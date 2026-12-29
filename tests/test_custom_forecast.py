"""Custom forecast module (src/forecast/custom.py), on a copy of the trained MOCK database."""

from __future__ import annotations

import shutil

import numpy as np
import pandas as pd
import pytest

from src.config import load_config
from src.db.connection import get_connection
from src.forecast import custom as C

MOCK_DB = load_config("mock")["data"]["db_path"]


def _trained() -> bool:
    if not MOCK_DB.exists():
        return False
    with get_connection(MOCK_DB) as c:
        return c.execute("SELECT COUNT(*) FROM experiments").fetchone()[0] > 0


pytestmark = pytest.mark.skipif(not _trained(), reason="run `python -m src.cli --source mock all` first")


@pytest.fixture(scope="module")
def conn(tmp_path_factory):
    path = tmp_path_factory.mktemp("custom") / "mock.db"
    shutil.copy(MOCK_DB, path)
    c = get_connection(path)
    yield c
    c.close()


@pytest.fixture(scope="module")
def opts(conn):
    return C.available_options(conn)


def _weeks(opts, last_offset: int, n: int) -> tuple[str, str]:
    """Start/end target weeks relative to the last observed week."""
    i = opts.weeks.index(opts.last_obs)
    return opts.weeks[i + last_offset], opts.weeks[i + last_offset + n - 1]


# ------------------------------------------------------------------ options + validation
def test_options_come_from_the_data(opts):
    assert opts.min_start < opts.last_obs < opts.max_end
    assert set(opts.models) == {"lightgbm", "random_forest", "sarimax", "persistence", "seasonal_naive"}
    assert "full" in opts.feature_sets and opts.main_set == "full"
    i = opts.weeks.index(opts.last_obs)
    assert opts.weeks.index(opts.max_end) - i <= C.MAX_FUTURE_WEEKS


def test_snap_to_week(opts):
    w = opts.weeks[200]
    mid = (pd.Timestamp(w) + pd.Timedelta(days=4)).strftime("%Y-%m-%d")
    assert C.snap_to_week(mid, opts.weeks) == w
    assert C.snap_to_week(w, opts.weeks) == w


@pytest.mark.parametrize("change,message", [
    ({"units": []}, "at least one"),
    ({"units": ["LK-99"]}, "Not available"),
    ({"model": "xgboost"}, "Unknown model"),
    ({"swap": True}, "before the start"),
    ({"start": "first"}, "earliest"),
    ({"end": "beyond"}, "latest"),
    ({"window_years": 1}, "at least 2 years"),
])
def test_invalid_specs_are_rejected(opts, change, message):
    s, e = _weeks(opts, -10, 5)
    spec = C.CustomSpec(units=["LK-11"], start=s, end=e)
    if change.pop("swap", False):
        spec.start, spec.end = e, s
    if change.get("start") == "first":
        change["start"] = opts.weeks[0]
    if change.get("end") == "beyond":
        change["end"] = opts.weeks[-1]
    for k, v in change.items():
        setattr(spec, k, v)
    assert any(message in err for err in C.validate(spec, opts))


def test_training_rows_never_reach_past_the_origin(conn, opts):
    from src.features.build import load_model_matrix
    df = load_model_matrix(conn)
    origin = opts.weeks[opts.weeks.index(opts.last_obs) - 30]
    spec = C.CustomSpec(units=["LK-11"], window_years=3)
    tr = C._train_rows(df, origin, spec)
    assert tr.target_week.max() <= origin
    assert tr.origin_week.min() >= (pd.Timestamp(origin) - pd.Timedelta(weeks=156)).strftime("%Y-%m-%d")


# ------------------------------------------------------------------ backtest
@pytest.fixture(scope="module")
def backtest(conn, opts):
    s, e = _weeks(opts, -11, 12)
    return C.run_custom_forecast(conn, C.CustomSpec(units=["LK-11", "LK-41"], model="lightgbm", start=s, end=e))


def test_backtest_rows_are_one_week_ahead_and_scored(backtest):
    p = backtest.predictions
    assert len(p) == 2 * 12 and set(p.kind) == {"backtest"} and set(p.horizon) == {1}
    assert (pd.to_datetime(p.target_week) - pd.to_datetime(p.origin_week)).dt.days.eq(7).all()
    assert p.y_true.notna().all() and (p.y_pred >= 0).all()
    assert (p.y_lower <= p.y_pred).all() and (p.y_upper >= p.y_pred).all()


def test_backtest_refits_every_4_weeks(backtest):
    assert backtest.n_fits == 3
    assert backtest.predictions.refit_origin.nunique() == 3


def test_metrics_and_baselines(backtest):
    m = backtest.metrics.set_index("unit")
    assert {"All selected units", "Colombo", "Jaffna"} <= set(m.index)
    p = backtest.predictions
    assert m.loc["All selected units", "MAE"] == pytest.approx(np.abs(p.y_pred - p.y_true).mean())
    assert m.loc["All selected units", "MAE previous-week"] == pytest.approx(np.abs(p.persistence - p.y_true).mean())


def test_explanations_for_tree_models(backtest):
    imp = backtest.importance
    assert len(imp) and imp.mean_abs_shap.is_monotonic_decreasing
    loc = backtest.local_shap
    assert set(loc.district_code) == {"LK-11", "LK-41"}
    one = loc[(loc.district_code == "LK-11") & (loc.target_week == loc.target_week.max())]
    total = one.value.sum()                               # base + contributions = raw score (log of forecast)
    fc = backtest.predictions.query("district_code == 'LK-11'").sort_values("target_week").y_pred.iloc[-1]
    assert np.exp(total) == pytest.approx(fc, rel=1e-3)


# ------------------------------------------------------------------ future (recursive)
@pytest.fixture(scope="module")
def future(conn, opts):
    s, e = _weeks(opts, -3, 12)                           # 4 observed + 8 future weeks
    return C.run_custom_forecast(conn, C.CustomSpec(units=["LK-11"], model="lightgbm", start=s, end=e))


def test_future_part_is_recursive(future, opts):
    p = future.predictions.sort_values("target_week")
    f = p[p.kind == "future"]
    assert len(f) == 8 and list(f.horizon) == list(range(1, 9))
    assert (f.origin_week == opts.last_obs).sum() == 1 and f.y_true.isna().all()
    assert (f.target_week > opts.last_obs).all()
    assert any("recursive" in n for n in future.notes)


def test_future_intervals_widen_with_horizon(future):
    f = future.predictions.query("kind == 'future'").sort_values("horizon")
    rel = (f.y_upper - f.y_pred) / (f.y_pred + 1)
    assert rel.is_monotonic_increasing


def test_persistence_future_is_flat_last_observation(conn, opts):
    s, e = _weeks(opts, 1, 6)
    r = C.run_custom_forecast(conn, C.CustomSpec(units=["LK-21"], model="persistence", start=s, end=e))
    last = conn.execute("SELECT reported_cases FROM v_dengue_current WHERE district_code='LK-21' AND week_start=?",
                        (opts.last_obs,)).fetchone()[0]
    assert np.allclose(r.predictions.y_pred, last)
    assert r.n_fits == 0 and r.metrics.empty


def test_feature_set_limits_the_inputs(conn, opts):
    s, e = _weeks(opts, -3, 4)
    r = C.run_custom_forecast(conn, C.CustomSpec(units=["LK-11"], model="random_forest", feature_set="cases_only",
                                                 start=s, end=e, refit_every=0))
    assert set(r.importance.group) == {"case_history"}


def test_sarimax_backtest_and_future(conn, opts):
    s, e = _weeks(opts, -1, 4)
    r = C.run_custom_forecast(conn, C.CustomSpec(units=["LK-41"], model="sarimax", start=s, end=e, refit_every=0))
    p = r.predictions
    assert list(p.kind) == ["backtest", "backtest", "future", "future"] and np.isfinite(p.y_pred).all()


# ------------------------------------------------------------------ storage
def test_save_load_delete(conn, backtest):
    rid = C.save_result(conn, backtest, "test run")
    runs = C.list_runs(conn)
    assert rid in set(runs.run_id) and runs.set_index("run_id").loc[rid, "label"] == "test run"
    back = C.load_result(conn, rid)
    assert back.spec == backtest.spec and len(back.predictions) == len(backtest.predictions)
    assert back.metrics.MAE.iloc[0] == pytest.approx(backtest.metrics.MAE.iloc[0])
    C.delete_run(conn, rid)
    assert conn.execute("SELECT COUNT(*) FROM custom_predictions WHERE run_id=?", (rid,)).fetchone()[0] == 0


# ------------------------------------------------------------------ weather scenarios
@pytest.fixture(scope="module")
def wetter(conn, opts):
    s, e = _weeks(opts, -2, 10)
    return C.run_custom_forecast(conn, C.CustomSpec(units=["LK-11"], start=s, end=e, weather_mode="adjust",
                                                    rain_pct=60, temp_delta=1.0))


def test_scenario_changes_only_unknown_weather(wetter, future, opts):
    p = wetter.predictions
    obs = p[p.target_week <= (opts.last_weather or opts.last_obs)]
    assert set(obs.weather_source) == {"observed"} and obs.y_pred_normal.isna().all()
    unk = p[p.weather_source == "scenario"]
    assert len(unk) and unk.y_pred_normal.notna().all()
    assert (unk.y_pred - unk.y_pred_normal).abs().max() > 0            # the scenario has an effect
    assert any("rainfall +60%" in n for n in wetter.notes)


def test_normal_weather_has_no_comparison_column(future):
    assert future.predictions.y_pred_normal.isna().all()
    assert set(future.predictions.weather_source) <= {"observed", "climatology"}


def test_outlook_daily_values_are_aggregated_like_observed(conn, opts):
    w = opts.weeks[opts.weeks.index(opts.last_obs) + 2]
    days = pd.date_range(w, periods=7).strftime("%Y-%m-%d")
    raw = pd.DataFrame({"reporting_unit": "Colombo", "date": days, "rain_mm": [0, 2, 0, 10, 0, 0.5, 1.5],
                        "tmax_c": range(30, 37)})
    o = C.parse_outlook(raw, conn, opts.weeks)
    assert len(o) == 1 and o.district_code.iloc[0] == "LK-11" and o.week_start.iloc[0] == w
    assert o.rain_mm.iloc[0] == pytest.approx(14.0) and o.rainy_days.iloc[0] == 3 and o.tmax_c.iloc[0] == 36
    with pytest.raises(ValueError, match="Unknown reporting unit"):
        C.parse_outlook(raw.assign(reporting_unit="Atlantis"), conn, opts.weeks)


def test_outlook_run(conn, opts):
    s, e = _weeks(opts, -1, 6)
    fut = [w for w in opts.weeks if opts.last_obs < w <= e]
    o = pd.DataFrame({"district_code": "LK-11", "week_start": fut, "rain_mm": 400.0})
    r = C.run_custom_forecast(conn, C.CustomSpec(units=["LK-11"], start=s, end=e, weather_mode="outlook"), outlook=o)
    p = r.predictions.set_index("target_week")
    later = [w for w in fut if w > (opts.last_weather or opts.last_obs)]
    assert (p.loc[later, "weather_source"] == "outlook").all() and (p.loc[later, "rain_mm"] == 400).all()
    with pytest.raises(ValueError, match="outlook file"):
        C.run_custom_forecast(conn, C.CustomSpec(units=["LK-11"], start=s, end=e, weather_mode="outlook"))


# ------------------------------------------------------------------ past history (usual range)
def test_usual_range_uses_only_earlier_years(conn, backtest):
    p = backtest.predictions.iloc[0]
    yr = (pd.Timestamp(p.target_week) + pd.Timedelta(days=3)).year
    a = pd.read_sql("SELECT week_start, reported_cases FROM v_dengue_current WHERE district_code=?", conn,
                    params=(p.district_code,))
    mid = pd.to_datetime(a.week_start) + pd.Timedelta(days=3)
    woy = lambda d: min((d.dayofyear - 1) // 7, 51)                       # noqa: E731
    t = pd.Timestamp(p.target_week) + pd.Timedelta(days=3)
    v = a.reported_cases[(mid.dt.year < yr) & (mid.map(woy) == woy(t))]
    assert p.hist_years == len(v) and p.hist_p90 == pytest.approx(v.quantile(0.9))
    assert (backtest.predictions.above_usual == (backtest.predictions.y_pred > backtest.predictions.hist_p90)).all()


def test_saved_run_keeps_scenario_columns(conn, wetter):
    rid = C.save_result(conn, wetter)
    back = C.load_result(conn, rid).predictions
    assert back.y_pred_normal.notna().sum() == wetter.predictions.y_pred_normal.notna().sum()
    assert (back.weather_source == wetter.predictions.weather_source).all()
    C.delete_run(conn, rid)


# ------------------------------------------------------------------ context: age / sex / hospitals / demand
@pytest.fixture(scope="module")
def context(conn, tmp_path_factory):
    from src.ingest.context_csv import ingest_context_file
    d = tmp_path_factory.mktemp("ctx")
    pd.DataFrame([["Colombo", 2024, "sex", "F", 45], ["Colombo", 2024, "sex", "m", 55],
                  ["Sri Lanka", 2024, "age_group", "0-14", 250], ["Sri Lanka", 2024, "age_group", "15+", 750],
                  ["Atlantis", 2024, "sex", "Male", 1]],
                 columns=["reporting_unit", "year", "dimension", "category", "cases"]).assign(source="t").to_csv(d / "b.csv", index=False)
    pd.DataFrame([["NH", "NH", "Colombo", 2024, 300, 1], ["CSTH", "TH", "Colombo", 2024, 100, 0]],
                 columns=["hospital_name", "hospital_type", "reporting_unit", "year", "admissions", "deaths"]
                 ).assign(source="t").to_csv(d / "h.csv", index=False)
    pd.DataFrame([["mean_length_of_stay_days", "", 4.0, "days", "t"], ["admission_rate", "", 0.5, "", "t"],
                  ["hdu_share_of_admissions", "", "", "", ""], ["admission_rate", "", 2.0, "", "t"]],
                 columns=["parameter", "reporting_unit", "value", "unit", "source"]).to_csv(d / "a.csv", index=False)
    return [ingest_context_file(conn, d / f) for f in ("b.csv", "h.csv", "a.csv")]


def test_context_ingest_skips_bad_rows(context):
    b, h, a = context
    assert (b["rows_loaded"], b["rows_skipped"]) == (4, 1)               # unknown unit skipped
    assert h["rows_loaded"] == 2
    assert (a["rows_loaded"], a["rows_skipped"]) == (2, 1)               # blank row ignored, rate 2.0 rejected


def test_breakdown_shares_fall_back_to_national(conn, context):
    from src.forecast import context as X
    sx = X.breakdown_shares(conn, "sex", ["LK-11", "LK-41"])
    assert set(sx.district_code) == {"LK-11"} and sx.set_index("category").share.to_dict() == {"Female": 0.45, "Male": 0.55}
    ag = X.breakdown_shares(conn, "age_group", ["LK-11", "LK-41"])
    assert set(ag.basis) == {"national"} and ag.groupby("district_code").share.sum().round(6).eq(1).all()


def test_apportioned_totals_add_up(conn, context, backtest):
    from src.forecast import context as X
    ap = X.apportion(backtest.predictions, X.breakdown_shares(conn, "age_group", ["LK-11", "LK-41"]), "category")
    assert ap.y_pred.sum() == pytest.approx(backtest.predictions.y_pred.sum())


def test_hospital_demand(conn, context, backtest):
    from src.forecast import context as X
    units = ["LK-11", "LK-41"]
    r = X.stored_ratios(conn, units)
    assert r.get("admission_rate", "LK-11")[1].startswith("hospital admissions")      # derived beats national
    assert r.get("admission_rate", "LK-41") == (0.5, "t (national)")
    r = X.with_user_values(r, {"hdu_share_of_admissions": 0.1, "admission_rate": 0.9}, units)
    assert r.get("admission_rate", "LK-41")[0] == 0.5                                # user never overrides stored
    d, missing = X.hospital_demand(backtest.predictions, r)
    row = d[d.district_code == "LK-41"].iloc[0]
    assert row.admissions == pytest.approx(row.forecast_cases * 0.5)
    assert row.occupied_beds == pytest.approx(row.admissions * 4 / 7) and row.hdu_beds == pytest.approx(row.occupied_beds * 0.1)
    assert missing == ["fbc_tests_per_admission", "ns1_tests_per_case"]
    hs = X.hospital_shares(conn, units)
    assert hs.set_index("hospital_name").share.to_dict() == {"CSTH": 0.25, "NH": 0.75}


def test_reloading_a_changed_file_replaces_its_rows(conn, context, tmp_path):
    from src.ingest.context_csv import ingest_context_file
    f = tmp_path / "sex_colombo.csv"                    # same file name = a new version of that file
    pd.DataFrame([["Colombo", 2024, "sex", "F", 10]], columns=["reporting_unit", "year", "dimension", "category", "cases"]
                 ).assign(source="t").to_csv(f, index=False)
    before = conn.execute("SELECT COUNT(*) FROM case_breakdown").fetchone()[0]
    ingest_context_file(conn, f)
    pd.DataFrame([["Colombo", 2024, "sex", "F", 20]], columns=["reporting_unit", "year", "dimension", "category", "cases"]
                 ).assign(source="t").to_csv(f, index=False)
    ingest_context_file(conn, f)
    assert conn.execute("SELECT COUNT(*) FROM case_breakdown").fetchone()[0] == before + 1


# ------------------------------------------------------------------ sentinel hospitals: ratio and forecast
def test_sentinel_ratio_and_forecast():
    from src.forecast import context as X
    hist = pd.DataFrame({"hospital_id": "H", "hospital_name": "TH – X", "hospital_type": "TH", "district_code": "LK-11",
                         "week_start": ["2026-11-14", "2026-11-21", "2026-11-28"], "avg_midnight_total": [10.0, 20.0, 30.0],
                         "unit_cases": [100.0, 100.0, 200.0]})
    r = X.sentinel_ratios(hist)
    assert r.ratio.iloc[0] == pytest.approx(60 / 400) and r.weeks_listed.iloc[0] == 3 and r.latest_total.iloc[0] == 30
    pred = pd.DataFrame({"district_code": ["LK-11", "LK-21"], "district_name": ["Colombo", "Kandy"],
                         "target_week": "2026-12-12", "kind": "future", "y_pred": [400.0, 50.0], "y_lower": [200.0, 10.0],
                         "y_upper": [600.0, 90.0]})
    f = X.sentinel_forecast(pred, r)
    assert len(f) == 1 and f.beds.iloc[0] == pytest.approx(60) and f.beds_high.iloc[0] == pytest.approx(90)
