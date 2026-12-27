# Descriptive analysis

> **SYNTHETIC (MOCK) DATA — pipeline test only. Do not use these numbers as findings.**

_Generated 2026-12-27 18:59 from `03_database/dengue_mock.db` by `src/reports/generate.py`._

Study period **2018-01-01 → 2025-12-22**; 10 reporting units; 331,859 reported cases in total.

## Weekly national trend

![fig_weekly_national_trend.png](../../05_figures/_mock/fig_weekly_national_trend.png)

## Annual cases

| year | cases |
|---|---|
| 2018 | 34,630 |
| 2019 | 71,753 |
| 2020 | 22,194 |
| 2021 | 17,698 |
| 2022 | 54,615 |
| 2023 | 62,052 |
| 2024 | 34,508 |
| 2025 | 34,409 |

![fig_annual_cases_by_province.png](../../05_figures/_mock/fig_annual_cases_by_province.png)

![fig_annual_cases_by_unit.png](../../05_figures/_mock/fig_annual_cases_by_unit.png)

CSV: `02_processed_data/annual_cases_by_unit.csv`, `annual_cases_by_province.csv`.

## Ranking by total cases

| district_name | province | reported_cases | share_pct |
|---|---|---|---|
| Colombo | Western | 83,547.0 | 25.2 |
| Gampaha | Western | 70,797.0 | 21.3 |
| Kandy | Central | 32,307.0 | 9.7 |
| Kalutara | Western | 31,185.0 | 9.4 |
| Kurunegala | North Western | 23,154.0 | 7.0 |
| Jaffna | Northern | 22,825.0 | 6.9 |
| Batticaloa | Eastern | 18,671.0 | 5.6 |
| Galle | Southern | 18,053.0 | 5.4 |
| Ratnapura | Sabaragamuwa | 17,784.0 | 5.4 |
| Matara | Southern | 13,536.0 | 4.1 |

![fig_unit_ranking_total_cases.png](../../05_figures/_mock/fig_unit_ranking_total_cases.png)

## Ranking by incidence

| district_name | mean annual incidence per 100,000 |
|---|---|
| Jaffna | 489.30 |
| Colombo | 445.90 |
| Batticaloa | 405.70 |
| Gampaha | 368.70 |
| Kalutara | 302.80 |
| Kandy | 280.20 |
| Galle | 208.70 |
| Matara | 202.70 |
| Ratnapura | 196.50 |
| Kurunegala | 166.70 |

## Seasonal / monthly pattern

![fig_monthly_pattern.png](../../05_figures/_mock/fig_monthly_pattern.png)

## High-incidence periods

Weeks in which the all-unit total reached the 90th percentile (1,682 cases/week), per year, and the peak week of each year:

| year | weeks ≥ 90th percentile |
|---|---|
| 2018 | 1 |
| 2019 | 16 |
| 2022 | 7 |
| 2023 | 13 |
| 2024 | 3 |
| 2025 | 2 |

| year | week_start | reported_cases |
|---|---|---|
| 2018 | 2018-07-09 | 1,782 |
| 2019 | 2019-07-08 | 3,664 |
| 2020 | 2020-06-29 | 838 |
| 2021 | 2021-07-05 | 707 |
| 2022 | 2022-12-26 | 2,498 |
| 2023 | 2023-07-24 | 3,095 |
| 2024 | 2024-12-30 | 2,246 |
| 2025 | 2025-12-22 | 2,049 |

## Zero-case and missing-data pattern

| district_name | zero_weeks | missing_weeks |
|---|---|---|
| Matara | 1 | 6 |
| Ratnapura | 1 | 5 |
| Batticaloa | 0 | 6 |
| Colombo | 0 | 5 |
| Galle | 0 | 3 |
| Gampaha | 0 | 11 |
| Jaffna | 0 | 5 |
| Kalutara | 0 | 7 |
| Kandy | 0 | 3 |
| Kurunegala | 0 | 2 |

See also the coverage report (heatmaps of coverage and zero weeks per year).
