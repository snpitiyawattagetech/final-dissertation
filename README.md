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
| NDCU *Weekly Dengue Update* PDFs | **Cross-check only** | A different notification system; does not match the primary series week for week. Stored with `is_current = 0` and compared in `v_ndcu_crosscheck`. |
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
| Dashboard | `08_dashboard/dashboard.py` | read-only, plus NDCU upload page (cross-check) |

All settings are in `config/config.yaml`. The plan is in `PROJECT_PLAN.md`, and the database design is in `docs/database_design.md`.

## Still needed from the researcher

- Official **population** figures per RDHS (template provided).
- Verify the dengue dataset's provenance and licence (denguedatahub / Ministry of Health source) and record the access date.
- Dashboard **screenshots**, a **GitHub** repository and a **Streamlit Community Cloud** URL (these need your accounts).
