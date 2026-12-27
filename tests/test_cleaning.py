"""Validate the (mock) cleaning stage against the hidden ground truth in 01_raw_sources/mock_synthetic/_truth/."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from src.config import PROJECT_ROOT, load_config
from src.db.connection import get_connection
from src.db.init_db import init_db
from src.pipeline.align import align_weather
from src.pipeline.clean import parse_cases, run_all

TRUTH = PROJECT_ROOT / "01_raw_sources" / "mock_synthetic" / "_truth"


@pytest.fixture(scope="module")
def conn(tmp_path_factory, monkeypatch_module):
    path = tmp_path_factory.mktemp("db") / "clean.db"
    monkeypatch_module.setitem(load_config()["data"], "db_path", path)
    d = load_config()["data"]
    init_db(path, d["reference_dir"], reset=True, calendar_start=d["calendar_start"], calendar_end=d["calendar_end"])
    c = get_connection(path)
    run_all(c)
    align_weather(c)
    yield c
    c.close()


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


@pytest.mark.parametrize("raw,expected", [
    ("120", (120, None)), (" 7 ", (7, None)), ("-1", (None, "NEGATIVE_VALUE")),
    ("99999", (None, "IMPLAUSIBLE_VALUE")), ("1O5", (None, "INVALID_VALUE")),
    ("", (None, "INVALID_VALUE")), ("n/a", (None, "INVALID_VALUE")),
])
def test_parse_cases(raw, expected):
    assert parse_cases(raw, 50000) == expected


def test_clean_values_match_truth(conn):
    truth = pd.read_csv(TRUTH / "dengue_weekly_truth.csv")
    truth["week_start"] = truth["week_start"].astype(str)
    got = pd.read_sql("""SELECT district_code, week_start, reported_cases FROM dengue_reports
                         WHERE report_version = 1 AND reported_cases IS NOT NULL""", conn)
    m = got.merge(truth, on=["district_code", "week_start"], suffixes=("", "_true"))
    assert len(m) == len(got) > 4000
    assert (m.reported_cases == m.reported_cases_true).all()


def test_one_current_row_per_district_week(conn):
    dup = conn.execute("""SELECT COUNT(*) FROM (SELECT 1 FROM dengue_reports WHERE is_current=1
                          GROUP BY district_code, week_start HAVING COUNT(*) > 1)""").fetchone()[0]
    assert dup == 0


def test_injected_issue_counts_detected(conn):
    issues = json.loads((TRUTH / "injected_issues.json").read_text())
    by = {i["issue"]: i for i in issues["dengue"]}
    q = dict(conn.execute("SELECT issue_type, COUNT(*) FROM qa_issues GROUP BY issue_type").fetchall())
    assert q["EXACT_DUPLICATE"] == by["exact_duplicate"]["rows"]
    assert q["REVISED_RECORD"] == by["revised_duplicate"]["rows"]
    assert q["INVALID_VALUE"] + q["NEGATIVE_VALUE"] + q["IMPLAUSIBLE_VALUE"] >= by["impossible_or_blank_value"]["rows"] - 1
    assert q["SENTINEL_VALUE"] == 30
    assert q["REPORTING_GAP"] >= 1


def test_all_name_variants_mapped(conn):
    assert conn.execute("SELECT COUNT(*) FROM qa_issues WHERE issue_type='UNKNOWN_NAME'").fetchone()[0] == 0


def test_station_outage_weeks_are_null(conn):
    rows = conn.execute("""SELECT rain_mm, valid_days FROM weather_records
                           WHERE district_code='LK-51' AND week_start BETWEEN '2022-11-07' AND '2022-11-14'""").fetchall()
    assert rows and all(r["rain_mm"] is None and r["valid_days"] < 5 for r in rows)


def test_no_sentinels_or_spikes_in_db(conn):
    assert conn.execute("SELECT COUNT(*) FROM weather_daily WHERE rainfall_mm < 0 OR tmax_c > 42").fetchone()[0] == 0
