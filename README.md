# Explainable One-Week-Ahead Dengue Forecasting for Sri Lankan Reporting Units

MSc Computer Science dissertation project (COM752). The prototype forecasts weekly **reported** dengue cases one week
ahead for the **26 RDHS reporting units** of Sri Lanka (2011–2025). It compares five models, each against the
baselines: the previous-week baseline, the seasonal-naive baseline, SARIMAX, Random Forest and LightGBM. Evaluation
uses rolling-origin validation, and a feature-set ablation tests cases only → + rainfall → + all weather → full. The
models are explained with permutation importance and SHAP, and the results are shown in a Streamlit dashboard.

> ⚠️ This prototype supports surveillance and preparedness. It is not a diagnosis, treatment, hospital-admission, or
> legal-enforcement system.

## Folder layout (project roadmap)

| Folder | Contents |
|---|---|
| `01_raw_sources/` | Original files, unchanged: `dengue/weekly_dengue_2011_2025.csv`, NDCU PDFs; `weather/weather_daily_nasa_power_2011_2025.csv`; `population/` (template, to fill); `hospital/`, `environment/` (optional, empty); `mock_synthetic/` (synthetic test data) |
| `02_processed_data/` | Cleaned and aligned tables as CSV: weekly dengue, weekly weather, panel, model-ready features, coverage, dictionary |
| `03_database/` | `sql/schema.sql`, `sql/views.sql`, `reference/` (26 units, label aliases), `dengue_real.db`, `backups/` |
| `04_reports/` | Reports from roadmap §13: inventory, dictionary, data quality, coverage, geography, weather alignment, descriptive, model-ready, model evaluation, explanation |
| `05_figures/` | Figures used by the reports |
| `06_notebooks/` | (exploratory notebooks, optional) |
| `07_model_results/` | Leaderboards, per-unit metrics, ablation, folds, predictions, explanation CSVs |
| `08_dashboard/` | Streamlit app |

Mock (synthetic) outputs go to `_mock/` sub-folders and to `03_database/dengue_mock.db`. They are for pipeline tests only.

## Quick start

```bash
make setup        # Python 3.13 venv + dependencies
make real         # REAL data: ingest → align → audit → features → train (+ ablation) → explain → reports
make app          # dashboard at http://localhost:8501
make test         # unit tests (+ dashboard smoke tests once the mock DB exists: `make all`)
make backup       # copy the validated database to 03_database/backups/
```

`make rebuild` deletes `03_database/dengue_real.db` and rebuilds it from `01_raw_sources/`. `make reports` regenerates
the reports only.

## Data

| Source | Use | Notes |
|---|---|---|
| Weekly dengue cases by RDHS, 2011-01-01 → 2025-12-19 (file note: derived from CRAN *denguedatahub*) | **Primary** target series | Saturday–Friday weeks. The source's year/week labels drift, so the dates are the key and the labels are kept in `source_week_label`. No deaths. |
| NASA POWER daily weather, one grid point per RDHS | Rainfall, rain days, temperature (mean/max/min), humidity | Aggregated to the dengue weeks (at least 5 valid days per week) |
| NDCU *Weekly Dengue Update* PDFs | **Cross-check up to 2025-12-13, then the data** (`real_data.ndcu_role: extend`) | A different notification system (NaDSys). For weeks the CSV covers they are compared in `v_ndcu_crosscheck` (2025: NDCU totals +1.6%, r = 0.98). For later weeks the newest report's value becomes current (`promote_ndcu`), so the series runs to the latest report. All 50 reports for 2026 are in `01_raw_sources/dengue/ndcu_2026/` (downloaded from dengue.health.gov.lk/weekly-report). Table 3 (sentinel hospitals' average midnight totals) is read into `hospital_weekly`. |
| NASA POWER 2026 extension | Weather after 2025 | `01_raw_sources/weather/weather_daily_nasa_power_2026.csv`, downloaded with `python -m src.ingest.nasa_power --start 2026-01-01 --end <date>` at the same grid points (identical to the main file on overlapping days). |
| Population (DCS / Annual Health Bulletin) | Incidence per 100,000 | **Not yet supplied.** Fill `01_raw_sources/population/population_rdhs_TEMPLATE.csv` and re-run `make real`. |

Units: 24 RDHS that equal districts (ISO 3166-2:LK codes), plus Ampara (`LK-52-AMP`) and Kalmunai (`LK-52-KAL`),
both in Ampara district. The roadmap tables are SQL views: `weekly_dengue`, `geography`, `population`, `data_sources`.

## Pipeline

| Stage | Code | Output |
|---|---|---|
| Database + reference (26 units, aliases, Saturday–Friday calendar) | `src/db/init_db.py` | districts, district_aliases, epi_weeks |
| Dengue CSV ingest + validation | `src/ingest/real_csv.py` | dengue_reports, data_sources, qa_issues |
| Weather ingest + daily → weekly alignment | `src/ingest/real_csv.py`, `src/pipeline/align.py` | weather_daily, weather_records |
| Audit + inclusion rule (≥ 90% weeks observed) | `src/quality/audit.py` | districts.in_study |
| Leakage-safe features (origin-relative names, feature sets) | `src/features/build.py` | features |
| Rolling-origin training, baselines, ablation | `src/models/`, `src/evaluation/` | experiments (feature list), model_runs (software versions), predictions, evaluation_results |
| Explanations + stability | `src/explain/` | explanations |
| Reports and figures | `src/reports/generate.py` | `04_reports/`, `05_figures/`, `02_processed_data/`, `07_model_results/` |
| Dashboard | `08_dashboard/dashboard.py` | evaluation results, custom forecasts, NDCU upload page |

All settings are in `config/config.yaml`. The plan is in `PROJECT_PLAN.md`, and the database design is in `docs/database_design.md`.

## Custom forecasts

Dashboard → **Page → Custom forecast**. The page has three steps:
1. Choose the reporting units (with an optional province filter), the model and the input features.
2. Choose any date range. The earliest start leaves 2 years of training data; the latest end is 52 weeks after the last observed week.
3. Optionally set the training start, an expanding or sliding window, how often to refit, and the interval level.

Then press **Run forecast**.

- **Weeks with reported cases** are real one-week-ahead backtests: the model only sees data up to the week before.
  They are scored with MAE and RMSE, compared with both baselines, and checked for interval coverage.
- **Weeks after the data ends** are forecast recursively: each forecast becomes the input for the next week. Weather
  after the end of the weather data is replaced by each unit's weekly climatology. Intervals widen by √h (approximate).
- **Intervals** are calibrated per unit on the model's stored out-of-sample forecasts made before the chosen period.
- **Explanations:** LightGBM and Random Forest show SHAP contributions overall and for any single week.
- **Saving:** runs can be downloaded as CSV, or saved (`custom_runs` and `custom_predictions` tables) and reopened later.

- **Weather for future weeks:** use normal weather for the time of year, a what-if scenario (rainfall %,
  temperature °C, humidity points), or an uploaded weather outlook CSV. Only weeks without observed weather change, and
  the normal-weather forecast is shown next to the scenario.
- **Result tabs:**
  - **Forecast:** chart with the usual range, the interval and rainfall.
  - **District-wise:** totals, peaks and weeks above the usual range per unit.
  - **Past history:** yearly totals, every year by week of year, and the same weeks in earlier years.
  - **Age & gender**, **Hospitals & demand**, **Explanation**, and **Table**.
- **Age, gender and hospital views** need official figures. The weekly RDHS data has totals only, so these views
  say "not available" until you fill the templates in `01_raw_sources/demographics/` and `01_raw_sources/hospital/`
  (each folder has a README) and run `make real`. The forecast is then split by the observed shares: an apportioned
  estimate, not a separate model.
- **Loaded age and sex figures:** `01_raw_sources/demographics/dengue_cases_by_age_sex_published.csv` holds published
  national figures: sex for 2024 (Annual Health Bulletin, via Ceylon Med J 2026) and age bands 0-8, 9-18 and 19+ for
  2012 and 2018 (PLoS NTD 2021). The full citations and limitations are in the folder's README.
- **Period presets:** next 3 months (the default), next 6 months, last 6 months scored plus next 3 months, or any
  dates. CLI: `--next-weeks 13`.
- **Forecasting 2027:** the data now runs to the week of 2026-12-05 (NDCU reports), so "Next 3 / 6 / 12 months"
  covers December 2026 to December 2027. Uploading the next Weekly Dengue Update moves it forward by a week. The
  evaluation results (Forecasts page) are unchanged: they cover 2011–2025 (CSV) only.
- **Hospital-wise (sentinel hospitals):** for each of the 63 sentinel hospitals listed in NDCU Table 3, the page shows
  its weekly average midnight total of dengue patients in 2026 and an expected value. The expected value is the unit's
  forecast multiplied by that hospital's beds per weekly case (its listed weeks in the last 26 weeks). Hospitals are
  linked to RDHS units in `03_database/reference/sentinel_hospitals.csv`.
- **Expected hospital demand** (admissions, occupied beds, HDU beds, FBC/NS1 tests) uses planning ratios. These come
  from the assumptions file, from an admission rate derived from hospital admissions, or are typed on the page and
  labelled as user assumptions. There are no built-in defaults.

The same forecast can be run from the command line:

```bash
.venv/bin/python -m src.forecast.custom --source real --units LK-11 LK-52-KAL --model lightgbm \
    --start 2025-10-01 --end 2026-02-28 [--feature-set cases_only] [--refit-every 4] [--csv out.csv] [--save] \
    [--weather adjust --rain-pct 30 --temp-delta 0.5] [--weather outlook --outlook outlook.csv]
```

## Still needed from the researcher

- Official **population** figures per RDHS (template provided).
- Verify the dengue dataset's provenance and licence (denguedatahub / Ministry of Health source) and record the access date.
- Dashboard **screenshots**, a **GitHub** repository and a **Streamlit Community Cloud** URL (these need your accounts).
