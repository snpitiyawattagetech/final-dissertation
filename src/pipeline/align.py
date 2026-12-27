"""Aggregate daily weather to reporting unit x reporting week (roadmap Stage 5).

Method (documented for the dissertation, see 04_reports/weather_alignment_report.md):
* Each day is assigned to the reporting period that contains it, using the database calendar
  (`epi_weeks`): Saturday-Friday weeks for the real data (the dengue file's own periods),
  Monday-Sunday ISO weeks for the mock data. The weather file's own week labels are not used.
* Daily values of the unit's grid point / station(s) are averaged per day first.
* Weekly rainfall   = mean daily rainfall over valid days x 7 (6 valid days are not under-counted).
* Rain days        = number of valid days with rainfall >= `rainy_day_mm`.
* Mean temperature = mean of daily means (or of (max+min)/2 if no daily mean is provided).
* Max / min        = highest daily maximum / lowest daily minimum in the week.
* Humidity         = mean daily relative humidity.
* A variable is NULL for a week with fewer than `min_valid_days_per_week` valid days.
* Weeks with no observations at all are still inserted with NULLs (missingness is explicit).
"""

from __future__ import annotations

import sqlite3

import numpy as np
import pandas as pd

from src.config import load_config
from src.pipeline.runs import PipelineRun


def assign_periods(dates: pd.Series, calendar: pd.DataFrame) -> pd.Series:
    """Map each date to the week_start of the calendar period containing it (NaN if none)."""
    cal = calendar.assign(ws=pd.to_datetime(calendar.week_start), we=pd.to_datetime(calendar.week_end)).sort_values("ws")
    left = pd.DataFrame({"d": pd.to_datetime(dates).values, "i": np.arange(len(dates))}).sort_values("d")
    m = pd.merge_asof(left, cal[["ws", "we", "week_start"]], left_on="d", right_on="ws", direction="backward")
    m.loc[m.d > m.we, "week_start"] = np.nan
    return pd.Series(m.sort_values("i").week_start.values, index=dates.index)


def align_weather(conn: sqlite3.Connection) -> dict:
    cfg = load_config()
    min_days = cfg["cleaning"]["min_valid_days_per_week"]
    rain_mm = cfg["cleaning"].get("rainy_day_mm", 1.0)
    daily = pd.read_sql("""
        SELECT s.district_code, w.obs_date, w.rainfall_mm, w.tmax_c, w.tmin_c, w.tmean_c, w.rh_mean_pct, w.source_id
        FROM weather_daily w JOIN weather_stations s ON s.station_id = w.station_id""", conn)
    if daily.empty:
        return {"daily_rows": 0, "weekly_rows": 0}
    src_id = daily.source_id.iloc[0]
    calendar = pd.read_sql("SELECT week_start, week_end FROM epi_weeks", conn)

    with PipelineRun(conn, "align", {"min_valid_days": min_days, "rainy_day_mm": rain_mm}) as run:
        d = daily.groupby(["district_code", "obs_date"], as_index=False)[
            ["rainfall_mm", "tmax_c", "tmin_c", "tmean_c", "rh_mean_pct"]].mean()
        d["tmean_c"] = d.tmean_c.fillna((d.tmax_c + d.tmin_c) / 2)
        d["week_start"] = assign_periods(d.obs_date, calendar)
        outside = d.week_start.isna()
        if outside.any():
            run.issue("weather_daily", f"{int(outside.sum())} days", "OUT_OF_RANGE", "EXCLUDED",
                      detail="days outside the reporting calendar")
        d = d[~outside]
        d["rain_day"] = np.where(d.rainfall_mm.notna(), (d.rainfall_mm >= rain_mm).astype(float), np.nan)

        g = d.groupby(["district_code", "week_start"])
        wk = pd.DataFrame({
            "rain_mean": g.rainfall_mm.mean(), "rain_n": g.rainfall_mm.count(), "rainy_days": g.rain_day.sum(),
            "tmean_c": g.tmean_c.mean(), "t_n": g.tmean_c.count(),
            "tmax_c": g.tmax_c.max(), "tmin_c": g.tmin_c.min(),
            "rh_pct": g.rh_mean_pct.mean(), "rh_n": g.rh_mean_pct.count(),
        }).reset_index()
        wk["rain_mm"] = np.where(wk.rain_n >= min_days, wk.rain_mean * 7, np.nan)
        wk.loc[wk.rain_n < min_days, "rainy_days"] = np.nan
        for col, n in (("tmean_c", "t_n"), ("tmax_c", "t_n"), ("tmin_c", "t_n"), ("rh_pct", "rh_n")):
            wk.loc[wk[n] < min_days, col] = np.nan
        wk["valid_days"] = wk[["rain_n", "t_n", "rh_n"]].max(axis=1).astype(int)

        # full grid: every unit x calendar week inside the observed date range
        weeks = calendar[(calendar.week_start >= wk.week_start.min()) & (calendar.week_start <= wk.week_start.max())]
        grid = pd.MultiIndex.from_product([wk.district_code.unique(), weeks.week_start], names=["district_code", "week_start"])
        wk = wk.set_index(["district_code", "week_start"]).reindex(grid).reset_index()
        wk["valid_days"] = wk["valid_days"].fillna(0).astype(int)

        for r in wk[wk.valid_days < min_days].itertuples():
            run.issue("weather_records", f"{r.district_code}|{r.week_start}", "INSUFFICIENT_DAYS", "SET_NULL",
                      detail=f"{r.valid_days} valid days")

        conn.execute("DELETE FROM weather_records")
        rows = [(r.district_code, r.week_start,
                 *[None if pd.isna(v) else round(float(v), 2) for v in (r.rain_mm, r.tmean_c, r.tmax_c, r.tmin_c, r.rh_pct)],
                 None if pd.isna(r.rainy_days) else int(r.rainy_days), int(r.valid_days), src_id, run.run_id)
                for r in wk.itertuples()]
        conn.executemany("""INSERT INTO weather_records
            (district_code, week_start, rain_mm, tmean_c, tmax_c, tmin_c, rh_pct, rainy_days, valid_days, source_id,
             pipeline_run_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)""", rows)
        run.finish(len(daily), len(rows))
    conn.commit()
    return {"daily_rows": len(daily), "weekly_rows": len(rows)}
