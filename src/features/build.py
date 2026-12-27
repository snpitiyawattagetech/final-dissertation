"""Leakage-safe feature engineering (roadmap Stages 5-6).

Notation
--------
origin week t  = the latest completed week whose data is known when the forecast is made.
target         = reported cases in week t+1 (one week ahead) -> column y_target.

Feature names are relative to the ORIGIN (roadmap style):
    cases_current_week            cases in week t
    cases_lag_k_week              cases in week t-k
    cases_same_week_last_year     cases in week t+1-52 (seasonal-naive value)
    rainfall_current_week         rainfall in week t;  rainfall_lag_k_week = week t-k
    rainfall_rolling_4_week       rainfall summed over weeks t-3..t
    rainy_days, mean_temperature, temperature_max, temperature_min, mean_humidity  (week t, + lags)
Every feature for origin t uses only rows with week <= t. `tests/test_features.py` proves
this by changing all data after t and checking the features at t do not change.

Feature groups (for the ablation study, config features.sets):
    case_history | rainfall | temperature | humidity | seasonality | geography
"""

from __future__ import annotations

import json
import sqlite3

import numpy as np
import pandas as pd

from src.config import load_config

ID_COLS = ["district_code", "origin_week", "target_week"]


NUMERIC_PANEL_COLS = ["reported_cases", "rain_mm", "rainy_days", "tmean_c", "tmax_c", "tmin_c", "rh_pct", "population"]


def load_panel(conn: sqlite3.Connection) -> pd.DataFrame:
    p = pd.read_sql("""SELECT district_code, climate_zone, week_start, epi_week,
                              reported_cases, rain_mm, rainy_days, tmean_c, tmax_c, tmin_c, rh_pct, population
                       FROM v_weekly_panel ORDER BY district_code, week_start""", conn)
    # all-NULL columns (e.g. population before it is loaded) arrive as object dtype; keep them numeric
    p[NUMERIC_PANEL_COLS] = p[NUMERIC_PANEL_COLS].apply(pd.to_numeric, errors="coerce").astype(float)
    return p


def _col(g: pd.DataFrame, name: str) -> pd.Series:
    return g[name] if name in g else pd.Series(np.nan, index=g.index)


def _unit_features(g: pd.DataFrame, fc: dict) -> pd.DataFrame:
    """Features for one reporting unit. g is sorted by week; row i = origin week t."""
    c, rain = g["reported_cases"], _col(g, "rain_mm")
    temp, rh = _col(g, "tmean_c"), _col(g, "rh_pct")
    out = {"cases_current_week": c}
    for k in fc["case_lags"]:
        out[f"cases_lag_{k}_week"] = c.shift(k)
    out["cases_same_week_last_year"] = c.shift(51)                   # week (t+1) - 52
    for w in fc["case_rolling_windows"]:
        out[f"cases_rolling_{w}_week_mean"] = c.rolling(w, min_periods=max(2, w // 2)).mean()
    out["cases_rolling_4_week_std"] = c.rolling(4, min_periods=3).std()
    out["cases_growth"] = np.log1p(c) - np.log1p(c.shift(1))
    out["incidence_current_week"] = c / _col(g, "population") * 1e5

    out["rainfall_current_week"] = rain
    for k in fc["rain_lags"]:
        out[f"rainfall_lag_{k}_week"] = rain.shift(k)
    w = fc["rain_rolling_window"]
    roll = rain.rolling(w, min_periods=w - 1).mean() * w
    out[f"rainfall_rolling_{w}_week"] = roll
    for k in fc["rain_rolling_lags"]:
        out[f"rainfall_rolling_{w}_week_lag_{k}_week"] = roll.shift(k)
    rd = _col(g, "rainy_days")
    out["rainy_days"] = rd
    for k in fc["rainy_days_lags"]:
        out[f"rainy_days_lag_{k}_week"] = rd.shift(k)

    out["mean_temperature"] = temp
    for k in fc["temp_lags"]:
        out[f"mean_temperature_lag_{k}_week"] = temp.shift(k)
    out["temperature_max"] = _col(g, "tmax_c")
    out["temperature_min"] = _col(g, "tmin_c")
    out["mean_humidity"] = rh
    for k in fc["rh_lags"]:
        out[f"mean_humidity_lag_{k}_week"] = rh.shift(k)
    return pd.DataFrame(out, index=g.index)


def build_features(panel: pd.DataFrame, cfg: dict | None = None) -> pd.DataFrame:
    """Pure function: panel (unit x week) -> wide feature matrix + y_target.

    Returns one row per (unit, origin week). y_target is NaN when the next week's
    count is missing (those rows are excluded from training and scoring).
    """
    fc = (cfg or load_config())["features"]
    panel = panel.sort_values(["district_code", "week_start"]).reset_index(drop=True)
    feats = [_unit_features(g, fc) for _, g in panel.groupby("district_code", sort=False)]
    X = pd.concat(feats).sort_index()

    df = panel[["district_code", "climate_zone", "week_start"]].rename(columns={"week_start": "origin_week"})
    df["target_week"] = (pd.to_datetime(df.origin_week) + pd.Timedelta(days=7)).dt.strftime("%Y-%m-%d")
    df = pd.concat([df, X], axis=1)

    # calendar features of the TARGET week are known in advance (not leakage); calendar-independent
    mid = pd.to_datetime(df.target_week) + pd.Timedelta(days=3)
    angle = 2 * np.pi * (mid.dt.dayofyear - 1) / 365.25
    df["season_sin"], df["season_cos"] = np.sin(angle), np.cos(angle)
    m = mid.dt.month
    df["monsoon_sw"] = m.between(5, 9).astype(int)
    df["monsoon_ne"] = m.isin([12, 1, 2]).astype(int)
    for z in ("wet", "intermediate", "dry"):
        df[f"zone_{z}"] = (df.climate_zone == z).astype(int)

    df["y_target"] = panel.groupby("district_code")["reported_cases"].shift(-1)
    return df


GROUP_RULES = {
    "case_history": lambda c: c.startswith(("cases_", "incidence_")),
    "rainfall": lambda c: c.startswith(("rainfall_", "rainy_days")),
    "temperature": lambda c: c.startswith(("mean_temperature", "temperature_")),
    "humidity": lambda c: c.startswith("mean_humidity"),
    "seasonality": lambda c: c.startswith(("season_", "monsoon_")),
    "geography": lambda c: c.startswith("zone_") or c == "district_code",
}


def feature_group(col: str) -> str:
    return next((g for g, f in GROUP_RULES.items() if f(col)), "other")


def uses_unit_identity(feature_set: str | None, cfg: dict | None = None) -> bool:
    groups = (cfg or load_config())["features"]["sets"][feature_set or "full"]
    return "geography" in groups


def feature_columns(df: pd.DataFrame, feature_set: str | None = None, cfg: dict | None = None) -> list[str]:
    """Numeric feature columns. With a feature_set, only the groups of that set (config features.sets).
    The unit identity (district_code) is categorical and handled by each model (see uses_unit_identity)."""
    cols = [c for c in df.columns if c not in ID_COLS + ["climate_zone", "y_target"]]
    if feature_set is None:
        return cols
    groups = set((cfg or load_config())["features"]["sets"][feature_set])
    return [c for c in cols if feature_group(c) in groups]


def build_and_store(conn: sqlite3.Connection) -> dict:
    cfg = load_config()
    fs = cfg["features"]["version"]
    df = build_features(load_panel(conn), cfg)
    cols = feature_columns(df)

    # Upsert, never delete the feature_sets row: experiments reference it, so a rerun after training
    # must keep it. Only the feature values are replaced.
    conn.execute("""INSERT INTO feature_sets (feature_set_version, description, config_json) VALUES (?,?,?)
                    ON CONFLICT (feature_set_version) DO UPDATE SET description = excluded.description,
                    config_json = excluded.config_json, created_at = datetime('now')""",
                 (fs, "Case history, rainfall, temperature, humidity, seasonality, geography (origin-relative names)",
                  json.dumps(cfg["features"])))
    conn.execute("DELETE FROM features WHERE feature_set_version=?", (fs,))
    long = df.melt(id_vars=["district_code", "origin_week"], value_vars=cols,
                   var_name="feature_name", value_name="value")
    long = long[long.origin_week.isin(set(r[0] for r in conn.execute("SELECT week_start FROM epi_weeks")))]
    conn.executemany("INSERT INTO features VALUES (?,?,?,?,?)",
                     [(fs, d, w, f, None if pd.isna(v) else float(v))
                      for d, w, f, v in long.itertuples(index=False, name=None)])
    conn.commit()
    return {"feature_set": fs, "n_features": len(cols), "n_rows_wide": len(df), "n_rows_long": len(long)}


def load_model_matrix(conn: sqlite3.Connection, fs: str | None = None) -> pd.DataFrame:
    """Pivot the stored long-format features back to wide and attach the target."""
    fs = fs or load_config()["features"]["version"]
    long = pd.read_sql("SELECT district_code, origin_week, feature_name, value FROM features WHERE feature_set_version=?",
                       conn, params=(fs,))
    wide = long.pivot_table(index=["district_code", "origin_week"], columns="feature_name", values="value",
                            dropna=False).reset_index()
    wide.columns.name = None
    wide["target_week"] = (pd.to_datetime(wide.origin_week) + pd.Timedelta(days=7)).dt.strftime("%Y-%m-%d")
    y = pd.read_sql("SELECT district_code, week_start AS target_week, reported_cases AS y_target FROM v_dengue_current", conn)
    zone = pd.read_sql("SELECT district_code, climate_zone FROM districts WHERE in_study=1", conn)
    wide = wide.merge(y, on=["district_code", "target_week"], how="left").merge(zone, on="district_code")
    return wide.sort_values(["origin_week", "district_code"]).reset_index(drop=True)
