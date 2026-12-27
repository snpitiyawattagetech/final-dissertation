"""Leakage tests: features at origin t must not depend on any data after t."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.features.build import build_features, feature_columns


@pytest.fixture()
def panel():
    rng = np.random.default_rng(0)
    weeks = pd.date_range("2018-01-01", periods=160, freq="7D").strftime("%Y-%m-%d")
    rows = []
    for d, zone in [("LK-11", "wet"), ("LK-41", "dry")]:
        rows.append(pd.DataFrame({
            "district_code": d, "climate_zone": zone, "week_start": weeks,
            "epi_week": pd.to_datetime(weeks).isocalendar().week.values,
            "reported_cases": rng.poisson(50, len(weeks)).astype(float),
            "rain_mm": rng.gamma(2, 30, len(weeks)), "tmean_c": rng.normal(27, 1, len(weeks)),
            "rh_pct": rng.normal(80, 3, len(weeks)), "population": 1_000_000}))
    return pd.concat(rows, ignore_index=True)


@pytest.mark.parametrize("origin_idx", [60, 100, 140])
def test_features_do_not_use_future_data(panel, origin_idx):
    origin = sorted(panel.week_start.unique())[origin_idx]
    base = build_features(panel)
    future = panel.week_start > origin
    perturbed = panel.copy()
    for col in ["reported_cases", "rain_mm", "tmean_c", "rh_pct"]:
        perturbed.loc[future, col] = perturbed.loc[future, col] * 10 + 999
    pert = build_features(perturbed)
    cols = feature_columns(base)
    a = base[base.origin_week == origin][cols].reset_index(drop=True)
    b = pert[pert.origin_week == origin][cols].reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b)


def test_target_is_next_week(panel):
    f = build_features(panel)
    g = panel[panel.district_code == "LK-11"].reset_index(drop=True)
    row = f[(f.district_code == "LK-11") & (f.origin_week == g.week_start[10])].iloc[0]
    assert row.y_target == g.reported_cases[11]
    assert row.cases_current_week == g.reported_cases[10]  # most recent known week (origin t)
    assert row.cases_lag_1_week == g.reported_cases[9]


def test_lag_definitions(panel):
    f = build_features(panel)
    g = panel[panel.district_code == "LK-41"].reset_index(drop=True)
    i = 120
    row = f[(f.district_code == "LK-41") & (f.origin_week == g.week_start[i])].iloc[0]
    assert row.cases_same_week_last_year == g.reported_cases[i + 1 - 52]   # same week, one year before the target
    assert row.rainfall_lag_5_week == pytest.approx(g.rain_mm[i - 5])
    assert row.rainfall_rolling_4_week == pytest.approx(g.rain_mm[i - 3:i + 1].sum())
    assert row.rainfall_rolling_4_week_lag_3_week == pytest.approx(g.rain_mm[i - 6:i - 2].sum())
    assert row.cases_rolling_4_week_mean == pytest.approx(g.reported_cases[i - 3:i + 1].mean())


def test_districts_do_not_leak_into_each_other(panel):
    f = build_features(panel)
    first_jaffna = f[f.district_code == "LK-41"].iloc[0]
    assert np.isnan(first_jaffna.cases_rolling_4_week_std) and np.isnan(first_jaffna.rainfall_lag_2_week)


def test_feature_sets_are_nested(panel):
    f = build_features(panel)
    sets = ["cases_only", "cases_rainfall", "cases_weather", "full"]
    cols = [set(feature_columns(f, fs)) for fs in sets]
    assert all(a < b for a, b in zip(cols, cols[1:]))
    assert not any(c.startswith(("rainfall", "mean_temperature", "mean_humidity")) for c in cols[0])
    assert any(c.startswith("rainfall") for c in cols[1]) and not any(c.startswith("mean_temperature") for c in cols[1])


def test_rebuilding_features_after_training_keeps_experiments(tmp_path):
    """Regression: `make real` on an existing database rebuilt the feature store after models had been trained,
    and deleting the feature_sets row violated the experiments foreign key."""
    from src.config import load_config
    from src.db.connection import get_connection
    from src.db.init_db import init_db
    from src.features.build import build_and_store

    path = tmp_path / "rerun.db"
    init_db(path, reset=True)
    conn = get_connection(path)
    fs = load_config()["features"]["version"]
    first = build_and_store(conn)
    conn.execute("INSERT INTO experiments (experiment_id, model_name, phase, feature_set_version, params_json, "
                 "window_type, refit_every_weeks) VALUES ('e1', 'lightgbm', 'test', ?, '{}', 'expanding', 4)", (fs,))
    conn.commit()
    second = build_and_store(conn)                     # must not raise
    assert second["n_rows_long"] == first["n_rows_long"]
    assert conn.execute("SELECT COUNT(*) FROM experiments WHERE experiment_id='e1'").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM features").fetchone()[0] == first["n_rows_long"]   # no duplicates
    conn.close()
