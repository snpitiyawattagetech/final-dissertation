"""Streamlit dashboard: explainable one-week-ahead dengue forecasting by reporting unit (RDHS), Sri Lanka.

Run:  .venv/bin/streamlit run 08_dashboard/dashboard.py

Sidebar:
  Dataset  - Real (RDHS weekly dengue 2011-2025 + NASA POWER weather) or Mock (synthetic development data);
             the two live in separate databases and are never mixed.
  Page     - Forecasts (evaluation results), Custom forecast (choose units, model, features and dates and
             run a forecast), or Upload reports (add NDCU weekly PDFs: cross-check up to 2025-12-13,
             data after that).
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from src.config import load_config  # noqa: E402
from src.explain.run_explain import stability  # noqa: E402
MODEL_LABEL = {"seasonal_naive": "Seasonal-naive", "persistence": "Previous-week (persistence)", "sarimax": "SARIMAX",
               "random_forest": "Random Forest", "lightgbm": "LightGBM"}
MODEL_COLOR = {"persistence": "#257de0", "seasonal_naive": "#f47230", "sarimax": "#00b894",
               "random_forest": "#6a4ce2", "lightgbm": "#008a17"}      # same colours as the report figures
ACTUAL_COLOR = "#191919"
RAIN_COLOR = "#6aabf1"
WARNING = ("This prototype supports surveillance and preparedness. It is not a diagnosis, treatment, "
           "hospital-admission, or legal-enforcement system.")

st.set_page_config(page_title="Dengue Forecast Prototype — Sri Lanka", layout="wide")

st.sidebar.title("Dengue forecast prototype")
dataset = st.sidebar.radio("Dataset", ["real", "mock"], key="dataset", horizontal=True,
                           format_func={"mock": "🧪 Mock", "real": "📄 Real (RDHS)"}.get,
                           help="Real = weekly dengue cases by RDHS 2011–2025 with NASA POWER weather. "
                                "Mock = synthetic data for pipeline development only.")
page = st.sidebar.radio("Page", ["Forecasts", "Custom forecast", "Upload reports"], key="page")
CFG = load_config(dataset)
DB = Path(st.session_state["_test_db"]) if "_test_db" in st.session_state else CFG["data"]["db_path"]   # tests use a copy


@st.cache_resource
def _restore(db: str) -> str | None:
    """Hosted deployments: unpack 03_database/deploy/<db>.gz when the database is missing or untrained."""
    from src.db.deploy import restore_if_needed
    return restore_if_needed(Path(db))


if "_test_db" not in st.session_state and (msg := _restore(str(DB))):
    st.toast(msg)
WEEK_RULE = "Saturday–Friday" if CFG["data"]["calendar"] == "sat_fri" else "ISO, Monday–Sunday"


# --------------------------------------------------------------------------- data access
@st.cache_resource
def _conn(db: str) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db}?mode=ro", uri=True, check_same_thread=False)


@st.cache_data
def _q(db: str, sql: str, params: tuple) -> pd.DataFrame:
    return pd.read_sql(sql, _conn(db), params=params)


def q(sql: str, params: tuple = ()) -> pd.DataFrame:
    return _q(str(DB), sql, params)



if page == "Upload reports":
    from app_upload import upload_page
    upload_page()
    st.stop()
if page == "Custom forecast":
    from app_custom import custom_page
    custom_page(dataset, DB)
    st.stop()

if not DB.exists():
    if dataset == "real":
        st.info("No real database yet. Build it from `01_raw_sources/` with:  `make real`  "
                "(or `.venv/bin/python -m src.cli --source real pipeline`).")
    else:
        st.error("Mock database not found. Build it first:  `.venv/bin/python -m src.cli all`")
    st.stop()
if q("SELECT COUNT(*) n FROM predictions").n[0] == 0:
    if dataset == "real":
        from app_upload import collected_data_summary
        st.info("**No forecasts for the real dataset yet.** Run `make real` to train and evaluate the models. "
                "What has been collected so far is shown below.")
        collected_data_summary()
    else:
        st.error("No forecasts in the database yet. Run:  `.venv/bin/python -m src.cli --source mock train explain`")
    st.stop()

is_synth = bool(q("SELECT MAX(is_synthetic) s FROM data_sources").s[0])
districts = q("SELECT district_code, district_name, province, climate_zone, centroid_lat, centroid_lon FROM districts WHERE in_study=1 ORDER BY district_name")
name_of = dict(zip(districts.district_code, districts.district_name))
preds = q("SELECT * FROM v_predictions_actuals WHERE phase='test'")
lb = q("SELECT * FROM v_leaderboard")
best_val = lb[lb.phase == "validation"].sort_values("mae").model_name.iloc[0]   # chosen on validation, not test

# --------------------------------------------------------------------------- banner + sidebar
if is_synth:
    st.info("**MOCK DATA:** all figures below are generated from synthetic data for pipeline development.", icon="🧪")

st.sidebar.divider()
st.sidebar.subheader("Controls")
weeks = sorted(preds.target_week.unique())
observed_weeks = sorted(preds.dropna(subset=["y_true"]).target_week.unique())
district = st.sidebar.selectbox("Reporting unit (RDHS)", districts.district_code, format_func=name_of.get,
                                index=int(list(districts.district_code).index("LK-11")) if "LK-11" in name_of else 0)
target_week = st.sidebar.select_slider("Forecast week (week starting)", options=weeks, value=weeks[-1])
model = st.sidebar.selectbox("Model", list(MODEL_LABEL), index=list(MODEL_LABEL).index(best_val),
                             format_func=MODEL_LABEL.get,
                             help=f"Default = lowest validation MAE ({MODEL_LABEL[best_val]}). "
                                  "The test period was not used to choose the model.")
st.sidebar.caption(f"Forecast horizon: 1 week ahead. Unit: reporting unit × week ({WEEK_RULE}).")

tabs = st.tabs(["Overview", "Trends", "Unit comparison", "Model comparison", "Explanations", "Data & limitations"])
P = preds[preds.model_name == model]

# --------------------------------------------------------------------------- 1. overview
with tabs[0]:
    row = P[(P.district_code == district) & (P.target_week == target_week)]
    origin = (pd.Timestamp(target_week) - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
    last = q("SELECT reported_cases FROM v_dengue_current WHERE district_code=? AND week_start=?", (district, origin))
    st.subheader(f"{name_of[district]} — forecast for the week starting {target_week}")
    c1, c2, c3, c4 = st.columns(4)
    if len(row):
        r = row.iloc[0]
        c1.metric("Forecast (reported cases)", f"{r.y_pred:,.0f}")
        c2.metric("80% interval", "—" if pd.isna(r.y_lower) else f"{r.y_lower:,.0f} – {r.y_upper:,.0f}")
        if len(last) and pd.notna(last.reported_cases[0]):
            lv = last.reported_cases[0]
            c3.metric(f"Last observed ({origin})", f"{lv:,.0f}",
                      delta=f"{(r.y_pred - lv) / max(lv, 1):+.0%} forecast change", delta_color="inverse")
        c4.metric("Actual (if known)", "not yet observed" if pd.isna(r.y_true) else f"{r.y_true:,.0f}")
    st.caption("Interval: SARIMAX = model-based 80% interval; other models = empirical 80% interval from earlier forecast errors.")

    # baseline comparison for this unit-week
    b = preds[(preds.district_code == district) & (preds.target_week == target_week)
              & preds.model_name.isin(["persistence", "seasonal_naive", model])].copy()
    b["model"] = b.model_name.map(MODEL_LABEL)
    cA, cB = st.columns(2)
    with cA:
        st.markdown("**Baseline comparison (this unit and week)**")
        st.dataframe(b[["model", "y_pred", "y_lower", "y_upper", "y_true"]].rename(
            columns={"y_pred": "forecast", "y_lower": "80% low", "y_upper": "80% high", "y_true": "actual"}).round(0),
            hide_index=True, width="stretch")
    with cB:
        st.markdown("**Model accuracy summary (test period, MAE in cases)**")
        acc = q("""SELECT e.model_name, r.scope, r.value FROM evaluation_results r JOIN experiments e USING (experiment_id)
                   WHERE e.phase='test' AND e.feature_set='full' AND r.metric='MAE' AND r.fold_id=0
                   AND r.scope IN ('pooled', ?) AND e.model_name IN (?, 'persistence', 'seasonal_naive')""", (district, model))
        acc = acc.pivot(index="model_name", columns="scope", values="value").rename(
            columns={"pooled": "all units", district: name_of[district]})
        acc.index = acc.index.map(MODEL_LABEL)
        st.dataframe(acc.round(2), width="stretch")
    cov = q("""SELECT ROUND(100.0*SUM(reported_cases IS NOT NULL)/COUNT(*),1) dengue,
                      ROUND(100.0*SUM(rain_mm IS NOT NULL)/COUNT(*),1) weather, COUNT(*) n,
                      MAX(CASE WHEN reported_cases IS NOT NULL THEN week_start END) last_obs
               FROM v_weekly_panel WHERE district_code=? AND week_start <= ?""", (district, origin)).iloc[0]
    k1, k2, k3 = st.columns(3)
    k1.metric("Data coverage — dengue", f"{cov.dengue:.0f}% of {cov.n} weeks")
    k2.metric("Data coverage — weather", f"{cov.weather:.0f}% of weeks")
    k3.metric("Last observed dengue week", str(cov.last_obs))
    rw = q("""SELECT week_start, reported_cases, rain_mm FROM v_weekly_panel WHERE district_code=? AND week_start <= ?
              ORDER BY week_start DESC LIMIT 26""", (district, origin)).sort_values("week_start")
    from plotly.subplots import make_subplots
    sp = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08,
                       subplot_titles=("Recent reported cases", "Recent rainfall (mm/week)"))
    sp.add_scatter(x=rw.week_start, y=rw.reported_cases, line=dict(color=ACTUAL_COLOR, width=2), name="cases", row=1, col=1)
    sp.add_bar(x=rw.week_start, y=rw.rain_mm, marker_color=RAIN_COLOR, name="rainfall", row=2, col=1)
    sp.update_layout(height=380, showlegend=False, margin=dict(t=30, b=10), hovermode="x unified")
    st.plotly_chart(sp, width="stretch")
    wk = P[P.target_week == target_week].sort_values("y_pred", ascending=False)
    if len(wk):
        top = wk.iloc[0]
        st.markdown(f"**Highest predicted unit this week:** {top.district_name} ({top.y_pred:,.0f} cases, {MODEL_LABEL[model]})")

# --------------------------------------------------------------------------- 2. trends
with tabs[1]:
    st.subheader(f"Weekly reported cases vs one-week-ahead forecasts — {name_of[district]}")
    compare = st.multiselect("Models to show", list(MODEL_LABEL), default=[model, "seasonal_naive"],
                             format_func=MODEL_LABEL.get)
    hist = q("""SELECT week_start, reported_cases, rain_mm FROM v_weekly_panel
                WHERE district_code=? AND week_start BETWEEN ? AND ? ORDER BY week_start""",
             (district, (pd.Timestamp(weeks[0]) - pd.Timedelta(weeks=104)).strftime("%Y-%m-%d"), weeks[-1]))
    from plotly.subplots import make_subplots
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.75, 0.25], vertical_spacing=0.05)
    sel = P[P.district_code == district].sort_values("target_week")
    if sel.y_lower.notna().any():
        fig.add_scatter(x=list(sel.target_week) + list(sel.target_week[::-1]),
                        y=list(sel.y_upper) + list(sel.y_lower[::-1]), fill="toself",
                        fillcolor="rgba(37,125,224,0.12)", line=dict(width=0), name=f"{MODEL_LABEL[model]} 80% interval",
                        hoverinfo="skip", row=1, col=1)
    fig.add_scatter(x=hist.week_start, y=hist.reported_cases, name="Reported cases", line=dict(color=ACTUAL_COLOR, width=2),
                    row=1, col=1)
    for m in compare:
        s = preds[(preds.model_name == m) & (preds.district_code == district)].sort_values("target_week")
        fig.add_scatter(x=s.target_week, y=s.y_pred, name=MODEL_LABEL[m],
                        line=dict(color=MODEL_COLOR[m], width=1.6, dash="dot" if m in ("seasonal_naive", "persistence") else "solid"),
                        row=1, col=1)
    fig.add_bar(x=hist.week_start, y=hist.rain_mm, name="Rainfall (mm/week)", marker_color=RAIN_COLOR, row=2, col=1)
    fig.add_vline(x=target_week, line_dash="dash", line_color="#888")
    fig.update_layout(height=540, hovermode="x unified", legend=dict(orientation="h", y=-0.12), margin=dict(t=20))
    fig.update_yaxes(title_text="Reported cases", row=1, col=1)
    fig.update_yaxes(title_text="Rain (mm)", row=2, col=1)
    st.plotly_chart(fig, width="stretch")
    st.caption(f"Forecast lines cover the held-out test period ({weeks[0]} → {weeks[-1]}, rolling-origin); "
               "earlier weeks show observed data only.")

# --------------------------------------------------------------------------- 3. districts
with tabs[2]:
    st.subheader(f"Forecasts by reporting unit — week starting {target_week} ({MODEL_LABEL[model]})")
    wk = P[P.target_week == target_week].merge(districts, on=["district_code", "district_name"])
    c1, c2 = st.columns([1, 1])
    with c1:
        bar = px.bar(wk.sort_values("y_pred"), x="y_pred", y="district_name", orientation="h",
                     error_x=(wk.sort_values("y_pred").y_upper - wk.sort_values("y_pred").y_pred) if wk.y_upper.notna().all() else None,
                     labels={"y_pred": "Forecast reported cases", "district_name": ""},
                     color_discrete_sequence=[MODEL_COLOR[model]])
        bar.update_layout(height=430, margin=dict(t=10))
        st.plotly_chart(bar, width="stretch")
    with c2:
        mp = px.scatter_map(wk, lat="centroid_lat", lon="centroid_lon", size="y_pred", color="climate_zone",
                            hover_name="district_name", hover_data={"y_pred": ":.0f", "centroid_lat": False, "centroid_lon": False},
                            size_max=40, zoom=6.0, center={"lat": 7.8, "lon": 80.7}, height=430,
                            color_discrete_map={"wet": "#257de0", "intermediate": "#00b894", "dry": "#f47230"})
        mp.update_layout(map_style="open-street-map", margin=dict(t=10, b=0, l=0, r=0))
        st.plotly_chart(mp, width="stretch")
        st.caption("Bubble = reporting-unit weather point, size = forecast. (Map tiles need internet.)")
    st.markdown("**Per-100k view** (population-normalised, secondary analysis)")
    pop = q("SELECT district_code, population FROM population_records WHERE year=?", (int(target_week[:4]),))
    if pop.empty:
        st.info("Official population figures have not been loaded yet, so incidence per 100,000 is not shown. "
                "Fill `01_raw_sources/population/population_rdhs_TEMPLATE.csv` and re-run the pipeline.")
    else:
        wk2 = wk.merge(pop, on="district_code")
        wk2["forecast_per_100k"] = wk2.y_pred / wk2.population * 1e5
        st.dataframe(wk2[["district_name", "y_pred", "population", "forecast_per_100k"]]
                     .sort_values("forecast_per_100k", ascending=False).round(1), hide_index=True, width="stretch")

# --------------------------------------------------------------------------- 4. models
with tabs[3]:
    st.subheader("Model comparison (rolling-origin, one week ahead)")
    phase = st.radio("Period", ["test", "validation"], horizontal=True,
                     format_func=lambda p: {"test": "Test period (held out)", "validation": "Validation period"}[p])
    t = lb[lb.phase == phase].sort_values("mae").copy()
    t["model"] = t.model_name.map(MODEL_LABEL)
    st.dataframe(t[["model", "mae", "rmse", "mase", "rel_mae_vs_snaive", "mae_fold_std", "dm_pvalue_vs_snaive", "n_obs"]]
                 .rename(columns={"mae": "MAE", "rmse": "RMSE", "mase": "MASE", "rel_mae_vs_snaive": "MAE / seasonal-naive",
                                  "mae_fold_std": "MAE std across folds", "dm_pvalue_vs_snaive": "DM p-value vs seasonal-naive"})
                 .round(3), hide_index=True, width="stretch")
    st.caption("MAE = mean absolute error in reported cases (primary metric). DM = Diebold–Mariano test "
               "(HLN-corrected) on weekly absolute errors; p < 0.05 means a significant difference from seasonal-naive.")
    c1, c2 = st.columns(2)
    with c1:
        fm = q("""SELECT e.model_name, r.fold_id, r.value AS mae FROM evaluation_results r
                  JOIN experiments e USING (experiment_id)
                  WHERE e.phase=? AND e.feature_set='full' AND r.scope='pooled' AND r.metric='MAE' AND r.fold_id>0""", (phase,))
        f = px.line(fm, x="fold_id", y="mae", color="model_name", color_discrete_map=MODEL_COLOR,
                    labels={"fold_id": "Fold (4-week block)", "mae": "MAE", "model_name": "Model"}, title="MAE per fold (stability over time)")
        f.for_each_trace(lambda tr: tr.update(name=MODEL_LABEL[tr.name]))
        st.plotly_chart(f, width="stretch")
    with c2:
        dm = q("""SELECT e.model_name, r.scope AS district_code, r.value AS rel FROM evaluation_results r
                  JOIN experiments e USING (experiment_id)
                  WHERE e.phase=? AND e.feature_set='full' AND r.metric='REL_MAE_SNAIVE' AND r.scope LIKE 'LK-%'""", (phase,))
        dm["district"] = dm.district_code.map(name_of)
        dm["model"] = dm.model_name.map(MODEL_LABEL)
        h = px.imshow(dm.pivot(index="district", columns="model", values="rel"), text_auto=".2f",
                      color_continuous_scale="RdYlGn_r", zmin=0.2, zmax=1.2, aspect="auto",
                      title="MAE relative to seasonal-naive, by reporting unit (<1 = better)")
        h.update_layout(height=max(420, 22 * dm.district.nunique()))
        st.plotly_chart(h, width="stretch")
    hi = q("""SELECT e.model_name, r.scope, r.value mae, r.n_obs FROM evaluation_results r JOIN experiments e USING (experiment_id)
              WHERE e.phase=? AND e.feature_set='full' AND r.metric='MAE' AND r.fold_id=0
              AND (r.scope IN ('high_incidence','low_incidence') OR r.scope LIKE 'season_%')""", (phase,))
    hi["model"] = hi.model_name.map(MODEL_LABEL)
    st.markdown("**Error by period** — high = above each unit's pre-period 90th percentile, low = at or below its 25th; "
                "seasons by target week (NE Dec–Feb, FIM Mar–Apr, SW May–Sep, SIM Oct–Nov)")
    if len(hi):
        st.dataframe(hi.pivot_table(index="model", columns="scope", values="mae").round(2), width="stretch")
    ab = q("SELECT model_name, feature_set, mae FROM v_ablation WHERE phase=? AND model_name IN ('random_forest','lightgbm')", (phase,))
    if ab.feature_set.nunique() > 1:
        st.markdown("**Feature-set ablation** (MAE; cases only → + rainfall → + all weather → + seasonality & geography)")
        order = list(CFG["features"]["sets"])
        t2 = ab.pivot(index="feature_set", columns="model_name", values="mae").reindex(order).rename(columns=MODEL_LABEL)
        st.dataframe(t2.round(2), width="stretch")

# --------------------------------------------------------------------------- 5. explanations
with tabs[4]:
    st.subheader("What drives the forecasts?")
    st.caption("Importance shows **associations learned by the model, not causes**. Correlated features "
               "(e.g. neighbouring rainfall lags) share credit, so grouped importance is easier to read.")
    xm = st.radio("Model", ["lightgbm", "random_forest"], horizontal=True, format_func=MODEL_LABEL.get)
    gi = q("SELECT method, feature_name, mean_importance FROM v_global_importance WHERE experiment_id=?", (f"{xm}_test",))
    c1, c2 = st.columns(2)
    with c1:
        g = gi[gi.method == "permutation_group"].sort_values("mean_importance")
        st.plotly_chart(px.bar(g, x="mean_importance", y="feature_name", orientation="h",
                               title="Grouped permutation importance (MAE increase, cases)",
                               labels={"mean_importance": "MAE increase", "feature_name": ""},
                               color_discrete_sequence=[MODEL_COLOR[xm]]), width="stretch")
    with c2:
        s = gi[gi.method == "shap_global"].nlargest(12, "mean_importance").sort_values("mean_importance")
        st.plotly_chart(px.bar(s, x="mean_importance", y="feature_name", orientation="h",
                               title="Global SHAP: mean |SHAP| (top 12, log scale of model)",
                               labels={"mean_importance": "mean |SHAP|", "feature_name": ""},
                               color_discrete_sequence=[MODEL_COLOR[xm]]), width="stretch")

    st.markdown(f"**Local explanation — {name_of[district]}, week starting {target_week}**")
    loc = q("""SELECT x.feature_name, x.value, x.feature_value FROM explanations x
               JOIN model_runs m USING (run_id) WHERE m.experiment_id=? AND x.method='shap_local'
               AND x.district_code=? AND x.target_week=?""", (f"{xm}_test", district, target_week))
    if len(loc):
        base = loc.loc[loc.feature_name == "_base_value", "value"].iloc[0]
        loc = loc[loc.feature_name != "_base_value"].copy()
        loc["abs"] = loc.value.abs()
        top = loc.nlargest(10, "abs")
        other = loc.drop(top.index).value.sum()
        labels = [f"{r.feature_name} = {r.feature_value:,.1f}" if pd.notna(r.feature_value) else r.feature_name
                  for r in top.itertuples()] + ["all other features"]
        wf = go.Figure(go.Waterfall(
            orientation="h",
            y=["model average (base)"] + labels + ["this forecast"],
            x=[base] + list(top.value) + [other] + [0],
            measure=["absolute"] + ["relative"] * (len(labels)) + ["total"],
            decreasing=dict(marker_color="#2e9e6a"), increasing=dict(marker_color="#d0453b"),
            totals=dict(marker_color="#2f6fdf")))
        wf.update_layout(height=480, title="SHAP waterfall (red pushes the forecast up, green down)", margin=dict(t=40))
        wf.update_yaxes(autorange="reversed")
        st.plotly_chart(wf, width="stretch")
        st.caption(f"Starts from the model's average output ({base:.2f}) on its internal log scale; "
                   "bars add up to this district-week's forecast.")
    else:
        st.info("No local explanation stored for this district-week.")

    st.markdown("**Explanation stability across explanation folds (H2)**")
    ex = q("""SELECT m.experiment_id, m.fold_id, x.method, x.feature_name, x.value FROM explanations x
              JOIN model_runs m USING (run_id) WHERE x.method IN ('permutation','permutation_group','shap_global')""")
    rows = []
    for (e, meth), g in ex.groupby(["experiment_id", "method"]):
        imp = g.pivot(index="fold_id", columns="feature_name", values="value")
        rows.append({"model": MODEL_LABEL.get(e.replace("_test", ""), e), "method": meth, **stability(imp)})
    st.dataframe(pd.DataFrame(rows).round(3), hide_index=True, width="stretch")
    st.caption("Mean Spearman ρ / Kendall's W / top-5 Jaccard of feature rankings across folds — closer to 1 = more stable.")

# --------------------------------------------------------------------------- 6. data & limitations
with tabs[5]:
    st.subheader("Data sources (provenance register)")
    st.dataframe(q("SELECT source_id, title, publisher, access_date, coverage, format, licence, is_synthetic, limitations FROM data_sources"),
                 hide_index=True, width="stretch")
    st.subheader("Completeness of the target (reported cases)")
    comp = q("SELECT district_name, epi_year, ROUND(100.0*SUM(reported_cases IS NOT NULL)/COUNT(*),1) pct "
             "FROM v_weekly_panel WHERE week_start BETWEEN (SELECT MIN(week_start) FROM v_dengue_current) "
             "AND (SELECT MAX(week_start) FROM v_dengue_current) GROUP BY 1,2")
    st.plotly_chart(px.imshow(comp.pivot(index="district_name", columns="epi_year", values="pct"), text_auto=True,
                              color_continuous_scale="Blues", zmin=80, zmax=100, aspect="auto",
                              labels={"color": "% weeks present"}), width="stretch")
    st.subheader("Data-quality issues handled by the pipeline")
    st.dataframe(q("SELECT * FROM v_qa_summary"), hide_index=True, width="stretch")
    xc = q("SELECT district_name, week_start, ndcu_week, ndcu_cases, primary_cases, difference FROM v_ndcu_crosscheck ORDER BY week_start DESC, district_name")
    if len(xc):
        st.subheader("NDCU weekly reports — cross-check against the primary dataset")
        st.dataframe(xc, hide_index=True, width="stretch")
    v = CFG["validation"]
    st.subheader("Definitions & limitations")
    st.markdown(f"""
- **Target:** number of *reported* dengue cases in a reporting unit (RDHS area) in the next week ({WEEK_RULE}).
  Reported cases reflect surveillance and health-care seeking, not true infections.
- **Forecast origin:** information up to the end of the current week; assumes that week's cases are available (real reporting delays may be longer).
- **Validation:** rolling-origin, expanding window, refit every {v["refit_every_weeks"]} weeks; validation from {v["validation_start"]}
  (model choice), test from {v["test_start"]} (held out).
- **Weather:** NASA POWER gridded estimates at one point per unit — not station observations, and one point may not represent a whole RDHS area.
- **Limitations:** under-reporting and revisions; deaths, age, sex, hospital, vector and drainage data are not included;
  population denominators {"not yet loaded" if q("SELECT COUNT(*) n FROM population_records").n[0] == 0 else "may be uncertain"};
  performance in rare outbreak conditions may be poor; unit averages hide local variation.
- {WARNING} Any operational use would require independent validation and public-health governance.
""")
