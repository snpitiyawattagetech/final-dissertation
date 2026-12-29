# Model evaluation

_Generated 2026-12-29 09:18 from `03_database/dengue_real.db` by `src/reports/generate.py`._

All numbers are 1-week-ahead forecasts from rolling-origin evaluation (see model-ready report). Lower MAE is better;
"MAE vs …" is the percentage reduction in MAE relative to the baseline (positive = better than the baseline).
DM p = two-sided Diebold–Mariano test (HLN correction) on weekly errors against the seasonal-naive baseline.

## Minimum results table — test period

| Model | Overall MAE | Overall RMSE | MASE | MAE vs previous-week (%) | MAE vs seasonal-naive (%) | Fold MAE std | DM p (vs s-naive) | 80% interval coverage |
|---|---|---|---|---|---|---|---|---|
| Previous-week baseline | 9.37 | 17.45 | 0.23 | 0.00 | 67.28 | 4.55 | <0.001 | 0.86 |
| Seasonal-naive baseline | 28.62 | 64.68 | 0.72 | -205.60 | 0.00 | 18.00 | — | 0.94 |
| SARIMAX | 8.25 | 15.48 | 0.21 | 11.94 | 71.19 | 3.20 | <0.001 | 0.91 |
| Random Forest | 8.28 | 15.30 | 0.21 | 11.56 | 71.06 | 3.58 | <0.001 | 0.87 |
| LightGBM (gradient boosting) | 8.01 | 14.24 | 0.20 | 14.48 | 72.02 | 3.22 | <0.001 | 0.87 |

![fig_model_mae_test.png](../05_figures/fig_model_mae_test.png)

## Validation period (model selection)

| Model | Overall MAE | Overall RMSE | MASE | MAE vs previous-week (%) | MAE vs seasonal-naive (%) | Fold MAE std | DM p (vs s-naive) | 80% interval coverage |
|---|---|---|---|---|---|---|---|---|
| Previous-week baseline | 15.13 | 33.51 | 0.36 | 0.00 | 48.48 | 7.47 | <0.001 | 0.81 |
| Seasonal-naive baseline | 29.38 | 64.11 | 0.70 | -94.10 | 0.00 | 16.98 | — | 0.83 |
| SARIMAX | 14.91 | 33.14 | 0.36 | 1.49 | 49.25 | 8.31 | <0.001 | 0.80 |
| Random Forest | 14.46 | 31.93 | 0.34 | 4.43 | 50.76 | 7.86 | <0.001 | 0.80 |
| LightGBM (gradient boosting) | 14.02 | 30.95 | 0.33 | 7.35 | 52.27 | 7.07 | <0.001 | 0.80 |

Model with the lowest validation MAE among SARIMAX / Random Forest / LightGBM: **LightGBM (gradient boosting)**.
Explained model (best tree model on validation): **LightGBM (gradient boosting)**.

## Rolling folds

![fig_fold_mae_test.png](../05_figures/fig_fold_mae_test.png)

## Error by period

High-incidence weeks = weeks above each unit's 90th percentile in
the pre-test history; low-incidence weeks = at or below its 25th percentile.
Seasons: NE = Dec–Feb, FIM = Mar–Apr, SW = May–Sep, SIM = Oct–Nov (by target week).

| Model | pooled | high_incidence | low_incidence | season_NE | season_FIM | season_SW | season_SIM |
|---|---|---|---|---|---|---|---|
| Previous-week baseline | 9.37 | 22.88 | 3.87 | 14.16 | 8.88 | 8.26 | 6.95 |
| Seasonal-naive baseline | 28.62 | 51.59 | 10.98 | 47.89 | 23.72 | 24.78 | 20.44 |
| SARIMAX | 8.25 | 21.15 | 3.79 | 11.03 | 8.79 | 7.34 | 6.67 |
| Random Forest | 8.28 | 20.66 | 3.11 | 12.22 | 8.01 | 7.19 | 6.62 |
| LightGBM (gradient boosting) | 8.01 | 17.45 | 4.25 | 11.46 | 7.65 | 7.10 | 6.55 |

## Error by reporting unit (LightGBM (gradient boosting))

| unit | lightgbm MAE | previous-week MAE | MAE / mean weekly cases | rel. MAE vs seasonal-naive |
|---|---|---|---|---|
| Mullaitivu | 1.51 | 1.71 | 0.60 | 0.36 |
| Vavuniya | 1.71 | 1.92 | 0.50 | 0.50 |
| Kilinochchi | 2.01 | 2.45 | 0.55 | 0.38 |
| Ampara | 2.32 | 2.93 | 0.25 | 0.53 |
| Nuwara Eliya | 2.67 | 3.22 | 0.23 | 0.46 |
| Mannar | 2.68 | 2.74 | 0.68 | 0.59 |
| Polonnaruwa | 4.02 | 4.67 | 0.35 | 0.57 |
| Trincomalee | 4.77 | 5.02 | 0.28 | 0.24 |
| Hambantota | 5.56 | 6.62 | 0.17 | 0.39 |
| Badulla | 5.90 | 6.72 | 0.24 | 0.39 |
| Matale | 5.94 | 7.38 | 0.22 | 0.33 |
| Monaragala | 6.13 | 6.94 | 0.28 | 0.44 |
| Anuradhapura | 6.18 | 7.20 | 0.35 | 0.49 |
| Kalmunai | 6.26 | 7.18 | 0.26 | 0.38 |
| Puttalam | 7.41 | 8.20 | 0.26 | 0.32 |
| Batticaloa | 7.43 | 7.87 | 0.21 | 0.26 |
| Matara | 8.04 | 9.69 | 0.13 | 0.41 |
| Kegalle | 8.96 | 11.42 | 0.19 | 0.35 |
| Kurunegala | 9.07 | 11.14 | 0.21 | 0.29 |
| Galle | 9.53 | 11.49 | 0.13 | 0.29 |
| Kalutara | 10.19 | 12.73 | 0.11 | 0.23 |
| Jaffna | 11.61 | 17.28 | 0.21 | 0.11 |
| Kandy | 13.75 | 16.42 | 0.11 | 0.19 |
| Ratnapura | 15.36 | 17.06 | 0.18 | 0.46 |
| Gampaha | 19.03 | 20.31 | 0.08 | 0.26 |
| Colombo | 30.17 | 33.20 | 0.09 | 0.27 |

Best five units (lowest error relative to their case level): Gampaha, Colombo, Kandy, Kalutara, Matara.
Worst five: Mannar, Mullaitivu, Kilinochchi, Vavuniya, Anuradhapura.

![fig_unit_relative_error.png](../05_figures/fig_unit_relative_error.png)

MAE and RMSE for every model and unit: `07_model_results/metrics_by_unit_test.csv`.

## Effect of coverage

All units have 100% coverage of the dengue series, so coverage cannot explain error differences in this dataset; the effect of missing data could only be studied by masking weeks (future work). Spearman correlation between the share of zero-case weeks and relative MAE: 0.52.

## Cases-only versus weather-enhanced models (ablation)

Test MAE:

| feature_set | LightGBM (gradient boosting) | Random Forest | SARIMAX |
|---|---|---|---|
| cases_only | 8.61 | 8.56 |  |
| cases_rainfall | 8.40 | 8.32 |  |
| cases_weather | 8.33 | 8.33 |  |
| full | 8.01 | 8.28 | 8.25 |

Validation MAE:

| feature_set | LightGBM (gradient boosting) | Random Forest | SARIMAX |
|---|---|---|---|
| cases_only | 14.36 | 14.48 |  |
| cases_rainfall | 14.21 | 14.38 |  |
| cases_weather | 14.11 | 14.44 |  |
| full | 14.02 | 14.46 | 14.91 |

![fig_ablation_test_mae.png](../05_figures/fig_ablation_test_mae.png)

All metrics: `07_model_results/evaluation_metrics_all.csv`; predictions: `07_model_results/predictions_main_models.csv.gz`.
