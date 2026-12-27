# Model-ready dataset

> **SYNTHETIC (MOCK) DATA — pipeline test only. Do not use these numbers as findings.**

_Generated 2026-12-27 18:59 from `03_database/dengue_mock.db` by `src/reports/generate.py`._

## Target and forecast-origin rule

* **Target (`y_target`)**: reported dengue cases of a reporting unit in week **t+1**.
* **Forecast origin**: the end of week t. Every feature uses only data from weeks ≤ t (calendar features describe
  the target week, which is known in advance). Tested in `tests/test_features.py` (future-perturbation test).
* Rows: 4,700 unit-weeks; 4,107 with an observed target; 10 units modelled.
* Excluded units: none.

## Chronological evaluation design

Rolling-origin, expanding window: the model is refitted every 4 weeks on all rows whose
target week is ≤ the refit origin, then produces 1-week-ahead forecasts for the next 4 origins.
The first 12 weeks with data are a warm-up (no training rows).

| Period | Dates |
|---|---|
| Training history from | 2018-01-01 |
| Validation (model selection) | 2022-01-03 → 2024-01-01 (exclusive) |
| Test (final, reported) | 2024-01-01 → 2025-12-22 |

| phase | folds | first_origin | last_origin |
|---|---|---|---|
| test | 26 | 2024-01-01 | 2025-12-22 |
| validation | 26 | 2022-01-03 | 2023-12-18 |

Exact dates of every fold: `07_model_results/rolling_origin_folds.csv`.

## Feature list and ablation sets

Feature set version `fs_v2`. Sets: **cases_only** = case_history, **cases_rainfall** = case_history + rainfall, **cases_weather** = case_history + rainfall + temperature + humidity, **full** = case_history + rainfall + temperature + humidity + seasonality + geography.

| feature | group | meaning | missing_pct | cases_only | cases_rainfall | cases_weather | full |
|---|---|---|---|---|---|---|---|
| cases_current_week | case_history | Cases in the origin week t (latest known week) | 12.4 | ✓ | ✓ | ✓ | ✓ |
| cases_growth | case_history | log(1+cases_t) − log(1+cases_{t−1}) | 13.7 | ✓ | ✓ | ✓ | ✓ |
| cases_lag_1_week | case_history | Cases in week t−1 | 12.4 | ✓ | ✓ | ✓ | ✓ |
| cases_lag_2_week | case_history | Cases in week t−2 | 12.4 | ✓ | ✓ | ✓ | ✓ |
| cases_lag_3_week | case_history | Cases in week t−3 | 12.4 | ✓ | ✓ | ✓ | ✓ |
| cases_lag_7_week | case_history | Cases in week t−7 | 12.4 | ✓ | ✓ | ✓ | ✓ |
| cases_rolling_4_week_mean | case_history | Mean cases over weeks t−3..t | 11.1 | ✓ | ✓ | ✓ | ✓ |
| cases_rolling_4_week_std | case_history | Std of cases over weeks t−3..t | 11.7 | ✓ | ✓ | ✓ | ✓ |
| cases_rolling_8_week_mean | case_history | Mean cases over weeks t−7..t | 11.1 | ✓ | ✓ | ✓ | ✓ |
| cases_same_week_last_year | case_history | Cases in the target week one year earlier (week t+1−52) | 12.4 | ✓ | ✓ | ✓ | ✓ |
| incidence_current_week | case_history | Cases in week t per 100,000 population (needs population) | 12.4 | ✓ | ✓ | ✓ | ✓ |
| mean_humidity | humidity | Mean relative humidity in week t | 11.4 |  |  | ✓ | ✓ |
| mean_humidity_lag_1_week | humidity | Mean relative humidity in week t−1 | 11.4 |  |  | ✓ | ✓ |
| mean_humidity_lag_3_week | humidity | Mean relative humidity in week t−3 | 11.4 |  |  | ✓ | ✓ |
| mean_humidity_lag_5_week | humidity | Mean relative humidity in week t−5 | 11.4 |  |  | ✓ | ✓ |
| mean_temperature | temperature | Mean temperature in week t | 11.5 |  |  | ✓ | ✓ |
| mean_temperature_lag_1_week | temperature | Mean temperature in week t−1 | 11.5 |  |  | ✓ | ✓ |
| mean_temperature_lag_2_week | temperature | Mean temperature in week t−2 | 11.5 |  |  | ✓ | ✓ |
| mean_temperature_lag_3_week | temperature | Mean temperature in week t−3 | 11.5 |  |  | ✓ | ✓ |
| mean_temperature_lag_4_week | temperature | Mean temperature in week t−4 | 11.5 |  |  | ✓ | ✓ |
| mean_temperature_lag_5_week | temperature | Mean temperature in week t−5 | 11.5 |  |  | ✓ | ✓ |
| monsoon_ne | seasonality | 1 if the target week is in the North-East monsoon (Dec–Feb) | 0.0 |  |  |  | ✓ |
| monsoon_sw | seasonality | 1 if the target week is in the South-West monsoon (May–Sep) | 0.0 |  |  |  | ✓ |
| rainfall_current_week | rainfall | Rainfall in week t | 11.4 |  | ✓ | ✓ | ✓ |
| rainfall_lag_1_week | rainfall | Rainfall in week t−1 | 11.4 |  | ✓ | ✓ | ✓ |
| rainfall_lag_2_week | rainfall | Rainfall in week t−2 | 11.4 |  | ✓ | ✓ | ✓ |
| rainfall_lag_3_week | rainfall | Rainfall in week t−3 | 11.4 |  | ✓ | ✓ | ✓ |
| rainfall_lag_4_week | rainfall | Rainfall in week t−4 | 11.4 |  | ✓ | ✓ | ✓ |
| rainfall_lag_5_week | rainfall | Rainfall in week t−5 | 11.4 |  | ✓ | ✓ | ✓ |
| rainfall_lag_6_week | rainfall | Rainfall in week t−6 | 11.4 |  | ✓ | ✓ | ✓ |
| rainfall_lag_7_week | rainfall | Rainfall in week t−7 | 11.4 |  | ✓ | ✓ | ✓ |
| rainfall_rolling_4_week | rainfall | Rainfall summed over weeks t−3..t | 11.6 |  | ✓ | ✓ | ✓ |
| rainfall_rolling_4_week_lag_3_week | rainfall | 4-week rainfall total ending week t−3 | 11.6 |  | ✓ | ✓ | ✓ |
| rainfall_rolling_4_week_lag_5_week | rainfall | 4-week rainfall total ending week t−5 | 11.6 |  | ✓ | ✓ | ✓ |
| rainfall_rolling_4_week_lag_7_week | rainfall | 4-week rainfall total ending week t−7 | 11.6 |  | ✓ | ✓ | ✓ |
| rainy_days | rainfall | Rain days (≥1 mm) in week t | 11.4 |  | ✓ | ✓ | ✓ |
| rainy_days_lag_1_week | rainfall | Rain days in week t−1 | 11.4 |  | ✓ | ✓ | ✓ |
| rainy_days_lag_2_week | rainfall | Rain days in week t−2 | 11.4 |  | ✓ | ✓ | ✓ |
| season_cos | seasonality | Day-of-year of the target week on a circle (known in advance) | 0.0 |  |  |  | ✓ |
| season_sin | seasonality | Day-of-year of the target week on a circle (known in advance) | 0.0 |  |  |  | ✓ |
| temperature_max | temperature | Weekly maximum temperature in week t | 11.5 |  |  | ✓ | ✓ |
| temperature_min | temperature | Weekly minimum temperature in week t | 11.5 |  |  | ✓ | ✓ |
| zone_dry | geography | 1 if the unit is in the dry climate zone | 0.0 |  |  |  | ✓ |
| zone_intermediate | geography | 1 if the unit is in the intermediate climate zone | 0.0 |  |  |  | ✓ |
| zone_wet | geography | 1 if the unit is in the wet climate zone | 0.0 |  |  |  | ✓ |
| district_code | geography | Reporting-unit identity (categorical) | 0.0 |  |  |  | ✓ |

Model-ready table: `02_processed_data/model_ready_features.csv.gz`. Software: python 3.13.14, pandas 3.1.2, numpy 2.5.5, scikit-learn 1.9.1, lightgbm 4.7.0, statsmodels 0.15.0, shap 0.54.1, streamlit 1.68.0, pdfplumber 0.11.11, sqlite 3.53.4.
