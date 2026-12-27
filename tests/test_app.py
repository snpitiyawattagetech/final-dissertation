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


def test_disclaimer_banner_present(app):
    assert any("It is not a diagnosis, treatment, hospital-admission, or legal-enforcement system" in w.value
               for w in app.warning)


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
