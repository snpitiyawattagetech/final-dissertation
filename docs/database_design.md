# Database Design

**DBMS:** SQLite 3.37+ (STRICT tables), one file per dataset: `03_database/dengue_real.db` (real) and `03_database/dengue_mock.db` (synthetic)
**Schema:** [`03_database/sql/schema.sql`](../03_database/sql/schema.sql) · **Views:** [`03_database/sql/views.sql`](../03_database/sql/views.sql) · **Tests:** [`tests/test_schema.py`](../tests/test_schema.py)

```bash
python3 -m src.db.init_db --reset          # build the DB and load the reference tables
python3 -m pytest tests/test_schema.py     # 25 database-correctness tests
```

## Why SQLite
The dataset is small (fewer than 100k rows) and the prototype has one user. A file-based database gives the most reproducibility: an examiner can rebuild the whole database with one command and no server set-up. All access goes through `src/db/connection.py` (and SQLAlchemy URLs), so the schema can move to PostgreSQL later if the system is deployed for several users.

## Entity–Relationship Diagram

```mermaid
erDiagram
    data_sources ||--o{ dengue_reports      : "provides"
    data_sources ||--o{ weather_daily       : "provides"
    data_sources ||--o{ weather_records     : "provides"
    data_sources ||--o{ population_records  : "provides"
    data_sources ||--o{ weather_stations    : "provides"

    districts ||--o{ district_aliases    : "known as"
    districts ||--o{ weather_stations    : "contains"
    districts ||--o{ dengue_reports      : "reports"
    districts ||--o{ weather_records     : "has"
    districts ||--o{ population_records  : "has"
    districts ||--o{ features            : "has"
    districts ||--o{ predictions         : "forecast for"

    epi_weeks ||--o{ dengue_reports   : "week"
    epi_weeks ||--o{ weather_records  : "week"
    epi_weeks ||--o{ features         : "origin week"
    epi_weeks ||--o{ predictions      : "origin/target week"

    weather_stations ||--o{ weather_daily : "observes"

    pipeline_runs ||--o{ qa_issues      : "logs"
    pipeline_runs ||--o{ dengue_reports : "loaded by"

    feature_sets ||--o{ features     : "defines"
    feature_sets ||--o{ experiments  : "used by"
    experiments  ||--o{ model_runs          : "one per fold"
    experiments  ||--o{ evaluation_results  : "scored by"
    model_runs   ||--o{ predictions   : "produces"
    model_runs   ||--o{ explanations  : "explained by"
```

## Table Groups

| Layer | Table | Grain | Purpose |
|---|---|---|---|
| **Provenance** | `data_sources` | source | Provenance register: URL, access date, licence, SHA-256, `is_synthetic` |
| | `pipeline_runs` | stage execution | When each ingest/clean/align/features run happened, with which config and how many rows |
| | `qa_issues` | correction | Audit trail of every mapping, drop or null, using a fixed list of issue codes |
| **Reference** | `districts` | district | ISO 3166-2:LK code, climate zone, `in_study` + required `exclusion_reason` |
| | `district_aliases` | alias | Name standardisation lookup (e.g. `kaluthara` → LK-13) |
| | `epi_weeks` | ISO week | Calendar: Monday start, week 53, seasonal sin/cos, monsoon phase |
| | `weather_stations` | station | Station → district mapping |
| **Source observations** | `dengue_reports` | district × week × version | Raw extracted value **and** cleaned integer; all revisions kept, one `is_current` |
| | `weather_daily` | station × day | Daily observations after range checks |
| | `weather_records` | district × week | Weekly aggregate, with `valid_days` |
| | `population_records` | district × year | Denominators for the secondary incidence analysis |
| **Derived** | `feature_sets` | version | Feature configuration (JSON) |
| | `features` | version × district × origin week × feature | Long-format feature store |
| **Model outputs** | `experiments` | model config | Model, phase (validation/test), parameters, window type, `is_final` |
| | `model_runs` | fold refit | Training window, git commit, data hash, seed, fit time |
| | `predictions` | run × district × target week | 1-week-ahead forecast + interval |
| | `evaluation_results` | experiment × scope × fold × metric | MAE, RMSE, MASE, DM test … (`fold_id = 0` = aggregated) |
| | `explanations` | run × method × feature | Permutation / SHAP global and local values |

## Integrity Rules Enforced by the Database

| Rule | Mechanism |
|---|---|
| Cases are whole numbers from 0 to 50,000, or NULL if invalid | `CHECK` + STRICT typing |
| The original extracted text is always kept (`'1O5'`, `'n/a'`) | `raw_value` column |
| At most one current version per district-week | partial unique index `ux_dengue_one_current` |
| Weeks are real ISO weeks starting on a Monday | FK to `epi_weeks` + `strftime('%w')` check |
| Weather values within physical ranges; tmax ≥ tmin; no `-999` | `CHECK` |
| Weekly weather with fewer than 5 valid days carries no values | table `CHECK` |
| Forecast horizon is exactly 1 week | `CHECK (target_week = date(origin_week,'+7 days'))` |
| Forecasts ≥ 0; interval contains the point forecast | `CHECK` |
| One run per experiment and fold (and district for SARIMAX) | unique expression index |
| Local SHAP rows must name a district and week | `CHECK` |
| Excluded districts must give a reason | `CHECK (in_study = 1 OR exclusion_reason IS NOT NULL)` |
| QA issue and action codes come from a fixed list | `CHECK ... IN (...)` |
| Deleting an experiment removes its runs, predictions and metrics | `ON DELETE CASCADE` |

## Design Decisions
- **Actual values are not copied into `predictions`.** `v_predictions_actuals` joins them from `dengue_reports`, so revised actuals update every error automatically and nothing is stored twice.
- **Features are stored in long format** so that adding a feature needs no schema change. The pipeline pivots to wide format in pandas.
- **Experiment → run → prediction** separates a model configuration from its rolling-origin refits, which is what the evaluation and H2 stability analysis need.
- **The data is cleaned in Python and checked again by the DB.** The cleaner sets bad values to NULL and logs them in `qa_issues`. The DB constraints are a second line of defence that rejects anything the cleaner misses.

## Views

| View | Used for |
|---|---|
| `v_dengue_current` | Modelling target (current valid counts) |
| `v_weekly_panel` | Full district × week grid joining cases, weather, population and incidence |
| `v_completeness` | Data audit; the ≥ 90% inclusion rule |
| `v_qa_summary` | QA report and dashboard "Data & limitations" page |
| `v_predictions_actuals` | Errors per prediction, error analysis |
| `v_leaderboard` | Model comparison page |
| `v_latest_forecast` | Dashboard home: next-week forecast per district |
| `v_global_importance` | Explanations page, H2 stability |

## Schema version 3 (Completion Roadmap)

- **Reporting units.** `districts` holds the 26 RDHS units. The code is the ISO 3166-2:LK district code, or
  `LK-52-AMP` / `LK-52-KAL` for the two Ampara RDHS. New columns: `unit_type`, `parent_district_code`,
  `parent_district_name` and `admin_level`.
- **Calendar.** `epi_weeks` accepts any start weekday. The columns are now `epi_year`/`epi_week`, plus `calendar` (`iso` | `sat_fri`).
  Labels follow the ISO principle for every start day: the year containing the middle day of the period.
- **Dengue.** `dengue_reports.source_week_label` keeps the label printed in the source. NDCU PDF rows are stored with
  `is_current = 0` (cross-check) and are compared in `v_ndcu_crosscheck`.
- **Weather.** `weather_daily.tmean_c` and `weather_records.rainy_days` were added. Weekly `tmax_c`/`tmin_c` are the weekly extremes.
- **Run records.** `experiments.feature_set` and `features_json` hold the exact feature list; `model_runs.software_json` holds package versions.
- **Roadmap views.** `weekly_dengue`, `geography` and `population`. `v_ablation` compares feature sets; `v_leaderboard`
  and `v_predictions_actuals` show the main feature set only.
- **QA codes.** `LABEL_MISMATCH` (the source week label differs from the calendar) and `CROSSCHECK_DIFF` (NDCU differs from the primary dataset).

## Custom forecasts and optional context data (schema v4–v5)

| Table | Contents |
|---|---|
| `custom_runs` | one saved custom forecast: model, feature set, units, period, full spec (incl. weather scenario), summary, software versions, data hash |
| `custom_predictions` | its weekly rows (backtest / future), interval, baselines; `extra_json` holds the normal-weather forecast, weather used and the usual range |
| `case_breakdown` | official dengue cases by `age_group` or `sex`, per unit or national (`district_code` NULL), per year |
| `hospitals`, `hospital_admissions` | official dengue admissions (and deaths) per hospital and year, each hospital linked to its RDHS unit |
| `demand_assumptions` | planning ratios (admission rate, length of stay, HDU share, tests per admission / case) with a required source |

The context tables are filled only from researcher-supplied files (`01_raw_sources/demographics`, `01_raw_sources/hospital`;
templates are never loaded). They are not model inputs, so loading them does not retrain any model. Re-loading a changed
file replaces the rows of its previous version (cascade from `data_sources`). Older databases receive the new tables and
columns when the pipeline or the Custom forecast page opens them (`create_schema`, additive only).
