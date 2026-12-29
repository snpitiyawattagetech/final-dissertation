"""Dashboard smoke tests (Streamlit AppTest) on the MOCK database. Require a built database with forecasts:
    python -m src.cli --source mock all
"""

from __future__ import annotations

import sqlite3

import pytest
from streamlit.testing.v1 import AppTest

from src.config import PROJECT_ROOT, load_config

DB = load_config()["data"]["db_path"]


def _has_forecasts() -> bool:
    if not DB.exists():
        return False
    with sqlite3.connect(DB) as c:
        try:
            return c.execute("SELECT COUNT(*) FROM explanations").fetchone()[0] > 0
        except sqlite3.Error:
            return False


pytestmark = pytest.mark.skipif(not _has_forecasts(), reason="run `python -m src.cli --source mock all` first")
APP = str(PROJECT_ROOT / "08_dashboard" / "dashboard.py")


@pytest.fixture(scope="module")
def app():
    at = AppTest.from_file(APP, default_timeout=180).run()
    at.sidebar.radio[0].set_value("mock").run()          # default dataset is real; these tests use mock
    return at


def test_renders_without_errors(app):
    assert not app.exception
    assert len(app.tabs) == 6


def test_no_top_banner(app):
    assert not any("It is not a diagnosis" in w.value for w in app.warning)


def test_overview_shows_forecast(app):
    labels = [m.label for m in app.metric]
    assert "Forecast (reported cases)" in labels


@pytest.mark.parametrize("district,model", [("LK-41", "sarimax"), ("LK-51", "random_forest"), ("LK-12", "seasonal_naive")])
def test_changing_controls(app, district, model):
    app.sidebar.selectbox[0].select(district).run()
    app.sidebar.selectbox[1].select(model).run()
    assert not app.exception


# ------------------------------------------------------------------ dataset switch + upload page
def test_upload_page_renders(app):
    app.sidebar.radio[1].set_value("Upload reports").run()
    assert not app.exception
    assert any("Upload NDCU weekly dengue reports" in h.value for h in app.header)
    app.sidebar.radio[1].set_value("Forecasts").run()


def test_real_dataset_renders(app):
    app.sidebar.radio[0].set_value("real").run()
    assert not app.exception
    app.sidebar.radio[0].set_value("mock").run()


# ------------------------------------------------------------------ custom forecast page
def test_custom_forecast_page_runs_and_saves(tmp_path):
    import shutil
    from src.config import load_config as lc
    db = tmp_path / "mock.db"
    shutil.copy(lc("mock")["data"]["db_path"], db)          # saving must not touch the project database
    at = AppTest.from_file(APP, default_timeout=300).run()
    at.sidebar.radio[0].set_value("mock").run()
    at.session_state["_test_db"] = str(db)
    at.sidebar.radio[1].set_value("Custom forecast").run()
    assert not at.exception
    assert any("Custom forecast" in h.value for h in at.header)
    assert at.radio(key="cf_preset").value == "next3"                       # default: next 3 months
    at.radio(key="cf_preset").set_value("check3").run()
    at.button(key="cf_run").click().run()
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert "MAE (cases/week)" in labels and "vs previous-week baseline" in labels
    assert "📋 Table" in [t.label for t in at.tabs] and len(at.dataframe) >= 2
    at.text_input(key="cf_label").input("smoke test").run()
    at.button(key="cf_save").click().run()
    assert not at.exception
    assert any("Saved as" in s.value for s in at.success)
    at.button(key="cf_open").click().run()
    assert not at.exception


def test_custom_forecast_scenario_and_context_tabs(tmp_path):
    import shutil
    import pandas as pd
    from src.config import load_config as lc
    from src.db.connection import get_connection
    from src.db.init_db import create_schema
    from src.ingest.context_csv import ingest_context_file
    db = tmp_path / "mock.db"
    shutil.copy(lc("mock")["data"]["db_path"], db)
    with get_connection(db) as c:
        create_schema(c)
        f = tmp_path / "sex.csv"
        pd.DataFrame([["Colombo", 2024, "sex", "Female", 45, "t"], ["Colombo", 2024, "sex", "Male", 55, "t"]],
                     columns=["reporting_unit", "year", "dimension", "category", "cases", "source"]).to_csv(f, index=False)
        ingest_context_file(c, f)
    at = AppTest.from_file(APP, default_timeout=300).run()
    at.sidebar.radio[0].set_value("mock").run()
    at.session_state["_test_db"] = str(db)
    at.sidebar.radio[1].set_value("Custom forecast").run()
    at.radio(key="cf_wx_mode").set_value("adjust").run()
    at.slider(key="cf_rain").set_value(50).run()
    at.button(key="cf_run").click().run()
    assert not at.exception
    tabs = [t.label for t in at.tabs]
    assert {"👥 Age & gender", "🏥 Hospitals & demand", "🗺️ District-wise", "🕰️ Past history"} <= set(tabs)
    text = " ".join(i.value for i in at.info)
    assert "Hospital-level dengue data is not available" in text            # no hospital file loaded
    assert "age group is not available" in text                            # only sex figures loaded
    assert any("apportioned" in c.value for c in at.caption)
    at.number_input(key="cf_ratio_admission_rate").set_value(0.3).run()
    at.number_input(key="cf_ratio_mean_length_of_stay_days").set_value(4.0).run()
    assert not at.exception
    assert any(m.label.startswith("Occupied beds") for m in at.metric)
