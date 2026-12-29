"""Stage 6: explainability + explanation stability (PROJECT_PLAN.md §12, hypothesis H2).

For the final (test-phase) Random Forest and LightGBM experiments:
* Every fold is refitted exactly as in training (same data, same seed) and
  local SHAP values are stored for each of its forecasts (dashboard waterfall).
* On every 3rd fold ("explanation folds") the model is also explained over the
  next 12 weeks (120 district-weeks):
    - permutation importance (MAE increase when a feature is shuffled), per feature
    - grouped permutation importance (all rainfall lags together, etc.) to deal
      with correlated features sharing credit
    - global SHAP = mean |SHAP| per feature
* Stability across explanation folds: mean pairwise Spearman rho of feature
  rankings, Kendall's W, and top-5 Jaccard overlap.

SHAP values are on the model's internal scale: log(expected cases) for the
Poisson LightGBM, log1p(cases) for the Random Forest. They describe model
associations, not causes.
"""

from __future__ import annotations

import itertools
import sqlite3

import numpy as np
import pandas as pd
import shap
from scipy import stats

from src.config import PROJECT_ROOT, load_config
from src.evaluation import metrics as M
from src.evaluation.splits import make_folds, resolve_periods, test_rows, train_rows
from src.features.build import GROUP_RULES, feature_columns, load_model_matrix
from src.models.forecasters import make_model

EXPLAIN_MODELS = ["lightgbm", "random_forest"]
WINDOW_WEEKS = 12
EVERY_NTH_FOLD = 3

GROUPS = {g: f for g, f in GROUP_RULES.items()}   # same groups as the feature sets (src.features.build)


# --------------------------------------------------------------------------- SHAP
def shap_values(model, X: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    """Return (SHAP values per original feature, base values)."""
    if model.name == "lightgbm":
        contrib = model.model.booster_.predict(model.design(X), pred_contrib=True)
        cols = model.cols + (["district_code"] if model.unit_id else [])
        return pd.DataFrame(contrib[:, :-1], columns=cols, index=X.index), contrib[:, -1]
    # random forest: explain the RF on the transformed (imputed + one-hot) matrix, fold one-hot back
    pre, rf = model.pipe.named_steps["pre"], model.pipe.named_steps["rf"]
    Xt = pre.transform(model.design(X))
    names = pre.get_feature_names_out()
    sv = shap.TreeExplainer(rf).shap_values(Xt, check_additivity=False)
    df = pd.DataFrame(sv, columns=names, index=X.index)
    out = pd.DataFrame(index=X.index)
    for c in model.cols:
        out[c] = df[f"num__{c}"]
    if model.unit_id:
        out["district_code"] = df[[n for n in names if n.startswith("district__")]].sum(axis=1)
    base = np.full(len(X), float(np.ravel(shap.TreeExplainer(rf).expected_value)[0]))
    return out, base


# --------------------------------------------------------------------------- permutation
def permutation_importance(model, X: pd.DataFrame, features: dict[str, list[str]], repeats: int, seed: int):
    rng = np.random.default_rng(seed)
    y = X["y_target"].values
    base = M.mae(y, model.predict(X).y_pred.values)
    out = {}
    for name, cols in features.items():
        incs = []
        for _ in range(repeats):
            Xp = X.copy()
            perm = rng.permutation(len(Xp))
            for c in cols:                       # same permutation for all columns of a group
                Xp[c] = Xp[c].values[perm]
            incs.append(M.mae(y, model.predict(Xp).y_pred.values) - base)
        out[name] = (float(np.mean(incs)), float(np.std(incs)))
    return out


# --------------------------------------------------------------------------- stability
def stability(imp: pd.DataFrame) -> dict:
    """imp: rows = folds, columns = features (importance values)."""
    ranks = imp.rank(axis=1, ascending=False)
    rhos = [stats.spearmanr(ranks.iloc[i], ranks.iloc[j]).statistic
            for i, j in itertools.combinations(range(len(ranks)), 2)]
    m, n = ranks.shape                                         # Kendall's W
    R = ranks.sum(axis=0)
    W = 12 * ((R - R.mean()) ** 2).sum() / (m ** 2 * (n ** 3 - n))
    top = [set(r.nsmallest(5).index) for _, r in ranks.iterrows()]
    jac = [len(a & b) / len(a | b) for a, b in itertools.combinations(top, 2)]
    return {"mean_spearman": float(np.nanmean(rhos)), "kendall_w": float(W),
            "top5_jaccard": float(np.mean(jac)), "n_folds": m}


# --------------------------------------------------------------------------- main
def run_explain(conn: sqlite3.Connection) -> pd.DataFrame:
    cfg = load_config()
    v, seed, repeats = cfg["validation"], cfg["models"]["seed"], cfg["explain"]["permutation_repeats"]
    df = load_model_matrix(conn)
    per = resolve_periods(cfg, df)
    test_end = (pd.Timestamp(per["test_end"]) + pd.Timedelta(days=7)).strftime("%Y-%m-%d")
    folds = make_folds(df, per["test_start"], test_end, v["refit_every_weeks"], v["warmup_weeks"], v["window_type"])
    REPORT_DIR = cfg["outputs"]["model_results_dir"] / "explainability"
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stab_rows, global_rows = [], []

    for name in EXPLAIN_MODELS:
        exp_id = f"{name}_test"
        runs = dict(conn.execute("SELECT fold_id, run_id FROM model_runs WHERE experiment_id=?", (exp_id,)).fetchall())
        conn.execute("DELETE FROM explanations WHERE run_id IN (SELECT run_id FROM model_runs WHERE experiment_id=?)", (exp_id,))
        perm_by_fold, shap_by_fold, group_by_fold = {}, {}, {}
        for fold in folds:
            model = make_model(name, cfg).fit(train_rows(df, fold))
            rid = runs[fold.fold_id]
            te = test_rows(df, fold)
            sv, base = shap_values(model, te)
            rows = []
            for i, (idx, r) in enumerate(te.iterrows()):
                rows.append((rid, "shap_local", r.district_code, r.target_week, "_base_value", float(base[i]), None, None))
                for c in sv.columns:
                    fv = r[c] if c != "district_code" else None
                    rows.append((rid, "shap_local", r.district_code, r.target_week, c, float(sv.at[idx, c]), None,
                                 None if fv is None or pd.isna(fv) else float(fv)))

            if (fold.fold_id - 1) % EVERY_NTH_FOLD == 0:
                win_end = (pd.Timestamp(fold.origin) + pd.Timedelta(weeks=WINDOW_WEEKS - 1)).strftime("%Y-%m-%d")
                win = df[(df.origin_week >= fold.origin) & (df.origin_week <= win_end) & df.y_target.notna()]
                cols = feature_columns(df) + ["district_code"]
                singles = {c: [c] for c in cols}
                groups = {g: [c for c in cols if f(c)] for g, f in GROUPS.items()}
                p_single = permutation_importance(model, win, singles, repeats, seed)
                p_group = permutation_importance(model, win, groups, repeats, seed)
                sv_win, _ = shap_values(model, win)
                g_shap = sv_win.abs().mean()
                for c, (m_, s_) in p_single.items():
                    rows.append((rid, "permutation", None, None, c, m_, s_, None))
                for g, (m_, s_) in p_group.items():
                    rows.append((rid, "permutation_group", None, None, g, m_, s_, None))
                for c, val in g_shap.items():
                    rows.append((rid, "shap_global", None, None, c, float(val), None, None))
                perm_by_fold[fold.fold_id] = {c: m_ for c, (m_, _) in p_single.items()}
                group_by_fold[fold.fold_id] = {g: m_ for g, (m_, _) in p_group.items()}
                shap_by_fold[fold.fold_id] = g_shap.to_dict()
            conn.executemany("""INSERT INTO explanations (run_id, method, district_code, target_week, feature_name,
                                value, value_std, feature_value) VALUES (?,?,?,?,?,?,?,?)""", rows)
            conn.commit()

        for method, d in (("permutation", perm_by_fold), ("permutation_group", group_by_fold), ("shap_global", shap_by_fold)):
            imp = pd.DataFrame(d).T
            s = stability(imp)
            stab_rows.append({"model": name, "method": method, **s})
            mean_imp = imp.mean().sort_values(ascending=False)
            global_rows += [{"model": name, "method": method, "feature": f, "mean_importance": val,
                             "rank": i + 1} for i, (f, val) in enumerate(mean_imp.items())]
        print(f"  {name}: local SHAP for {len(folds)} folds, global explanations for {len(perm_by_fold)} folds")

    stab = pd.DataFrame(stab_rows)
    glob = pd.DataFrame(global_rows)
    stab.to_csv(REPORT_DIR / "stability.csv", index=False)
    glob.to_csv(REPORT_DIR / "global_importance.csv", index=False)

    pd.set_option("display.width", 160)
    print("\nExplanation stability across folds (higher = more stable):")
    print(stab.round(3).to_string(index=False))
    print("\nTop-5 features (permutation importance, MAE increase in cases):")
    for name in EXPLAIN_MODELS:
        t = glob[(glob.model == name) & (glob.method == "permutation")].head(5)
        print(f"  {name:<14} " + ", ".join(f"{r.feature} ({r.mean_importance:.1f})" for r in t.itertuples()))
    print("\nGrouped permutation importance:")
    print(glob[glob.method == "permutation_group"].pivot(index="feature", columns="model", values="mean_importance").round(2))
    return stab
