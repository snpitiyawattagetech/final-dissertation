"""Train every model with rolling-origin evaluation and store everything (roadmap Stages 7-9).

Main comparison: all five models on the main feature set (config features.main_set).
Ablation: RF and LightGBM on each feature set in config features.sets (cases only ->
+ rainfall -> + temperature/humidity -> full), same folds, same metrics.

For each phase (validation, test) and each model / feature set:
  experiments  <- one row      model_runs <- one row per fold (per district for SARIMAX)
  predictions  <- every 1-week-ahead forecast
  evaluation_results <- MAE, RMSE, MASE, relative MAE, fold stability, high-incidence MAE,
                        interval coverage, Diebold-Mariano vs seasonal-naive
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import uuid

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

from src.config import git_commit, load_config, software_versions
from src.evaluation import metrics as M
from src.evaluation.splits import make_folds, resolve_periods, test_rows, train_rows
from src.features.build import feature_columns, load_model_matrix, uses_unit_identity
from src.models.forecasters import make_model

MODELS = ["seasonal_naive", "persistence", "sarimax", "random_forest", "lightgbm"]
INTERVAL_LEVEL = 0.8


def data_hash(df: pd.DataFrame) -> str:
    return hashlib.sha256(pd.util.hash_pandas_object(df, index=False).values.tobytes()).hexdigest()[:16]


# --------------------------------------------------------------------------- fitting
def _fit_predict_pooled(name, cfg, df, fold, fs=None):
    tr, te = train_rows(df, fold), test_rows(df, fold)
    t0 = time.time()
    model = make_model(name, cfg, fs).fit(tr)
    out = model.predict(te)
    out.index = te.index
    return [dict(district=None, n_train=len(tr), secs=time.time() - t0, status="success",
                 preds=pd.concat([te[["district_code", "origin_week", "target_week"]], out], axis=1))]


def _fit_predict_sarimax_one(cfg, dfd, fold, fs=None):
    tr = train_rows(dfd, fold, drop_missing_target=False).sort_values("target_week")
    te = test_rows(dfd, fold).sort_values("target_week")
    t0 = time.time()
    try:
        model = make_model("sarimax", cfg, fs).fit(tr)
        out = model.predict(te, known_actuals=te["y_target"])
        status = "success" if model.converged else "not_converged"
    except Exception:                                           # fall back to persistence, logged as failed
        out = make_model("persistence", cfg).predict(te)
        status = "failed"
    out.index = te.index
    return dict(district=te.district_code.iloc[0], n_train=int(tr.y_target.notna().sum()),
                secs=time.time() - t0, status=status,
                preds=pd.concat([te[["district_code", "origin_week", "target_week"]], out], axis=1))


def add_empirical_intervals(preds: pd.DataFrame, history: pd.DataFrame | None, min_obs: int = 52) -> pd.DataFrame:
    """Split-conformal style 80% intervals for models without native intervals:
    width at fold f uses relative absolute errors |y - yhat| / (yhat + 1) of all EARLIER folds only."""
    preds = preds.sort_values(["fold_id", "target_week"]).copy()
    past = [] if history is None else list((np.abs(history.y_true - history.y_pred) / (history.y_pred + 1)).dropna())
    lo, hi = np.full(len(preds), np.nan), np.full(len(preds), np.nan)
    for f, g in preds.groupby("fold_id", sort=True):
        idx = preds.index.get_indexer(g.index)
        if len(past) >= min_obs:
            q = np.quantile(past, INTERVAL_LEVEL)
            lo[idx] = np.clip(g.y_pred - q * (g.y_pred + 1), 0, None)
            hi[idx] = g.y_pred + q * (g.y_pred + 1)
        past += list((np.abs(g.y_true - g.y_pred) / (g.y_pred + 1)).dropna())
    preds["y_lower"], preds["y_upper"] = lo, hi
    return preds


# --------------------------------------------------------------------------- storage
def model_features(name, cfg, df, fs) -> list[str]:
    """The exact inputs a model uses (stored with the experiment for reproducibility)."""
    if name == "seasonal_naive":
        return ["cases_same_week_last_year"]
    if name == "persistence":
        return ["cases_current_week"]
    if name == "sarimax":
        m = make_model("sarimax", cfg, fs)
        return ["own case history (log1p, ARIMA)", f"fourier_k={m.k}", *m.exog_cols]
    return feature_columns(df, fs) + (["district_code"] if uses_unit_identity(fs) else [])


def store_experiment(conn, exp_id, name, phase, cfg, folds, results, preds, dhash, fs, features, is_final):
    params = cfg["models"].get(name, {})
    conn.execute("DELETE FROM experiments WHERE experiment_id=?", (exp_id,))
    conn.execute("""INSERT INTO experiments (experiment_id, model_name, phase, feature_set_version, feature_set,
                    features_json, params_json, target_transform, window_type, refit_every_weeks, is_final)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                 (exp_id, name, phase, cfg["features"]["version"], fs, json.dumps(features), json.dumps(params),
                  "log1p" if name in ("random_forest", "sarimax") else "none",
                  cfg["validation"]["window_type"], cfg["validation"]["refit_every_weeks"], int(is_final)))
    commit, sw = git_commit(), json.dumps(software_versions())
    run_ids = {}
    for fold, res_list in zip(folds, results):
        for r in res_list:
            rid = str(uuid.uuid4())
            run_ids[(fold.fold_id, r["district"])] = rid
            conn.execute("""INSERT INTO model_runs (run_id, experiment_id, fold_id, district_code, train_start, train_end,
                            n_train_rows, git_commit, data_hash, seed, fit_seconds, status, software_json)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (rid, exp_id, fold.fold_id, r["district"], fold.train_start, fold.train_end,
                          max(r["n_train"], 1), commit, dhash, cfg["models"]["seed"], r["secs"], r["status"], sw))
    key = preds.apply(lambda r: run_ids.get((r.fold_id, r.district_code), run_ids.get((r.fold_id, None))), axis=1)
    rows = [(rid, r.district_code, r.origin_week, r.target_week, float(r.y_pred),
             None if pd.isna(r.y_lower) else float(r.y_lower),
             None if pd.isna(r.y_upper) else float(max(r.y_upper, r.y_pred)),
             INTERVAL_LEVEL if pd.notna(r.y_lower) else None)
            for rid, r in zip(key, preds.itertuples())]
    conn.executemany("""INSERT INTO predictions (run_id, district_code, origin_week, target_week, y_pred,
                        y_lower, y_upper, interval_level) VALUES (?,?,?,?,?,?,?,?)""", rows)


def store_metrics(conn, exp_id, rows):
    conn.executemany("""INSERT OR REPLACE INTO evaluation_results (experiment_id, scope, fold_id, metric, value, n_obs)
                        VALUES (?,?,?,?,?,?)""",
                     [(exp_id, s, f, m, float(v), int(n)) for s, f, m, v, n in rows if v is not None and np.isfinite(v)])


# --------------------------------------------------------------------------- metrics
def _season(target_week: pd.Series) -> pd.Series:
    m = pd.to_datetime(target_week).dt.month
    return np.select([m.isin([12, 1, 2]), m.isin([3, 4]), m.between(5, 9)], ["NE", "FIM", "SW"], "SIM")


def compute_metrics(preds: dict[str, pd.DataFrame], df: pd.DataFrame, phase_start: str, fit_secs: dict, hi_q: float,
                    lo_q: float = 0.25, base: dict | None = None):
    hist = df[df.target_week < phase_start]
    scale = M.seasonal_naive_scale(hist)
    thr = hist.groupby("district_code").y_target.quantile(hi_q)
    thr_lo = hist.groupby("district_code").y_target.quantile(lo_q)
    base = base or {b: preds[b].set_index(["district_code", "target_week"]) for b in ("seasonal_naive", "persistence")}
    out = {}
    for name, p in preds.items():
        p = p.dropna(subset=["y_true"])
        k = p.set_index(["district_code", "target_week"])
        sn = base["seasonal_naive"].loc[k.index]
        pe = base["persistence"].loc[k.index]
        rows = []
        n = len(p)
        m = M.mae(p.y_true, p.y_pred)
        rows += [("pooled", 0, "MAE", m, n), ("pooled", 0, "RMSE", M.rmse(p.y_true, p.y_pred), n),
                 ("pooled", 0, "MASE", m / scale, n), ("pooled", 0, "BIAS", M.bias(p.y_true, p.y_pred), n),
                 ("pooled", 0, "REL_MAE_SNAIVE", m / M.mae(sn.y_true, sn.y_pred), n),
                 ("pooled", 0, "REL_MAE_PERSIST", m / M.mae(pe.y_true, pe.y_pred), n),
                 ("pooled", 0, "COVERAGE", M.coverage(p.y_true, p.y_lower, p.y_upper), n),
                 ("pooled", 0, "FIT_SECONDS", fit_secs[name], n)]
        fold_mae = p.groupby("fold_id").apply(lambda g: M.mae(g.y_true, g.y_pred), include_groups=False)
        rows += [("pooled", int(f), "MAE", v, int((p.fold_id == f).sum())) for f, v in fold_mae.items()]
        rows.append(("pooled", 0, "MAE_FOLD_STD", float(fold_mae.std()), n))
        for d, g in p.groupby("district_code"):
            gs = base["seasonal_naive"].loc[g.set_index(["district_code", "target_week"]).index]
            rows += [(d, 0, "MAE", M.mae(g.y_true, g.y_pred), len(g)), (d, 0, "RMSE", M.rmse(g.y_true, g.y_pred), len(g)),
                     (d, 0, "REL_MAE_SNAIVE", M.mae(g.y_true, g.y_pred) / M.mae(gs.y_true, gs.y_pred), len(g))]
        hi = p[p.y_true > p.district_code.map(thr)]
        if len(hi):
            rows.append(("high_incidence", 0, "MAE", M.mae(hi.y_true, hi.y_pred), len(hi)))
        lo = p[p.y_true <= p.district_code.map(thr_lo)]
        if len(lo):
            rows.append(("low_incidence", 0, "MAE", M.mae(lo.y_true, lo.y_pred), len(lo)))
        for season, g in p.groupby(_season(p.target_week)):
            rows.append((f"season_{season}", 0, "MAE", M.mae(g.y_true, g.y_pred), len(g)))
        if name != "seasonal_naive":   # DM on weekly mean error across districts
            e_m = (k.y_pred - k.y_true).groupby(level="target_week").mean()
            e_b = (sn.y_pred - sn.y_true).groupby(level="target_week").mean().loc[e_m.index]
            stat, pv = M.diebold_mariano(e_m.values, e_b.values)
            rows += [("pooled", 0, "DM_STAT", stat, len(e_m)), ("pooled", 0, "DM_PVALUE", pv, len(e_m))]
        out[name] = rows
    return out


# --------------------------------------------------------------------------- main
def _run_one(name, fs, cfg, df, folds):
    if make_model(name, cfg, fs).pooled:
        return [_fit_predict_pooled(name, cfg, df, f, fs) for f in folds]
    jobs = [(f, d) for f in folds for d in sorted(df.district_code.unique())]
    flat = Parallel(n_jobs=-1)(delayed(_fit_predict_sarimax_one)(cfg, df[df.district_code == d], f, fs) for f, d in jobs)
    return [[r for (f2, _), r in zip(jobs, flat) if f2.fold_id == f.fold_id] for f in folds]


def run_all_experiments(conn: sqlite3.Connection, models: list[str] | None = None, ablation: bool = True) -> pd.DataFrame:
    cfg = load_config()
    v = cfg["validation"]
    main_fs = cfg["features"]["main_set"]
    df = load_model_matrix(conn)
    dhash = data_hash(df)
    per = resolve_periods(cfg, df)
    phases = {"validation": (per["validation_start"], per["test_start"]),
              "test": (per["test_start"], (pd.Timestamp(per["test_end"]) + pd.Timedelta(days=7)).strftime("%Y-%m-%d"))}
    history_for_intervals: dict[str, pd.DataFrame] = {}

    for phase, (start, end) in phases.items():
        # validation targets must stay before the test period; the test phase also produces
        # one genuine forward forecast (origin = last observed week, target unknown)
        end_excl = (pd.Timestamp(end) - pd.Timedelta(days=7)).strftime("%Y-%m-%d") if phase == "validation" else end
        folds = make_folds(df, start, end_excl, v["refit_every_weeks"], v["warmup_weeks"], v["window_type"])
        print(f"\n[{phase}] {len(folds)} folds, origins {folds[0].origin} .. {folds[-1].test_origins[-1]}")
        preds, fit_secs = {}, {}
        runs = [(n, main_fs) for n in (models or MODELS)]
        if ablation:
            runs += [(n, fs) for n in cfg["features"]["ablation_models"] for fs in cfg["features"]["sets"]
                     if fs != main_fs and (models is None or n in models)]
        for name, fs in runs:
            key = name if fs == main_fs else f"{name}__{fs}"
            t0 = time.time()
            results = _run_one(name, fs, cfg, df, folds)
            p = pd.concat([r["preds"].assign(fold_id=f.fold_id) for f, rl in zip(folds, results) for r in rl])
            p = p.merge(df[["district_code", "target_week", "y_target"]].rename(columns={"y_target": "y_true"}),
                        on=["district_code", "target_week"], how="left")
            if name != "sarimax":
                p = add_empirical_intervals(p, history_for_intervals.get(key))
            history_for_intervals[key] = p if phase == "validation" else history_for_intervals.get(key)
            exp_id = f"{key}_{phase}"
            store_experiment(conn, exp_id, name, phase, cfg, folds, results, p, dhash, fs,
                             model_features(name, cfg, df, fs), is_final=(phase == "test" and fs == main_fs))
            conn.commit()
            preds[key] = p
            fit_secs[key] = time.time() - t0
            n_fail = sum(r["status"] != "success" for rl in results for r in rl)
            print(f"  {key:<30} {len(p):>6} predictions  {fit_secs[key]:7.1f}s"
                  + (f"  ({n_fail} runs not converged/failed)" if n_fail else ""))
        for key, rows in compute_metrics(preds, df, start, fit_secs, v["high_incidence_quantile"],
                                         v.get("low_incidence_quantile", 0.25)).items():
            store_metrics(conn, f"{key}_{phase}", rows)
        conn.commit()

    lb = pd.read_sql("SELECT phase, model_name, ROUND(mae,2) mae, ROUND(rmse,2) rmse, ROUND(mase,3) mase, "
                     "ROUND(rel_mae_vs_snaive,3) rel_snaive, ROUND(mae_fold_std,2) fold_std, "
                     "ROUND(dm_pvalue_vs_snaive,4) dm_p FROM v_leaderboard ORDER BY phase DESC, mae", conn)
    pd.set_option("display.width", 160)
    print("\nLeaderboard (pooled, all folds):\n" + lb.to_string(index=False))
    if ablation:
        ab = pd.read_sql("SELECT phase, model_name, feature_set, ROUND(mae,2) mae, ROUND(rel_mae_vs_snaive,3) rel_snaive "
                         "FROM v_ablation WHERE model_name IN ('random_forest','lightgbm') "
                         "ORDER BY phase DESC, model_name, mae", conn)
        print("\nFeature-set ablation:\n" + ab.to_string(index=False))
    return lb
