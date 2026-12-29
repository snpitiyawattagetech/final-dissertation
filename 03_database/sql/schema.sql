-- =============================================================================
-- Dengue Forecasting Prototype (Sri Lanka): SQLite database schema
-- -----------------------------------------------------------------------------
-- Target: SQLite >= 3.37 (STRICT tables). Tested on SQLite 3.54.
--
-- Design principles
--   1. SOURCE observations (exactly as received) are kept separate from
--      DERIVED data (features) and MODEL OUTPUTS (runs, predictions, metrics).
--   2. Nothing is silently changed: every correction is logged in qa_issues.
--   3. Every model output traces back to: experiment -> run -> git commit +
--      data hash -> data_sources.
--   4. Constraints live in the database itself (keys, CHECKs, partial unique
--      indexes), so invalid data is rejected whichever script inserts it.
--
-- Conventions
--   * Dates are TEXT in ISO-8601 'YYYY-MM-DD' (SQLite has no DATE type).
--     CHECK (x = date(x)) guarantees a valid calendar date in that format.
--   * Booleans are INTEGER 0/1.
--   * Weeks are ISO-8601 (Monday-Sunday). week_start is always a Monday.
--   * IMPORTANT: SQLite enforces foreign keys only when each connection runs
--     PRAGMA foreign_keys = ON; (src/db/connection.py does this).
-- =============================================================================

PRAGMA foreign_keys = ON;

-- -----------------------------------------------------------------------------
-- 0. Metadata
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS schema_version (
    version      INTEGER PRIMARY KEY,
    description  TEXT    NOT NULL,
    applied_at   TEXT    NOT NULL DEFAULT (datetime('now'))
) STRICT;

-- -----------------------------------------------------------------------------
-- 1. Provenance & pipeline runs
-- -----------------------------------------------------------------------------

-- Data-provenance register (proposal §6.3): one row per acquired source file/dataset.
CREATE TABLE IF NOT EXISTS data_sources (
    source_id     TEXT    PRIMARY KEY,                       -- e.g. SRC-DEN-2026-02-10
    dataset       TEXT    NOT NULL CHECK (dataset IN ('dengue','weather','population','boundaries','other')),
    title         TEXT    NOT NULL,
    publisher     TEXT    NOT NULL,
    url           TEXT,
    access_date   TEXT    NOT NULL CHECK (access_date = date(access_date)),
    coverage      TEXT,                                      -- free text, e.g. '2018-W01..2025-W52, 10 districts'
    variables     TEXT,
    units         TEXT,
    format        TEXT,                                      -- PDF, CSV, NetCDF ...
    licence       TEXT,
    file_sha256   TEXT    CHECK (file_sha256 IS NULL OR length(file_sha256) = 64),
    transformations TEXT,
    limitations   TEXT,
    is_synthetic  INTEGER NOT NULL DEFAULT 0 CHECK (is_synthetic IN (0,1))
) STRICT;

-- One row per execution of a pipeline stage (ingest / clean / align / features).
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id        TEXT    PRIMARY KEY,                       -- uuid4
    stage         TEXT    NOT NULL CHECK (stage IN ('ingest','clean','align','features','load_reference')),
    started_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    finished_at   TEXT,
    status        TEXT    NOT NULL DEFAULT 'running' CHECK (status IN ('running','success','failed')),
    git_commit    TEXT,
    config_json   TEXT    CHECK (config_json IS NULL OR json_valid(config_json)),
    rows_in       INTEGER CHECK (rows_in  IS NULL OR rows_in  >= 0),
    rows_out      INTEGER CHECK (rows_out IS NULL OR rows_out >= 0),
    message       TEXT
) STRICT;

-- -----------------------------------------------------------------------------
-- 2. Reference / dimension tables
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS districts (
    district_code TEXT    PRIMARY KEY CHECK (district_code GLOB 'LK-[0-9][0-9]*'),
                  -- REPORTING-UNIT code. For the real data these are the 26 RDHS units: the ISO 3166-2:LK
                  -- district code where RDHS = district, and LK-52-AMP / LK-52-KAL for the two Ampara RDHS.
    district_name TEXT    NOT NULL UNIQUE,                 -- standard reporting-unit name
    unit_type     TEXT    NOT NULL DEFAULT 'district' CHECK (unit_type IN ('district','RDHS')),
    parent_district_code TEXT,                             -- administrative district (ISO 3166-2:LK)
    parent_district_name TEXT,
    admin_level   TEXT    NOT NULL DEFAULT 'district',     -- e.g. 'RDHS (health region)'
    province      TEXT    NOT NULL,
    climate_zone  TEXT    NOT NULL CHECK (climate_zone IN ('wet','intermediate','dry')),
    centroid_lat  REAL    CHECK (centroid_lat BETWEEN 5.5 AND 10.0),   -- Sri Lanka bounding box
    centroid_lon  REAL    CHECK (centroid_lon BETWEEN 79.5 AND 82.0),
    area_km2      REAL    CHECK (area_km2 > 0),
    in_study      INTEGER NOT NULL DEFAULT 1 CHECK (in_study IN (0,1)),
    exclusion_reason TEXT,
    CHECK (in_study = 1 OR exclusion_reason IS NOT NULL)            -- excluded => must say why
) STRICT;

-- Controlled lookup for name standardisation (proposal §6.4).
CREATE TABLE IF NOT EXISTS district_aliases (
    alias_normalised TEXT PRIMARY KEY CHECK (alias_normalised = lower(trim(alias_normalised))),
    alias_original   TEXT NOT NULL,
    district_code    TEXT NOT NULL REFERENCES districts(district_code) ON UPDATE CASCADE
) STRICT;

-- Calendar of ISO epidemiological weeks: the single source of truth for weeks.
CREATE TABLE IF NOT EXISTS epi_weeks (
    week_start    TEXT    PRIMARY KEY CHECK (week_start = date(week_start)),
                  -- ISO calendar (mock): Monday. Source calendar (real): Saturday. Always 7-day periods.
    week_end      TEXT    NOT NULL
                  CHECK (week_end = date(week_start, '+6 days')),
    epi_year      INTEGER NOT NULL CHECK (epi_year BETWEEN 2000 AND 2100),
    epi_week      INTEGER NOT NULL CHECK (epi_week BETWEEN 1 AND 53),
    calendar      TEXT    NOT NULL DEFAULT 'iso' CHECK (calendar IN ('iso','sat_fri')),
    week_of_year_sin REAL NOT NULL,
    week_of_year_cos REAL NOT NULL,
    monsoon_phase TEXT    NOT NULL CHECK (monsoon_phase IN ('NE','FIM','SW','SIM')),
                  -- NE = North-East monsoon (Dec-Feb), FIM = First Inter-Monsoon (Mar-Apr),
                  -- SW = South-West monsoon (May-Sep), SIM = Second Inter-Monsoon (Oct-Nov)
    UNIQUE (epi_year, epi_week)
) STRICT;

CREATE TABLE IF NOT EXISTS weather_stations (
    station_id    TEXT    PRIMARY KEY,
    station_name  TEXT    NOT NULL,
    district_code TEXT    NOT NULL REFERENCES districts(district_code),
    lat           REAL,
    lon           REAL,
    elevation_m   REAL,
    source_id     TEXT    NOT NULL REFERENCES data_sources(source_id)
) STRICT;

-- -----------------------------------------------------------------------------
-- 3. Source observations (kept as received + cleaned value)
-- -----------------------------------------------------------------------------

-- Weekly dengue reports. ALL versions are kept; is_current marks the one used.
CREATE TABLE IF NOT EXISTS dengue_reports (
    report_id      INTEGER PRIMARY KEY,
    district_code  TEXT    NOT NULL REFERENCES districts(district_code),
    week_start     TEXT    NOT NULL REFERENCES epi_weeks(week_start),
    raw_district_name TEXT NOT NULL,                     -- exactly as extracted
    raw_value      TEXT,                                 -- exactly as extracted ('1O5', 'n/a', ...)
    reported_cases INTEGER CHECK (reported_cases IS NULL OR reported_cases BETWEEN 0 AND 50000),
                                                         -- NULL = invalid/unusable (reason in qa_issues)
    report_version INTEGER NOT NULL DEFAULT 1 CHECK (report_version >= 1),
    is_current     INTEGER NOT NULL DEFAULT 0 CHECK (is_current IN (0,1)),
    source_id      TEXT    NOT NULL REFERENCES data_sources(source_id),
    source_doc     TEXT,                                 -- e.g. PDF file name / page
    source_report_week TEXT REFERENCES epi_weeks(week_start),  -- issue week of the report (newer report wins)
    source_week_label TEXT,                              -- year-week label exactly as in the source
    pipeline_run_id TEXT   REFERENCES pipeline_runs(run_id),
    loaded_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (district_code, week_start, report_version)
) STRICT;

-- At most ONE current report per district-week (partial unique index).
CREATE UNIQUE INDEX IF NOT EXISTS ux_dengue_one_current
    ON dengue_reports (district_code, week_start) WHERE is_current = 1;
CREATE INDEX IF NOT EXISTS ix_dengue_week ON dengue_reports (week_start);

-- Daily station observations (source grain).
CREATE TABLE IF NOT EXISTS weather_daily (
    station_id    TEXT    NOT NULL REFERENCES weather_stations(station_id),
    obs_date      TEXT    NOT NULL CHECK (obs_date = date(obs_date)),
    rainfall_mm   REAL    CHECK (rainfall_mm IS NULL OR rainfall_mm BETWEEN 0 AND 500),
    tmax_c        REAL    CHECK (tmax_c IS NULL OR tmax_c BETWEEN 15 AND 42),
    tmin_c        REAL    CHECK (tmin_c IS NULL OR tmin_c BETWEEN 10 AND 32),
    tmean_c       REAL    CHECK (tmean_c IS NULL OR tmean_c BETWEEN 10 AND 40),   -- if the source provides it
    rh_mean_pct   REAL    CHECK (rh_mean_pct IS NULL OR rh_mean_pct BETWEEN 0 AND 100),
    source_id     TEXT    NOT NULL REFERENCES data_sources(source_id),
    pipeline_run_id TEXT  REFERENCES pipeline_runs(run_id),
    PRIMARY KEY (station_id, obs_date),
    CHECK (tmax_c IS NULL OR tmin_c IS NULL OR tmax_c >= tmin_c)
) STRICT, WITHOUT ROWID;

-- Weekly weather aligned to district-week (derived from weather_daily by the pipeline).
CREATE TABLE IF NOT EXISTS weather_records (
    district_code TEXT    NOT NULL REFERENCES districts(district_code),
    week_start    TEXT    NOT NULL REFERENCES epi_weeks(week_start),
    rain_mm       REAL    CHECK (rain_mm IS NULL OR rain_mm BETWEEN 0 AND 2000),
    tmean_c       REAL    CHECK (tmean_c IS NULL OR tmean_c BETWEEN 10 AND 40),
    tmax_c        REAL,                                  -- weekly maximum of daily maxima
    tmin_c        REAL,                                  -- weekly minimum of daily minima
    rh_pct        REAL    CHECK (rh_pct IS NULL OR rh_pct BETWEEN 0 AND 100),
    rainy_days    INTEGER CHECK (rainy_days IS NULL OR rainy_days BETWEEN 0 AND 7),
    valid_days    INTEGER NOT NULL CHECK (valid_days BETWEEN 0 AND 7),
    aggregation_method TEXT NOT NULL DEFAULT 'sum_x7_mean_min5of7',
    source_id     TEXT    NOT NULL REFERENCES data_sources(source_id),
    pipeline_run_id TEXT  REFERENCES pipeline_runs(run_id),
    PRIMARY KEY (district_code, week_start),
    -- weeks with fewer than 5 valid days must not carry values
    CHECK (valid_days >= 5 OR (rain_mm IS NULL AND tmean_c IS NULL AND rh_pct IS NULL))
) STRICT, WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS population_records (
    district_code TEXT    NOT NULL REFERENCES districts(district_code),
    year          INTEGER NOT NULL CHECK (year BETWEEN 2000 AND 2100),
    population    INTEGER NOT NULL CHECK (population > 0),
    estimate_type TEXT    NOT NULL CHECK (estimate_type IN ('census','mid-year estimate','projection')),
    source_id     TEXT    NOT NULL REFERENCES data_sources(source_id),
    PRIMARY KEY (district_code, year)
) STRICT, WITHOUT ROWID;

-- Audit trail: every correction, exclusion or mapping made by the pipeline.
CREATE TABLE IF NOT EXISTS qa_issues (
    issue_id      INTEGER PRIMARY KEY,
    pipeline_run_id TEXT  NOT NULL REFERENCES pipeline_runs(run_id),
    table_name    TEXT    NOT NULL,
    record_key    TEXT    NOT NULL,                      -- e.g. 'LK-11|2019-06-03|v1'
    issue_type    TEXT    NOT NULL CHECK (issue_type IN (
                      'NAME_VARIANT','UNKNOWN_NAME','EXACT_DUPLICATE','REVISED_RECORD',
                      'INVALID_VALUE','NEGATIVE_VALUE','IMPLAUSIBLE_VALUE','SENTINEL_VALUE',
                      'OUT_OF_RANGE','MISSING_RECORD','REPORTING_GAP','INSUFFICIENT_DAYS',
                      'TOTAL_MISMATCH','LABEL_MISMATCH','CROSSCHECK_DIFF','OTHER')),
    raw_value     TEXT,
    action        TEXT    NOT NULL CHECK (action IN (
                      'MAPPED','DROPPED','SET_NULL','KEPT_LATEST','FLAGGED','EXCLUDED')),
    detail        TEXT,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
) STRICT;
CREATE INDEX IF NOT EXISTS ix_qa_type ON qa_issues (issue_type);

-- -----------------------------------------------------------------------------
-- 4. Derived features
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS feature_sets (
    feature_set_version TEXT PRIMARY KEY,                -- e.g. 'fs_v1'
    description   TEXT    NOT NULL,
    config_json   TEXT    NOT NULL CHECK (json_valid(config_json)),  -- lags, windows used
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
) STRICT;

-- Long format: one row per (district, origin week, feature).
-- origin_week = last week whose information was used; target is origin + 7 days.
CREATE TABLE IF NOT EXISTS features (
    feature_set_version TEXT NOT NULL REFERENCES feature_sets(feature_set_version) ON DELETE CASCADE,
    district_code TEXT    NOT NULL REFERENCES districts(district_code),
    origin_week   TEXT    NOT NULL REFERENCES epi_weeks(week_start),
    feature_name  TEXT    NOT NULL,
    value         REAL,                                  -- NULL allowed (e.g. lag52 in first year)
    PRIMARY KEY (feature_set_version, district_code, origin_week, feature_name)
) STRICT, WITHOUT ROWID;

-- -----------------------------------------------------------------------------
-- 5. Modelling: experiments -> runs (one per fold) -> predictions
-- -----------------------------------------------------------------------------

-- An experiment = one model + one configuration evaluated over all folds.
CREATE TABLE IF NOT EXISTS experiments (
    experiment_id TEXT    PRIMARY KEY,                   -- e.g. 'lgbm_poisson_fs_v1_test'
    model_name    TEXT    NOT NULL CHECK (model_name IN
                      ('seasonal_naive','persistence','sarimax','random_forest','lightgbm')),
    phase         TEXT    NOT NULL CHECK (phase IN ('validation','test')),
    feature_set_version TEXT REFERENCES feature_sets(feature_set_version),
    feature_set   TEXT    NOT NULL DEFAULT 'full',        -- ablation set: cases_only | cases_rainfall | cases_weather | full
    features_json TEXT    CHECK (features_json IS NULL OR json_valid(features_json)),  -- exact feature list
    params_json   TEXT    NOT NULL CHECK (json_valid(params_json)),
    target_transform TEXT NOT NULL DEFAULT 'none' CHECK (target_transform IN ('none','log1p')),
    window_type   TEXT    NOT NULL DEFAULT 'expanding' CHECK (window_type IN ('expanding','sliding')),
    refit_every_weeks INTEGER NOT NULL DEFAULT 4 CHECK (refit_every_weeks >= 1),
    is_final      INTEGER NOT NULL DEFAULT 0 CHECK (is_final IN (0,1)),   -- chosen config for the dashboard
    notes         TEXT,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
) STRICT;

-- One row per fitted model (= one rolling-origin refit / fold).
CREATE TABLE IF NOT EXISTS model_runs (
    run_id        TEXT    PRIMARY KEY,                   -- uuid4
    experiment_id TEXT    NOT NULL REFERENCES experiments(experiment_id) ON DELETE CASCADE,
    fold_id       INTEGER NOT NULL CHECK (fold_id >= 1),
    district_code TEXT    REFERENCES districts(district_code),   -- NULL = pooled model; set for per-district SARIMAX
    train_start   TEXT    NOT NULL REFERENCES epi_weeks(week_start),
    train_end     TEXT    NOT NULL REFERENCES epi_weeks(week_start),
    n_train_rows  INTEGER NOT NULL CHECK (n_train_rows > 0),
    git_commit    TEXT    NOT NULL,
    data_hash     TEXT    NOT NULL,
    seed          INTEGER,
    fit_seconds   REAL    CHECK (fit_seconds IS NULL OR fit_seconds >= 0),
    status        TEXT    NOT NULL DEFAULT 'success' CHECK (status IN ('success','failed','not_converged')),
    software_json TEXT    CHECK (software_json IS NULL OR json_valid(software_json)),  -- package versions
    created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    CHECK (train_end >= train_start)
) STRICT;
CREATE UNIQUE INDEX IF NOT EXISTS ux_run_fold
    ON model_runs (experiment_id, fold_id, ifnull(district_code, '*'));

-- One-week-ahead forecasts. Actuals are NOT copied here (no redundancy);
-- they are joined from dengue_reports in v_predictions_actuals.
CREATE TABLE IF NOT EXISTS predictions (
    run_id        TEXT    NOT NULL REFERENCES model_runs(run_id) ON DELETE CASCADE,
    district_code TEXT    NOT NULL REFERENCES districts(district_code),
    origin_week   TEXT    NOT NULL REFERENCES epi_weeks(week_start),
    target_week   TEXT    NOT NULL REFERENCES epi_weeks(week_start),
    y_pred        REAL    NOT NULL CHECK (y_pred >= 0),
    y_lower       REAL    CHECK (y_lower IS NULL OR y_lower >= 0),
    y_upper       REAL,
    interval_level REAL   CHECK (interval_level IS NULL OR interval_level BETWEEN 0 AND 1),
    PRIMARY KEY (run_id, district_code, target_week),
    CHECK (target_week = date(origin_week, '+7 days')),              -- horizon is exactly 1 week
    CHECK (y_lower IS NULL OR y_upper IS NULL OR (y_lower <= y_pred AND y_pred <= y_upper))
) STRICT, WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_pred_target ON predictions (district_code, target_week);

-- -----------------------------------------------------------------------------
-- 6. Evaluation & explanations
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS evaluation_results (
    eval_id       INTEGER PRIMARY KEY,
    experiment_id TEXT    NOT NULL REFERENCES experiments(experiment_id) ON DELETE CASCADE,
    scope         TEXT    NOT NULL,     -- 'pooled' | district_code | 'high_incidence'
    fold_id       INTEGER NOT NULL DEFAULT 0 CHECK (fold_id >= 0),   -- 0 = aggregated over all folds
    metric        TEXT    NOT NULL CHECK (metric IN (
                      'MAE','RMSE','MASE','REL_MAE_SNAIVE','REL_MAE_PERSIST','MAE_FOLD_STD',
                      'BIAS','COVERAGE','DM_STAT','DM_PVALUE',
                      'PRECISION','RECALL','F1','PR_AUC','BRIER','FIT_SECONDS')),
    value         REAL    NOT NULL,
    n_obs         INTEGER NOT NULL CHECK (n_obs >= 0),
    computed_at   TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (experiment_id, scope, fold_id, metric)
) STRICT;

CREATE TABLE IF NOT EXISTS explanations (
    explanation_id INTEGER PRIMARY KEY,
    run_id        TEXT    NOT NULL REFERENCES model_runs(run_id) ON DELETE CASCADE,
    method        TEXT    NOT NULL CHECK (method IN
                      ('permutation','shap_global','shap_local','permutation_group')),
    district_code TEXT    REFERENCES districts(district_code),   -- NULL for global
    target_week   TEXT    REFERENCES epi_weeks(week_start),      -- NULL for global
    feature_name  TEXT    NOT NULL,
    value         REAL    NOT NULL,     -- importance (MAE increase) or SHAP value
    value_std     REAL,                 -- std over permutation repeats
    feature_value REAL,                 -- input value (local SHAP only)
    CHECK ((method = 'shap_local') = (district_code IS NOT NULL AND target_week IS NOT NULL))
) STRICT;
CREATE INDEX IF NOT EXISTS ix_expl_run ON explanations (run_id, method);

-- Cumulative year-to-date totals printed in each NDCU report (used for cross-report checks).
CREATE TABLE IF NOT EXISTS report_cumulative (
    source_id     TEXT    NOT NULL REFERENCES data_sources(source_id) ON DELETE CASCADE,
    district_code TEXT    NOT NULL REFERENCES districts(district_code),
    year          INTEGER NOT NULL,
    up_to_week    INTEGER NOT NULL CHECK (up_to_week BETWEEN 1 AND 53),
    cumulative_cases INTEGER CHECK (cumulative_cases IS NULL OR cumulative_cases >= 0),
    PRIMARY KEY (source_id, district_code, year)
) STRICT;

INSERT OR IGNORE INTO schema_version (version, description)
VALUES (1, 'Initial schema: provenance, reference, source, features, modelling, evaluation');
INSERT OR IGNORE INTO schema_version (version, description)
VALUES (2, 'Real NDCU reports: dengue_reports.source_report_week, report_cumulative');
INSERT OR IGNORE INTO schema_version (version, description)
VALUES (3, 'Roadmap: 26 RDHS units, Saturday-Friday calendar, rainy_days, feature sets, software versions');


-- -----------------------------------------------------------------------------
-- Custom forecasts (dashboard "Custom forecast" page / src/forecast/custom.py)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS custom_runs (
    run_id        TEXT    PRIMARY KEY,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    label         TEXT,
    model_name    TEXT    NOT NULL CHECK (model_name IN
                      ('seasonal_naive','persistence','sarimax','random_forest','lightgbm')),
    feature_set   TEXT,                                   -- NULL for the baselines
    units_json    TEXT    NOT NULL CHECK (json_valid(units_json)),
    start_week    TEXT    NOT NULL REFERENCES epi_weeks(week_start),
    end_week      TEXT    NOT NULL REFERENCES epi_weeks(week_start),
    spec_json     TEXT    NOT NULL CHECK (json_valid(spec_json)),     -- every option chosen
    summary_json  TEXT    CHECK (summary_json IS NULL OR json_valid(summary_json)),
    software_json TEXT    CHECK (software_json IS NULL OR json_valid(software_json)),
    data_hash     TEXT,
    CHECK (end_week >= start_week)
) STRICT;

CREATE TABLE IF NOT EXISTS custom_predictions (
    run_id        TEXT    NOT NULL REFERENCES custom_runs(run_id) ON DELETE CASCADE,
    district_code TEXT    NOT NULL REFERENCES districts(district_code),
    origin_week   TEXT    NOT NULL REFERENCES epi_weeks(week_start),
    target_week   TEXT    NOT NULL REFERENCES epi_weeks(week_start),
    horizon       INTEGER NOT NULL CHECK (horizon >= 1),   -- 1 = one week ahead; >1 = recursive future step
    kind          TEXT    NOT NULL CHECK (kind IN ('backtest','future')),
    y_pred        REAL    NOT NULL CHECK (y_pred >= 0),
    y_lower       REAL,
    y_upper       REAL,
    y_true        REAL,                                    -- reported cases (backtest weeks only)
    persistence   REAL,
    seasonal_naive REAL,
    extra_json    TEXT,                                    -- normal-weather forecast, weather used, usual range
    PRIMARY KEY (run_id, district_code, target_week),
    CHECK (target_week > origin_week)
) STRICT;

INSERT OR IGNORE INTO schema_version (version, description)
VALUES (4, 'Custom forecasts: custom_runs, custom_predictions');

-- -----------------------------------------------------------------------------
-- Optional context data for custom forecasts (roadmap Stage 9). Loaded ONLY from official files
-- the researcher supplies (templates in 01_raw_sources/demographics and 01_raw_sources/hospital);
-- empty tables mean "not available" and the dashboard says so. Nothing here is generated.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS case_breakdown (
    breakdown_id  INTEGER PRIMARY KEY,
    source_id     TEXT    NOT NULL REFERENCES data_sources(source_id) ON DELETE CASCADE,
    district_code TEXT    REFERENCES districts(district_code),      -- NULL = national figures
    year          INTEGER NOT NULL CHECK (year BETWEEN 2000 AND 2100),
    dimension     TEXT    NOT NULL CHECK (dimension IN ('age_group','sex')),
    category      TEXT    NOT NULL,                                 -- e.g. '15-24' or 'Female', as in the source
    cases         INTEGER NOT NULL CHECK (cases >= 0)
) STRICT;
CREATE UNIQUE INDEX IF NOT EXISTS ux_case_breakdown
    ON case_breakdown (source_id, COALESCE(district_code, 'LK'), year, dimension, category);

CREATE TABLE IF NOT EXISTS hospitals (
    hospital_id   TEXT    PRIMARY KEY,
    hospital_name TEXT    NOT NULL,
    hospital_type TEXT,                                             -- e.g. NH, TH, PGH, DGH, BH, DH (as in source)
    district_code TEXT    NOT NULL REFERENCES districts(district_code),   -- reporting unit (RDHS)
    source_id     TEXT    NOT NULL REFERENCES data_sources(source_id) ON DELETE CASCADE
) STRICT;

CREATE TABLE IF NOT EXISTS hospital_admissions (
    hospital_id   TEXT    NOT NULL REFERENCES hospitals(hospital_id) ON DELETE CASCADE,
    year          INTEGER NOT NULL CHECK (year BETWEEN 2000 AND 2100),
    admissions    INTEGER NOT NULL CHECK (admissions >= 0),          -- dengue / DHF admissions in the year
    deaths        INTEGER CHECK (deaths IS NULL OR deaths >= 0),
    source_id     TEXT    NOT NULL REFERENCES data_sources(source_id) ON DELETE CASCADE,
    PRIMARY KEY (hospital_id, year)
) STRICT;

-- Planning ratios for expected hospital demand. NULL district_code = applies to every unit.
CREATE TABLE IF NOT EXISTS demand_assumptions (
    parameter     TEXT    NOT NULL CHECK (parameter IN ('admission_rate','mean_length_of_stay_days',
                      'hdu_share_of_admissions','fbc_tests_per_admission','ns1_tests_per_case')),
    district_code TEXT    REFERENCES districts(district_code),
    value         REAL    NOT NULL CHECK (value >= 0),
    unit          TEXT,
    source        TEXT    NOT NULL,                                 -- citation or "planning assumption: <who>"
    source_id     TEXT    NOT NULL REFERENCES data_sources(source_id) ON DELETE CASCADE,
    CHECK (parameter NOT IN ('admission_rate','hdu_share_of_admissions') OR value <= 1)
) STRICT;
CREATE UNIQUE INDEX IF NOT EXISTS ux_demand_assumptions ON demand_assumptions (parameter, COALESCE(district_code, '*'));

INSERT OR IGNORE INTO schema_version (version, description)
VALUES (5, 'Optional context: case_breakdown (age/sex), hospitals, hospital_admissions, demand_assumptions');

-- -----------------------------------------------------------------------------
-- Sentinel hospitals: weekly average midnight total of dengue patients (NDCU Weekly Dengue Update,
-- Table 3, which lists the sentinel hospitals with the highest totals that week). Hospitals are
-- linked to RDHS units by location (03_database/reference/sentinel_hospitals.csv).
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS hospital_weekly (
    hospital_id        TEXT    NOT NULL REFERENCES hospitals(hospital_id) ON DELETE CASCADE,
    week_start         TEXT    NOT NULL REFERENCES epi_weeks(week_start),
    avg_midnight_total REAL    NOT NULL CHECK (avg_midnight_total >= 0),
    raw_name           TEXT    NOT NULL,
    source_id          TEXT    NOT NULL REFERENCES data_sources(source_id) ON DELETE CASCADE,
    source_report_week TEXT    NOT NULL,
    PRIMARY KEY (hospital_id, week_start, source_id)
) STRICT;

DROP VIEW IF EXISTS v_hospital_weekly;
CREATE VIEW v_hospital_weekly AS              -- newest report per hospital-week (later reports add delayed returns)
SELECT h.hospital_id, h.hospital_name, h.hospital_type, h.district_code, x.week_start, x.avg_midnight_total, x.source_id
FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY hospital_id, week_start ORDER BY source_report_week DESC) AS rk
      FROM hospital_weekly) x
JOIN hospitals h ON h.hospital_id = x.hospital_id
WHERE x.rk = 1;

INSERT OR IGNORE INTO schema_version (version, description)
VALUES (6, 'NDCU extension (ndcu_role=extend), hospital_weekly (sentinel hospital midnight totals)');
