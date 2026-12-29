# Explanation report

_Generated 2026-12-28 14:54 from `03_database/dengue_real.db` by `src/reports/generate.py`._

Explained model: **LightGBM (gradient boosting)** (best tree-based model on the validation period), test-period folds.
Permutation importance and global SHAP are averaged over the evaluated folds; stability across folds tests H2.

> Importance shows **predictive association within this model**, not causation. A high rainfall importance does not
> show that rainfall caused dengue cases; drainage, irrigation, vector control and reporting practice are not measured.

## Global importance

![fig_global_permutation_importance.png](../05_figures/fig_global_permutation_importance.png)

![fig_grouped_importance.png](../05_figures/fig_grouped_importance.png)

![fig_global_shap.png](../05_figures/fig_global_shap.png)

## Stability of explanations across folds

| model | method | mean_spearman | kendall_w | top5_jaccard | n_folds |
|---|---|---|---|---|---|
| lightgbm | permutation | 0.38 | 0.45 | 0.75 | 9 |
| lightgbm | permutation_group | 0.57 | 0.61 | 0.78 | 9 |
| lightgbm | shap_global | 0.96 | 0.97 | 1.00 | 9 |
| random_forest | permutation | 0.39 | 0.46 | 0.72 | 9 |
| random_forest | permutation_group | 0.54 | 0.59 | 0.74 | 9 |
| random_forest | shap_global | 0.96 | 0.96 | 0.71 | 9 |

## One high-case forecast

![fig_shap_high_case_forecast.png](../05_figures/fig_shap_high_case_forecast.png)

| feature | input value | SHAP contribution |
|---|---|---|
| cases_current_week | 805.00 | 2.24 |
| cases_rolling_4_week_mean | 720.00 | 1.01 |
| cases_lag_1_week | 623.00 | 0.39 |
| district_code |  | 0.12 |
| cases_rolling_8_week_mean | 493.88 | 0.09 |
| rainfall_lag_3_week | 180.33 | 0.04 |
| cases_rolling_4_week_std | 76.39 | 0.04 |
| rainfall_rolling_4_week_lag_3_week | 396.08 | 0.04 |
| rainfall_lag_4_week | 96.06 | 0.04 |
| rainfall_rolling_4_week_lag_7_week | 412.43 | -0.03 |

## One low-case forecast

![fig_shap_low_case_forecast.png](../05_figures/fig_shap_low_case_forecast.png)

| feature | input value | SHAP contribution |
|---|---|---|
| cases_rolling_4_week_mean | 0.50 | -1.34 |
| cases_current_week | 2.00 | -0.65 |
| cases_rolling_8_week_mean | 0.25 | -0.21 |
| district_code |  | -0.17 |
| cases_lag_1_week | 0.00 | -0.09 |
| cases_lag_3_week | 0.00 | 0.02 |
| season_cos | -0.93 | 0.02 |
| rainfall_lag_4_week | 6.02 | -0.02 |
| rainfall_rolling_4_week_lag_3_week | 41.15 | -0.02 |
| rainfall_rolling_4_week | 25.50 | -0.02 |

## Interpretation for a selected reporting unit

**Colombo** (the unit with the most cases in the test period). Mean |SHAP| by feature group: case_history 0.243, geography 0.0331, seasonality 0.00945, rainfall 0.00839, humidity 0.00683, temperature 0.00187. Strongest single features: `cases_current_week`, `cases_rolling_4_week_mean`, `cases_lag_1_week`, `district_code`, `cases_rolling_8_week_mean`. Among rainfall features, `rainfall_rolling_4_week_lag_3_week` has the most positive average contribution (+0.00987) and `rainfall_lag_3_week` the most negative (-5.62e-05).

SHAP values are on the model's log scale (LightGBM Poisson raw score: forecast = exp(baseline + sum of contributions)); positive values push the forecast up.
