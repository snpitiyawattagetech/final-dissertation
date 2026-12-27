# Explanation report

> **SYNTHETIC (MOCK) DATA — pipeline test only. Do not use these numbers as findings.**

_Generated 2026-12-27 18:59 from `03_database/dengue_mock.db` by `src/reports/generate.py`._

Explained model: **LightGBM (gradient boosting)** (best tree-based model on the validation period), test-period folds.
Permutation importance and global SHAP are averaged over the evaluated folds; stability across folds tests H2.

> Importance shows **predictive association within this model**, not causation. A high rainfall importance does not
> show that rainfall caused dengue cases; drainage, irrigation, vector control and reporting practice are not measured.

## Global importance

![fig_global_permutation_importance.png](../../05_figures/_mock/fig_global_permutation_importance.png)

![fig_grouped_importance.png](../../05_figures/_mock/fig_grouped_importance.png)

![fig_global_shap.png](../../05_figures/_mock/fig_global_shap.png)

## Stability of explanations across folds

| model | method | mean_spearman | kendall_w | top5_jaccard | n_folds |
|---|---|---|---|---|---|
| lightgbm | permutation | 0.28 | 0.36 | 0.62 | 9 |
| lightgbm | permutation_group | 0.78 | 0.80 | 0.77 | 9 |
| lightgbm | shap_global | 0.93 | 0.94 | 1.00 | 9 |
| random_forest | permutation | 0.26 | 0.34 | 0.64 | 9 |
| random_forest | permutation_group | 0.74 | 0.77 | 0.73 | 9 |
| random_forest | shap_global | 0.96 | 0.97 | 0.93 | 9 |

## One high-case forecast

![fig_shap_high_case_forecast.png](../../05_figures/_mock/fig_shap_high_case_forecast.png)

| feature | input value | SHAP contribution |
|---|---|---|
| cases_current_week | 889.00 | 1.44 |
| cases_rolling_4_week_mean | 713.75 | 0.54 |
| cases_lag_1_week | 990.00 | 0.39 |
| rainfall_rolling_4_week_lag_3_week | 445.18 | 0.23 |
| rainfall_lag_6_week | 198.68 | 0.08 |
| rainfall_rolling_4_week_lag_7_week | 508.50 | -0.08 |
| cases_lag_2_week | 514.00 | 0.06 |
| district_code |  | 0.05 |
| cases_rolling_8_week_mean | 416.88 | 0.05 |
| rainfall_rolling_4_week_lag_5_week | 476.18 | 0.04 |

## One low-case forecast

![fig_shap_low_case_forecast.png](../../05_figures/_mock/fig_shap_low_case_forecast.png)

| feature | input value | SHAP contribution |
|---|---|---|
| cases_current_week | 4.00 | -0.72 |
| cases_rolling_4_week_mean | 3.75 | -0.49 |
| cases_lag_1_week | 2.00 | -0.25 |
| rainfall_rolling_4_week_lag_3_week | 116.60 | -0.08 |
| cases_rolling_8_week_mean | 3.62 | -0.06 |
| cases_lag_2_week | 5.00 | -0.05 |
| cases_rolling_4_week_std | 1.26 | -0.04 |
| rainfall_lag_7_week | 0.00 | -0.03 |
| rainfall_lag_4_week | 44.40 | 0.03 |
| season_sin | -0.94 | -0.03 |

## Interpretation for a selected reporting unit

**Colombo** (the unit with the most cases in the test period). Mean |SHAP| by feature group: case_history 0.0855, rainfall 0.0195, geography 0.0161, seasonality 0.00885, humidity 0.00719, temperature 0.00703. Strongest single features: `cases_current_week`, `cases_rolling_4_week_mean`, `cases_lag_1_week`, `rainfall_rolling_4_week_lag_3_week`, `district_code`. Among rainfall features, `rainfall_rolling_4_week_lag_3_week` has the most positive average contribution (+0.0298) and `rainfall_rolling_4_week_lag_7_week` the most negative (-0.00661).

SHAP values are on the model's log scale (LightGBM Poisson raw score: forecast = exp(baseline + sum of contributions)); positive values push the forecast up.
