"""Stage 2: validate and clean raw sources, load them into the database.

Rules (PROJECT_PLAN.md §8):
* Raw text is always kept; an unusable value becomes NULL, never a guess.
* Every mapping / drop / null is written to qa_issues with a reason code.
* All report versions are kept; exactly one is marked is_current.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta

import numpy as np
import pandas as pd

from src.config import file_sha256, load_config
from src.pipeline.runs import PipelineRun

INT_RE = re.compile(r"^\d+$")


# ----------------------------------------------------------------------------- helpers
def alias_map(conn: sqlite3.Connection) -> dict[str, str]:
    return dict(conn.execute("SELECT alias_normalised, district_code FROM district_aliases").fetchall())


def canonical_names(conn: sqlite3.Connection) -> dict[str, str]:
    return dict(conn.execute("SELECT district_code, district_name FROM districts").fetchall())


def iso_week_start(year: int, week: int) -> str | None:
    try:
        return date.fromisocalendar(int(year), int(week), 1).isoformat()
    except ValueError:
        return None


def register_file_hash(conn, source_id: str, path):
    conn.execute("UPDATE data_sources SET file_sha256=? WHERE source_id=?", (file_sha256(path), source_id))


def parse_cases(raw, max_plausible: int) -> tuple[int | None, str | None]:
    """Return (value, issue_type). value is None when unusable."""
    if raw is None or (isinstance(raw, float) and np.isnan(raw)):
        return None, "INVALID_VALUE"
    s = str(raw).strip()
    if s == "" or s.lower() in {"n/a", "na", "-", "nan", "null"}:
        return None, "INVALID_VALUE"
    if re.fullmatch(r"-\d+", s):
        return None, "NEGATIVE_VALUE"
    if not INT_RE.match(s):
        return None, "INVALID_VALUE"          # e.g. OCR error '1O5'
    v = int(s)
    if v > max_plausible:
        return None, "IMPLAUSIBLE_VALUE"
    return v, None


# ----------------------------------------------------------------------------- dengue
def clean_dengue(conn: sqlite3.Connection, cfg: dict) -> dict:
    path = cfg["data"]["data_dir"] / "dengue_weekly_raw.csv"
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    aliases, names = alias_map(conn), canonical_names(conn)
    src_id = conn.execute("SELECT source_id FROM data_sources WHERE dataset='dengue'").fetchone()[0]
    valid_weeks = {r[0] for r in conn.execute("SELECT week_start FROM epi_weeks")}
    max_ok = cfg["cleaning"]["dengue_max_plausible"]

    with PipelineRun(conn, "clean", {"dataset": "dengue", "file": str(path)}) as run:
        register_file_hash(conn, src_id, path)
        n_in = len(raw)

        # 1. exact duplicates
        dup_mask = raw.duplicated(keep="first")
        for _, r in raw[dup_mask].iterrows():
            run.issue("dengue_reports", f"{r.district_name}|{r.year}-W{r.epi_week}|v{r.report_version}",
                      "EXACT_DUPLICATE", "DROPPED")
        raw = raw[~dup_mask].copy()

        # 2. district names -> codes
        raw["norm"] = raw["district_name"].str.strip().str.lower()
        raw["district_code"] = raw["norm"].map(aliases)
        for _, r in raw[raw.district_code.isna()].iterrows():
            run.issue("dengue_reports", f"{r.district_name}|{r.year}-W{r.epi_week}", "UNKNOWN_NAME", "EXCLUDED",
                      r.district_name, "Add to district_aliases if legitimate")
        raw = raw[raw.district_code.notna()].copy()
        variant = raw["district_name"] != raw["district_code"].map(names)
        for _, r in raw[variant].iterrows():
            run.issue("dengue_reports", f"{r.district_code}|{r.year}-W{r.epi_week}", "NAME_VARIANT", "MAPPED",
                      r.district_name, f"-> {names[r.district_code]}")

        # 3. weeks
        raw["week_start"] = [iso_week_start(y, w) for y, w in zip(raw.year, raw.epi_week)]
        bad_week = raw.week_start.isna() | ~raw.week_start.isin(valid_weeks)
        for _, r in raw[bad_week].iterrows():
            run.issue("dengue_reports", f"{r.district_code}|{r.year}-W{r.epi_week}", "OUT_OF_RANGE", "EXCLUDED",
                      f"{r.year}-W{r.epi_week}", "Week not in calendar")
        raw = raw[~bad_week].copy()

        # 4. values
        parsed = [parse_cases(v, max_ok) for v in raw.reported_cases]
        raw["cases"] = [p[0] for p in parsed]
        raw["issue"] = [p[1] for p in parsed]
        raw["report_version"] = raw["report_version"].astype(int)
        for _, r in raw[raw.issue.notna()].iterrows():
            run.issue("dengue_reports", f"{r.district_code}|{r.week_start}|v{r.report_version}", r.issue, "SET_NULL",
                      r.reported_cases)

        # 5. conflicting rows with same key (not exact duplicates) -> keep first, log
        key = ["district_code", "week_start", "report_version"]
        conflict = raw.duplicated(key, keep="first")
        for _, r in raw[conflict].iterrows():
            run.issue("dengue_reports", f"{r.district_code}|{r.week_start}|v{r.report_version}", "OTHER", "DROPPED",
                      r.reported_cases, "Conflicting duplicate key")
        raw = raw[~conflict].copy()

        # 6. revisions: current = latest version with a valid value (else latest version)
        raw = raw.sort_values(key)
        raw["has_val"] = raw["cases"].notna()
        raw["is_current"] = 0
        for (dc, wk), g in raw.groupby(["district_code", "week_start"]):
            valid = g[g.has_val]
            chosen = (valid if len(valid) else g).index[-1]
            raw.loc[chosen, "is_current"] = 1
            if len(g) > 1:
                run.issue("dengue_reports", f"{dc}|{wk}", "REVISED_RECORD", "KEPT_LATEST",
                          ",".join(g.reported_cases), f"{len(g)} versions; current=v{raw.loc[chosen, 'report_version']}")

        rows = [(r.district_code, r.week_start, r.district_name, r.reported_cases,
                 None if pd.isna(r.cases) else int(r.cases), int(r.report_version), int(r.is_current),
                 src_id, r.source_doc, run.run_id) for r in raw.itertuples()]
        conn.execute("DELETE FROM dengue_reports")
        conn.executemany("""INSERT INTO dengue_reports
            (district_code, week_start, raw_district_name, raw_value, reported_cases, report_version,
             is_current, source_id, source_doc, pipeline_run_id) VALUES (?,?,?,?,?,?,?,?,?,?)""", rows)

        # 7. missing district-weeks and reporting gaps (flag only; never imputed)
        study = pd.date_range(cfg["study"]["start_week"], cfg["study"]["end_week"], freq="7D").strftime("%Y-%m-%d")
        present = conn.execute("""SELECT district_code, week_start FROM dengue_reports
                                  WHERE is_current=1 AND reported_cases IS NOT NULL""").fetchall()
        present = {tuple(r) for r in present}
        n_missing = 0
        for dc in names:
            run_len, gap_start = 0, None
            for wk in list(study) + [None]:
                missing = wk is not None and (dc, wk) not in present
                if missing:
                    n_missing += 1
                    run.issue("dengue_reports", f"{dc}|{wk}", "MISSING_RECORD", "FLAGGED")
                    gap_start = gap_start or wk
                    run_len += 1
                else:
                    if run_len >= 3:
                        run.issue("dengue_reports", f"{dc}|{gap_start}", "REPORTING_GAP", "FLAGGED",
                                  detail=f"{run_len} consecutive weeks missing from {gap_start}")
                    run_len, gap_start = 0, None
        run.finish(n_in, len(rows), f"{n_missing} district-weeks without a usable value")
    conn.commit()
    return {"rows_in": n_in, "rows_out": len(rows), "missing_weeks": n_missing}


# ----------------------------------------------------------------------------- weather
def clean_weather(conn: sqlite3.Connection, cfg: dict) -> dict:
    path = cfg["data"]["data_dir"] / "weather_daily_raw.csv"
    wx = pd.read_csv(path)
    src_id = conn.execute("SELECT source_id FROM data_sources WHERE dataset='weather'").fetchone()[0]
    ranges = cfg["cleaning"]["weather_ranges"]
    sentinels = set(cfg["cleaning"]["sentinels"])

    with PipelineRun(conn, "clean", {"dataset": "weather", "file": str(path)}) as run:
        register_file_hash(conn, src_id, path)
        n_in = len(wx)
        wx = wx.drop_duplicates(["station_id", "obs_date"], keep="first")
        for col, (lo, hi) in ranges.items():
            s = wx[col]
            sent = s.isin(sentinels)
            oor = s.notna() & ~sent & ((s < lo) | (s > hi))
            for i in wx.index[sent]:
                run.issue("weather_daily", f"{wx.at[i, 'station_id']}|{wx.at[i, 'obs_date']}|{col}",
                          "SENTINEL_VALUE", "SET_NULL", wx.at[i, col])
            for i in wx.index[oor]:
                run.issue("weather_daily", f"{wx.at[i, 'station_id']}|{wx.at[i, 'obs_date']}|{col}",
                          "OUT_OF_RANGE", "SET_NULL", wx.at[i, col], f"allowed [{lo}, {hi}]")
            wx.loc[sent | oor, col] = np.nan
        inverted = wx.tmax_c.notna() & wx.tmin_c.notna() & (wx.tmax_c < wx.tmin_c)
        for i in wx.index[inverted]:
            run.issue("weather_daily", f"{wx.at[i, 'station_id']}|{wx.at[i, 'obs_date']}", "IMPLAUSIBLE_VALUE",
                      "SET_NULL", f"tmax={wx.at[i, 'tmax_c']}, tmin={wx.at[i, 'tmin_c']}")
        wx.loc[inverted, ["tmax_c", "tmin_c"]] = np.nan

        conn.execute("DELETE FROM weather_daily")
        cols = ["station_id", "obs_date", "rainfall_mm", "tmax_c", "tmin_c", "rh_mean_pct"]
        rows = [tuple(None if pd.isna(v) else v for v in r) + (src_id, run.run_id)
                for r in wx[cols].itertuples(index=False, name=None)]
        conn.executemany("""INSERT INTO weather_daily (station_id, obs_date, rainfall_mm, tmax_c, tmin_c,
                            rh_mean_pct, source_id, pipeline_run_id) VALUES (?,?,?,?,?,?,?,?)""", rows)
        run.finish(n_in, len(rows))
    conn.commit()
    return {"rows_in": n_in, "rows_out": len(rows)}


# ----------------------------------------------------------------------------- population
def clean_population(conn: sqlite3.Connection, cfg: dict) -> dict:
    path = cfg["data"]["data_dir"] / "population_district_raw.csv"
    pop = pd.read_csv(path)
    aliases = alias_map(conn)
    src_id = conn.execute("SELECT source_id FROM data_sources WHERE dataset='population'").fetchone()[0]
    with PipelineRun(conn, "clean", {"dataset": "population", "file": str(path)}) as run:
        register_file_hash(conn, src_id, path)
        pop["district_code"] = pop.district_name.str.strip().str.lower().map(aliases)
        for _, r in pop[pop.district_code.isna()].iterrows():
            run.issue("population_records", r.district_name, "UNKNOWN_NAME", "EXCLUDED", r.district_name)
        pop = pop[pop.district_code.notna()]
        conn.execute("DELETE FROM population_records")
        conn.executemany("""INSERT INTO population_records (district_code, year, population, estimate_type, source_id)
                            VALUES (?,?,?,?,?)""",
                         [(r.district_code, int(r.year), int(r.population), r.estimate_type, src_id)
                          for r in pop.itertuples()])
        run.finish(len(pop), len(pop))
    conn.commit()
    return {"rows_out": len(pop)}


def run_all(conn: sqlite3.Connection) -> dict:
    cfg = load_config()
    return {"dengue": clean_dengue(conn, cfg), "weather": clean_weather(conn, cfg),
            "population": clean_population(conn, cfg)}
