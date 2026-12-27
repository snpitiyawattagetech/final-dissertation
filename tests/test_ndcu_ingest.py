"""Tests for reading NDCU Weekly Dengue Update PDFs and saving them to the real-data DB as a
cross-check source. Uses the real report 01_raw_sources/dengue/Weekly-Dengue-Update-2026-Week-48.pdf."""

from __future__ import annotations

import copy
from pathlib import Path

import pandas as pd
import pytest

from src.config import PROJECT_ROOT, config_copy
from src.db.connection import get_connection
from src.ingest import ndcu_pdf
from src.ingest.store import ensure_real_db, save_report
from src.pipeline.real import readiness

CANDIDATES = [PROJECT_ROOT / "01_raw_sources" / "dengue" / "Weekly-Dengue-Update-2026-Week-48.pdf",
              *sorted((PROJECT_ROOT / "01_raw_sources" / "dengue").glob("2026-W48_*.pdf"))]
PDF = next((p for p in CANDIDATES if p.exists()), None)
pytestmark = pytest.mark.skipif(PDF is None, reason="sample NDCU report not available")


@pytest.fixture(scope="module")
def ex():
    return ndcu_pdf.extract(PDF.read_bytes(), PDF.name)


@pytest.fixture()
def real(tmp_path):
    cfg = config_copy("real")
    cfg["data"]["db_path"] = tmp_path / "real.db"
    cfg["data"]["data_dir"] = tmp_path / "raw"
    ensure_real_db(cfg)
    conn = get_connection(cfg["data"]["db_path"])
    yield cfg, conn
    conn.close()


# ------------------------------------------------------------------ extraction
def test_header_and_iso_week(ex):
    assert (ex.report_year, ex.report_week) == (2026, 48)
    assert ex.report_week_start == "2026-11-23"
    assert ex.years == (2025, 2026) and ex.weeks == (47, 48)
    assert next(c for c in ex.checks if "ISO" in c.name).ok          # NDCU weeks are ISO weeks


def test_all_rows_and_checks_pass(ex):
    assert ex.ok and len(ex.rows) == 26
    assert all(c.ok for c in ex.checks)                              # incl. totals add up


def test_known_values(ex):
    r = ex.rows.set_index("raw_name")
    assert list(r.loc["Colombo"]) == ["300", "260", "579", "604", "11703", "26834"]
    assert list(r.loc["Galle"])[:4] == ["56", "59", "122*", "112"]   # row split across cells in the PDF
    assert r.loc["Vavuniya", "prev_wk_a"] == "Nil"
    assert ex.total["cur_wk_b"] == "2395"


@pytest.mark.parametrize("raw,expected", [("345*", (345, "asterisk")), ("Nil", (0, "nil")),
                                          ("1,203", (1203, None)), ("-", (None, "dash")), ("x", (None, "invalid"))])
def test_parse_value(raw, expected):
    assert ndcu_pdf.parse_value(raw) == expected


def test_week_one_report_maps_previous_week_to_previous_year(ex):
    e = copy.copy(ex)
    e.years, e.weeks = (2025, 2026), (53, 1)
    p = ndcu_pdf.column_periods(e)
    assert p["cur_wk_a"] == (2025, 53) and p["cur_wk_b"] == (2026, 1)


def test_rdhs_rows_map_one_to_one(ex):
    al = dict(pd.read_csv(PROJECT_ROOT / "03_database/reference/district_aliases.csv")[["alias_normalised", "district_code"]].values)
    w, notes = ndcu_pdf.to_weekly(ex, al)
    assert len(w) == 26 * 4 and w.district_code.nunique() == 26
    assert not [n for n in notes if n["issue_type"] == "UNKNOWN_NAME"]
    wk = w[(w.iso_year == 2026) & (w.iso_week == 48)].set_index("district_code").cases
    assert wk["LK-52-AMP"] == 26 and wk["LK-52-KAL"] == 146          # two separate RDHS units


def test_non_pdf_is_rejected():
    e = ndcu_pdf.extract(b"not a pdf", "x.pdf")
    assert not e.ok


# ------------------------------------------------------------------ saving (cross-check only)
def test_save_is_crosscheck_only_and_idempotent(ex, real):
    cfg, conn = real
    r = save_report(conn, ex, PDF.read_bytes(), cfg)
    assert r["status"] == "saved" and r["stored"] == 104
    assert save_report(conn, ex, PDF.read_bytes(), cfg)["status"] == "already loaded"
    # NDCU ISO week 2026-W48 (Mon 2026-11-23) -> Saturday-Friday week starting 2026-11-21
    v = conn.execute("SELECT ndcu_cases, primary_cases FROM v_ndcu_crosscheck "
                     "WHERE district_code='LK-11' AND week_start='2026-11-21'").fetchone()
    assert tuple(v) == (604, None)
    assert conn.execute("SELECT COUNT(*) FROM v_dengue_current").fetchone()[0] == 0   # never used for modelling
    assert Path(r["archived_as"]).exists()
    assert conn.execute("SELECT COUNT(*) FROM report_cumulative").fetchone()[0] == 52


def test_crosscheck_difference_is_logged(ex, real):
    cfg, conn = real
    gam = ndcu_pdf.parse_value(ex.rows.set_index("raw_name").loc["Gampaha", "cur_wk_b"])[0]
    conn.execute("INSERT INTO data_sources (source_id, dataset, title, publisher, access_date) VALUES ('P','dengue','primary','test','2026-01-01')")
    conn.executemany("INSERT INTO dengue_reports (district_code, week_start, raw_district_name, raw_value, reported_cases, "
                     "is_current, source_id) VALUES (?, '2026-11-21', 'x', ?, ?, 1, 'P')", [("LK-11", "600", 600), ("LK-12", str(gam), gam)])
    r = save_report(conn, ex, PDF.read_bytes(), cfg)
    assert r["differs_from_primary"] == 1 and r["matches_primary"] == 1
    d = conn.execute("SELECT difference FROM v_ndcu_crosscheck WHERE district_code='LK-11' AND week_start='2026-11-21'").fetchone()
    assert d[0] == 4
    assert conn.execute("SELECT COUNT(*) FROM qa_issues WHERE issue_type='CROSSCHECK_DIFF'").fetchone()[0] == 1


def test_readiness_without_primary_data(real):
    cfg, conn = real
    r = readiness(conn, cfg)
    assert not r.ready and r.n_weeks == 0


# ------------------------------------------------------------------ header formats (no PDF needed)
@pytest.mark.parametrize("text,week,year,start,end", [
    ("Week 48 (23rd – 29th November 2026)", 48, 2026, "2026-11-23", "2026-11-29"),
    ("Week 49 (30th November – 06th December 2026)", 49, 2026, "2026-11-30", "2026-12-06"),   # spans two months
    ("Week 1 (29th December 2025 – 04th January 2026)", 1, 2026, "2025-12-29", "2026-01-04"),  # spans two years
    ("Week 1 (29th December – 04th January 2026)", 1, 2026, "2025-12-29", "2026-01-04"),       # start year omitted
    ("Week 53 (28th December 2026 - 03rd January 2027)", 53, 2026, "2026-12-28", "2027-01-03"),  # ISO year = 2026
    ("Week 9 (23 Feb – 1 Mar 2026)", 9, 2026, "2026-02-23", "2026-03-01"),                   # abbreviations, no ordinals
])
def test_parse_header_formats(text, week, year, start, end):
    h = ndcu_pdf.parse_header(text)
    assert (h["week"], h["year"], h["start"].isoformat(), h["end"].isoformat()) == (week, year, start, end)


def test_parse_header_rejects_other_text():
    assert ndcu_pdf.parse_header("Weekly Dengue Update, no header here") is None
