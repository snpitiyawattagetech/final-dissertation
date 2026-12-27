"""Data-quality audit summary (feeds the feasibility report and the dashboard)."""

from __future__ import annotations

import sqlite3

import pandas as pd

from src.config import load_config


def completeness(conn: sqlite3.Connection, start: str | None = None, end: str | None = None) -> pd.DataFrame:
    cfg = load_config()["study"]
    start, end = start or cfg["start_week"], end or cfg["end_week"]
    return pd.read_sql("""
        SELECT district_code, district_name,
               COUNT(*) AS n_weeks,
               ROUND(100.0 * SUM(reported_cases IS NOT NULL) / COUNT(*), 1) AS pct_cases,
               ROUND(100.0 * SUM(rain_mm IS NOT NULL) / COUNT(*), 1) AS pct_rain,
               ROUND(100.0 * SUM(tmean_c IS NOT NULL) / COUNT(*), 1) AS pct_temp,
               ROUND(100.0 * SUM(rh_pct  IS NOT NULL) / COUNT(*), 1) AS pct_rh
        FROM v_weekly_panel WHERE week_start BETWEEN ? AND ?
        GROUP BY district_code, district_name ORDER BY district_code""",
        conn, params=(start, end))


def apply_inclusion_rule(conn: sqlite3.Connection) -> pd.DataFrame:
    """Mark districts below the completeness threshold as excluded (with a reason)."""
    thr = load_config()["study"]["min_completeness_pct"]
    comp = completeness(conn)
    for r in comp.itertuples():
        ok = r.pct_cases >= thr
        conn.execute("UPDATE districts SET in_study=?, exclusion_reason=? WHERE district_code=?",
                     (int(ok), None if ok else f"Only {r.pct_cases}% of target weeks present (< {thr}%)",
                      r.district_code))
    conn.commit()
    return comp


def print_audit(conn: sqlite3.Connection) -> None:
    comp = apply_inclusion_rule(conn)
    pd.set_option("display.width", 140)
    print("Completeness by district (%):")
    print(comp.to_string(index=False))
    print("\nQA issues:")
    print(pd.read_sql("SELECT * FROM v_qa_summary", conn).to_string(index=False))
    print("\nExcluded districts:")
    exc = pd.read_sql("SELECT district_name, exclusion_reason FROM districts WHERE in_study=0", conn)
    print(exc.to_string(index=False) if len(exc) else "  none (all districts meet the inclusion rule)")
