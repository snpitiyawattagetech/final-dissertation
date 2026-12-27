# Weather-alignment report

> **SYNTHETIC (MOCK) DATA — pipeline test only. Do not use these numbers as findings.**

_Generated 2026-12-27 18:59 from `03_database/dengue_mock.db` by `src/reports/generate.py`._

## Source and station assignment

Synthetic daily station data, one station per district.

Units: rainfall mm/day, temperature °C (2 m), relative humidity % (2 m).

## Aggregation to reporting weeks

* Each day is assigned to the dengue reporting period that contains it (database calendar `epi_weeks`;
  ISO Monday–Sunday weeks). The weather file's own week labels are ignored.
* Weekly rainfall = mean daily rainfall over valid days × 7; rain days = days with ≥ 1.0 mm.
* Mean temperature / humidity = mean over valid days; maximum / minimum = highest daily max / lowest daily min.
* A variable is NULL for a week with fewer than 5 valid days; weeks with no data are still stored (NULL).

## Lags (no future weather)

For a forecast made at the end of week t for week t+1, weather features use weeks ≤ t only:
rainfall lags [1, 2, 3, 4, 5, 6, 7] weeks, 4-week rolling rainfall (and its lags [3, 5, 7]),
rain-day lags [1, 2], temperature lags [1, 2, 3, 4, 5], humidity lags [1, 3, 5].
`tests/test_features.py` changes all data after t and checks that no feature at t changes.

## Daily input

| index | value |
|---|---|
| n | 29165 |
| first | 2018-01-01 |
| last | 2025-12-28 |
| rain_null | 613 |
| tmax_null | 588 |
| rh_null | 584 |

## Weekly result

| index | value |
|---|---|
| unit_weeks | 4170 |
| full_weeks | 4152 |
| partial_weeks | 16 |
| empty_weeks | 2 |
| rain_null | 4 |
| temp_null | 10 |
| rh_null | 6 |
| first_week | 2018-01-01 |
| last_week | 2025-12-22 |

| index | mean (max/min for extremes) |
|---|---|
| rain_mm | 45.17 |
| rainy_days | 2.86 |
| tmean_c | 27.08 |
| tmax_c | 35.50 |
| tmin_c | 17.70 |
| rh_pct | 79.94 |

## Weather QA issues

| table_name | issue_type | action | n_issues |
|---|---|---|---|
| weather_daily | SENTINEL_VALUE | SET_NULL | 30 |
| weather_daily | OUT_OF_RANGE | SET_NULL | 6 |
| weather_records | INSUFFICIENT_DAYS | SET_NULL | 4 |

![fig_rainfall_and_cases.png](../../05_figures/_mock/fig_rainfall_and_cases.png)

The two panels share the time axis but have separate scales (no dual axis). The figure shows co-variation only.
CSV: `02_processed_data/weekly_weather_by_unit.csv`.
