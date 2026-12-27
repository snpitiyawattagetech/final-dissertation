# Data dictionary

> **SYNTHETIC (MOCK) DATA — pipeline test only. Do not use these numbers as findings.**

_Generated 2026-12-27 18:59 from `03_database/dengue_mock.db` by `src/reports/generate.py`._

Field definitions for the roadmap tables (`weekly_dengue`, `geography`, `population` are SQL views over the
normalised tables in `03_database/sql/schema.sql`) and every model feature. Also saved as
`02_processed_data/data_dictionary.csv`.

## Data tables

| table | field | meaning | type | units | missing rule | source |
|---|---|---|---|---|---|---|
| weekly_dengue | year, epi_week | Reporting year / week number of the period (calendar rule: year containing the middle day of the period) | INTEGER | — | never missing | derived from dates |
| weekly_dengue | week_start_date, week_end_date | First / last day of the 7-day reporting period (Saturday–Friday for the real data) | TEXT (ISO date) | date | never missing | dengue source |
| weekly_dengue | reporting_unit_code | Standard reporting-unit code: ISO 3166-2:LK district code, or LK-52-AMP / LK-52-KAL for the two Ampara RDHS | TEXT | — | never missing | 03_database/reference/districts.csv |
| weekly_dengue | reporting_unit | Standard reporting-unit (RDHS) name | TEXT | — | never missing | geography table |
| weekly_dengue | district, province | Administrative district and province of the unit | TEXT | — | never missing | geography table |
| weekly_dengue | cases | Reported dengue cases in the week | INTEGER | cases/week | NULL = not reported or invalid; a missing row is never treated as 0; 0 only when the source says 0 | dengue source |
| weekly_dengue | deaths | Dengue deaths in the week | INTEGER | deaths/week | not available in the source (always NULL) | — |
| weekly_dengue | source_week_label | Year-week label exactly as printed in the source (kept for audit; dates are the key) | TEXT | — | as in source | dengue source |
| weekly_dengue | source_id, report_version | Source register entry and version of the value (revisions) | TEXT / INTEGER | — | never missing | pipeline |
| geography | original_label | Unit name as it appears in any source (spelling variants included) | TEXT | — | — | sources |
| geography | standard_reporting_unit, unit_type, administrative_level | Standardised name and level of the unit | TEXT | — | — | reference table |
| population | population, reference_year, estimate_type | Official population of the unit for a year | INTEGER | persons | NULL until official figures are loaded | DCS / Annual Health Bulletin |
| weather_records | rain_mm | Weekly rainfall = mean daily rainfall over valid days × 7 | REAL | mm/week | NULL if < 5 valid days | NASA POWER (daily) |
| weather_records | rainy_days | Days in the week with rainfall ≥ 1 mm | INTEGER | days | NULL if < 5 valid days | NASA POWER (daily) |
| weather_records | tmean_c | Mean of daily mean 2 m air temperature | REAL | °C | NULL if < 5 valid days | NASA POWER (daily) |
| weather_records | tmax_c / tmin_c | Highest daily maximum / lowest daily minimum temperature in the week | REAL | °C | NULL if < 5 valid days | NASA POWER (daily) |
| weather_records | rh_pct | Mean daily relative humidity (2 m) | REAL | % | NULL if < 5 valid days | NASA POWER (daily) |
| weather_records | valid_days | Number of days with observations in the week | INTEGER | days | 0 if no data | pipeline |
| features | y_target | Target: reported cases in week t+1 (one week ahead of the origin week t) | REAL | cases/week | row excluded from training/scoring if NULL | weekly_dengue |

## Model features (origin week = t, target week = t+1)

| table | field | meaning | type | units | missing rule | feature group |
|---|---|---|---|---|---|---|
| features | cases_current_week | Cases in the origin week t (latest known week) | REAL | cases | NULL where history is too short or input missing (models impute / handle) | case_history |
| features | cases_growth | log(1+cases_t) − log(1+cases_{t−1}) | REAL | — | NULL where history is too short or input missing (models impute / handle) | case_history |
| features | cases_lag_1_week | Cases in week t−1 | REAL | cases | NULL where history is too short or input missing (models impute / handle) | case_history |
| features | cases_lag_2_week | Cases in week t−2 | REAL | cases | NULL where history is too short or input missing (models impute / handle) | case_history |
| features | cases_lag_3_week | Cases in week t−3 | REAL | cases | NULL where history is too short or input missing (models impute / handle) | case_history |
| features | cases_lag_7_week | Cases in week t−7 | REAL | cases | NULL where history is too short or input missing (models impute / handle) | case_history |
| features | cases_rolling_4_week_mean | Mean cases over weeks t−3..t | REAL | cases | NULL where history is too short or input missing (models impute / handle) | case_history |
| features | cases_rolling_4_week_std | Std of cases over weeks t−3..t | REAL | cases | NULL where history is too short or input missing (models impute / handle) | case_history |
| features | cases_rolling_8_week_mean | Mean cases over weeks t−7..t | REAL | cases | NULL where history is too short or input missing (models impute / handle) | case_history |
| features | cases_same_week_last_year | Cases in the target week one year earlier (week t+1−52) | REAL | cases | NULL where history is too short or input missing (models impute / handle) | case_history |
| features | incidence_current_week | Cases in week t per 100,000 population (needs population) | REAL | per 100,000 | NULL where history is too short or input missing (models impute / handle) | case_history |
| features | mean_humidity | Mean relative humidity in week t | REAL | % | NULL where history is too short or input missing (models impute / handle) | humidity |
| features | mean_humidity_lag_1_week | Mean relative humidity in week t−1 | REAL | % | NULL where history is too short or input missing (models impute / handle) | humidity |
| features | mean_humidity_lag_3_week | Mean relative humidity in week t−3 | REAL | % | NULL where history is too short or input missing (models impute / handle) | humidity |
| features | mean_humidity_lag_5_week | Mean relative humidity in week t−5 | REAL | % | NULL where history is too short or input missing (models impute / handle) | humidity |
| features | mean_temperature | Mean temperature in week t | REAL | °C | NULL where history is too short or input missing (models impute / handle) | temperature |
| features | mean_temperature_lag_1_week | Mean temperature in week t−1 | REAL | °C | NULL where history is too short or input missing (models impute / handle) | temperature |
| features | mean_temperature_lag_2_week | Mean temperature in week t−2 | REAL | °C | NULL where history is too short or input missing (models impute / handle) | temperature |
| features | mean_temperature_lag_3_week | Mean temperature in week t−3 | REAL | °C | NULL where history is too short or input missing (models impute / handle) | temperature |
| features | mean_temperature_lag_4_week | Mean temperature in week t−4 | REAL | °C | NULL where history is too short or input missing (models impute / handle) | temperature |
| features | mean_temperature_lag_5_week | Mean temperature in week t−5 | REAL | °C | NULL where history is too short or input missing (models impute / handle) | temperature |
| features | monsoon_ne | 1 if the target week is in the North-East monsoon (Dec–Feb) | REAL | — | NULL where history is too short or input missing (models impute / handle) | seasonality |
| features | monsoon_sw | 1 if the target week is in the South-West monsoon (May–Sep) | REAL | — | NULL where history is too short or input missing (models impute / handle) | seasonality |
| features | rainfall_current_week | Rainfall in week t | REAL | mm | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainfall_lag_1_week | Rainfall in week t−1 | REAL | mm | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainfall_lag_2_week | Rainfall in week t−2 | REAL | mm | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainfall_lag_3_week | Rainfall in week t−3 | REAL | mm | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainfall_lag_4_week | Rainfall in week t−4 | REAL | mm | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainfall_lag_5_week | Rainfall in week t−5 | REAL | mm | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainfall_lag_6_week | Rainfall in week t−6 | REAL | mm | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainfall_lag_7_week | Rainfall in week t−7 | REAL | mm | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainfall_rolling_4_week | Rainfall summed over weeks t−3..t | REAL | mm | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainfall_rolling_4_week_lag_3_week | 4-week rainfall total ending week t−3 | REAL | mm | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainfall_rolling_4_week_lag_5_week | 4-week rainfall total ending week t−5 | REAL | mm | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainfall_rolling_4_week_lag_7_week | 4-week rainfall total ending week t−7 | REAL | mm | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainy_days | Rain days (≥1 mm) in week t | REAL | days | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainy_days_lag_1_week | Rain days in week t−1 | REAL | days | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | rainy_days_lag_2_week | Rain days in week t−2 | REAL | days | NULL where history is too short or input missing (models impute / handle) | rainfall |
| features | season_cos | Day-of-year of the target week on a circle (known in advance) | REAL | — | NULL where history is too short or input missing (models impute / handle) | seasonality |
| features | season_sin | Day-of-year of the target week on a circle (known in advance) | REAL | — | NULL where history is too short or input missing (models impute / handle) | seasonality |
| features | temperature_max | Weekly maximum temperature in week t | REAL | °C | NULL where history is too short or input missing (models impute / handle) | temperature |
| features | temperature_min | Weekly minimum temperature in week t | REAL | °C | NULL where history is too short or input missing (models impute / handle) | temperature |
| features | zone_dry | 1 if the unit is in the dry climate zone | REAL | — | NULL where history is too short or input missing (models impute / handle) | geography |
| features | zone_intermediate | 1 if the unit is in the intermediate climate zone | REAL | — | NULL where history is too short or input missing (models impute / handle) | geography |
| features | zone_wet | 1 if the unit is in the wet climate zone | REAL | — | NULL where history is too short or input missing (models impute / handle) | geography |
| features | district_code | Reporting-unit identity (categorical) | category | — | NULL where history is too short or input missing (models impute / handle) | geography |
