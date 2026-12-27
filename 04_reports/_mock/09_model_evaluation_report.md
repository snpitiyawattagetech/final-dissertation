# Model evaluation

> **SYNTHETIC (MOCK) DATA — pipeline test only. Do not use these numbers as findings.**

_Generated 2026-12-27 18:59 from `03_database/dengue_mock.db` by `src/reports/generate.py`._

All numbers are 1-week-ahead forecasts from rolling-origin evaluation (see model-ready report). Lower MAE is better;
"MAE vs …" is the percentage reduction in MAE relative to the baseline (positive = better than the baseline).
DM p = two-sided Diebold–Mariano test (HLN correction) on weekly errors against the seasonal-naive baseline.

## Minimum results table — test period

| Model | Overall MAE | Overall RMSE | MASE | MAE vs previous-week (%) | MAE vs seasonal-naive (%) | Fold MAE std | DM p (vs s-naive) | 80% interval coverage |
|---|---|---|---|---|---|---|---|---|
| Previous-week baseline | 26.97 | 62.21 | 0.37 | 0.00 | 54.95 | 17.57 | 0.00 | 0.78 |
| Seasonal-naive baseline | 59.85 | 118.60 | 0.81 | -121.96 | 0.00 | 38.63 |  | 0.94 |
| SARIMAX | 22.54 | 56.50 | 0.31 | 16.41 | 62.34 | 16.80 | 0.00 | 0.81 |
| Random Forest | 24.13 | 63.29 | 0.33 | 10.52 | 59.69 | 19.56 | 0.00 | 0.81 |
| LightGBM (gradient boosting) | 24.16 | 59.39 | 0.33 | 10.40 | 59.63 | 18.16 | 0.00 | 0.82 |

![fig_model_mae_test.png](../../05_figures/_mock/fig_model_mae_test.png)

## Validation period (model selection)

| Model | Overall MAE | Overall RMSE | MASE | MAE vs previous-week (%) | MAE vs seasonal-naive (%) | Fold MAE std | DM p (vs s-naive) | 80% interval coverage |
|---|---|---|---|---|---|---|---|---|
| Previous-week baseline | 45.34 | 91.55 | 0.62 | 0.00 | 38.72 | 25.14 | 0.00 | 0.77 |
| Seasonal-naive baseline | 73.98 | 125.63 | 1.01 | -63.18 | 0.00 | 38.49 |  | 0.82 |
| SARIMAX | 38.12 | 75.52 | 0.52 | 15.91 | 48.47 | 21.47 | 0.00 | 0.81 |
| Random Forest | 38.40 | 78.71 | 0.53 | 15.29 | 48.09 | 21.65 | 0.00 | 0.81 |
| LightGBM (gradient boosting) | 37.46 | 74.25 | 0.51 | 17.38 | 49.37 | 19.85 | 0.00 | 0.81 |

Model with the lowest validation MAE among SARIMAX / Random Forest / LightGBM: **LightGBM (gradient boosting)**.
Explained model (best tree model on validation): **LightGBM (gradient boosting)**.

## Rolling folds

![fig_fold_mae_test.png](../../05_figures/_mock/fig_fold_mae_test.png)

## Error by period

High-incidence weeks = weeks above each unit's 90th percentile in
the pre-test history; low-incidence weeks = at or below its 25th percentile.
Seasons: NE = Dec–Feb, FIM = Mar–Apr, SW = May–Sep, SIM = Oct–Nov (by target week).

| index | pooled | high_incidence | low_incidence | season_NE | season_FIM | season_SW | season_SIM |
|---|---|---|---|---|---|---|---|
| Previous-week baseline | 26.97 | 148.42 | 10.67 | 40.12 | 14.82 | 28.41 | 15.94 |
| Seasonal-naive baseline | 59.85 | 237.10 | 43.81 | 91.11 | 30.00 | 63.54 | 34.06 |
| SARIMAX | 22.54 | 140.36 | 10.12 | 36.50 | 11.89 | 22.06 | 13.93 |
| Random Forest | 24.13 | 150.95 | 9.40 | 39.89 | 12.25 | 23.68 | 13.99 |
| LightGBM (gradient boosting) | 24.16 | 136.54 | 11.08 | 39.11 | 12.05 | 24.44 | 13.53 |

## Error by reporting unit (LightGBM (gradient boosting))

| unit | lightgbm MAE | previous-week MAE | MAE / mean weekly cases | rel. MAE vs seasonal-naive |
|---|---|---|---|---|
| Matara | 9.47 | 11.47 | 0.34 | 0.31 |
| Batticaloa | 12.03 | 13.98 | 0.33 | 0.48 |
| Galle | 12.31 | 14.85 | 0.35 | 0.35 |
| Kurunegala | 13.43 | 16.02 | 0.31 | 0.39 |
| Jaffna | 13.78 | 17.28 | 0.30 | 0.35 |
| Ratnapura | 14.00 | 13.79 | 0.37 | 0.47 |
| Kandy | 19.97 | 24.99 | 0.31 | 0.44 |
| Kalutara | 27.26 | 32.70 | 0.43 | 0.35 |
| Gampaha | 57.42 | 65.15 | 0.38 | 0.46 |
| Colombo | 62.91 | 60.49 | 0.37 | 0.40 |

Best five units (lowest error relative to their case level): Jaffna, Kurunegala, Kandy, Batticaloa, Matara.
Worst five: Kalutara, Gampaha, Ratnapura, Colombo, Galle.

![fig_unit_relative_error.png](../../05_figures/_mock/fig_unit_relative_error.png)

MAE and RMSE for every model and unit: `07_model_results/metrics_by_unit_test.csv`.

## Effect of coverage

Spearman correlation between unit coverage and relative MAE: -0.06 (n=10). Spearman correlation between the share of zero-case weeks and relative MAE: -0.16.

## Cases-only versus weather-enhanced models (ablation)

Test MAE:

| feature_set | LightGBM (gradient boosting) | Random Forest | SARIMAX |
|---|---|---|---|
| cases_only | 27.80 | 25.95 |  |
| cases_rainfall | 25.02 | 24.47 |  |
| cases_weather | 24.47 | 24.22 |  |
| full | 24.16 | 24.13 | 22.54 |

Validation MAE:

| feature_set | LightGBM (gradient boosting) | Random Forest | SARIMAX |
|---|---|---|---|
| cases_only | 40.90 | 40.34 |  |
| cases_rainfall | 38.12 | 38.76 |  |
| cases_weather | 37.94 | 38.24 |  |
| full | 37.46 | 38.40 | 38.12 |

![fig_ablation_test_mae.png](../../05_figures/_mock/fig_ablation_test_mae.png)

All metrics: `07_model_results/evaluation_metrics_all.csv`; predictions: `07_model_results/predictions_main_models.csv.gz`.
