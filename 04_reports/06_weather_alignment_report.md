# Weather-alignment report

_Generated 2026-12-27 19:55 from `03_database/dengue_real.db` by `src/reports/generate.py`._

## Source and station assignment

Daily NASA POWER values at **one grid point per reporting unit** (see geography report for coordinates). Each unit is assigned its own point (`weather_stations.station_id = POWER-<unit code>`); there is no station-to-district interpolation.

Units: rainfall mm/day, temperature °C (2 m), relative humidity % (2 m).

## Aggregation to reporting weeks

* Each day is assigned to the dengue reporting period that contains it (database calendar `epi_weeks`;
  Saturday–Friday weeks). The weather file's own week labels are ignored.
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
| n | 142454 |
| first | 2011-01-01 |
| last | 2025-12-31 |
| rain_null | 0 |
| tmax_null | 0 |
| rh_null | 0 |

## Weekly result

| index | value |
|---|---|
| unit_weeks | 20358 |
| full_weeks | 20332 |
| partial_weeks | 26 |
| empty_weeks | 0 |
| rain_null | 0 |
| temp_null | 0 |
| rh_null | 0 |
| first_week | 2011-01-01 |
| last_week | 2025-12-27 |

| index | mean (max/min for extremes) |
|---|---|
| rain_mm | 37.66 |
| rainy_days | 4.22 |
| tmean_c | 26.50 |
| tmax_c | 40.18 |
| tmin_c | 11.77 |
| rh_pct | 81.95 |

## Weather QA issues

_none_

![fig_rainfall_and_cases.png](../05_figures/fig_rainfall_and_cases.png)

The two panels share the time axis but have separate scales (no dual axis). The figure shows co-variation only.
CSV: `02_processed_data/weekly_weather_by_unit.csv`.
