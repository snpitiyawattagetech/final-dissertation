# Data inventory

> **SYNTHETIC (MOCK) DATA — pipeline test only. Do not use these numbers as findings.**

_Generated 2026-12-27 18:59 from `03_database/dengue_mock.db` by `src/reports/generate.py`._

Every source used by the prototype, as registered in the `data_sources` table (the source register). Original files
are kept unchanged in `01_raw_sources/`; their SHA-256 hash links each file to its register entry.

## Files in the raw-source folders

| file | size_kb | sha256 (first 12) | registered_as |
|---|---|---|---|
| 01_raw_sources/mock_synthetic/README.md | 3.90 | 9e3f635c95f4 |  |
| 01_raw_sources/mock_synthetic/data_sources.csv | 0.90 | 34e313f15704 |  |
| 01_raw_sources/mock_synthetic/dengue_weekly_raw.csv | 283.10 | c1d7e39843d7 | SRC-DEN-MOCK |
| 01_raw_sources/mock_synthetic/district_aliases.csv | 0.40 | 4540f72e8f8d |  |
| 01_raw_sources/mock_synthetic/districts.csv | 0.50 | f6ed7c391454 |  |
| 01_raw_sources/mock_synthetic/population_district_raw.csv | 3.00 | 6f4439e40014 | SRC-POP-MOCK |
| 01_raw_sources/mock_synthetic/weather_daily_raw.csv | 1589.50 | 8839f56373ff | SRC-WX-MOCK |

## Source register

### SRC-DEN-MOCK (dengue)

| Field | Value |
|---|---|
| Title | Dengue surveillance (weekly) |
| Organisation / owner | SYNTHETIC - mimics NDCU weekly reports |
| URL | https://www.dengue.health.gov.lk/weekly-report/ (real source to replace mock) |
| Access date | 2026-02-10 |
| Period / geography | 2018-W01..2025-W52, 10 districts |
| Format | CSV (real: PDF tables) |
| Licence / terms | N/A (synthetic) |
| Transformations | — |
| Limitations | Contains injected name variants, gaps, duplicates, invalid values |
### SRC-POP-MOCK (population)

| Field | Value |
|---|---|
| Title | District population |
| Organisation / owner | SYNTHETIC - approximates DCS estimates |
| URL | https://www.statistics.gov.lk/ |
| Access date | 2026-02-10 |
| Period / geography | 2018..2025 |
| Format | CSV |
| Licence / terms | N/A (synthetic) |
| Transformations | — |
| Limitations | Approximate magnitudes only; replace with official estimates |
### SRC-WX-MOCK (weather)

| Field | Value |
|---|---|
| Title | Daily station weather |
| Organisation / owner | SYNTHETIC - mimics Dept. of Meteorology |
| URL | https://www.meteo.gov.lk/ (or documented alternative, e.g. ERA5 / CHIRPS) |
| Access date | 2026-02-10 |
| Period / geography | 2018-01-01..2025-12-28, 10 stations |
| Format | CSV |
| Licence / terms | N/A (synthetic) |
| Transformations | — |
| Limitations | Contains NaNs, -999 sentinels, station outage, temperature spikes |


## Not available / pending

- **Deaths** — not in the weekly RDHS dataset (field kept as NULL in `weekly_dengue`).
- **Sex, age, hospital categories, mosquito breeding / premise inspections, irrigation, drainage, town-level data** — not available as comparable weekly series; treated as context / future work (roadmap Stage 9). They are not invented.
