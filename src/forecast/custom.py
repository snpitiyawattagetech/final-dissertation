"""Custom forecasts: the user chooses the reporting units, model, feature set, training data and a
forecast period, and gets weekly forecasts for that period.

How a forecast for target week T is made
----------------------------------------
* T inside the observed data (backtest): a genuine 1-week-ahead forecast from origin T-1 week.
  The model is (re)fitted only on rows whose target week is <= the refit origin, every
  `refit_every` weeks (0 = fit once at the start of the period), so nothing after the origin is used.
  These forecasts are scored against the reported cases.
* T after the last observed week L (future): recursive multi-step forecast from origin L.
  The model is fitted on everything up to L; each predicted week is fed back as the "observed"
  case count for the next step. Weather after the end of the weather data is unknown and is
  replaced by the unit's weekly climatology (mean of the same week of year over the training years),
  or by a user weather scenario (rainfall %, temperature / humidity change, or an uploaded outlook).
  Uncertainty grows with the horizon h. With a scenario, the normal-weather forecast is kept as
  `y_pred_normal` for comparison.

Each row also carries the "usual range" of reported cases for the same week of year in earlier
years (10th / 50th / 90th percentile), so a forecast can be read against the unit's own history.

Prediction intervals (every model, same method): split-conformal relative errors
|y - yhat| / (yhat + 1) of the model's own stored out-of-sample forecasts (validation and test
experiments from `make real`) made before the forecast period, per reporting unit (pooled fallback for units
with fewer than 52 calibration weeks); width x sqrt(h) for future steps (approximate).

Usage (CLI):
    python -m src.forecast.custom --source real --units LK-11 LK-12 --model lightgbm \\
        --start 2025-01-01 --end 2026-03-31
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

from src.config import load_config, software_versions
from src.features.build import build_features, feature_group, load_model_matrix, load_panel
from src.models.forecasters import Persistence, SeasonalNaive, make_model

MODELS = ["lightgbm", "random_forest", "sarimax", "persistence", "seasonal_naive"]
TREE_MODELS = ("lightgbm", "random_forest")
BASELINES = ("persistence", "seasonal_naive")
WEATHER_COLS = ["rain_mm", "rainy_days", "tmean_c", "tmax_c", "tmin_c", "rh_pct"]
MAX_FUTURE_WEEKS = 52
PRED_COLS = ["district_code", "district_name", "origin_week", "target_week", "horizon", "kind", "refit_origin",
             "y_pred", "y_lower", "y_upper", "y_true", "persistence", "seasonal_naive", "ndcu_cases", "y_pred_normal",
             "rain_mm", "tmean_c", "rh_pct", "weather_source", "hist_p10", "hist_median", "hist_p90", "hist_years",
             "above_usual"]
EXTRA_COLS = ["y_pred_normal", "rain_mm", "tmean_c", "rh_pct", "weather_source", "hist_p10", "hist_median",
              "hist_p90", "hist_years"]
MIN_TRAIN_WEEKS = 104            # two years: the seasonal lag needs one full year of history
MIN_CALIBRATION_OBS = 200       # pooled fallback
MIN_UNIT_CALIBRATION_OBS = 52   # per-unit calibration when a unit has at least a year of validation forecasts
WEEK = pd.Timedelta(days=7)

Progress = Callable[[float, str], None]


def _d(ts) -> str:
    return pd.Timestamp(ts).strftime("%Y-%m-%d")


# ============================================================================ options
@dataclass
class Options:
    """What can be chosen, derived from the data actually in the database."""
    units: pd.DataFrame                 # district_code, district_name, province, in_study
    models: list[str]
    feature_sets: dict[str, list[str]]
    main_set: str
    weeks: list[str]                    # calendar week starts
    first_obs: str                      # first week with reported cases
    last_obs: str                       # last week with reported cases (L)
    last_weather: str | None
    min_start: str                      # earliest target week that leaves MIN_TRAIN_WEEKS of training data
    max_end: str                        # last target week allowed (L + MAX_FUTURE_WEEKS, within the calendar)
    trained_models: list[str]           # models with stored validation forecasts (for intervals)
    has_population: bool
    ndcu_from: str | None = None        # first week whose current value comes from an NDCU report
    ndcu_note: str | None = None        # how NDCU compares with the primary CSV where both exist


def available_options(conn: sqlite3.Connection, cfg: dict | None = None) -> Options:
    cfg = cfg or load_config()
    units = pd.read_sql("""SELECT district_code, district_name, province, in_study FROM districts
                           ORDER BY district_name""", conn)
    weeks = [r[0] for r in conn.execute("SELECT week_start FROM epi_weeks ORDER BY week_start")]
    obs = conn.execute("""SELECT MIN(week_start), MAX(week_start) FROM v_dengue_current
                          WHERE reported_cases IS NOT NULL""").fetchone()
    if obs[0] is None:
        raise ValueError("The database has no reported dengue cases yet; run the pipeline first.")
    last_wx = conn.execute("SELECT MAX(week_start) FROM weather_records WHERE rain_mm IS NOT NULL").fetchone()[0]
    i_first, i_last = weeks.index(obs[0]), weeks.index(obs[1])
    warmup = cfg["validation"]["warmup_weeks"]
    min_start = weeks[min(i_first + warmup + MIN_TRAIN_WEEKS + 1, i_last)]
    max_end = weeks[min(i_last + MAX_FUTURE_WEEKS, len(weeks) - 1)]
    trained = [r[0] for r in conn.execute("SELECT DISTINCT model_name FROM experiments WHERE phase='validation'")]
    has_pop = conn.execute("SELECT COUNT(*) FROM population_records").fetchone()[0] > 0
    ndcu_from, note = _ndcu_extension(conn)
    return Options(units, MODELS, dict(cfg["features"]["sets"]), cfg["features"]["main_set"], weeks,
                   obs[0], obs[1], last_wx, min_start, max_end, trained, has_pop, ndcu_from, note)


def _ndcu_extension(conn: sqlite3.Connection) -> tuple[str | None, str | None]:
    first = conn.execute("""SELECT MIN(week_start) FROM dengue_reports
                            WHERE is_current=1 AND source_id LIKE 'NDCU-%'""").fetchone()[0]
    if first is None:
        return None, None
    x = pd.read_sql("SELECT ndcu_cases, primary_cases FROM v_ndcu_crosscheck "
                    "WHERE ndcu_cases IS NOT NULL AND primary_cases IS NOT NULL", conn)
    cmp = (f" Where both exist ({len(x):,} unit-weeks), NDCU totals are {100 * (x.ndcu_cases.sum() / x.primary_cases.sum() - 1):+.1f}% "
           f"vs the CSV (correlation {x.ndcu_cases.corr(x.primary_cases):.2f}); small units can differ more."
           if len(x) > 50 else "")
    return first, (f"Reported cases from {first} onwards come from NDCU Weekly Dengue Update reports (NaDSys; ISO weeks "
                   f"mapped to the Saturday–Friday weeks; newest revision used), continuing the primary CSV." + cmp)


def snap_to_week(day, weeks: list[str]) -> str:
    """Week start of the reporting week that contains `day` (clipped to the calendar)."""
    d = _d(day)
    i = int(np.searchsorted(weeks, d, side="right")) - 1
    return weeks[max(0, min(i, len(weeks) - 1))]


# ============================================================================ specification
@dataclass
class CustomSpec:
    units: list[str]
    model: str = "lightgbm"
    feature_set: str = "full"
    start: str = ""                     # first TARGET week (week start date)
    end: str = ""                       # last TARGET week
    train_start: str | None = None      # earliest origin week used for training (None = all history)
    window_years: int | None = None     # sliding window length; None = expanding
    refit_every: int = 4                # weeks between refits in the backtest part; 0 = fit once
    interval_level: float = 0.8
    weather_mode: str = "normal"        # unknown future weather: normal (climatology) | adjust | outlook
    rain_pct: float = 0.0               # adjust: rainfall change in %
    temp_delta: float = 0.0             # adjust: temperature change in degC (mean, max, min)
    rh_delta: float = 0.0               # adjust: relative humidity change in percentage points
    compare_normal: bool = True         # also forecast with normal weather (y_pred_normal)

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True)


def validate(spec: CustomSpec, opts: Options) -> list[str]:
    errs = []
    study = set(opts.units.loc[opts.units.in_study == 1, "district_code"])
    if not spec.units:
        errs.append("Choose at least one reporting unit.")
    bad = [u for u in spec.units if u not in study]
    if bad:
        errs.append(f"Not available for modelling (excluded or unknown): {', '.join(bad)}.")
    if spec.model not in opts.models:
        errs.append(f"Unknown model '{spec.model}'.")
    if spec.model not in BASELINES and spec.feature_set not in opts.feature_sets:
        errs.append(f"Unknown feature set '{spec.feature_set}'.")
    if spec.start not in opts.weeks or spec.end not in opts.weeks:
        errs.append("Start and end must be reporting-week start dates (use snap_to_week).")
    else:
        if spec.end < spec.start:
            errs.append("The end week is before the start week.")
        if spec.start < opts.min_start:
            errs.append(f"The forecast period can start at {opts.min_start} at the earliest "
                        f"(the models need at least {MIN_TRAIN_WEEKS} weeks of training history).")
        if spec.end > opts.max_end:
            errs.append(f"The forecast period can end at {opts.max_end} at the latest "
                        f"({MAX_FUTURE_WEEKS} weeks after the last observed week, {opts.last_obs}).")
    if spec.train_start and spec.start and spec.train_start >= spec.start:
        errs.append("Training must start before the forecast period.")
    elif spec.train_start and spec.start in opts.weeks and spec.train_start in opts.weeks:
        if opts.weeks.index(spec.start) - opts.weeks.index(spec.train_start) < MIN_TRAIN_WEEKS:
            errs.append(f"Leave at least {MIN_TRAIN_WEEKS} weeks between the training start and the forecast start.")
    if spec.window_years is not None and spec.window_years < 2:
        errs.append("A sliding training window must be at least 2 years.")
    if spec.refit_every < 0:
        errs.append("Refit interval must be 0 (once) or a positive number of weeks.")
    if not 0.5 <= spec.interval_level < 1:
        errs.append("Interval level must be between 0.5 and 0.99.")
    if spec.weather_mode not in ("normal", "adjust", "outlook"):
        errs.append("Weather mode must be normal, adjust or outlook.")
    if not -90 <= spec.rain_pct <= 300 or not -5 <= spec.temp_delta <= 5 or not -30 <= spec.rh_delta <= 30:
        errs.append("Weather changes must be within rainfall -90…+300 %, temperature ±5 °C, humidity ±30 points.")
    return errs


def estimate_fits(spec: CustomSpec, opts: Options) -> int:
    """Number of model fits the run will need (to warn about long runs)."""
    if spec.model in BASELINES or not spec.start or not spec.end:
        return 0
    back_end = min(spec.end, opts.last_obs)
    n_back = max(0, (pd.Timestamp(back_end) - pd.Timestamp(spec.start)).days // 7 + 1) if spec.start <= back_end else 0
    blocks = (math.ceil(n_back / spec.refit_every) if spec.refit_every else int(n_back > 0))
    fits = blocks + int(spec.end > opts.last_obs)
    return fits * (len(spec.units) if spec.model == "sarimax" else 1)


# ============================================================================ result
@dataclass
class CustomResult:
    spec: CustomSpec
    predictions: pd.DataFrame           # one row per unit x target week
    metrics: pd.DataFrame               # per unit + 'All selected units' (backtest weeks only)
    importance: pd.DataFrame            # feature, group, mean_abs_shap (tree models)
    local_shap: pd.DataFrame            # district_code, target_week, feature, value, feature_value
    notes: list[str] = field(default_factory=list)
    n_fits: int = 0
    seconds: float = 0.0
    run_id: str | None = None
    created_at: str | None = None


# ============================================================================ helpers
def _train_rows(df: pd.DataFrame, origin: str, spec: CustomSpec, units: list[str] | None = None,
                drop_missing: bool = True) -> pd.DataFrame:
    m = df.target_week <= origin
    if spec.train_start:
        m &= df.origin_week >= spec.train_start
    if spec.window_years:
        m &= df.origin_week >= _d(pd.Timestamp(origin) - pd.Timedelta(weeks=52 * spec.window_years))
    if units is not None:
        m &= df.district_code.isin(units)
    out = df[m]
    return out[out.y_target.notna()] if drop_missing else out


def _calibration(conn, model: str, fs: str, main_set: str, before: str, level: float
                 ) -> tuple[dict[str, float], float | None, str]:
    """Per-unit and pooled quantiles of relative absolute errors of the model's stored out-of-sample
    forecasts (validation + test experiments) whose target week is before the chosen period."""
    exact = model if fs == main_set or model in BASELINES else f"{model}__{fs}"
    for k in dict.fromkeys([exact, model]):
        e = pd.read_sql("""SELECT p.district_code, p.target_week, p.y_pred, a.reported_cases AS y_true
                           FROM predictions p JOIN model_runs m ON m.run_id = p.run_id
                           LEFT JOIN v_dengue_current a ON a.district_code = p.district_code AND a.week_start = p.target_week
                           WHERE m.experiment_id IN (?, ?)""", conn, params=(f"{k}_validation", f"{k}_test")).dropna()
        if len(e) == 0:
            continue
        early = e[e.target_week < before]
        use, where = (early, f"stored out-of-sample forecasts before {before}") if len(early) >= MIN_CALIBRATION_OBS \
            else (e, "all stored out-of-sample forecasts (some overlap the chosen period)")
        use = use.assign(rel=np.abs(use.y_true - use.y_pred) / (use.y_pred + 1))
        per_unit = {u: float(np.quantile(g.rel, level)) for u, g in use.groupby("district_code")
                    if len(g) >= MIN_UNIT_CALIBRATION_OBS}
        return per_unit, float(np.quantile(use.rel, level)), f"{len(use):,} {where} of `{k}`, per unit"
    return {}, None, "no stored validation forecasts for this model (run `make real` first)"


def _climatology_fill(panel: pd.DataFrame, last_obs: str) -> tuple[pd.DataFrame, str | None]:
    """Fill weather after the end of the weather data with each unit's mean for the same week of year.
    Adds `_wx_source` = observed | climatology."""
    p = panel.copy()
    mid = pd.to_datetime(p.week_start) + pd.Timedelta(days=3)
    p["_woy"] = ((mid.dt.dayofyear - 1) // 7).clip(upper=51)
    hist = p[p.week_start <= last_obs]
    clim = hist.groupby(["district_code", "_woy"])[WEATHER_COLS].mean()
    has_wx = p[WEATHER_COLS].notna().any(axis=1)
    last_wx = p.loc[has_wx, "week_start"].max() if has_wx.any() else None
    future = p.week_start > (last_wx or last_obs)
    p["_wx_source"] = np.where(future, "climatology", "observed")
    if future.any():
        filled = clim.reindex(pd.MultiIndex.from_frame(p.loc[future, ["district_code", "_woy"]])).values
        p.loc[future, WEATHER_COLS] = filled
    return p.drop(columns="_woy"), last_wx


def parse_outlook(raw: pd.DataFrame, conn: sqlite3.Connection, weeks: list[str]) -> pd.DataFrame:
    """Weather outlook supplied by the user -> unit x reporting week.

    Columns: `reporting_unit` (name or code) and either `week_start` (weekly values; rain_mm = weekly
    total) or `date` (daily values, aggregated like the observed weather: rain = mean x 7, rain days
    = days >= 1 mm, max of tmax, min of tmin, means otherwise). Any of rain_mm, rainy_days, tmean_c,
    tmax_c, tmin_c, rh_pct; missing variables keep the normal (climatology) value."""
    from src.pipeline.clean import alias_map
    df = raw.copy()
    df.columns = [c.strip().lower() for c in df.columns]
    if "reporting_unit" not in df or not ({"week_start", "date"} & set(df.columns)):
        raise ValueError("The outlook needs a reporting_unit column and a week_start or date column.")
    vars_ = [c for c in WEATHER_COLS if c in df]
    if not vars_:
        raise ValueError(f"The outlook needs at least one of: {', '.join(WEATHER_COLS)}.")
    aliases = alias_map(conn)
    codes = set(r[0] for r in conn.execute("SELECT district_code FROM districts"))
    key = df.reporting_unit.astype(str).str.strip()
    df["district_code"] = [k if k in codes else aliases.get(k.lower()) for k in key]
    if df.district_code.isna().any():
        raise ValueError("Unknown reporting unit(s) in the outlook: " + ", ".join(sorted(key[df.district_code.isna()].unique())))
    for c in vars_:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    if "week_start" in df:
        df["week_start"] = [snap_to_week(d, weeks) for d in df.week_start]
        return df.groupby(["district_code", "week_start"], as_index=False)[vars_].mean()
    df["week_start"] = [snap_to_week(d, weeks) for d in df.date]
    g = df.groupby(["district_code", "week_start"])
    agg = {"rain_mm": lambda s: s.mean() * 7, "tmean_c": "mean", "tmax_c": "max", "tmin_c": "min", "rh_pct": "mean"}
    out = g.agg({c: agg[c] for c in vars_ if c in agg}).reset_index()
    if "rain_mm" in vars_:
        out["rainy_days"] = g.rain_mm.apply(lambda s: int((s >= 1).sum())).values
    return out


def _apply_scenario(panel: pd.DataFrame, spec: "CustomSpec", outlook: pd.DataFrame | None) -> tuple[pd.DataFrame, str]:
    """Change the UNKNOWN (climatology) weeks only; observed weather is never altered."""
    p = panel.copy()
    unknown = p._wx_source == "climatology"
    if spec.weather_mode == "adjust":
        f = 1 + spec.rain_pct / 100
        p.loc[unknown, "rain_mm"] *= f
        p.loc[unknown, "rainy_days"] = (p.loc[unknown, "rainy_days"] * f).clip(0, 7)
        for c in ("tmean_c", "tmax_c", "tmin_c"):
            p.loc[unknown, c] += spec.temp_delta
        p.loc[unknown, "rh_pct"] = (p.loc[unknown, "rh_pct"] + spec.rh_delta).clip(0, 100)
        p.loc[unknown, "_wx_source"] = "scenario"
        return p, (f"rainfall {spec.rain_pct:+.0f}%, temperature {spec.temp_delta:+.1f} °C, "
                   f"humidity {spec.rh_delta:+.0f} points vs normal")
    if spec.weather_mode == "outlook" and outlook is not None and len(outlook):
        o = outlook.set_index(["district_code", "week_start"])
        idx = pd.MultiIndex.from_frame(p[["district_code", "week_start"]])
        hit = unknown & idx.isin(o.index)
        for c in [c for c in WEATHER_COLS if c in o]:
            vals = o[c].reindex(idx[hit]).values
            cur = p.loc[hit, c].values
            p.loc[hit, c] = np.where(pd.isna(vals), cur, vals)
        p.loc[hit, "_wx_source"] = "outlook"
        ignored = int((~unknown & idx.isin(o.index)).sum())
        return p, (f"weather outlook for {int(hit.sum())} unit-week(s)"
                   + (f"; {ignored} outlook row(s) for weeks with observed weather were ignored" if ignored else ""))
    return p, "normal weather (climatology)"


def _shap(model, rows: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray] | None:
    if model.name not in TREE_MODELS or rows.empty:
        return None
    from src.explain.run_explain import shap_values
    return shap_values(model, rows)


def _collect_shap(store: list, model, rows: pd.DataFrame):
    res = _shap(model, rows)
    if res is None:
        return
    sv, base = res
    for i, (idx, r) in enumerate(rows.iterrows()):
        store.append((r.district_code, r.target_week, "_base_value", float(base[i]), None))
        for c in sv.columns:
            fv = r[c] if c in rows.columns and c != "district_code" else None
            store.append((r.district_code, r.target_week, c, float(sv.at[idx, c]),
                          None if fv is None or pd.isna(fv) else float(fv)))


# ============================================================================ main
def run_custom_forecast(conn: sqlite3.Connection, spec: CustomSpec, cfg: dict | None = None,
                        progress: Progress | None = None, outlook: pd.DataFrame | None = None) -> CustomResult:
    t0 = time.time()
    cfg = cfg or load_config()
    say = progress or (lambda f, m: None)
    opts = available_options(conn, cfg)
    errs = validate(spec, opts)
    if spec.weather_mode == "outlook" and (outlook is None or outlook.empty):
        errs.append("Weather mode 'outlook' needs an outlook file.")
    if errs:
        raise ValueError(" ".join(errs))
    fs = None if spec.model in BASELINES else spec.feature_set
    notes: list[str] = []
    say(0.02, "Loading the model-ready data…")
    df = load_model_matrix(conn)
    L = opts.last_obs
    weeks = opts.weeks
    targets = [w for w in weeks if spec.start <= w <= spec.end]
    back_t = [t for t in targets if t <= L]
    fut_t = [t for t in targets if t > L]
    units = list(spec.units)
    pieces, local, n_fits = [], [], 0
    last_model = None

    # ---------------------------------------------------------------- backtest (1 week ahead)
    if back_t:
        origins = [_d(pd.Timestamp(t) - WEEK) for t in back_t]
        size = spec.refit_every or len(origins)
        blocks = [origins[i:i + size] for i in range(0, len(origins), size)]
        for b, block in enumerate(blocks):
            say(0.05 + 0.6 * b / len(blocks), f"Backtest: fitting block {b + 1} of {len(blocks)} (origin {block[0]})…")
            te = df[df.origin_week.isin(block) & df.district_code.isin(units)]
            if spec.model == "sarimax":
                for u in units:
                    tr = _train_rows(df, block[0], spec, [u], drop_missing=False).sort_values("target_week")
                    tu = te[te.district_code == u].sort_values("target_week")
                    if tu.empty:
                        continue
                    try:
                        m = make_model("sarimax", cfg, fs).fit(tr)
                        out = m.predict(tu, known_actuals=tu["y_target"])
                        if not m.converged:
                            notes.append(f"SARIMAX did not fully converge for {u} at {block[0]}.")
                    except Exception as e:                       # noqa: BLE001
                        out = Persistence().predict(tu)
                        notes.append(f"SARIMAX failed for {u} at {block[0]} ({type(e).__name__}); previous-week value used.")
                    n_fits += 1
                    out.index = tu.index
                    pieces.append(pd.concat([tu[["district_code", "origin_week", "target_week", "y_target"]], out], axis=1)
                                  .assign(horizon=1, kind="backtest", refit_origin=block[0]))
            else:
                m = make_model(spec.model, cfg, fs)
                if spec.model not in BASELINES:
                    tr = _train_rows(df, block[0], spec)
                    m.fit(tr)
                    n_fits += 1
                    _collect_shap(local, m, te)
                    last_model = m
                out = m.predict(te)
                out.index = te.index
                pieces.append(pd.concat([te[["district_code", "origin_week", "target_week", "y_target"]], out], axis=1)
                              .assign(horizon=1, kind="backtest", refit_origin=block[0]))

    # ---------------------------------------------------------------- future (recursive)
    wx_used = None
    if fut_t:
        say(0.7, f"Forecasting {len(fut_t)} week(s) after the last observed week ({L})…")
        panel = load_panel(conn)
        panel = panel[panel.district_code.isin(units)].copy()
        normal, last_wx = _climatology_fill(panel, L)
        scen, scen_txt = _apply_scenario(normal, spec, outlook)
        if last_wx and last_wx < fut_t[-1]:
            notes.append(f"Weather after {last_wx} is unknown; forecasts use {scen_txt}.")
        if opts.ndcu_note:
            notes.append(opts.ndcu_note)
        notes.append(f"Weeks after {L} are recursive forecasts: each predicted week is used as the input for the next. "
                     "They cannot be scored against the primary dataset.")
        f_origins = [_d(pd.Timestamp(t) - WEEK) for t in fut_t]
        models = {}
        if spec.model == "sarimax":
            for u in units:
                tr = _train_rows(df, L, spec, [u], drop_missing=False).sort_values("target_week")
                try:
                    models[u] = make_model("sarimax", cfg, fs).fit(tr)
                except Exception as e:                           # noqa: BLE001
                    models[u] = None
                    notes.append(f"SARIMAX failed for {u} ({type(e).__name__}); previous-week value used.")
                n_fits += 1
        else:
            models["_pooled"] = make_model(spec.model, cfg, fs)
            if spec.model not in BASELINES:
                models["_pooled"].fit(_train_rows(df, L, spec))
                n_fits += 1
        fut = _recursive(models, scen, f_origins, fut_t, spec, cfg, L, local, say)
        changed = spec.weather_mode != "normal" and (scen._wx_source != normal._wx_source).any()
        if changed and spec.compare_normal:
            say(0.93, "Forecasting again with normal weather for comparison…")
            base = _recursive(models, normal, f_origins, fut_t, spec, cfg, L, None, None)
            fut = fut.merge(base[["district_code", "target_week", "y_pred"]].rename(columns={"y_pred": "y_pred_normal"}),
                            on=["district_code", "target_week"], how="left")
        pieces.append(fut)
        wx_used = scen[["district_code", "week_start", "rain_mm", "tmean_c", "rh_pct", "_wx_source"]]

    pred = pd.concat(pieces, ignore_index=True).rename(columns={"y_target": "y_true"})

    # ---------------------------------------------------------------- reference baselines
    say(0.96, "Adding baselines, intervals and NDCU reference values…")
    pred = _add_baselines(conn, pred, df, L)
    q_unit, q_all, cal_note = _calibration(conn, spec.model, spec.feature_set, opts.main_set, spec.start,
                                           spec.interval_level)
    if q_all is None:
        pred["y_lower"] = pred["y_upper"] = np.nan
        notes.append(f"No prediction interval: {cal_note}.")
    else:
        q = pred.district_code.map(q_unit).fillna(q_all)
        w = q * (pred.y_pred + 1) * np.sqrt(pred.horizon)
        pred["y_lower"], pred["y_upper"] = np.clip(pred.y_pred - w, 0, None), pred.y_pred + w
        notes.append(f"{int(spec.interval_level * 100)}% intervals calibrated on {cal_note}"
                     + ("; future weeks widened by √h (approximate)." if fut_t else "."))
    ndcu = pd.read_sql("SELECT district_code, week_start AS target_week, ndcu_cases FROM v_ndcu_crosscheck", conn)
    pred = pred.merge(ndcu, on=["district_code", "target_week"], how="left")
    obs_wx = pd.read_sql("SELECT district_code, week_start, rain_mm, tmean_c, rh_pct FROM weather_records", conn)
    obs_wx["_wx_source"] = "observed"
    if wx_used is not None:
        obs_wx = pd.concat([obs_wx[~obs_wx.set_index(["district_code", "week_start"]).index.isin(
            wx_used.set_index(["district_code", "week_start"]).index)], wx_used])
    pred = pred.merge(obs_wx.rename(columns={"week_start": "target_week", "_wx_source": "weather_source"}),
                      on=["district_code", "target_week"], how="left")
    if "y_pred_normal" not in pred:
        pred["y_pred_normal"] = np.nan
    names = dict(conn.execute("SELECT district_code, district_name FROM districts").fetchall())
    pred.insert(1, "district_name", pred.district_code.map(names))
    pred = pred.sort_values(["district_code", "target_week"]).reset_index(drop=True)
    pred = _history_range(conn, pred)
    pred = pred[PRED_COLS]

    loc = pd.DataFrame(local, columns=["district_code", "target_week", "feature", "value", "feature_value"])
    imp = _importance(loc)
    if spec.model not in TREE_MODELS:
        notes.append("Feature contributions (SHAP) are available for LightGBM and Random Forest only.")
    say(1.0, "Done.")
    return CustomResult(spec, pred, compute_metrics(pred), imp, loc, notes, n_fits, round(time.time() - t0, 1))


def _recursive(models: dict, panel: pd.DataFrame, f_origins: list[str], fut_t: list[str], spec: "CustomSpec",
               cfg: dict, L: str, local: list | None, say: Progress | None) -> pd.DataFrame:
    """Multi-step forecast after the last observed week; each forecast becomes the next week's input."""
    panel = panel.copy()
    out_rows = []
    if spec.model == "sarimax":
        feats = build_features(panel, cfg)
        for u, m in models.items():
            fu = feats[(feats.district_code == u) & feats.origin_week.isin(f_origins)].sort_values("target_week")
            out = (m.predict(fu, known_actuals=pd.Series(np.nan, index=fu.index)) if m is not None
                   else Persistence().predict(fu))
            out.index = fu.index
            out_rows.append(pd.concat([fu[["district_code", "origin_week", "target_week"]], out], axis=1)
                            .assign(horizon=range(1, len(fu) + 1)))
    else:
        m = models["_pooled"]
        for h, (o, t) in enumerate(zip(f_origins, fut_t), start=1):
            if say:
                say(0.7 + 0.22 * h / len(fut_t), f"Future week {h} of {len(fut_t)} ({t})…")
            feats = build_features(panel, cfg)
            rows = feats[feats.origin_week == o]
            out = m.predict(rows)
            out.index = rows.index
            if local is not None:
                _collect_shap(local, m, rows)
            out_rows.append(pd.concat([rows[["district_code", "origin_week", "target_week"]], out], axis=1).assign(horizon=h))
            upd = dict(zip(rows.district_code, out.y_pred))
            hit = (panel.week_start == t) & panel.district_code.isin(upd)
            panel.loc[hit, "reported_cases"] = panel.loc[hit, "district_code"].map(upd).values
    return pd.concat(out_rows, ignore_index=True).assign(y_target=np.nan, kind="future", refit_origin=L)


def _history_range(conn, pred: pd.DataFrame) -> pd.DataFrame:
    """Usual range of reported cases for the same week of year in EARLIER years (before the target's year)."""
    act = pd.read_sql("""SELECT district_code, week_start, reported_cases FROM v_dengue_current
                         WHERE reported_cases IS NOT NULL AND district_code IN (%s)"""
                      % ",".join("?" * pred.district_code.nunique()), conn, params=tuple(pred.district_code.unique()))
    mid = pd.to_datetime(act.week_start) + pd.Timedelta(days=3)
    act["woy"], act["year"] = ((mid.dt.dayofyear - 1) // 7).clip(upper=51), mid.dt.year
    groups = {k: g for k, g in act.groupby(["district_code", "woy"])}
    tmid = pd.to_datetime(pred.target_week) + pd.Timedelta(days=3)
    out = []
    for u, w, y in zip(pred.district_code, ((tmid.dt.dayofyear - 1) // 7).clip(upper=51), tmid.dt.year):
        g = groups.get((u, w))
        v = g.reported_cases[g.year < y] if g is not None else pd.Series(dtype=float)
        out.append((v.quantile(0.1), v.median(), v.quantile(0.9), len(v)) if len(v) >= 3 else (np.nan,) * 3 + (len(v),))
    h = pd.DataFrame(out, columns=["hist_p10", "hist_median", "hist_p90", "hist_years"], index=pred.index)
    return pd.concat([pred, h], axis=1).assign(above_usual=lambda d: d.y_pred > d.hist_p90)


def _add_baselines(conn, pred: pd.DataFrame, df: pd.DataFrame, L: str) -> pd.DataFrame:
    """Previous-week and seasonal-naive reference forecasts for the same unit-weeks.
    Backtest: the usual 1-week-ahead baselines. Future: last observed week (flat) and the observed
    value 52 weeks before the target."""
    key = ["district_code", "origin_week"]
    back = pred[pred.kind == "backtest"]
    out = pred.copy()
    out["persistence"] = np.nan
    out["seasonal_naive"] = np.nan
    if len(back):
        rows = df.merge(back[key], on=key)
        bl = rows[key].assign(persistence=Persistence().predict(rows).y_pred.values,
                              seasonal_naive=SeasonalNaive().predict(rows).y_pred.values)
        m = out.merge(bl, on=key, how="left", suffixes=("", "_b"))
        out.loc[out.kind == "backtest", "persistence"] = m.loc[out.kind == "backtest", "persistence_b"].values
        out.loc[out.kind == "backtest", "seasonal_naive"] = m.loc[out.kind == "backtest", "seasonal_naive_b"].values
    fut = out.kind == "future"
    if fut.any():
        act = pd.read_sql("SELECT district_code, week_start, reported_cases FROM v_dengue_current", conn)
        act = act.set_index(["district_code", "week_start"]).reported_cases
        last = {u: act.get((u, L), np.nan) for u in out.loc[fut, "district_code"].unique()}
        out.loc[fut, "persistence"] = out.loc[fut, "district_code"].map(last).astype(float)
        ly = [_d(pd.Timestamp(t) - pd.Timedelta(weeks=52)) for t in out.loc[fut, "target_week"]]
        out.loc[fut, "seasonal_naive"] = [act.get((u, w), np.nan) for u, w in zip(out.loc[fut, "district_code"], ly)]
    return out


def compute_metrics(pred: pd.DataFrame) -> pd.DataFrame:
    """Accuracy on the weeks that have reported cases (backtest part only)."""
    s = pred[(pred.kind == "backtest") & pred.y_true.notna()]
    rows = []
    groups = [("All selected units", s)] + [(n, g) for n, g in s.groupby("district_name")] if len(s) else []
    for name, g in groups:
        e = g.y_pred - g.y_true
        mae = float(np.abs(e).mean())
        mae_p = float(np.abs(g.persistence - g.y_true).mean())
        mae_s = float(np.abs(g.seasonal_naive - g.y_true).mean())
        ok = g.y_lower.notna()
        rows.append({"unit": name, "weeks": int(len(g)), "MAE": mae, "RMSE": float(np.sqrt((e ** 2).mean())),
                     "bias": float(e.mean()), "MAE previous-week": mae_p, "MAE seasonal-naive": mae_s,
                     "skill vs previous-week %": 100 * (1 - mae / mae_p) if mae_p else np.nan,
                     "skill vs seasonal-naive %": 100 * (1 - mae / mae_s) if mae_s else np.nan,
                     "interval coverage": float(((g.y_true >= g.y_lower) & (g.y_true <= g.y_upper))[ok].mean())
                     if ok.any() else np.nan})
    return pd.DataFrame(rows)


def _importance(loc: pd.DataFrame) -> pd.DataFrame:
    if loc.empty:
        return pd.DataFrame(columns=["feature", "group", "mean_abs_shap"])
    v = loc[loc.feature != "_base_value"]
    imp = v.groupby("feature").value.apply(lambda s: s.abs().mean()).rename("mean_abs_shap").reset_index()
    imp["group"] = imp.feature.map(feature_group)
    return imp.sort_values("mean_abs_shap", ascending=False).reset_index(drop=True)[["feature", "group", "mean_abs_shap"]]


# ============================================================================ storage
def _data_hash(conn) -> str:
    r = conn.execute("SELECT COUNT(*), SUM(reported_cases), MAX(loaded_at) FROM dengue_reports WHERE is_current=1").fetchone()
    return hashlib.sha256(repr(tuple(r)).encode()).hexdigest()[:16]


def save_result(conn: sqlite3.Connection, res: CustomResult, label: str | None = None) -> str:
    from src.db.init_db import create_schema
    create_schema(conn)                                  # adds the custom-forecast tables to older databases
    rid = res.run_id or str(uuid.uuid4())
    s = res.spec
    summary = {"metrics": res.metrics.to_dict("records"), "importance": res.importance.head(20).to_dict("records"),
               "notes": res.notes, "n_fits": res.n_fits, "seconds": res.seconds}
    conn.execute("""INSERT OR REPLACE INTO custom_runs (run_id, label, model_name, feature_set, units_json, start_week,
                    end_week, spec_json, summary_json, software_json, data_hash) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                 (rid, label, s.model, None if s.model in BASELINES else s.feature_set, json.dumps(s.units), s.start,
                  s.end, s.to_json(), json.dumps(summary, default=float), json.dumps(software_versions()),
                  _data_hash(conn)))
    conn.execute("DELETE FROM custom_predictions WHERE run_id=?", (rid,))
    p = res.predictions
    def extra(r):
        d = {c: getattr(r, c) for c in EXTRA_COLS if c in p}
        return json.dumps({k: (None if (not isinstance(v, str) and pd.isna(v)) else
                               (v if isinstance(v, str) else float(v))) for k, v in d.items()})
    conn.executemany("""INSERT INTO custom_predictions (run_id, district_code, origin_week, target_week, horizon, kind,
                        y_pred, y_lower, y_upper, y_true, persistence, seasonal_naive, extra_json)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                     [(rid, r.district_code, r.origin_week, r.target_week, int(r.horizon), r.kind, float(r.y_pred),
                       *[None if pd.isna(v) else float(v) for v in (r.y_lower, r.y_upper, r.y_true, r.persistence,
                                                                     r.seasonal_naive)], extra(r))
                      for r in p.itertuples()])
    conn.commit()
    res.run_id = rid
    return rid


def list_runs(conn: sqlite3.Connection) -> pd.DataFrame:
    try:
        return pd.read_sql("""SELECT run_id, created_at, label, model_name, feature_set, units_json, start_week, end_week
                              FROM custom_runs ORDER BY created_at DESC""", conn)
    except Exception:                                    # noqa: BLE001 - table not created yet
        return pd.DataFrame(columns=["run_id", "created_at", "label", "model_name", "feature_set", "units_json",
                                     "start_week", "end_week"])


def load_result(conn: sqlite3.Connection, run_id: str) -> CustomResult:
    r = conn.execute("SELECT spec_json, summary_json, created_at FROM custom_runs WHERE run_id=?", (run_id,)).fetchone()
    if r is None:
        raise KeyError(run_id)
    known = set(CustomSpec.__dataclass_fields__)
    spec = CustomSpec(**{k: v for k, v in json.loads(r[0]).items() if k in known})
    summary = json.loads(r[1])
    pred = pd.read_sql("""SELECT c.district_code, d.district_name, c.origin_week, c.target_week, c.horizon, c.kind,
                                 NULL AS refit_origin, c.y_pred, c.y_lower, c.y_upper, c.y_true, c.persistence,
                                 c.seasonal_naive, x.ndcu_cases, c.extra_json
                          FROM custom_predictions c JOIN districts d ON d.district_code = c.district_code
                          LEFT JOIN v_ndcu_crosscheck x ON x.district_code = c.district_code AND x.week_start = c.target_week
                          WHERE c.run_id=? ORDER BY c.district_code, c.target_week""", conn, params=(run_id,))
    ex = pd.DataFrame([json.loads(j) if j else {} for j in pred.pop("extra_json")], index=pred.index)
    pred = pd.concat([pred, ex], axis=1)
    for c in PRED_COLS:
        if c not in pred:
            pred[c] = np.nan
    if pred.hist_p10.isna().all():                       # runs saved before the usual range was stored
        pred = _history_range(conn, pred.drop(columns=["hist_p10", "hist_median", "hist_p90", "hist_years", "above_usual"]))
    pred["above_usual"] = pred.y_pred > pred.hist_p90
    pred = pred[PRED_COLS]
    return CustomResult(spec, pred, compute_metrics(pred), pd.DataFrame(summary.get("importance", [])),
                        pd.DataFrame(columns=["district_code", "target_week", "feature", "value", "feature_value"]),
                        summary.get("notes", []), summary.get("n_fits", 0), summary.get("seconds", 0.0), run_id, r[2])


def delete_run(conn: sqlite3.Connection, run_id: str) -> None:
    conn.execute("DELETE FROM custom_runs WHERE run_id=?", (run_id,))
    conn.commit()


# ============================================================================ CLI
def main() -> None:
    import os
    from src.db.connection import get_connection
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", default=None)
    ap.add_argument("--units", nargs="+", required=True, help="reporting-unit codes, e.g. LK-11 LK-52-KAL")
    ap.add_argument("--model", default="lightgbm", choices=MODELS)
    ap.add_argument("--feature-set", default="full")
    ap.add_argument("--start", default=None, help="first target date (snapped to its reporting week)")
    ap.add_argument("--end", default=None)
    ap.add_argument("--train-start", default=None)
    ap.add_argument("--window-years", type=int, default=None)
    ap.add_argument("--refit-every", type=int, default=4)
    ap.add_argument("--level", type=float, default=0.8)
    ap.add_argument("--weather", default="normal", choices=["normal", "adjust", "outlook"],
                    help="weather for weeks after the weather data ends")
    ap.add_argument("--rain-pct", type=float, default=0.0, help="adjust: rainfall change %%")
    ap.add_argument("--temp-delta", type=float, default=0.0, help="adjust: temperature change degC")
    ap.add_argument("--rh-delta", type=float, default=0.0, help="adjust: humidity change (points)")
    ap.add_argument("--outlook", default=None, help="outlook: CSV of forecast weather (see docs)")
    ap.add_argument("--save", action="store_true", help="store the run in the database")
    ap.add_argument("--next-weeks", type=int, default=None,
                    help="forecast this many weeks after the last observed week (e.g. 13 = 3 months); "
                         "overrides --start/--end")
    ap.add_argument("--csv", default=None, help="write the forecasts to this CSV file")
    a = ap.parse_args()
    if a.source:
        os.environ["DENGUE_SOURCE"] = a.source
    cfg = load_config()
    conn = get_connection(cfg["data"]["db_path"])
    opts = available_options(conn, cfg)
    if a.next_weeks:
        i = opts.weeks.index(opts.last_obs)
        a.start, a.end = opts.weeks[i + 1], opts.weeks[min(i + a.next_weeks, opts.weeks.index(opts.max_end))]
    spec = CustomSpec(a.units, a.model, a.feature_set, snap_to_week(a.start, opts.weeks), snap_to_week(a.end, opts.weeks),
                      snap_to_week(a.train_start, opts.weeks) if a.train_start else None, a.window_years,
                      a.refit_every, a.level, a.weather, a.rain_pct, a.temp_delta, a.rh_delta)
    outlook = parse_outlook(pd.read_csv(a.outlook), conn, opts.weeks) if a.outlook else None
    res = run_custom_forecast(conn, spec, cfg, progress=lambda f, m: print(f"  [{f:4.0%}] {m}"), outlook=outlook)
    pd.set_option("display.width", 180)
    print(res.predictions.drop(columns=["refit_origin"]).round(1).to_string(index=False))
    print("\n" + (res.metrics.round(2).to_string(index=False) if len(res.metrics) else "No observed weeks to score."))
    for n in res.notes:
        print(" -", n)
    if a.csv:
        res.predictions.to_csv(a.csv, index=False)
    if a.save:
        print("saved as", save_result(conn, res))
    conn.close()


if __name__ == "__main__":
    main()
