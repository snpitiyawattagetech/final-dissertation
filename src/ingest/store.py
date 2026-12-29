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
from src.db.connection import get_connection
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
    else:
        extend_calendar(db, cfg)
    return db


def extend_calendar(db, cfg: dict) -> int:
    """Add reporting weeks up to the configured calendar_end to an existing database (never removes any)."""
    from src.db.init_db import build_epi_weeks
    d = cfg["data"]
    rows = build_epi_weeks(date.fromisoformat(d["calendar_start"]), date.fromisoformat(d["calendar_end"]), d["calendar"])
    with get_connection(db) as conn:
        before = conn.execute("SELECT COUNT(*) FROM epi_weeks").fetchone()[0]
        conn.executemany("""INSERT OR IGNORE INTO epi_weeks (week_start, week_end, epi_year, epi_week, calendar,
                            week_of_year_sin, week_of_year_cos, monsoon_phase) VALUES (?,?,?,?,?,?,?,?)""", rows)
        conn.commit()
        return conn.execute("SELECT COUNT(*) FROM epi_weeks").fetchone()[0] - before


def primary_csv_end(conn: sqlite3.Connection) -> str | None:
    """Last week with a value from the primary dengue CSV (not from NDCU reports)."""
    return conn.execute("""SELECT MAX(week_start) FROM dengue_reports
                           WHERE is_current=1 AND source_id NOT LIKE 'NDCU-%'""").fetchone()[0]


def promote_ndcu(conn: sqlite3.Connection, cfg: dict | None = None) -> dict:
    """ndcu_role = extend: for every unit-week AFTER the primary CSV ends, the value from the newest
    NDCU report (later reports include delayed hospital reports, marked *) becomes the current
    value (is_current = 1). Weeks covered by the CSV are never changed. Idempotent."""
    cfg = cfg or load_config("real")
    role = cfg.get("real_data", {}).get("ndcu_role", "crosscheck")
    end = primary_csv_end(conn)
    if role != "extend" or end is None:
        n = conn.execute("UPDATE dengue_reports SET is_current=0 WHERE source_id LIKE 'NDCU-%' AND is_current=1").rowcount
        conn.commit()
        return {"role": role, "demoted": n}
    conn.execute("UPDATE dengue_reports SET is_current=0 WHERE source_id LIKE 'NDCU-%' AND is_current=1")
    conn.execute("""UPDATE dengue_reports SET is_current=1 WHERE report_id IN (
                        SELECT report_id FROM (
                            SELECT report_id, ROW_NUMBER() OVER (PARTITION BY district_code, week_start
                                   ORDER BY source_report_week DESC, report_version DESC) AS rk
                            FROM dengue_reports WHERE source_id LIKE 'NDCU-%' AND week_start > ?) WHERE rk = 1)""", (end,))
    r = conn.execute("""SELECT COUNT(*), COUNT(DISTINCT week_start), MIN(week_start), MAX(week_start) FROM dengue_reports
                        WHERE is_current=1 AND source_id LIKE 'NDCU-%'""").fetchone()
    conn.commit()
    return {"role": role, "primary_csv_end": end, "ndcu_unit_weeks": r[0], "ndcu_weeks": r[1],
            "first": r[2], "last": r[3]}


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
                           "stored as cross-check (is_current=0); with real_data.ndcu_role=extend, weeks after the "
                           "primary CSV ends become primary data (newest report wins)",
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


# ----------------------------------------------------------------------------- sentinel hospitals (Table 3)
HOSPITAL_REF_ID = "REF-SENTINEL-HOSPITALS"


def load_hospital_reference(conn: sqlite3.Connection, cfg: dict | None = None) -> dict[str, str]:
    """Upsert the sentinel-hospital reference list; return {normalised printed name: hospital_id}."""
    cfg = cfg or load_config("real")
    path = Path(cfg["data"]["reference_dir"]) / "sentinel_hospitals.csv"
    ref = pd.read_csv(path, dtype=str, keep_default_na=False)
    conn.execute("""INSERT INTO data_sources (source_id, dataset, title, publisher, access_date, format, file_sha256,
                    transformations, limitations, is_synthetic) VALUES (?, 'other', ?, ?, ?, 'CSV', ?, ?, ?, 0)
                    ON CONFLICT (source_id) DO UPDATE SET file_sha256=excluded.file_sha256""",
                 (HOSPITAL_REF_ID, "Sentinel hospitals and their RDHS unit", "compiled for this project",
                  date.today().isoformat(), hashlib.sha256(path.read_bytes()).hexdigest(),
                  "hospital names as printed in NDCU Table 3, linked to the RDHS unit of the hospital's location",
                  "national referral hospitals (NHSL, NIID, LRH) admit patients from many units"))
    conn.executemany("""INSERT INTO hospitals (hospital_id, hospital_name, hospital_type, district_code, source_id)
                        VALUES (?,?,?,?,?) ON CONFLICT (hospital_id) DO UPDATE SET hospital_name=excluded.hospital_name,
                        hospital_type=excluded.hospital_type, district_code=excluded.district_code""",
                     [(r.hospital_id, r.hospital_name, r.hospital_type, r.district_code, HOSPITAL_REF_ID)
                      for r in ref.itertuples()])
    gone = {r[0] for r in conn.execute("SELECT hospital_id FROM hospitals WHERE source_id=?", (HOSPITAL_REF_ID,))} \
        - set(ref.hospital_id)
    conn.executemany("DELETE FROM hospitals WHERE hospital_id=?", [(g,) for g in gone])   # merged/removed entries
    keys = {}
    for r in ref.itertuples():
        for a in [r.hospital_id, *r.aliases.split("|")]:
            keys[ndcu_pdf.hospital_key(a)] = r.hospital_id
    return keys


def import_hospital_tables(conn: sqlite3.Connection, paths: list[Path], cfg: dict | None = None) -> dict:
    """Table 3 of every NDCU report already registered in data_sources. Idempotent."""
    cfg = cfg or load_config("real")
    keys = load_hospital_reference(conn, cfg)
    valid = {r[0] for r in conn.execute("SELECT week_start FROM epi_weeks")}
    n, unknown = 0, set()
    with PipelineRun(conn, "ingest", {"dataset": "sentinel_hospitals", "files": len(paths)}) as run:
        for p in paths:
            data = Path(p).read_bytes()
            sid = already_loaded(conn, hashlib.sha256(data).hexdigest())
            if not sid or not sid.startswith("NDCU-"):
                continue
            ex = ndcu_pdf.extract(data, Path(p).name)
            if not ex.ok:
                continue
            wa, wb = ex.weeks
            ya = ex.report_year - (1 if wa > wb else 0)
            weeks = {"week_a": to_reporting_week(date.fromisocalendar(ya, wa, 1).isoformat(), cfg),
                     "week_b": to_reporting_week(date.fromisocalendar(ex.report_year, wb, 1).isoformat(), cfg)}
            rep = to_reporting_week(ex.report_week_start, cfg)
            conn.execute("DELETE FROM hospital_weekly WHERE source_id=?", (sid,))
            for r in ndcu_pdf.sentinel_hospitals(data).itertuples():
                hid = keys.get(ndcu_pdf.hospital_key(r.raw_name))
                if hid is None:
                    unknown.add(r.raw_name)
                    continue
                for col, wk in weeks.items():
                    v, _ = ndcu_pdf.parse_value(getattr(r, col))
                    if v is None or wk not in valid:
                        continue
                    conn.execute("""INSERT OR REPLACE INTO hospital_weekly (hospital_id, week_start, avg_midnight_total,
                                    raw_name, source_id, source_report_week) VALUES (?,?,?,?,?,?)""",
                                 (hid, wk, float(v), r.raw_name, sid, rep))
                    n += 1
        for u in sorted(unknown):
            run.issue("hospital_weekly", u, "UNKNOWN_NAME", "EXCLUDED", u,
                      "add to 03_database/reference/sentinel_hospitals.csv (aliases) if legitimate")
        run.finish(len(paths), n, f"{len(unknown)} unknown hospital names")
    conn.commit()
    return {"rows": n, "unknown_names": sorted(unknown)}
