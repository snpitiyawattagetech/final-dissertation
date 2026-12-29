"""Create the SQLite database and load the reference tables.

Usage:
    python3 -m src.db.init_db --source real --reset     # rebuild 03_database/dengue_real.db
    python3 -m src.db.init_db --source mock --reset     # rebuild 03_database/dengue_mock.db

Loads: data_sources, districts, district_aliases, epi_weeks, weather_stations.
Source observations (dengue, weather, population) are loaded by the ingest/clean
pipeline stages, not here.
"""

from __future__ import annotations

import argparse
import math
import sqlite3
import uuid
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from src.db.connection import DEFAULT_DB_PATH, PROJECT_ROOT, SQL_DIR, get_connection

DEFAULT_DATA_DIR = PROJECT_ROOT / "01_raw_sources" / "mock_synthetic"
CALENDAR_START = date(2018, 1, 1)      # Monday, ISO 2018-W01
CALENDAR_END = date(2026, 12, 28)      # Monday, ISO 2026-W53 (room for forward forecasts)


# --------------------------------------------------------------------------- schema
# Columns added after a table was first released: (table, column, type). CREATE TABLE IF NOT EXISTS
# does not change an existing table, so older databases get them here.
ADDED_COLUMNS = [("custom_predictions", "extra_json", "TEXT")]


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript((SQL_DIR / "schema.sql").read_text())
    for table, col, typ in ADDED_COLUMNS:
        if col not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    conn.executescript((SQL_DIR / "views.sql").read_text())


# --------------------------------------------------------------------------- calendar
def monsoon_phase(d: date) -> str:
    """Sri Lankan monsoon season for a date (month-based convention)."""
    m = d.month
    if m in (12, 1, 2):
        return "NE"     # North-East monsoon
    if m in (3, 4):
        return "FIM"    # First Inter-Monsoon
    if 5 <= m <= 9:
        return "SW"     # South-West monsoon
    return "SIM"        # Second Inter-Monsoon (Oct-Nov)


def _first_same_weekday(year: int, weekday: int) -> date:
    d = date(year, 1, 1)
    return d + timedelta(days=(weekday - d.weekday()) % 7)


def build_epi_weeks(start: date = CALENDAR_START, end: date = CALENDAR_END, calendar: str = "iso") -> list[tuple]:
    """Consecutive 7-day reporting periods from `start`.

    Year/week labels follow the ISO 8601 principle for any start weekday: a period belongs to
    the year that contains its MIDDLE day, and periods are numbered 1, 2, ... within that year.
    For Monday starts (calendar='iso') this is exactly ISO 8601 (middle day = Thursday); for the
    real data's Saturday-Friday weeks the middle day is Tuesday.
    """
    if calendar == "iso" and start.weekday() != 0:
        raise ValueError("ISO calendar must start on a Monday")
    rows, d = [], start
    while d <= end:
        mid = d + timedelta(days=3)
        first = _first_same_weekday(mid.year, mid.weekday())
        week = (mid - first).days // 7 + 1
        n_weeks = (date(mid.year, 12, 31) - first).days // 7 + 1        # 52 or 53
        angle = 2 * math.pi * (week - 1) / n_weeks
        rows.append((d.isoformat(), (d + timedelta(days=6)).isoformat(), mid.year, week, calendar,
                     round(math.sin(angle), 6), round(math.cos(angle), 6), monsoon_phase(mid)))
        d += timedelta(days=7)
    return rows


# --------------------------------------------------------------------------- loaders
DATASET_BY_PREFIX = {"SRC-DEN": "dengue", "SRC-WX": "weather", "SRC-POP": "population", "SRC-GEO": "boundaries"}


def load_reference(conn: sqlite3.Connection, data_dir: Path, calendar_start: date = CALENDAR_START,
                   calendar_end: date = CALENDAR_END, calendar: str = "iso") -> dict[str, int]:
    run_id = str(uuid.uuid4())
    conn.execute("INSERT INTO pipeline_runs (run_id, stage, config_json) VALUES (?, 'load_reference', json_object('data_dir', ?))",
                 (run_id, str(data_dir)))

    # data_sources (optional: the real dataset registers each report when it is uploaded)
    src_path = data_dir / "data_sources.csv"
    src = pd.read_csv(src_path) if src_path.exists() else pd.DataFrame(columns=["source_id"])
    for r in src.itertuples(index=False):
        dataset = next((v for k, v in DATASET_BY_PREFIX.items() if r.source_id.startswith(k)), "other")
        conn.execute("""
            INSERT OR REPLACE INTO data_sources
              (source_id, dataset, title, publisher, url, access_date, coverage, format, licence, limitations, is_synthetic)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (r.source_id, dataset, r.dataset, r.publisher, r.url, r.access_date, r.coverage,
             r.format, r.licence, r.notes, int(bool(r.is_synthetic))))

    # districts
    dist = pd.read_csv(data_dir / "districts.csv")
    defaults = {"unit_type": "district", "admin_level": "district",
                "parent_district_code": dist["district_code"], "parent_district_name": dist["district_name"]}
    for col, val in defaults.items():
        if col not in dist:
            dist[col] = val
    cols = ["district_code", "district_name", "unit_type", "parent_district_code", "parent_district_name",
            "admin_level", "province", "climate_zone", "centroid_lat", "centroid_lon", "area_km2"]
    dist = dist.astype(object).where(dist.notna(), None)
    conn.executemany(f"INSERT OR REPLACE INTO districts ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                     dist[cols].itertuples(index=False, name=None))

    # aliases (canonical names are aliases of themselves)
    al = pd.read_csv(data_dir / "district_aliases.csv")
    conn.executemany("INSERT OR REPLACE INTO district_aliases (alias_normalised, alias_original, district_code) VALUES (?,?,?)",
                     al[["alias_normalised", "alias", "district_code"]].itertuples(index=False, name=None))

    # epi-week calendar
    weeks = build_epi_weeks(calendar_start, calendar_end, calendar)
    conn.executemany("""INSERT OR REPLACE INTO epi_weeks (week_start, week_end, epi_year, epi_week, calendar,
                        week_of_year_sin, week_of_year_cos, monsoon_phase) VALUES (?,?,?,?,?,?,?,?)""", weeks)

    # weather stations (derived from the weather file header rows), if a weather file exists
    wx_path = data_dir / "weather_daily_raw.csv"
    if wx_path.exists():
        wx = pd.read_csv(wx_path, usecols=["station_id", "station_name", "district_hint"]).drop_duplicates()
        code = dict(zip(dist.district_name, dist.district_code))
        wx_src = next(s for s in src.source_id if s.startswith("SRC-WX"))
        conn.executemany("INSERT OR REPLACE INTO weather_stations (station_id, station_name, district_code, source_id) VALUES (?,?,?,?)",
                         [(r.station_id, r.station_name, code[r.district_hint], wx_src) for r in wx.itertuples(index=False)])

    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("data_sources", "districts", "district_aliases", "epi_weeks", "weather_stations")}
    conn.execute("UPDATE pipeline_runs SET status='success', finished_at=datetime('now'), rows_out=? WHERE run_id=?",
                 (sum(counts.values()), run_id))
    return counts


# --------------------------------------------------------------------------- main
def init_db(db_path: Path = DEFAULT_DB_PATH, data_dir: Path = DEFAULT_DATA_DIR, reset: bool = False,
            calendar_start: str | date | None = None, calendar_end: str | date | None = None,
            calendar: str = "iso") -> dict[str, int]:
    db_path = Path(db_path)
    if reset:
        for suffix in ("", "-wal", "-shm"):
            Path(str(db_path) + suffix).unlink(missing_ok=True)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = get_connection(db_path)
    try:
        create_schema(conn)
        start = date.fromisoformat(str(calendar_start)) if calendar_start else CALENDAR_START
        end = date.fromisoformat(str(calendar_end)) if calendar_end else CALENDAR_END
        counts = load_reference(conn, Path(data_dir), start, end, calendar)
        conn.commit()
        problems = conn.execute("PRAGMA foreign_key_check").fetchall()
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if problems or integrity != "ok":
            raise RuntimeError(f"Database checks failed: fk={problems}, integrity={integrity}")
        return counts
    finally:
        conn.close()


def init_from_config(cfg: dict, reset: bool = True) -> dict[str, int]:
    d = cfg["data"]
    return init_db(d["db_path"], d["reference_dir"], reset=reset, calendar_start=d["calendar_start"],
                   calendar_end=d["calendar_end"], calendar=d["calendar"])


def main() -> None:
    from src.config import load_config
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default=None, help="real | mock (default: config)")
    ap.add_argument("--reset", action="store_true", help="delete the existing database first")
    args = ap.parse_args()
    cfg = load_config(args.source)
    counts = init_from_config(cfg, args.reset)
    print(f"Database ready: {cfg['data']['db_path']}")
    for t, n in counts.items():
        print(f"  {t:<18} {n:>5} rows")


if __name__ == "__main__":
    main()
