# Implementation Project Plan
## Explainable ML Prototype for District-Level Dengue Forecasting in Sri Lanka

| | |
|---|---|
| Module | COM752 — MSc Computer Science Dissertation |
| Source document | Dissertation Proposal (S21003629) |
| Duration | 8 weeks (per proposal §7) |
| Target | Weekly **reported** dengue cases, **1 week ahead**, per district |
| Status of data | Development starts on **synthetic mock data** (`data/mock/`) and switches to real public data once the Week 1–2 audit is complete |

---

## 1. Scope at a Glance

**In scope (core):** data audit, provenance register, relational DB, leakage-safe Python pipeline, 4 models (Seasonal-naive, SARIMA(X), Random Forest, Gradient Boosting), rolling-origin evaluation (MAE primary, RMSE/MASE secondary), permutation importance + SHAP with stability analysis, Streamlit dashboard, tests, dissertation.

**Optional (cut first if time runs short; proposal §7):** stakeholder usability sessions → choropleth map with real boundaries → secondary risk classification → population-normalised incidence.

**Out of scope:** individual risk, clinical outcomes, serotypes, mosquito data, official alerting, deep learning.

---

## 2. Objectives → Work Packages → Deliverables

| # | Proposal objective | Work package | Deliverable (evidence) |
|---|---|---|---|
| O1 | Literature review | WP0 | Literature matrix (`docs/literature_matrix.xlsx`), Ch. 2 draft |
| O2 | Data feasibility audit | WP1 | `docs/data_feasibility_report.md`, `reports/audit/*.html` |
| O3 | Define districts, period and target | WP1 | `config/study.yaml` + decision log entry |
| O4 | Relational database | WP2 | `sql/schema.sql`, `src/db/`, DB tests |
| O5 | Leakage-safe pipeline | WP3–WP4 | `src/pipeline/`, `src/features/`, leakage tests |
| O6 | Compare 4 models | WP5 | `src/models/`, `model_runs` + `predictions` tables |
| O7 | MAE / RMSE / MASE evaluation | WP6 | `evaluation_results` table, `reports/evaluation.md` |
| O8 | Permutation importance + SHAP | WP7 | `reports/explainability.md`, stability metrics |
| O9 | Streamlit dashboard | WP8 | `app/` (multi-page Streamlit) |
| O10 | Quality, reproducibility and usability assessment | WP9 | pytest report, reproducibility check, usability results |
| O11 | Limitations and recommendations | WP10 | Dissertation Ch. 6–7 |

---

## 3. System Architecture

```
 ┌──────────────── Sources ─────────────────┐
 │ NDCU weekly PDFs │ Met. daily │ DCS pop. │   (mock: data/mock/*.csv)
 └────────┬─────────┴─────┬──────┴────┬─────┘
          ▼               ▼           ▼
   [1] INGEST  ── raw files archived (data/raw/<source>/<access_date>/) + SHA-256 hash
          │                          → data_sources (provenance register)
          ▼
   [2] VALIDATE & CLEAN ── alias mapping, type coercion, range checks, dedup/revisions
          │                → dengue_reports / weather_records / population_records
          │                → qa_issues (every correction logged with a reason code)
          ▼
   [3] ALIGN ── daily weather → ISO epi-week per district (≥5/7 valid days)
          ▼
   [4] FEATURES ── lags, shifted rolling stats, seasonality, district id → features
          ▼
   [5] MODEL + ROLLING-ORIGIN EVAL ── model_runs, predictions, evaluation_results
          ▼
   [6] EXPLAIN ── permutation importance, SHAP (global + local), stability
          ▼
   [7] STREAMLIT DASHBOARD (read-only from the DB)
```

Each stage is a CLI command (`python -m src.cli <stage>`) and is driven by `config/*.yaml`. The full rebuild is `make all`. Each stage reads only from the DB or the previous stage's outputs, so any stage can be re-run on its own.

---

## 4. Repository Structure

```
dengue-forecast-lk/
├── README.md                 # setup, how to reproduce, disclaimer
├── PROJECT_PLAN.md
├── Makefile                  # make data | db | features | train | evaluate | explain | app | test | all
├── pyproject.toml            # pinned deps (uv / pip-tools lock file)
├── config/
│   ├── study.yaml            # districts, study period, target, horizon
│   ├── features.yaml         # lag sets, rolling windows
│   ├── models.yaml           # hyperparameter grids
│   └── validation.yaml       # fold origins, refit frequency, test period
├── data/
│   ├── mock/                 # synthetic data (committed)
│   ├── raw/                  # real downloads (git-ignored, hashed in register)
│   ├── interim/              # extracted PDF tables
│   └── processed/
├── sql/
│   ├── schema.sql            # DDL (SQLite & PostgreSQL compatible)
│   └── views.sql             # v_model_matrix, v_latest_forecast, v_leaderboard
├── src/
│   ├── cli.py
│   ├── config.py
│   ├── db/                   # connection, repository functions
│   ├── ingest/               # dengue_pdf.py, weather.py, population.py
│   ├── quality/              # checks.py, audit_report.py
│   ├── pipeline/             # clean.py, align.py
│   ├── features/             # build.py (pure, origin-aware functions)
│   ├── models/               # base.py, seasonal_naive.py, sarima.py, rf.py, gbm.py
│   ├── evaluation/           # splits.py, metrics.py, stats_tests.py
│   └── explain/              # permutation.py, shap_utils.py, stability.py
├── notebooks/                # 01_audit, 02_eda, 03_models, 04_errors, 05_explain
├── app/                      # Streamlit: Home.py + pages/
├── tests/                    # unit, data, db, leakage, app smoke tests
├── reports/                  # generated figures/tables for the dissertation
├── docs/                     # data dictionary, decision log, dev log, feasibility report
└── scripts/generate_mock_data.py
```

---

## 5. Technology Stack

| Concern | Choice | Notes |
|---|---|---|
| Language | Python **3.11** (proposal §9) | The machine currently has 3.9.6; install 3.11 with `uv` or `pyenv` |
| Data | pandas 2.x, NumPy | |
| PDF extraction | `pdfplumber` (fallback `camelot`), with manual verification | Only needed for real NDCU reports |
| DB | **SQLite** for development and the submission; SQLAlchemy Core so PostgreSQL also works | SQLite keeps the project reproducible with one file |
| Stats | statsmodels (SARIMAX), pmdarima (optional order search) | |
| ML | scikit-learn (RandomForest, permutation importance), **LightGBM** (gradient boosting) | LightGBM has native categorical support and fast TreeSHAP |
| XAI | `shap` (TreeExplainer) | |
| Viz / app | Streamlit, Plotly, Folium/GeoPandas (optional map) | |
| Quality | pytest, pytest-cov, `pandera` (dataframe schemas), ruff | |
| Repro | git + GitHub, lock file, fixed seeds, `make all` | |

---

## 6. Data Plan

### 6.1 Study definition (initial; confirmed in Week 1 audit)

| Item | Value |
|---|---|
| Unit of analysis | district × ISO 8601 epidemiological week (Mon–Sun) |
| Candidate districts | Colombo, Gampaha, Kalutara, Kandy, Galle, Matara, Jaffna, Batticaloa, Kurunegala, Ratnapura (wet, intermediate and dry zones) |
| Inclusion rule | ≥ 90% non-missing target weeks over the study period and no gap > 4 consecutive weeks |
| Study period | 2018-W01 → 2025-W52 (418 weeks; 2020 has W53) |
| Target `y(t+1)` | reported cases in the week after the forecast origin `t` |
| Secondary | incidence per 100k (only if denominators are suitable) |

> **Week convention:** the epi-week convention used in the NDCU reports must be checked in Week 2. If it is not ISO, `src/pipeline/align.py::epiweek()` is the only place to change.

### 6.2 Mock data (available now)

`python3 scripts/generate_mock_data.py --seed 42` writes `data/mock/`. See `data/mock/README.md` for the full data dictionary.

| Mock file | Rows | Realism features |
|---|---|---|
| `dengue_weekly_raw.csv` | ~4.2k | National pattern (2019 and 2023 peaks, 2020–21 low), lagged rainfall effect (peak r at ~6 weeks), autocorrelation, over-dispersed counts |
| `weather_daily_raw.csv` | ~29k | Monsoon climatology by zone, realistic temperature and humidity ranges |
| `population_district_raw.csv` | 80 | 2024-census-scale magnitudes with growth |
| `districts.csv`, `district_aliases.csv`, `data_sources.csv` | — | Lookups and the seed provenance register |

**Deliberately injected problems** (so the QA work produces real findings): name variants, missing weeks, a 3-week reporting gap, revised duplicates, exact duplicates, invalid strings and OCR errors, `-999` sentinels, a station outage, and temperature spikes. `data/mock/_truth/` holds the clean truth and an issue log, so tests can check that the cleaner recovers it.

### 6.3 Real data sources (to be acquired in Weeks 1–2)

| Dataset | Source | Acquisition | Fallback |
|---|---|---|---|
| Dengue | NDCU weekly reports (dengue.health.gov.lk) | Download PDFs → `pdfplumber` → `data/interim/` → manual check of 5% of tables against the printed totals | Narrow the period or districts to what can be extracted reliably |
| Weather | Dept. of Meteorology station data | Request or download; record the licence | ERA5-Land (Copernicus, CC-BY) or CHIRPS rainfall, averaged over each district's area |
| Population | Dept. of Census & Statistics | Mid-year estimates table | Drop the secondary incidence analysis |
| Boundaries | HDX / OCHA COD-AB Sri Lanka (admin-2) | GeoJSON | Centroid bubble map using `districts.csv` |

### 6.4 Switching from mock to real data

1. Put the real files in `data/raw/...` and add rows to the provenance register.
2. Write or adjust the ingest adapters so they produce **the same canonical columns** as the mock files.
3. Set `data.source: real` in `config/study.yaml`.
4. Run `make all`. All downstream code, tests and the dashboard stay the same.
5. Keep the mock results as a pipeline-validation appendix. Report **only** real-data results as findings.

---

## 7. Database Design (SQLite) ✅ implemented

**Decision:** SQLite (single file `data/dengue.db`); SQLAlchemy-compatible, so it can move to PostgreSQL later. Reasons are given in `docs/database_design.md`.

| Artefact | Path |
|---|---|
| DDL: 18 tables (STRICT), constraints, indexes | `sql/schema.sql` |
| Views: 8 (panel, completeness, leaderboard, latest forecast …) | `sql/views.sql` |
| Build + reference data loader | `python3 -m src.db.init_db --reset` |
| Connection helper (turns on foreign keys) | `src/db/connection.py` |
| Design doc + ER diagram + integrity rules | `docs/database_design.md` |
| 25 DB-correctness tests (all passing) | `tests/test_schema.py` |

Table layers: **provenance** (`data_sources`, `pipeline_runs`, `qa_issues`) → **reference** (`districts`, `district_aliases`, `epi_weeks`, `weather_stations`) → **source** (`dengue_reports`, `weather_daily`, `weather_records`, `population_records`) → **derived** (`feature_sets`, `features`) → **model outputs** (`experiments`, `model_runs`, `predictions`, `evaluation_results`, `explanations`).

---

## 8. Pipeline Stages

| Stage | Key rules | Output |
|---|---|---|
| **Ingest** | Never modify the raw files. Hash each file and register it in `data_sources`. | raw tables |
| **Clean: dengue** | trim + lowercase → alias lookup (unknown name → **error**); `raw_value` → int with regex `^\d+$`, else NULL + QA issue; values above the plausibility cap (99.9th percentile × 5) → NULL + QA issue; exact duplicates dropped; highest `report_version` → `is_current` | `dengue_reports` |
| **Clean: weather** | `-999` → NULL; tmax outside 15–42, tmin outside 10–32, rain < 0 or > 500 mm/day → NULL; all logged | daily clean |
| **Align** | daily → ISO week per district; sum rain, mean temperature and humidity; NULL if `valid_days < 5` | `weather_records` |
| **Gaps** | The target is **never imputed**. Weeks with a missing target are excluded from training and scoring. Missing predictors are imputed *inside* the model pipeline, fitted on the training fold only | — |
| **QA report** | completeness heatmap (district × week), issue counts by type, revision summary | `reports/audit/qa_report.html` |

**Acceptance check on mock data:** after cleaning, `dengue_reports(is_current)` matches `_truth/dengue_weekly_truth.csv` on every row that was not deliberately removed or invalidated, and the QA issue counts match `_truth/injected_issues.json`.

---

## 9. Feature Engineering (`config/features.yaml`)

All features for a target week `t+1` use information up to and including origin week `t` only.

| Group | Features |
|---|---|
| Case lags | `cases_lag1..lag4`, `cases_lag8`, `cases_lag52` (same week last year) |
| Rolling (shifted) | `cases_roll4_mean`, `cases_roll8_mean`, `cases_roll4_std`, `cases_growth = lag1/lag2` (log ratio) |
| Weather lags | `rain_lag{2..8}`, `rain4_sum_lag{4,6,8}`, `tmean_lag{2..6}`, `rh_lag{2..6}` |
| Seasonality | `woy_sin`, `woy_cos` (week of year), `monsoon_phase` (SW / inter / NE) |
| District | `district_code` (categorical in LightGBM; one-hot in RF), `climate_zone` |
| Secondary | `incidence_lag1` per 100k (population analysis only) |

**Leakage controls (each one has a unit test):**
1. `build_features(df, origin)` is a pure function. A test changes every value after `origin` and asserts that the features do not change.
2. Rolling windows always use `.shift(1)` relative to the target.
3. Scalers, imputers and feature selection sit inside a scikit-learn `Pipeline` that is fitted per fold.
4. Hyperparameters are tuned on validation folds only. The test period is used once.

Feature selection: start from the literature-based set above. Prune only with training-fold permutation importance (drop features whose importance is ≤ 0 in at least 80% of folds). Log the decision in `docs/decision_log.md`.

---

## 10. Models (`src/models/`, common `fit(train) / predict(X_origin)` interface)

| Model | Implementation | Design |
|---|---|---|
| **Seasonal-naive** (primary baseline) | custom | ŷ(t+1) = y(t+1−52). Also report the persistence naive ŷ = y(t), because for 1-week-ahead forecasts it is often the harder baseline to beat |
| **SARIMA(X)** | statsmodels `SARIMAX` per district on `log1p(y)` | Weekly s = 52 seasonal ARIMA is slow and unstable, so use ARIMA(p,d,q) + **Fourier terms** (K = 1–3) + optional exogenous lagged rain and temperature. Choose the order by AIC on the first training window and keep it fixed afterwards |
| **Random Forest** | `RandomForestRegressor` (pooled district-week) | Target `log1p(y)` (back-transformed); grid: `n_estimators` {300, 600}, `max_depth` {None, 10, 20}, `min_samples_leaf` {1, 5, 10}, `max_features` {0.33, 0.6, 1.0} |
| **Gradient boosting** | **LightGBM** (pooled) | objective {`l1`, `poisson`, `tweedie`}; `num_leaves` {15, 31}, `learning_rate` {0.03, 0.1}, `n_estimators` with early stopping on the inner validation set, `min_child_samples` {10, 30}. Fallback: sklearn `HistGradientBoostingRegressor` |

Prediction intervals: SARIMAX gives native intervals. RF/LGBM use quantile models (LGBM `objective=quantile`) or empirical residual quantiles from the validation folds. The dashboard shows a band with a caveat.

---

## 11. Validation Design (`config/validation.yaml`)

```
2018-W01..W12 ─ warm-up, dropped (short lags/rolling windows undefined).
               cases_lag52 is NaN throughout 2018: LightGBM handles NaN natively; RF imputes inside its pipeline.
2018 ────────────────── 2021 │ 2022 ──── 2023 │ 2024 ──────── 2025
      initial training        │ VALIDATION     │ TEST (held out, used once)
                              │ rolling origin │ rolling origin
```

- **Expanding window, rolling origin.** At each origin, train on all data up to that origin and predict 1 week ahead. To control cost, **refit every 4 weeks** and predict the 4 one-step-ahead targets that follow. Each prediction uses only data available at its own origin; features are updated weekly and model parameters are frozen between refits.
- **Validation:** 2022-W01 → 2023-W52, about 26 refit folds. Used to tune hyperparameters and choose the feature set.
- **Test:** 2024-W01 → 2025-W52, about 26 refit folds, run once with the frozen configuration.
- Sensitivity check: sliding window (last 3 years only) compared with expanding window. COVID-period years 2020–21 included or excluded.

### Metrics (`src/evaluation/metrics.py`)

| Metric | Level |
|---|---|
| **MAE** (primary) | pooled, per district, per fold |
| RMSE | pooled, per district |
| MASE (scaled by in-sample seasonal-naive MAE) and relative MAE vs. seasonal-naive / persistence | pooled, per district |
| Fold-to-fold std of MAE | stability |
| MAE in high-incidence weeks (y > training 90th percentile per district) | outbreak performance |
| Fit/predict time, minimum data needed | cost |
| *(optional)* Precision, recall, F1, PR-AUC and calibration for "high week" (threshold from training data) | secondary |

### Hypothesis testing
- **H1** (some model beats seasonal-naive on MAE): **Diebold–Mariano test** with the Harvey–Leybourne–Newbold correction, on absolute-error loss, pooled and per district, with Holm correction across models. Robustness check: moving-block bootstrap 95% CI of the MAE difference.
- **H2** (lowest-error model ≠ most stable explanations): for each model and fold, rank features by importance. Measure stability as the **mean pairwise Spearman ρ** of rankings across folds, plus **Kendall's W**, plus top-5 Jaccard overlap. Compare the MAE ranking with the stability ranking.

Results that do not support H1 or H2 are reported as they are (proposal §3.2).

---

## 12. Explainability (`src/explain/`)

| Output | Method | Scope |
|---|---|---|
| Global comparison across all 4 models | `sklearn.inspection.permutation_importance` on each test fold (MAE scorer, 20 repeats) | all models (SARIMAX limited to its exogenous variables) |
| Global, tree models | SHAP TreeExplainer: mean \|SHAP\| bar plot and beeswarm | RF, LGBM |
| Local | SHAP waterfall for a selected district-week (also shown in the dashboard) | RF, LGBM |
| Dependence | SHAP dependence for `rain4_sum_lag6`, `cases_lag1`, `tmean_lag4` | LGBM |
| Stability | Spearman ρ / Kendall's W / Jaccard across folds and districts | all |
| Correlated features | Group importance (all case lags together, all rain lags together) to deal with shared credit | all |

Reporting rule: describe explanations as **model associations, not causes** (proposal §4.4).

*Expected sanity check on mock data:* `cases_lag1` should rank highest, followed by a 4–8 week rain lag. The simulator was built that way, so this is a correctness test of the XAI code.

---

## 13. Streamlit Dashboard (`08_dashboard/`)

Every page shows a persistent banner: **"Research prototype — not an official dengue alert or public-health advice."**

| Page | Content |
|---|---|
| **Home / Overview** | selectors for district and forecast week; KPI tiles (latest observed, next-week forecast with interval, change vs. last week); which district has the highest predicted cases |
| **Trends** | historical weekly cases vs. forecasts (Plotly line with interval band), rainfall overlay, year-on-year comparison |
| **District comparison** | ranked bar chart of next-week forecasts; small multiples; map (Folium choropleth or centroid bubbles) |
| **Model comparison** | leaderboard (MAE / RMSE / MASE, pooled and per district), MAE per fold over time, DM-test results |
| **Explanations** | global importance (permutation and SHAP), local SHAP waterfall for the selected district-week, stability heatmap |
| **Data & limitations** | provenance register, completeness heatmap, QA issue summary, target definition, limitations, and a "mock data" badge when `is_synthetic` |

Technical notes: reads only from the DB through cached queries (`st.cache_data`). If the DB is missing it shows a friendly error. All charts use one consistent colour per model.

---

## 14. Testing & Evaluation (WP9)

| Dimension (proposal §6.10) | How it is checked | Pass criterion |
|---|---|---|
| Predictive performance | §11 protocol | Results tables produced; H1 and H2 tested |
| Data quality & reproducibility | Cleaner checked against `_truth/`; `make all` on a fresh clone gives identical metrics (fixed seeds, data hash) | 100% of injected issues detected; metrics reproduce to 1e-6 |
| Database correctness | `tests/db/` (constraints, FKs, reconciliation, views) | all pass |
| Software functionality | pytest unit tests (features, metrics, splits, models) + Streamlit `AppTest` smoke tests for each page | ≥ 80% line coverage on `src/` |
| Leakage | the future-perturbation test (§9) for every feature | all pass |
| Basic usability | 5–10 participants (after ethics approval), 5 structured tasks + SUS questionnaire | report task success, time and SUS score |

**Usability tasks:** (1) find the forecast week; (2) find the district with the highest predicted cases; (3) compare two districts; (4) name the top 2 contributing features for a forecast; (5) say whether the output is official advice.

---

## 15. Week-by-Week Schedule

Each week ends with a **supervisor checkpoint** and a development-log entry (`docs/dev_log.md`).

### Week 1: Scope, audit and set-up
- [ ] Repo, `pyproject.toml`, Makefile, CI (GitHub Actions: ruff + pytest)
- [ ] Generate mock data, write a skeleton of `src/` with the CLI
- [ ] Literature search; literature matrix (about 25–35 sources: dengue and climate in Sri Lanka, ARIMA/ML forecasting, time-series cross-validation, SHAP stability, decision-support design)
- [ ] **Feasibility audit** of NDCU, Met. Dept and DCS: coverage, format, licence, district naming, PDF extraction effort (time one year of extraction)
- [ ] Confirm whether ethics approval is needed for usability testing; submit the form if so
- **Deliverable:** `config/study.yaml` finalised, `docs/data_feasibility_report.md`, provenance register v1
- **Exit criterion:** district set and study period fixed, with documented reasons

### Week 2: Data collection and provenance
- [ ] Download or request the real data; archive the raw files with hashes
- [ ] Build the PDF extractor; manually verify a 5% sample against the report totals
- [ ] Define and test the epi-week convention
- [ ] Fall back to ERA5/CHIRPS if station data is unavailable (decision log)
- **Deliverable:** raw archive, provenance register v2, literature matrix complete
- **Exit criterion:** real dengue series for at least 5 districts extracted; otherwise continue on mock data and narrow scope

### Week 3: Cleaning, alignment and database
- [ ] `sql/schema.sql`, `src/db/`, load scripts
- [ ] Cleaners and QA checks (validated first against mock `_truth/`)
- [ ] Weekly weather alignment; QA report with completeness heatmap
- [ ] DB tests
- **Deliverable:** cleaned DB, data dictionary, SQL scripts, QA report
- **Exit criterion:** `make db` loads mock and real data with all DB tests passing

### Week 4: Features, EDA and validation set-up
- [ ] `build_features()` + leakage tests
- [ ] EDA notebook: seasonality, lag cross-correlation (cases vs. rain/temperature by district), ACF/PACF, outbreak years
- [ ] `splits.py` (rolling-origin generator) + metrics + baselines (seasonal-naive and persistence)
- **Deliverable:** feature pipeline, EDA figures, `docs/validation_plan.md` (frozen before model tuning)
- **Exit criterion:** baseline MAE on the validation folds stored in `evaluation_results`

### Week 5: Model training
- [ ] SARIMAX per district (order search, Fourier terms, exogenous weather)
- [ ] RF and LightGBM pooled models with hyperparameter search on the validation folds
- [ ] Log every run (`model_runs` with git commit and data hash)
- **Deliverable:** trained models, initial validation leaderboard
- **Exit criterion:** all 4 models produce predictions for every validation fold

### Week 6: Final evaluation and explainability
- [ ] Freeze the configuration → **run the test period once**
- [ ] Metrics by district, fold and high-incidence weeks; DM tests (H1)
- [ ] Error analysis: largest misses, outbreak onset lag, district effects
- [ ] Permutation importance, SHAP, stability metrics (H2)
- **Deliverable:** final evaluation tables and figures, explainability report
- **Exit criterion:** results chapter can be drafted from `reports/`

### Week 7: Dashboard and testing
- [ ] Streamlit pages (§13), with the banner and limitations page
- [ ] AppTest smoke tests, coverage ≥ 80%, reproducibility test on a fresh clone
- [ ] Usability sessions (if approved), or a heuristic self-evaluation if not
- **Deliverable:** working dashboard, test report, usability findings
- **Exit criterion:** demo runs end-to-end from `make all && make app`

### Week 8: Write-up and submission
- [ ] Dissertation chapters (see §17), references, appendices (data dictionary, schema, QA report, mock-data validation)
- [ ] README (setup, reproduce, disclaimer), tag release `v1.0`, recorded demo
- **Deliverable:** final dissertation, repository, demonstration

**Ongoing writing:** draft the methodology during Weeks 3–4 and the results during Week 6, so that Week 8 is for editing rather than first drafts.

---

## 16. Risk Register

| Risk | Likelihood | Impact | Mitigation / contingency |
|---|---|---|---|
| NDCU data only in PDFs; extraction is slow or error-prone | High | High | Time it in Week 1; extract the minimum years and districts; verify a 5% sample; mock data keeps development moving |
| Station weather unavailable or restricted by licence | Medium | Medium | ERA5-Land or CHIRPS gridded data (open licence), averaged per district |
| Sparse or missing weeks in some districts | Medium | Medium | Inclusion rule (§6.1); narrow the district set; report it |
| Reporting changes (e.g. COVID 2020–21) shift the distribution | High | Medium | Sensitivity run with and without 2020–21; sliding-window variant |
| Data leakage inflates the results | Medium | High | Pure origin-aware features, the perturbation test, pipelines fitted per fold, test set used once |
| SARIMA s = 52 slow or not converging | High | Low | Fourier terms + ARIMA; fix the order after the first window |
| ML models fail to beat the baselines | Medium | Low | A valid finding (proposal §10); report it honestly |
| Ethics approval delayed | Medium | Low | Usability is optional; do a heuristic or technical evaluation instead |
| Scope creep (maps, classification) | Medium | Medium | Strict cut order (§1) |
| Data or work loss | Low | High | Git + GitHub, daily push, cloud backup of `data/raw` |

---

## 17. Mapping to Dissertation Chapters

| Chapter | Source artefacts |
|---|---|
| 1 Introduction | proposal §1–3 |
| 2 Literature Review | literature matrix |
| 3 Methodology | §6–12 of this plan, `validation_plan.md`, decision log |
| 4 Design & Implementation | architecture, schema, pipeline, dashboard screenshots |
| 5 Results | `reports/evaluation.md`, `reports/explainability.md` |
| 6 System Evaluation & Discussion | test report, usability results, H1/H2 discussion, limitations |
| 7 Conclusion & Future Work | recommendations, operational validation needs |
| Appendices | data dictionary, provenance register, QA report, mock-data validation, user guide |

---

## 18. Reproducibility Checklist
- [ ] Lock file committed; Python version pinned
- [ ] All seeds set in config (`numpy`, `random`, model `random_state`)
- [ ] Raw files hashed; `data_hash` stored with each model run
- [ ] `git_commit` stored with each model run
- [ ] `make all` rebuilds the DB → features → models → reports from raw data
- [ ] Decision log covers every scope, data or method change
- [ ] Synthetic data is clearly flagged everywhere (`is_synthetic`, dashboard badge, appendix)

---

## 19. Implementation Status (updated to the Completion Roadmap)

The project now follows `MSc_Dengue_Forecasting_Project_Completion_Roadmap.docx`. It uses the roadmap folder layout
(`01_raw_sources` … `08_dashboard`; see README) and the **real** data: 26 RDHS units, weekly dengue 2011–2025 and
NASA POWER weather. Mock data stays available for tests (`_mock` outputs, `dengue_mock.db`).

| Roadmap stage | Status |
|---|---|
| 1. Folders, original files kept unchanged | ✅ done |
| 2. Database: `data_sources`, `weekly_dengue`, `geography`, `population` (views over the normalised schema v3) | ✅ done (population values pending) |
| 3. Dengue validation and data-quality report (before training) | ✅ `04_reports/03_data_quality_report.md` |
| 4. Population + descriptive analysis | ✅ descriptive; ⏳ incidence waits for official population figures |
| 5. Rainfall and weather (Saturday–Friday alignment, rain days, max/min, lags without future data) | ✅ done |
| 6. Baselines + SARIMAX + RF + LightGBM, rolling origin, feature list and software versions saved | ✅ done |
| 7. Evaluation by unit, high/low incidence, season, best/worst units, coverage effect, ablation | ✅ done |
| 8. Explanations: global, high-case and low-case waterfalls, unit interpretation | ✅ done |
| 9. Optional context (sex/age, hospital, vector, irrigation, drainage, town) | documented as unavailable / future work |
| 10. Dashboard with the roadmap items and warning text | ✅ done (screenshots: manual) |
| 13. Reports | ✅ generated by `make reports` |
| GitHub / Streamlit Cloud links | ⏳ need the researcher's accounts |
