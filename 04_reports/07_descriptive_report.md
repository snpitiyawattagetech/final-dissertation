# Descriptive analysis

_Generated 2026-12-27 19:55 from `03_database/dengue_real.db` by `src/reports/generate.py`._

Study period **2011-01-01 → 2025-12-13**; 26 reporting units; 739,615 reported cases in total.

## Weekly national trend

![fig_weekly_national_trend.png](../05_figures/fig_weekly_national_trend.png)

## Annual cases

| year | cases |
|---|---|
| 2011 | 21647 |
| 2012 | 23527 |
| 2013 | 23021 |
| 2014 | 35650 |
| 2015 | 22180 |
| 2016 | 34355 |
| 2017 | 174687 |
| 2018 | 51321 |
| 2019 | 97949 |
| 2020 | 29404 |
| 2021 | 19862 |
| 2022 | 31674 |
| 2023 | 73678 |
| 2024 | 52873 |
| 2025 | 47787 |

![fig_annual_cases_by_province.png](../05_figures/fig_annual_cases_by_province.png)

![fig_annual_cases_by_unit.png](../05_figures/fig_annual_cases_by_unit.png)

CSV: `02_processed_data/annual_cases_by_unit.csv`, `annual_cases_by_province.csv`.

## Ranking by total cases

| district_name | province | reported_cases | share_pct |
|---|---|---|---|
| Colombo | Western | 162300 | 21.9 |
| Gampaha | Western | 95119 | 12.9 |
| Kandy | Central | 61521 | 8.3 |
| Kalutara | Western | 45652 | 6.2 |
| Jaffna | Northern | 42752 | 5.8 |
| Kurunegala | North Western | 37076 | 5.0 |
| Ratnapura | Sabaragamuwa | 35634 | 4.8 |
| Batticaloa | Eastern | 31473 | 4.3 |
| Kegalle | Sabaragamuwa | 30376 | 4.1 |
| Galle | Southern | 29387 | 4.0 |
| Matara | Southern | 24037 | 3.2 |
| Puttalam | North Western | 23598 | 3.2 |
| Trincomalee | Eastern | 17523 | 2.4 |
| Kalmunai | Eastern | 15445 | 2.1 |
| Matale | Central | 15064 | 2.0 |
| Badulla | Uva | 15037 | 2.0 |
| Hambantota | Southern | 14331 | 1.9 |
| Anuradhapura | North Central | 9697 | 1.3 |
| Monaragala | Uva | 9322 | 1.3 |
| Polonnaruwa | North Central | 5687 | 0.8 |
| Nuwara Eliya | Central | 4548 | 0.6 |
| Vavuniya | Northern | 3853 | 0.5 |
| Ampara | Eastern | 3195 | 0.4 |
| Mannar | Northern | 3054 | 0.4 |
| Kilinochchi | Northern | 2291 | 0.3 |
| Mullaitivu | Northern | 1643 | 0.2 |

![fig_unit_ranking_total_cases.png](../05_figures/fig_unit_ranking_total_cases.png)

## Ranking by incidence

**Pending — official population figures have not been loaded yet** (see data inventory). Incidence = (reported cases / population) × 100,000 will be computed automatically when `01_raw_sources/population/` contains the filled template.

## Seasonal / monthly pattern

![fig_monthly_pattern.png](../05_figures/fig_monthly_pattern.png)

## High-incidence periods

Weeks in which the all-unit total reached the 90th percentile (1,863 cases/week), per year, and the peak week of each year:

| year | weeks ≥ 90th percentile |
|---|---|
| 2017 | 39 |
| 2018 | 1 |
| 2019 | 21 |
| 2020 | 4 |
| 2023 | 9 |
| 2024 | 5 |

| year | week_start | reported_cases |
|---|---|---|
| 2011 | 2011-06-25 | 909 |
| 2012 | 2012-01-07 | 906 |
| 2013 | 2013-07-20 | 690 |
| 2014 | 2014-06-21 | 1450 |
| 2015 | 2015-01-17 | 1275 |
| 2016 | 2016-12-24 | 1745 |
| 2017 | 2017-07-15 | 10590 |
| 2018 | 2018-06-30 | 1942 |
| 2019 | 2019-11-23 | 4809 |
| 2020 | 2020-01-11 | 3076 |
| 2021 | 2021-11-27 | 1019 |
| 2022 | 2022-12-31 | 1351 |
| 2023 | 2023-12-16 | 3829 |
| 2024 | 2024-01-06 | 2913 |
| 2025 | 2025-04-19 | 1445 |

## Zero-case and missing-data pattern

| district_name | zero_weeks | missing_weeks |
|---|---|---|
| Mullaitivu | 333 | 0 |
| Kilinochchi | 295 | 0 |
| Mannar | 266 | 0 |
| Vavuniya | 212 | 0 |
| Ampara | 203 | 0 |
| Monaragala | 110 | 0 |
| Kalmunai | 102 | 0 |
| Polonnaruwa | 97 | 0 |
| Trincomalee | 78 | 0 |
| Nuwara Eliya | 71 | 0 |
| Puttalam | 38 | 0 |
| Matale | 33 | 0 |
| Matara | 33 | 0 |
| Badulla | 33 | 0 |
| Galle | 32 | 0 |
| Hambantota | 30 | 0 |
| Anuradhapura | 30 | 0 |
| Jaffna | 26 | 0 |
| Gampaha | 17 | 0 |
| Kalutara | 15 | 0 |
| Kandy | 14 | 0 |
| Batticaloa | 10 | 0 |
| Kegalle | 9 | 0 |
| Kurunegala | 5 | 0 |
| Ratnapura | 5 | 0 |
| Colombo | 5 | 0 |

See also the coverage report (heatmaps of coverage and zero weeks per year).
