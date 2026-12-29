"""Dashboard page: custom forecast. The user picks reporting units, model, feature set, training data
and a forecast period from what is available in the database, then runs the forecast.
All forecasting logic is in src/forecast/custom.py (also usable from the command line)."""

from __future__ import annotations

import json
from datetime import date

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.config import use_source
from src.db.connection import get_connection
from src.db.init_db import create_schema
from src.forecast import context as X
from src.forecast import custom as C

MODEL_LABEL = {"lightgbm": "LightGBM (gradient boosting)", "random_forest": "Random Forest", "sarimax": "SARIMAX",
               "persistence": "Previous-week baseline", "seasonal_naive": "Seasonal-naive baseline"}
MODEL_HELP = {"lightgbm": "Lowest error in the evaluation; explanations available.",
              "random_forest": "Tree ensemble; explanations available (slower).",
              "sarimax": "Statistical time-series model, fitted per reporting unit (slower with many units).",
              "persistence": "Next week = this week. Simple reference.",
              "seasonal_naive": "Next week = same week last year. Seasonal reference."}
SET_LABEL = {"cases_only": "Past cases only", "cases_rainfall": "Cases + rainfall",
             "cases_weather": "Cases + all weather", "full": "Full (cases, weather, season, geography)"}
COLOR = {"forecast": "#008a17", "actual": "#191919", "persistence": "#257de0", "seasonal_naive": "#f47230",
         "ndcu": "#6a4ce2", "band": "rgba(0,138,23,0.14)", "usual": "rgba(120,120,120,0.13)"}
PARAMS = {"admission_rate": ("Admission rate (0–1)", 0.0, 1.0, 0.05),
          "mean_length_of_stay_days": ("Mean stay (days)", 0.0, 30.0, 0.5),
          "hdu_share_of_admissions": ("HDU share (0–1)", 0.0, 1.0, 0.01),
          "fbc_tests_per_admission": ("FBCs per admission", 0.0, 50.0, 1.0),
          "ns1_tests_per_case": ("NS1 tests per case", 0.0, 5.0, 0.1)}
REFIT = {4: "Every 4 weeks (as in the evaluation)", 1: "Every week (slowest)", 13: "Every 13 weeks",
         0: "Once, at the start of the period (fastest)"}


def _d(x) -> date:
    return pd.Timestamp(x).date()


def custom_page(dataset: str, db) -> None:
    st.header("🔮 Custom forecast")
    st.markdown("Choose reporting units, a model and a period, then run the forecast. "
                "Weeks that have reported cases are **one-week-ahead backtests**: the model only sees data up to the "
                "week before, and its forecast is scored against what was reported. Weeks **after the data ends** "
                "are forecast step by step, feeding each forecast into the next week.")
    if not db.exists():
        st.info("No database for this dataset yet. Run `make real` first.")
        return
    with use_source(dataset) as cfg:
        conn = get_connection(db)
        create_schema(conn)                    # adds new tables/columns to older databases (additive only)
        try:
            opts = C.available_options(conn, cfg)
            _form(conn, cfg, opts, dataset)
            res = st.session_state.get(f"custom_result_{dataset}")
            if res is not None:
                _results(conn, res, opts)
            _saved_runs(conn, dataset)
        except ValueError as e:
            st.error(str(e))
        finally:
            conn.close()


# ----------------------------------------------------------------------------- selection
def _form(conn, cfg, opts: C.Options, dataset: str) -> None:
    units = opts.units[opts.units.in_study == 1]
    name = dict(zip(units.district_code, units.district_name))
    st.subheader("1 · What to forecast")
    c1, c2 = st.columns([1, 2])
    provinces = c1.multiselect("Province (optional filter)", sorted(units.province.unique()), key="cf_prov")
    pool = units[units.province.isin(provinces)] if provinces else units
    default = [u for u in st.session_state.get("cf_units_last", ["LK-11"]) if u in set(pool.district_code)] or \
        list(pool.district_code[:1])
    if c1.checkbox(f"All {len(pool)} units" + (" in the province filter" if provinces else ""), key="cf_all_units"):
        default = list(pool.district_code)
    sel = c2.multiselect("Reporting units", list(pool.district_code), default=default, format_func=name.get,
                         key="cf_units_" + "_".join(sorted(provinces)) + ("_all" if len(default) == len(pool) > 1 else ""),
                         help="One chart per unit; metrics for each unit and for all selected units.")
    st.session_state["cf_units_last"] = sel

    c1, c2 = st.columns(2)
    model = c1.selectbox("Model", C.MODELS, format_func=MODEL_LABEL.get, key="cf_model",
                         help=" · ".join(f"{MODEL_LABEL[m]}: {h}" for m, h in MODEL_HELP.items()))
    c1.caption(MODEL_HELP[model] + ("" if model in opts.trained_models else
                                   " ⚠️ Not trained by `make real` yet, so no prediction interval."))
    is_base = model in C.BASELINES
    fsets = list(opts.feature_sets)
    fs = c2.selectbox("Input features", fsets, index=fsets.index(opts.main_set), format_func=lambda s: SET_LABEL.get(s, s),
                      disabled=is_base, key="cf_fs", help="Which inputs the model may use (same sets as the ablation study).")
    c2.caption("Not used by baseline models." if is_base else
               "Groups: " + ", ".join(g.replace("_", " ") for g in opts.feature_sets[fs]))

    st.subheader("2 · Forecast period")
    lo, hi, last = _d(opts.min_start), _d(opts.max_end), _d(opts.last_obs)
    i_last = opts.weeks.index(opts.last_obs)
    wk = lambda k: _d(opts.weeks[min(max(i_last + k, 0), len(opts.weeks) - 1)])      # noqa: E731
    presets = {"next3": ("Next 3 months (13 weeks after the data ends)", (wk(1), min(hi, wk(13)))),
               "next6": ("Next 6 months (26 weeks after the data ends)", (wk(1), min(hi, wk(26)))),
               "next12": ("Next 12 months", (wk(1), min(hi, wk(52)))),
               "check3": ("Last 6 months scored + next 3 months", (max(lo, wk(-25)), min(hi, wk(13)))),
               "custom": ("Choose dates", None)}
    preset = st.radio("Period", list(presets), format_func=lambda k: presets[k][0], horizontal=True, key="cf_preset",
                      help=f"Reported cases end on {opts.last_obs}; future weeks start the week after.")
    if preset == "custom":
        period = st.date_input("From – to (any dates; snapped to reporting weeks)", value=presets["check3"][1],
                               min_value=lo, max_value=hi, key="cf_period",
                               help=f"Reported cases end on {opts.last_obs}. Forecasts are possible up to {opts.max_end}.")
    else:
        period = presets[preset][1]
    if not isinstance(period, (list, tuple)) or len(period) != 2:
        st.info("Choose both a start and an end date.")
        return
    start, end = C.snap_to_week(period[0], opts.weeks), C.snap_to_week(period[1], opts.weeks)
    n_back = sum(start <= w <= min(end, opts.last_obs) for w in opts.weeks)
    n_fut = sum(start <= w <= end and w > opts.last_obs for w in opts.weeks)
    st.caption(f"Reporting weeks **{start} → {end}**: {n_back} week(s) scored against reported cases"
               + (f", {n_fut} week(s) after the data ends (step-by-step)" if n_fut else "") + ".")

    with st.expander("Advanced: training data, refitting and uncertainty"):
        a1, a2, a3 = st.columns(3)
        tr_start = a1.date_input("Training data from", value=_d(opts.first_obs), min_value=_d(opts.first_obs),
                                 max_value=_d(start), key="cf_train_start",
                                 help="Earliest week used to train. Default = all history.")
        win = a2.selectbox("Training window", [None, 3, 5, 8], key="cf_window",
                           format_func=lambda w: "Expanding (all data up to each forecast)" if w is None
                           else f"Sliding: last {w} years")
        refit = a3.selectbox("Refit the model", list(REFIT), format_func=REFIT.get, key="cf_refit",
                             disabled=is_base)
        level = a1.select_slider("Prediction interval", [0.5, 0.8, 0.9, 0.95], value=0.8, key="cf_level",
                                 format_func=lambda v: f"{int(v * 100)}%")
    wx = _weather_controls(conn, opts, end, n_fut, is_base, fs)
    tr = C.snap_to_week(tr_start, opts.weeks)
    spec = C.CustomSpec(units=sel, model=model, feature_set=fs, start=start, end=end,
                        train_start=None if tr <= opts.first_obs else tr, window_years=win,
                        refit_every=0 if is_base else refit, interval_level=level, **wx["spec"])
    errs = C.validate(spec, opts) + wx["errors"]
    for e in errs:
        st.error(e)
    fits = C.estimate_fits(spec, opts)
    if fits > 40:
        st.warning(f"This needs about {fits} model fits and may take several minutes. "
                   "Fewer units, a shorter period or less frequent refitting will be faster.")
    elif fits:
        st.caption(f"About {fits} model fit(s).")
    if st.button("▶️ Run forecast", type="primary", disabled=bool(errs), key="cf_run"):
        bar = st.progress(0.0, text="Starting…")
        try:
            res = C.run_custom_forecast(conn, spec, cfg, progress=lambda f, m: bar.progress(min(f, 1.0), text=m),
                                        outlook=wx["outlook"])
        except Exception as e:                                       # noqa: BLE001 - show, don't crash the page
            bar.empty()
            st.error(f"The forecast could not be produced: {e}")
            return
        bar.empty()
        st.session_state[f"custom_result_{dataset}"] = res


def _weather_controls(conn, opts: C.Options, end: str, n_fut: int, is_base: bool, fs: str) -> dict:
    """Weather for weeks after the weather data ends: normal, an adjusted scenario, or an uploaded outlook."""
    out = {"spec": {}, "errors": [], "outlook": None}
    last_wx = opts.last_weather or opts.last_obs
    if end <= last_wx:
        return out
    st.markdown("**Weather for future weeks**")
    uses_wx = not is_base and any(g in opts.feature_sets[fs] for g in ("rainfall", "temperature", "humidity"))
    if not uses_wx:
        st.caption("The chosen model / input features do not use weather, so a weather scenario has no effect.")
        return out
    mode = st.radio("Weather after " + last_wx, ["normal", "adjust", "outlook"], horizontal=True, key="cf_wx_mode",
                    format_func={"normal": "Normal for the time of year", "adjust": "What-if scenario",
                                 "outlook": "Upload a weather outlook"}.get,
                    help="Observed weather is never changed; only weeks without weather data are affected.")
    out["spec"]["weather_mode"] = mode
    if mode == "adjust":
        c1, c2, c3 = st.columns(3)
        out["spec"]["rain_pct"] = float(c1.slider("Rainfall change (%)", -80, 200, 0, 10, key="cf_rain"))
        out["spec"]["temp_delta"] = float(c2.slider("Temperature change (°C)", -3.0, 3.0, 0.0, 0.5, key="cf_temp"))
        out["spec"]["rh_delta"] = float(c3.slider("Humidity change (points)", -20, 20, 0, 5, key="cf_rh"))
        st.caption("Example: a wetter-than-usual monsoon = rainfall +30 to +50%. Effects are what the model learned "
                   "from past weather–case associations, not a causal simulation.")
    elif mode == "outlook":
        f = st.file_uploader("Weather outlook CSV", type="csv", key="cf_outlook",
                             help="Columns: reporting_unit, week_start (weekly, rain_mm = weekly total) or date "
                                  "(daily); any of rain_mm, rainy_days, tmean_c, tmax_c, tmin_c, rh_pct. "
                                  "E.g. a Department of Meteorology or NASA POWER forecast.")
        if f is None:
            out["errors"].append("Upload a weather outlook file, or choose another weather option.")
        else:
            try:
                out["outlook"] = C.parse_outlook(pd.read_csv(f), conn, opts.weeks)
                st.caption(f"Outlook: {len(out['outlook'])} unit-weeks, "
                           f"{out['outlook'].week_start.min()} → {out['outlook'].week_start.max()}.")
            except Exception as e:                                   # noqa: BLE001
                out["errors"].append(f"Outlook file: {e}")
    if mode != "normal":
        out["spec"]["compare_normal"] = st.checkbox("Also show the normal-weather forecast for comparison", True,
                                                    key="cf_wx_compare")
    return out


# ----------------------------------------------------------------------------- results
def _results(conn, res: C.CustomResult, opts: C.Options) -> None:
    s, p = res.spec, res.predictions
    st.divider()
    st.subheader("3 · Results")
    st.caption(f"{MODEL_LABEL[s.model]}"
               + ("" if s.model in C.BASELINES else f" · {SET_LABEL.get(s.feature_set, s.feature_set)}")
               + f" · {len(s.units)} unit(s) · {s.start} → {s.end} · {res.n_fits} fit(s) in {res.seconds:.0f} s"
               + (f" · saved run `{res.run_id[:8]}`" if res.run_id else ""))
    m = res.metrics
    if len(m):
        a = m.iloc[0]
        k = st.columns(5)
        k[0].metric("MAE (cases/week)", f"{a.MAE:,.1f}", help="Mean absolute error over the scored weeks.")
        k[1].metric("RMSE", f"{a.RMSE:,.1f}")
        k[2].metric("vs previous-week baseline", f"{a['skill vs previous-week %']:+.0f}%",
                    help="Reduction in MAE compared with 'next week = this week'. Positive = better.")
        k[3].metric("vs seasonal-naive baseline", f"{a['skill vs seasonal-naive %']:+.0f}%")
        k[4].metric(f"{int(s.interval_level * 100)}% interval coverage",
                    "—" if pd.isna(a["interval coverage"]) else f"{a['interval coverage']:.0%}",
                    help="Share of scored weeks whose reported cases fell inside the interval.")
    else:
        st.info("The whole period is after the last observed week, so there is nothing to score yet.")

    units = list(dict.fromkeys(p.district_code))
    names = dict(zip(p.district_code, p.district_name))
    tabs = st.tabs(["📈 Forecast", "🗺️ District-wise", "🕰️ Past history", "👥 Age & gender", "🏥 Hospitals & demand",
                    "🔍 Explanation", "📋 Table"])
    with tabs[0]:
        u = st.selectbox("Show reporting unit", units, format_func=names.get, key="cf_show_unit") \
            if len(units) > 1 else units[0]
        c1, c2, c3, c4 = st.columns(4)
        show_base = c1.checkbox("Baselines", value=True, key="cf_show_base")
        show_usual = c2.checkbox("Usual range (past years)", value=True, key="cf_show_usual",
                                 help="10th–90th percentile of reported cases in the same week of earlier years.")
        show_ndcu = c3.checkbox("NDCU report values", value=False, key="cf_show_ndcu",
                                disabled=p.ndcu_cases.isna().all(), help="Different reporting system; reference only.")
        show_hist = c4.checkbox("26 weeks before", value=True, key="cf_show_hist")
        st.plotly_chart(_chart(conn, p[p.district_code == u], s, opts, show_base, show_ndcu, show_hist, show_usual),
                        width="stretch")
        if len(m):
            st.markdown("**Accuracy on the scored weeks**")
            st.dataframe(m.round(2), hide_index=True, width="stretch")
        for n in res.notes:
            st.caption("ℹ️ " + n)
    with tabs[1]:
        _district_tab(p, s, names)
    with tabs[2]:
        _history_tab(conn, p, s, units, names)
    with tabs[3]:
        _demography_tab(conn, p, units, names)
    with tabs[4]:
        _hospital_tab(conn, p, units, names)
    with tabs[5]:
        if len(res.importance):
            _explain(res, u, names)
        else:
            st.info("Explanations are available for LightGBM and Random Forest.")
    with tabs[6]:
        tab = p.rename(columns={"district_name": "unit", "target_week": "week (start)", "y_pred": "forecast",
                                "y_lower": "low", "y_upper": "high", "y_true": "reported",
                                "persistence": "previous-week", "seasonal_naive": "seasonal-naive", "ndcu_cases": "NDCU",
                                "y_pred_normal": "forecast (normal weather)", "hist_p90": "usual high (p90)",
                                "above_usual": "above usual", "weather_source": "weather"})
        cols = ["unit", "week (start)", "kind", "horizon", "forecast", "low", "high", "reported", "previous-week",
                "seasonal-naive", "usual high (p90)", "above usual", "weather", "forecast (normal weather)", "NDCU"]
        st.dataframe(tab[cols].round(1), hide_index=True, width="stretch", height=360)
    st.download_button("⬇️ Download forecasts (CSV)", p.to_csv(index=False).encode(),
                       file_name=f"custom_forecast_{s.model}_{s.start}_{s.end}.csv", mime="text/csv", key="cf_dl")

    if not res.run_id:
        c1, c2 = st.columns([3, 1])
        label = c1.text_input("Name this run (optional)", key="cf_label", placeholder="e.g. Colombo outlook Jan 2026")
        if c2.button("💾 Save run", key="cf_save"):
            rid = C.save_result(conn, res, label or None)
            st.success(f"Saved as `{rid[:8]}`.")


def _chart(conn, g: pd.DataFrame, s: C.CustomSpec, opts: C.Options, base: bool, ndcu: bool, hist: bool,
           usual: bool = True) -> go.Figure:
    from plotly.subplots import make_subplots
    g = g.sort_values("target_week")
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.74, 0.26], vertical_spacing=0.06,
                        subplot_titles=(None, "Rainfall used (mm/week)"))
    if usual and g.hist_p90.notna().any():
        fig.add_scatter(x=list(g.target_week) + list(g.target_week[::-1]), y=list(g.hist_p90) + list(g.hist_p10[::-1]),
                        fill="toself", fillcolor=COLOR["usual"], line=dict(width=0), hoverinfo="skip",
                        name="Usual range (p10–p90, earlier years)", row=1, col=1)
    if g.y_lower.notna().any():
        fig.add_scatter(x=list(g.target_week) + list(g.target_week[::-1]), y=list(g.y_upper) + list(g.y_lower[::-1]),
                        fill="toself", fillcolor=COLOR["band"], line=dict(width=0), hoverinfo="skip",
                        name=f"{int(s.interval_level * 100)}% interval", row=1, col=1)
    if hist:
        h0 = (pd.Timestamp(s.start) - pd.Timedelta(weeks=26)).strftime("%Y-%m-%d")
        a = pd.read_sql("""SELECT week_start, reported_cases FROM v_dengue_current WHERE district_code=?
                           AND week_start BETWEEN ? AND ? ORDER BY week_start""", conn,
                        params=(g.district_code.iloc[0], h0, min(s.end, opts.last_obs)))
    else:
        a = g.rename(columns={"target_week": "week_start", "y_true": "reported_cases"})
    fig.add_scatter(x=a.week_start, y=a.reported_cases, name="Reported cases", mode="lines+markers",
                    line=dict(color=COLOR["actual"], width=2), marker=dict(size=4), row=1, col=1)
    if g.y_pred_normal.notna().any():
        fig.add_scatter(x=g.target_week, y=g.y_pred_normal, name="Forecast, normal weather", mode="lines",
                        line=dict(color=COLOR["forecast"], width=1.6, dash="dash"), row=1, col=1)
    fig.add_scatter(x=g.target_week, y=g.y_pred, name="Forecast" + (" (scenario)" if g.y_pred_normal.notna().any() else ""),
                    mode="lines+markers", line=dict(color=COLOR["forecast"], width=2.4), marker=dict(size=6),
                    customdata=g[["horizon", "kind"]], hovertemplate="%{y:.1f} (%{customdata[1]}, h=%{customdata[0]})",
                    row=1, col=1)
    if base:
        fig.add_scatter(x=g.target_week, y=g.persistence, name="Previous-week baseline",
                        line=dict(color=COLOR["persistence"], width=1.4, dash="dot"), row=1, col=1)
        fig.add_scatter(x=g.target_week, y=g.seasonal_naive, name="Seasonal-naive baseline",
                        line=dict(color=COLOR["seasonal_naive"], width=1.4, dash="dot"), row=1, col=1)
    if ndcu and g.ndcu_cases.notna().any():
        fig.add_scatter(x=g.target_week, y=g.ndcu_cases, name="NDCU weekly report", mode="markers",
                        marker=dict(color=COLOR["ndcu"], size=9, symbol="diamond"), row=1, col=1)
    wcol = g.weather_source.map({"observed": "#257de0", "climatology": "#9ec5f0", "scenario": "#f2a600",
                                 "outlook": "#6a4ce2"}).fillna("#bbbbbb")
    fig.add_bar(x=g.target_week, y=g.rain_mm, marker_color=wcol, name="Rainfall", showlegend=False,
                customdata=g.weather_source, hovertemplate="%{y:.0f} mm (%{customdata})", row=2, col=1)
    if opts.ndcu_from and a.week_start.min() <= opts.ndcu_from <= max(s.end, opts.last_obs) if len(a) else False:
        fig.add_vline(x=opts.ndcu_from, line_dash="dot", line_color="#6a4ce2", row=1, col=1)
        fig.add_annotation(x=opts.ndcu_from, y=0.93, yref="paper", text="NDCU reports from here", showarrow=False,
                           xanchor="left", font=dict(color="#6a4ce2", size=11))
    if s.end > opts.last_obs:
        for r in (1, 2):
            fig.add_vline(x=opts.last_obs, line_dash="dash", line_color="#888", row=r, col=1)
        fig.add_annotation(x=opts.last_obs, y=1, yref="paper", text="data ends", showarrow=False,
                           xanchor="left", font=dict(color="#666", size=11))
    fig.update_layout(height=560, hovermode="x unified", margin=dict(t=40),
                      title=f"{g.district_name.iloc[0]} — weekly reported cases and forecasts",
                      legend=dict(orientation="h", y=-0.12))
    fig.update_yaxes(title_text="cases per week", row=1, col=1)
    fig.update_yaxes(title_text="mm", row=2, col=1)
    return fig


def _sentinel_section(conn, p: pd.DataFrame, units: list[str], names: dict) -> None:
    """Sentinel hospitals: weekly average midnight total of dengue patients (NDCU Table 3) and its forecast."""
    hist = X.sentinel_history(conn, units)
    rat = X.sentinel_ratios(hist)
    if rat.empty:
        st.info("None of the selected units has a sentinel hospital in the NDCU reports.")
        return
    fc = X.sentinel_forecast(p, rat)
    fut = fc[fc.kind == "future"] if (fc.kind == "future").any() else fc
    summ = fut.groupby("hospital_id", as_index=False).agg(forecast_mean=("beds", "mean"), forecast_peak=("beds", "max"),
                                                          peak_high=("beds_high", "max"))
    tab = rat.merge(summ, on="hospital_id").sort_values("forecast_mean", ascending=False)
    tab["unit"] = tab.district_code.map(names)
    st.caption(f"Dengue patients in sentinel hospital beds (average midnight total), from NDCU Weekly Dengue Update "
               f"Table 3 ({hist.week_start.min()} → {hist.week_start.max()}). Expected beds = the unit's forecast cases × "
               f"the hospital's beds per weekly case over its listed weeks in the last {X.SENTINEL_WEEKS} weeks.")
    k = st.columns(3)
    tot = fut.groupby("target_week").beds.sum()
    k[0].metric("Sentinel hospitals in the selected units", f"{len(tab)}")
    last = hist.week_start.max()
    k[1].metric(f"Reported total, week {last} (beds)", f"{tab.loc[tab.latest_week == last, 'latest_total'].sum():,.0f}",
                help="Sum over the hospitals listed in the latest report week.")
    k[2].metric("Forecast peak (beds, all listed hospitals)", f"{tot.max():,.0f}" if len(tot) else "—",
                help=f"Week {tot.idxmax()}" if len(tot) else None)
    hid = st.selectbox("Hospital", list(tab.hospital_id), key="cf_hosp",
                       format_func=lambda h: f"{tab.set_index('hospital_id').at[h, 'hospital_name']} "
                                             f"({tab.set_index('hospital_id').at[h, 'unit']})")
    hh, ff = hist[hist.hospital_id == hid], fc[fc.hospital_id == hid].sort_values("target_week")
    f = go.Figure()
    f.add_scatter(x=list(ff.target_week) + list(ff.target_week[::-1]), y=list(ff.beds_high) + list(ff.beds_low[::-1]),
                  fill="toself", fillcolor=COLOR["band"], line=dict(width=0), hoverinfo="skip", name="interval")
    f.add_scatter(x=hh.week_start, y=hh.avg_midnight_total, mode="markers+lines", name="Reported (NDCU Table 3)",
                  line=dict(color=COLOR["actual"], width=1.5), marker=dict(size=5), connectgaps=False)
    f.add_scatter(x=ff.target_week, y=ff.beds, mode="lines+markers", name="Expected", line=dict(color=COLOR["forecast"], width=2.4))
    f.update_layout(height=380, margin=dict(t=40), hovermode="x unified", yaxis_title="dengue patients in beds (midnight)",
                    title=tab.set_index("hospital_id").at[hid, "hospital_name"], legend=dict(orientation="h", y=-0.18))
    st.plotly_chart(f, width="stretch")
    st.dataframe(tab[["hospital_name", "hospital_type", "unit", "ratio", "weeks_listed", "latest_week", "latest_total",
                      "forecast_mean", "forecast_peak", "peak_high"]]
                 .rename(columns={"ratio": "beds per weekly case", "forecast_mean": "expected beds (mean)",
                                  "forecast_peak": "expected peak", "peak_high": "peak (high end)"}).round(2),
                 hide_index=True, width="stretch")
    st.download_button("⬇️ Download hospital forecasts (CSV)", fc.to_csv(index=False).encode(),
                       file_name="custom_forecast_sentinel_hospitals.csv", mime="text/csv", key="cf_dl_hosp")
    st.caption("Limitations: Table 3 lists only the sentinel hospitals with the highest totals each week, so a hospital "
               "missing from a week is unknown (not zero) and its ratio is based on its higher weeks. National hospitals "
               "(NHSL, NIID, LRH) admit patients from many units but are linked to Colombo. Planning estimate only.")


def _district_tab(p: pd.DataFrame, s: C.CustomSpec, names: dict) -> None:
    """Totals, peaks and weeks above the usual range for every selected unit."""
    g = p.groupby(["district_code", "district_name"], as_index=False).agg(
        forecast_total=("y_pred", "sum"), low_total=("y_lower", "sum"), high_total=("y_upper", "sum"),
        **{"reported (scored weeks only)": ("y_true", lambda x: x.sum(min_count=1))},
        usual_median_total=("hist_median", "sum"),
        weeks_above_usual=("above_usual", "sum"), weeks=("y_pred", "size"))
    peak = p.loc[p.groupby("district_code").y_pred.idxmax(), ["district_code", "target_week", "y_pred"]]
    g = g.merge(peak.rename(columns={"target_week": "peak_week", "y_pred": "peak_forecast"}), on="district_code")
    g["vs usual %"] = 100 * (g.forecast_total / g.usual_median_total.replace(0, np.nan) - 1)
    g = g.sort_values("forecast_total", ascending=False)
    fig = go.Figure(go.Bar(x=g.forecast_total, y=g.district_name, orientation="h", marker_color="#008a17",
                           error_x=dict(type="data", symmetric=False, array=g.high_total - g.forecast_total,
                                        arrayminus=g.forecast_total - g.low_total, color="#555"),
                           name="Forecast total"))
    fig.add_scatter(x=g.usual_median_total, y=g.district_name, mode="markers", name="Usual (median of earlier years)",
                    marker=dict(color="#191919", symbol="line-ns-open", size=16, line=dict(width=2)))
    fig.update_layout(height=max(260, 34 * len(g) + 90), margin=dict(t=30), yaxis=dict(autorange="reversed"),
                      xaxis_title=f"forecast cases, {s.start} → {s.end}", legend=dict(orientation="h", y=-0.2),
                      title="Total forecast per reporting unit (bars: interval sum, approximate)")
    st.plotly_chart(fig, width="stretch")
    st.dataframe(g.drop(columns=["district_code"]).rename(columns={"district_name": "unit"}).round(1),
                 hide_index=True, width="stretch")
    st.caption("'Weeks above usual' = forecast above the 90th percentile of the same week in earlier years. "
               "Interval totals add weekly bounds, which overstates the width of a total.")


def _history_tab(conn, p: pd.DataFrame, s: C.CustomSpec, units: list[str], names: dict) -> None:
    """Past reported cases: yearly totals, and the chosen weeks in every earlier year."""
    q = ",".join("?" * len(units))
    a = pd.read_sql(f"""SELECT district_code, week_start, reported_cases FROM v_dengue_current
                        WHERE district_code IN ({q}) AND reported_cases IS NOT NULL""", conn, params=tuple(units))
    if a.empty:
        st.info("No reported cases for these units.")
        return
    mid = pd.to_datetime(a.week_start) + pd.Timedelta(days=3)
    a["year"], a["woy"] = mid.dt.year, ((mid.dt.dayofyear - 1) // 7).clip(upper=51) + 1
    u = st.selectbox("Reporting unit", units, format_func=names.get, key="cf_hist_unit") if len(units) > 1 else units[0]
    h = a[a.district_code == u]
    c1, c2 = st.columns(2)
    with c1:
        y = h.groupby("year", as_index=False).reported_cases.agg(["sum", "count"]).reset_index()
        y = y[y["count"] >= 40]                               # complete-enough years only
        f = go.Figure(go.Bar(x=y.year, y=y["sum"], marker_color="#257de0"))
        f.update_layout(height=340, margin=dict(t=30), title=f"{names[u]} — reported cases per year",
                        yaxis_title="cases", xaxis=dict(dtick=1))
        st.plotly_chart(f, width="stretch")
    with c2:
        tmid = pd.to_datetime(p.target_week[p.district_code == u]) + pd.Timedelta(days=3)
        wk = sorted(set(((tmid.dt.dayofyear - 1) // 7).clip(upper=51) + 1))
        sea = h.pivot_table(index="woy", columns="year", values="reported_cases")
        f = go.Figure()
        yrs = list(sea.columns)
        for yr in yrs:
            last = yr == yrs[-1]
            f.add_scatter(x=sea.index, y=sea[yr], mode="lines", name=str(yr),
                          line=dict(width=2.4 if last else 1, color="#ec4647" if last else "rgba(37,125,224,0.30)"),
                          showlegend=last or yr == yrs[0])
        if wk:
            f.add_vrect(x0=min(wk) - 0.5, x1=max(wk) + 0.5, fillcolor="#f2a600", opacity=0.12, line_width=0)
        f.update_layout(height=340, margin=dict(t=30), title="Every year by week of year (shaded: chosen period)",
                        xaxis_title="week of year", yaxis_title="cases per week", showlegend=False)
        st.plotly_chart(f, width="stretch")
    same = h[h.woy.isin(wk)].groupby("year", as_index=False).reported_cases.sum() if wk else pd.DataFrame()
    if len(same):
        fc = p[p.district_code == u]
        st.markdown(f"**Same weeks of year in earlier years** (weeks {min(wk)}–{max(wk)}) vs this forecast: "
                    f"{fc.y_pred.sum():,.0f} cases")
        st.dataframe(same.rename(columns={"reported_cases": "reported cases in these weeks"}).sort_values(
            "year", ascending=False).T, width="stretch")
    st.caption("History of reported cases (all ages, both sexes) from the primary weekly RDHS data. "
               "Individual patient records are not part of this dataset.")


def _not_available(what: str, folder: str, template: str) -> None:
    st.info(f"**{what} is not available in the current data.** The weekly RDHS dataset has total cases only. "
            f"To enable this view, fill `01_raw_sources/{folder}/{template}` with official figures (see the README "
            f"in that folder), save it without 'TEMPLATE' in the name, and run `make real`.")


def _demography_tab(conn, p: pd.DataFrame, units: list[str], names: dict) -> None:
    av = X.availability(conn)
    for dim, title in (("age_group", "Age group"), ("sex", "Gender (sex)")):
        st.markdown(f"#### {title}")
        if not av[dim]:
            _not_available(f"Dengue cases by {title.lower()}", "demographics", "dengue_cases_by_age_sex_TEMPLATE.csv")
            continue
        sh = X.breakdown_shares(conn, dim, units)
        if sh.empty:
            st.info("No figures for these units (and no national figures).")
            continue
        ap_ = X.apportion(p, sh, "category")
        fut_only = st.toggle("Future weeks only", value=(p.kind == "future").any(), key=f"cf_{dim}_future",
                             disabled=not (p.kind == "future").any())
        tot = ap_[ap_.kind == "future"] if fut_only else ap_
        tot = tot.groupby("category", as_index=False)[["y_pred", "y_lower", "y_upper"]].sum()
        import re
        cats = sorted(dict.fromkeys(sh.category), key=lambda c: (int(m.group()) if (m := re.search(r"\d+", c)) else 999, c))
        c1, c2 = st.columns([2, 3])
        with c1:
            f = go.Figure(go.Bar(x=tot.y_pred, y=tot.category, orientation="h", marker_color="#6a4ce2"))
            f.update_layout(height=60 + 34 * len(tot), margin=dict(t=10), yaxis=dict(categoryorder="array",
                            categoryarray=cats[::-1]), xaxis_title="forecast cases in the period (all units)")
            st.plotly_chart(f, width="stretch")
        with c2:
            st.dataframe(sh.assign(unit=sh.district_code.map(names), share=(sh.share * 100).round(1))
                         .pivot_table(index="unit", columns="category", values="share")[cats].round(1),
                         width="stretch")
            b = sh.drop_duplicates("district_code")
            if set(b.basis) == {"national"}:
                st.caption(f"Shares (%) from national figures {', '.join(sorted(set(b.years)))}, the same for every "
                           "unit (no unit-level figures loaded).")
            else:
                st.caption("Shares (%) from " + "; ".join(f"{names[r.district_code]}: {r.basis} figures {r.years}"
                                                          for r in b.itertuples()) + ".")
            src = conn.execute("""SELECT DISTINCT d.title FROM data_sources d JOIN case_breakdown b USING (source_id)
                                  WHERE b.dimension=?""", (dim,)).fetchall()
            st.caption("Source file: " + ", ".join(r[0].split(": ", 1)[-1] for r in src)
                       + " — full citations in its `source` column and in 01_raw_sources/demographics/README.md.")
    st.caption("These are apportioned estimates: the forecast is split with the shares observed in the official "
               "figures. The model does not forecast age or sex separately.")


def _hospital_tab(conn, p: pd.DataFrame, units: list[str], names: dict) -> None:
    av = X.availability(conn)
    st.markdown("#### Expected hospital demand")
    stored = X.stored_ratios(conn, units)
    with st.expander("Planning ratios", expanded=not av["assumptions"] and not av["hospital"]):
        st.caption("Stored ratios come from `01_raw_sources/hospital/` files. Values typed here fill only what is "
                   "missing and are labelled as user assumptions. There are no default values: enter figures from an "
                   "official source or an agreed planning assumption.")
        cols = st.columns(len(PARAMS))
        user = {}
        for c, (k, (lab, lo, hi, step)) in zip(cols, PARAMS.items()):
            have = all(stored.get(k, u) for u in units)
            v = c.number_input(lab, min_value=lo, max_value=hi, value=None, step=step, key=f"cf_ratio_{k}",
                               disabled=have, placeholder="stored" if have else "not set",
                               help="Stored value used." if have else None)
            user[k] = v
    ratios = X.with_user_values(stored, user, units)
    d, missing = X.hospital_demand(p, ratios)
    if "admission_rate" in missing:
        st.info("Enter an **admission rate** (share of reported cases admitted) to estimate admissions and beds, or "
                "load hospital admissions / assumptions files.")
    else:
        u = st.selectbox("Reporting unit", ["_all"] + units, format_func=lambda x: "All selected units" if x == "_all"
                         else names[x], key="cf_dem_unit")
        g = d if u == "_all" else d[d.district_code == u]
        g = g.groupby("target_week", as_index=False).sum(numeric_only=True)
        metrics = [m for m in ("admissions", "occupied_beds", "hdu_beds", "fbc_tests", "ns1_tests") if g[m].notna().any()]
        lab = {"admissions": "Admissions per week", "occupied_beds": "Occupied beds (average)",
               "hdu_beds": "HDU beds (average)", "fbc_tests": "Full blood counts per week",
               "ns1_tests": "NS1 tests per week"}
        k = st.columns(len(metrics))
        for c, m_ in zip(k, metrics):
            c.metric(lab[m_] + " — peak", f"{g[m_].max():,.0f}", help=f"Interval at the peak week: "
                     f"{g.loc[g[m_].idxmax(), m_ + '_low']:,.0f}–{g.loc[g[m_].idxmax(), m_ + '_high']:,.0f}")
        from plotly.subplots import make_subplots
        f = make_subplots(rows=len(metrics), cols=1, shared_xaxes=True, vertical_spacing=0.07,
                          subplot_titles=[lab[m_] for m_ in metrics])
        for r, m_ in enumerate(metrics, start=1):
            f.add_scatter(x=list(g.target_week) + list(g.target_week[::-1]),
                          y=list(g[m_ + "_high"]) + list(g[m_ + "_low"][::-1]), fill="toself",
                          fillcolor="rgba(0,138,23,0.14)", line=dict(width=0), hoverinfo="skip", showlegend=False,
                          row=r, col=1)
            f.add_scatter(x=g.target_week, y=g[m_], mode="lines+markers", line=dict(color="#008a17", width=2),
                          showlegend=False, name=lab[m_], row=r, col=1)
        f.update_layout(height=200 * len(metrics) + 40, margin=dict(t=40))
        st.plotly_chart(f, width="stretch")
        st.dataframe(X.ratio_table(ratios, names), hide_index=True, width="stretch")
        st.download_button("⬇️ Download hospital demand (CSV)", d.to_csv(index=False).encode(),
                           file_name="custom_forecast_hospital_demand.csv", mime="text/csv", key="cf_dl_dem")
        st.caption("Beds ≈ weekly admissions × mean stay ÷ 7 (steady state). Planning estimates derived from "
                   "forecast reported cases; not clinical guidance.")

    st.markdown("#### Hospital-wise")
    if av["sentinel"]:
        _sentinel_section(conn, p, units, names)
    if not av["hospital"]:
        if not av["sentinel"]:
            _not_available("Hospital-level dengue data", "hospital", "dengue_admissions_by_hospital_TEMPLATE.csv")
        return
    st.markdown("##### Admissions by hospital (from the hospital admissions file)")
    hs = X.hospital_shares(conn, units)
    if hs.empty:
        st.info("The hospital file has no hospitals in the selected units.")
        return
    if "admission_rate" in missing:
        st.caption("Shares of admissions by hospital (enter an admission rate above to see expected admissions).")
        st.dataframe(hs.assign(unit=hs.district_code.map(names), share=(hs.share * 100).round(1))
                     [["unit", "hospital_name", "hospital_type", "share", "years"]], hide_index=True, width="stretch")
        return
    dd = d[["district_code", "target_week", "admissions", "admissions_low", "admissions_high"]].merge(hs, on="district_code")
    for c in ("admissions", "admissions_low", "admissions_high"):
        dd[c] = dd[c] * dd.share
    tot = dd.groupby(["district_code", "hospital_name", "hospital_type", "years"], as_index=False, dropna=False).agg(
        share=("share", "first"), admissions=("admissions", "sum"), peak_week_admissions=("admissions", "max"))
    tot["unit"] = tot.district_code.map(names)
    st.dataframe(tot.assign(share=(tot.share * 100).round(1))[["unit", "hospital_name", "hospital_type", "share",
                 "admissions", "peak_week_admissions", "years"]].sort_values(["unit", "admissions"], ascending=[True, False])
                 .round(1), hide_index=True, width="stretch")
    st.caption("Expected admissions split by each hospital's share of the unit's dengue admissions in the hospital "
               "file. Hospitals not in the file are not shown.")


def _explain(res: C.CustomResult, u: str, names: dict) -> None:
    st.markdown("**What drives these forecasts** (SHAP contributions; association, not cause)")
    c1, c2 = st.columns(2)
    imp = res.importance
    with c1:
        grouped = st.toggle("Group features", value=True, key="cf_grouped")
        d = (imp.groupby("group", as_index=False).mean_abs_shap.sum().rename(columns={"group": "feature"})
             if grouped else imp.head(15)).sort_values("mean_abs_shap")
        f = go.Figure(go.Bar(x=d.mean_abs_shap, y=d.feature, orientation="h", marker_color="#257de0"))
        f.update_layout(height=380, margin=dict(t=10), xaxis_title="mean |SHAP| (model log scale)")
        st.plotly_chart(f, width="stretch")
    loc = res.local_shap
    with c2:
        if loc.empty:
            st.caption("Per-week contributions are not stored for saved runs; re-run to see them.")
            return
        weeks = sorted(loc[loc.district_code == u].target_week.unique())
        if not weeks:
            return
        wk = st.select_slider(f"Week to explain — {names[u]}", weeks, value=weeks[-1], key="cf_explain_week")
        l = loc[(loc.district_code == u) & (loc.target_week == wk)]
        base = l.loc[l.feature == "_base_value", "value"].iloc[0]
        l = l[l.feature != "_base_value"].assign(a=lambda x: x.value.abs()).nlargest(10, "a")
        other = loc[(loc.district_code == u) & (loc.target_week == wk) & (loc.feature != "_base_value")].value.sum() - l.value.sum()
        labels = [f"{r.feature} = {r.feature_value:,.1f}" if pd.notna(r.feature_value) else r.feature for r in l.itertuples()]
        wf = go.Figure(go.Waterfall(orientation="h", y=["model average"] + labels + ["other features", "this forecast"],
                                    x=[base] + list(l.value) + [other, 0],
                                    measure=["absolute"] + ["relative"] * (len(labels) + 1) + ["total"],
                                    increasing=dict(marker_color="#ec4647"), decreasing=dict(marker_color="#257de0"),
                                    totals=dict(marker_color="#666666")))
        wf.update_yaxes(autorange="reversed")
        wf.update_layout(height=380, margin=dict(t=10), xaxis_title="contribution (model log scale)")
        st.plotly_chart(wf, width="stretch")
        st.caption("Red pushes the forecast up, blue down. For weeks after the data ends, case inputs are earlier forecasts.")


# ----------------------------------------------------------------------------- saved runs
def _saved_runs(conn, dataset: str) -> None:
    runs = C.list_runs(conn)
    if runs.empty:
        return
    st.divider()
    st.subheader("Saved runs")
    names = dict(conn.execute("SELECT district_code, district_name FROM districts").fetchall())
    runs["units"] = runs.units_json.map(lambda j: ", ".join(names.get(x, x) for x in json.loads(j)))
    runs["model"] = runs.model_name.map(MODEL_LABEL)
    st.dataframe(runs[["created_at", "label", "model", "feature_set", "units", "start_week", "end_week"]],
                 hide_index=True, width="stretch")
    c1, c2, c3 = st.columns([3, 1, 1])
    rid = c1.selectbox("Run", runs.run_id, key="cf_saved",
                       format_func=lambda r: (lambda x: f"{x.created_at} · {x.label or x.model} · {x.units}")(
                           runs.set_index("run_id").loc[r]))
    if c2.button("📂 Open", key="cf_open"):
        st.session_state[f"custom_result_{dataset}"] = C.load_result(conn, rid)
        st.rerun()
    if c3.button("🗑️ Delete", key="cf_delete"):
        C.delete_run(conn, rid)
        st.session_state.pop(f"custom_result_{dataset}", None)
        st.rerun()
