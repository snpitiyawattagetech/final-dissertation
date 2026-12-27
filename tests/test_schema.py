"""Database correctness tests (proposal §6.5 / §6.10 'database correctness').

Run:  python3 -m pytest tests/test_schema.py -v
Each test gets a fresh temporary database built from sql/schema.sql + reference data.
"""

from __future__ import annotations

import sqlite3

import pytest

from src.db.connection import get_connection
from src.db.init_db import init_db

SRC_DEN = "SRC-DEN-MOCK"


@pytest.fixture()
def db(tmp_path):
    path = tmp_path / "test.db"
    init_db(path, reset=True)
    conn = get_connection(path)
    run_id = "run-test"
    conn.execute("INSERT INTO pipeline_runs (run_id, stage) VALUES (?, 'clean')", (run_id,))
    yield conn
    conn.close()


def add_report(conn, district="LK-11", week="2019-06-03", cases=120, version=1, current=1, raw=None):
    conn.execute("""INSERT INTO dengue_reports
        (district_code, week_start, raw_district_name, raw_value, reported_cases, report_version, is_current, source_id)
        VALUES (?,?,?,?,?,?,?,?)""",
        (district, week, "Colombo", raw if raw is not None else str(cases), cases, version, current, SRC_DEN))


def add_experiment_and_run(conn, exp="exp1", run="r1", fold=1):
    conn.execute("INSERT OR IGNORE INTO experiments (experiment_id, model_name, phase, params_json) VALUES (?, 'lightgbm', 'test', '{}')", (exp,))
    conn.execute("""INSERT INTO model_runs (run_id, experiment_id, fold_id, train_start, train_end, n_train_rows, git_commit, data_hash)
                    VALUES (?, ?, ?, '2018-01-01', '2023-12-25', 3000, 'abc123', 'h')""", (run, exp, fold))


# ----------------------------------------------------------------- reference data
def test_reference_tables_loaded(db):
    assert db.execute("SELECT COUNT(*) FROM districts").fetchone()[0] == 10
    assert db.execute("SELECT COUNT(*) FROM epi_weeks").fetchone()[0] == 470
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_foreign_keys_enabled(db):
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_iso_week_53_exists_for_2020(db):
    row = db.execute("SELECT week_start FROM epi_weeks WHERE epi_year=2020 AND epi_week=53").fetchone()
    assert row["week_start"] == "2020-12-28"


def test_alias_lookup_resolves_variants(db):
    for alias in ("kaluthara", "rathnapura", "batticalo", "colombo rdhs"):
        assert db.execute("SELECT district_code FROM district_aliases WHERE alias_normalised=?", (alias,)).fetchone()


# ----------------------------------------------------------------- constraints reject bad data
@pytest.mark.parametrize("district,week,cases", [
    ("LK-99", "2019-06-03", 10),     # unknown district (FK)
    ("LK-11", "2019-06-04", 10),     # Tuesday, not an epi-week start (FK)
    ("LK-11", "2019-06-03", -1),     # negative cases (CHECK)
    ("LK-11", "2019-06-03", 99999),  # implausible value (CHECK)
])
def test_invalid_dengue_rows_rejected(db, district, week, cases):
    with pytest.raises(sqlite3.IntegrityError):
        add_report(db, district, week, cases)


def test_invalid_value_stored_as_null_with_raw_kept(db):
    add_report(db, cases=None, raw="1O5")
    row = db.execute("SELECT raw_value, reported_cases FROM dengue_reports").fetchone()
    assert row["raw_value"] == "1O5" and row["reported_cases"] is None


def test_duplicate_version_rejected(db):
    add_report(db, version=1, current=0)
    with pytest.raises(sqlite3.IntegrityError):
        add_report(db, version=1, current=0)


def test_only_one_current_report_per_district_week(db):
    add_report(db, version=1, current=1)
    with pytest.raises(sqlite3.IntegrityError):
        add_report(db, version=2, current=1)


def test_revision_kept_and_view_returns_current(db):
    add_report(db, cases=120, version=1, current=0)
    add_report(db, cases=131, version=2, current=1)
    rows = db.execute("SELECT reported_cases FROM v_dengue_current").fetchall()
    assert [r[0] for r in rows] == [131]
    assert db.execute("SELECT COUNT(*) FROM dengue_reports").fetchone()[0] == 2


def test_strict_typing_rejects_text_in_integer_column(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("""INSERT INTO dengue_reports (district_code, week_start, raw_district_name, reported_cases, source_id)
                      VALUES ('LK-11','2019-06-03','Colombo','abc', ?)""", (SRC_DEN,))


def test_weather_daily_range_checks(db):
    ins = "INSERT INTO weather_daily (station_id, obs_date, rainfall_mm, tmax_c, tmin_c, source_id) VALUES ('ST-43466', ?, ?, ?, ?, 'SRC-WX-MOCK')"
    db.execute(ins, ("2019-01-01", 12.5, 31.0, 23.0))          # valid
    for bad in [("2019-01-02", -999.0, 31.0, 23.0),           # sentinel
                ("2019-01-03", 5.0, 51.0, 23.0),              # tmax spike
                ("2019-01-04", 5.0, 22.0, 25.0),              # tmax < tmin
                ("2019-02-30", 5.0, 31.0, 23.0)]:             # impossible date
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(ins, bad)


def test_weekly_weather_requires_5_valid_days(db):
    ins = """INSERT INTO weather_records (district_code, week_start, rain_mm, tmean_c, rh_pct, valid_days, source_id)
             VALUES ('LK-51', '2022-11-07', ?, ?, ?, ?, 'SRC-WX-MOCK')"""
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(ins, (40.0, 27.0, 80.0, 3))                # values with only 3 valid days
    db.execute(ins, (None, None, None, 3))                    # NULLs are fine


def test_qa_issue_type_controlled_vocabulary(db):
    db.execute("INSERT INTO qa_issues (pipeline_run_id, table_name, record_key, issue_type, action) VALUES ('run-test','dengue_reports','k','SENTINEL_VALUE','SET_NULL')")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO qa_issues (pipeline_run_id, table_name, record_key, issue_type, action) VALUES ('run-test','dengue_reports','k','TYPO','FIXED')")


# ----------------------------------------------------------------- modelling tables
def test_prediction_horizon_must_be_one_week(db):
    add_experiment_and_run(db)
    ins = "INSERT INTO predictions (run_id, district_code, origin_week, target_week, y_pred) VALUES ('r1','LK-11',?,?,?)"
    db.execute(ins, ("2024-01-01", "2024-01-08", 85.0))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(ins, ("2024-01-01", "2024-01-15", 85.0))   # 2 weeks ahead
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(ins, ("2024-01-08", "2024-01-15", -3.0))   # negative forecast


def test_prediction_interval_must_contain_point(db):
    add_experiment_and_run(db)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("""INSERT INTO predictions (run_id, district_code, origin_week, target_week, y_pred, y_lower, y_upper)
                      VALUES ('r1','LK-11','2024-01-01','2024-01-08', 100, 110, 150)""")


def test_prediction_requires_existing_run(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO predictions (run_id, district_code, origin_week, target_week, y_pred) VALUES ('nope','LK-11','2024-01-01','2024-01-08',1)")


def test_pooled_run_fold_unique(db):
    add_experiment_and_run(db, run="r1", fold=1)
    with pytest.raises(sqlite3.IntegrityError):
        add_experiment_and_run(db, run="r2", fold=1)          # same experiment + fold, pooled


def test_predictions_view_joins_actuals_and_error(db):
    add_report(db, district="LK-11", week="2024-01-08", cases=100)
    add_experiment_and_run(db)
    db.execute("INSERT INTO predictions (run_id, district_code, origin_week, target_week, y_pred) VALUES ('r1','LK-11','2024-01-01','2024-01-08', 90)")
    row = db.execute("SELECT y_true, abs_error FROM v_predictions_actuals").fetchone()
    assert row["y_true"] == 100 and row["abs_error"] == 10


def test_evaluation_unique_and_leaderboard(db):
    add_experiment_and_run(db)
    ins = "INSERT INTO evaluation_results (experiment_id, scope, fold_id, metric, value, n_obs) VALUES ('exp1','pooled',0,?,?,1040)"
    db.execute(ins, ("MAE", 21.4))
    db.execute(ins, ("RMSE", 33.0))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(ins, ("MAE", 20.0))                        # duplicate metric row
    lb = db.execute("SELECT mae, rmse FROM v_leaderboard").fetchone()
    assert (lb["mae"], lb["rmse"]) == (21.4, 33.0)


def test_local_shap_requires_district_and_week(db):
    add_experiment_and_run(db)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO explanations (run_id, method, feature_name, value) VALUES ('r1','shap_local','cases_lag1',4.2)")
    db.execute("INSERT INTO explanations (run_id, method, district_code, target_week, feature_name, value) VALUES ('r1','shap_local','LK-11','2024-01-08','cases_lag1',4.2)")


def test_cascade_delete_experiment_removes_children(db):
    add_experiment_and_run(db)
    db.execute("INSERT INTO predictions (run_id, district_code, origin_week, target_week, y_pred) VALUES ('r1','LK-11','2024-01-01','2024-01-08', 90)")
    db.execute("DELETE FROM experiments WHERE experiment_id='exp1'")
    assert db.execute("SELECT COUNT(*) FROM model_runs").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM predictions").fetchone()[0] == 0


def test_weekly_panel_is_full_grid(db):
    n = db.execute("SELECT COUNT(*) FROM v_weekly_panel").fetchone()[0]
    assert n == 10 * 470
