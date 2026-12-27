"""Save an extracted NDCU weekly report into the real-data database as a CROSS-CHECK source.

Why cross-check only: the NDCU (NaDSys) weekly figures do not match the 2011-2025 RDHS
dataset week-for-week (different counting/notification systems; checked for 2025), so the
two series are never mixed in the modelling table.

Rules
* The PDF is archived in 01_raw_sources/dengue/ndcu_archive/ and registered in data_sources with its SHA-256.
  Uploading the same file twice is a no-op.
* NDCU uses ISO (Monday-Sunday) weeks. Each ISO week is mapped to the Saturday-Friday
  reporting week that overlaps it most (Monday - 2 days; 5 of 7 days shared).
* Every value is stored in dengue_reports with is_current = 0 (history/cross-check), so
  v_dengue_current - and therefore the models - keep using the primary dataset.
* Where the primary dataset has a value for the same unit-week, the difference is logged
  (qa_issues CROSSCHECK_DIFF) and visible in v_ndcu_crosscheck.
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from src.config import load_config
from src.db.init_db import init_from_config
from src.ingest import ndcu_pdf
from src.pipeline.clean import alias_map
from src.pipeline.runs import PipelineRun

NDCU_URL = "https://www.dengue.health.gov.lk/weekly-report/"


def ensure_real_db(cfg: dict | None = None) -> Path:
    cfg = cfg or load_config("real")
    db = cfg["data"]["db_path"]
    if not db.exists():
        init_from_config(cfg)
    return db


def to_reporting_week(iso_monday: str, cfg: dict) -> str:
    off = cfg.get("real_data", {}).get("ndcu_period_offset_days", 0) if cfg["data"]["calendar"] != "iso" else 0
    return (date.fromisoformat(iso_monday) + timedelta(days=off)).isoformat()


def source_id_for(ex: ndcu_pdf.Extraction, sha: str) -> str:
    return f"NDCU-{ex.report_year}-W{ex.report_week:02d}-{sha[:8]}"


def already_loaded(conn: sqlite3.Connection, sha: str) -> str | None:
    r = conn.execute("SELECT source_id FROM data_sources WHERE file_sha256=?", (sha,)).fetchone()
    return r[0] if r else None


def save_report(conn: sqlite3.Connection, ex: ndcu_pdf.Extraction, pdf_bytes: bytes, cfg: dict | None = None) -> dict:
    cfg = cfg or load_config("real")
    if not ex.ok:
        raise ValueError(f"{ex.filename}: extraction failed checks, not saved")
    sha = hashlib.sha256(pdf_bytes).hexdigest()
    if (sid := already_loaded(conn, sha)):
        return {"file": ex.filename, "status": "already loaded", "source_id": sid}

    src_id = source_id_for(ex, sha)
    report_week = to_reporting_week(ex.report_week_start, cfg)   # FK to the database calendar
    raw_dir = Path(cfg["data"]["data_dir"]) / "ndcu_archive"       # uploaded copies; originals stay untouched
    raw_dir.mkdir(parents=True, exist_ok=True)
    archived = raw_dir / f"{ex.report_year}-W{ex.report_week:02d}_{sha[:8]}.pdf"
    archived.write_bytes(pdf_bytes)

    aliases = alias_map(conn)
    weekly, notes = ndcu_pdf.to_weekly(ex, aliases)
    cum = ndcu_pdf.cumulative(ex, aliases)
    if len(weekly):
        weekly["week_start"] = [to_reporting_week(w, cfg) for w in weekly.week_start]
    valid_weeks = {r[0] for r in conn.execute("SELECT week_start FROM epi_weeks")}

    counts = {"stored": 0, "matches_primary": 0, "differs_from_primary": 0, "no_primary_value": 0, "out_of_calendar": 0}
    with PipelineRun(conn, "ingest", {"file": ex.filename, "source_id": src_id}) as run:
        failed = [c for c in ex.checks if not c.ok]
        conn.execute("""INSERT INTO data_sources (source_id, dataset, title, publisher, url, access_date, coverage,
                        variables, units, format, licence, file_sha256, transformations, limitations, is_synthetic)
                        VALUES (?, 'dengue', ?, ?, ?, ?, ?, ?, ?, 'PDF', ?, ?, ?, ?, 0)""",
                     (src_id, f"Weekly Dengue Update {ex.report_year} Week {ex.report_week}",
                      "National Dengue Control Unit, Ministry of Health, Sri Lanka", NDCU_URL, date.today().isoformat(),
                      f"{ex.period_text}; weeks {ex.weeks} of {ex.years}; {len(ex.rows)} districts/RDHS",
                      "reported dengue cases by district/RDHS; cumulative year-to-date", "cases", "Public report; check NDCU reuse terms",
                      sha, f"Table 1 extracted with pdfplumber (text-line parsing); archived as {archived.name}; "
                           "ISO week mapped to the overlapping Saturday-Friday week; 'Nil' read as 0; "
                           "stored as cross-check (is_current=0), not used for modelling",
                      "; ".join(f"{c.name}: {c.detail}" for c in failed) or None))

        for n in notes:
            run.issue("dengue_reports", f"{src_id}|{n['raw']}", n["issue_type"], n["action"], n["raw"], n.get("detail"))
        for c in failed:
            run.issue("dengue_reports", src_id, "TOTAL_MISMATCH" if "total" in c.name.lower() else "OTHER",
                      "FLAGGED", None, f"{c.name}: {c.detail}")

        for r in weekly.itertuples():
            key = f"{r.district_code}|{r.week_start}"
            if r.week_start not in valid_weeks:
                counts["out_of_calendar"] += 1
                run.issue("dengue_reports", key, "OUT_OF_RANGE", "EXCLUDED", r.raw_value, "week outside calendar")
                continue
            cases = None if pd.isna(r.cases) else int(r.cases)
            conn.execute("""DELETE FROM dengue_reports WHERE district_code=? AND week_start=? AND is_current=0
                            AND source_report_week=?""", (r.district_code, r.week_start, report_week))
            version = conn.execute("SELECT COALESCE(MAX(report_version),0)+1 FROM dengue_reports "
                                   "WHERE district_code=? AND week_start=?", (r.district_code, r.week_start)).fetchone()[0]
            conn.execute("""INSERT INTO dengue_reports (district_code, week_start, raw_district_name, raw_value,
                            reported_cases, report_version, is_current, source_id, source_doc, source_report_week,
                            source_week_label, pipeline_run_id) VALUES (?,?,?,?,?,?,0,?,?,?,?,?)""",
                         (r.district_code, r.week_start, r.raw_name, r.raw_value, cases, version, src_id,
                          f"{ex.filename} / Table 1", report_week, f"{r.iso_year}-W{r.iso_week:02d} (ISO)", run.run_id))
            counts["stored"] += 1
            prim = conn.execute("SELECT reported_cases FROM dengue_reports WHERE district_code=? AND week_start=? "
                                "AND is_current=1", (r.district_code, r.week_start)).fetchone()
            if prim is None or prim[0] is None or cases is None:
                counts["no_primary_value"] += 1
            elif prim[0] == cases:
                counts["matches_primary"] += 1
            else:
                counts["differs_from_primary"] += 1
                run.issue("dengue_reports", key, "CROSSCHECK_DIFF", "FLAGGED", r.raw_value,
                          f"NDCU {cases} vs primary {prim[0]} ({cases - prim[0]:+d})")

        conn.executemany("INSERT OR REPLACE INTO report_cumulative VALUES (?,?,?,?,?)",
                         [(src_id, c.district_code, int(c.year), ex.report_week,
                           None if pd.isna(c.value) else int(c.value)) for c in cum.itertuples()])
        run.finish(len(ex.rows), counts["stored"], str(counts))
    conn.commit()
    return {"file": ex.filename, "status": "saved", "source_id": src_id, "archived_as": str(archived), **counts}


def import_folder(conn: sqlite3.Connection, paths: list[Path], cfg: dict | None = None) -> list[dict]:
    """Extract + save every PDF (oldest report first so revisions apply in order)."""
    exs = []
    for p in paths:
        data = Path(p).read_bytes()
        ex = ndcu_pdf.extract(data, Path(p).name)
        exs.append((ex, data))
    exs.sort(key=lambda t: (t[0].report_year or 0, t[0].report_week or 0))
    out = []
    for ex, data in exs:
        if ex.ok:
            out.append(save_report(conn, ex, data, cfg))
        else:
            out.append({"file": ex.filename, "status": "failed checks",
                        "errors": [f"{c.name}: {c.detail}" for c in ex.checks if not c.ok and c.severity == "error"]})
    return out
