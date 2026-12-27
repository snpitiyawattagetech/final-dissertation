# Data inventory

_Generated 2026-12-27 19:55 from `03_database/dengue_real.db` by `src/reports/generate.py`._

Every source used by the prototype, as registered in the `data_sources` table (the source register). Original files
are kept unchanged in `01_raw_sources/`; their SHA-256 hash links each file to its register entry.

## Files in the raw-source folders

| file | size_kb | sha256 (first 12) | registered_as |
|---|---|---|---|
| 01_raw_sources/dengue/Weekly-Dengue-Update-2026-Week-48.pdf | 515.70 | 658d370f2c51 | NDCU-2026-W48-658d370f |
| 01_raw_sources/dengue/Weekly-Dengue-Update-2026-Week-49.pdf | 514.50 | 64d417c70a09 | NDCU-2026-W49-64d417c7 |
| 01_raw_sources/dengue/ndcu_archive/2026-W48_658d370f.pdf | 515.70 | 658d370f2c51 | NDCU-2026-W48-658d370f |
| 01_raw_sources/dengue/ndcu_archive/2026-W49_64d417c7.pdf | 514.50 | 64d417c70a09 | NDCU-2026-W49-64d417c7 |
| 01_raw_sources/dengue/weekly_dengue_2011_2025.csv | 2493.20 | 6847ac7ecf7b | SRC-DEN-DDH-2011-2025 |
| 01_raw_sources/mock_synthetic/README.md | 3.90 | 9e3f635c95f4 |  |
| 01_raw_sources/mock_synthetic/data_sources.csv | 0.90 | 34e313f15704 |  |
| 01_raw_sources/mock_synthetic/dengue_weekly_raw.csv | 283.10 | c1d7e39843d7 |  |
| 01_raw_sources/mock_synthetic/district_aliases.csv | 0.40 | 4540f72e8f8d |  |
| 01_raw_sources/mock_synthetic/districts.csv | 0.50 | f6ed7c391454 |  |
| 01_raw_sources/mock_synthetic/population_district_raw.csv | 3.00 | 6f4439e40014 |  |
| 01_raw_sources/mock_synthetic/weather_daily_raw.csv | 1589.50 | 8839f56373ff |  |
| 01_raw_sources/population/population_rdhs_TEMPLATE.csv | 36.70 | f5e659d279aa |  |
| 01_raw_sources/weather/weather_daily_nasa_power_2011_2025.csv | 10580.50 | 05468cf2298b | SRC-WX-NASAPOWER-2011-2025 |

## Source register

### NDCU-2026-W48-658d370f (dengue)

| Field | Value |
|---|---|
| Title | Weekly Dengue Update 2026 Week 48 |
| Organisation / owner | National Dengue Control Unit, Ministry of Health, Sri Lanka |
| URL | https://www.dengue.health.gov.lk/weekly-report/ |
| Access date | 2026-12-27 |
| Period / geography | Week 48 (23rd – 29th November 2026); weeks (47, 48) of (2025, 2026); 26 districts/RDHS |
| Format | PDF |
| Licence / terms | Public report; check NDCU reuse terms |
| Transformations | Table 1 extracted with pdfplumber (text-line parsing); archived as 2026-W48_658d370f.pdf; ISO week mapped to the overlapping Saturday-Friday week; 'Nil' read as 0; stored as cross-check (is_current=0), not used for modelling |
| Limitations | nan |
### NDCU-2026-W49-64d417c7 (dengue)

| Field | Value |
|---|---|
| Title | Weekly Dengue Update 2026 Week 49 |
| Organisation / owner | National Dengue Control Unit, Ministry of Health, Sri Lanka |
| URL | https://www.dengue.health.gov.lk/weekly-report/ |
| Access date | 2026-12-27 |
| Period / geography | Week 49 (30th November - 06th December 2026); weeks (48, 49) of (2025, 2026); 26 districts/RDHS |
| Format | PDF |
| Licence / terms | Public report; check NDCU reuse terms |
| Transformations | Table 1 extracted with pdfplumber (text-line parsing); archived as 2026-W49_64d417c7.pdf; ISO week mapped to the overlapping Saturday-Friday week; 'Nil' read as 0; stored as cross-check (is_current=0), not used for modelling |
| Limitations | nan |
### SRC-DEN-DDH-2011-2025 (dengue)

| Field | Value |
|---|---|
| Title | Weekly reported dengue cases by RDHS reporting unit, 2011-2025 |
| Organisation / owner | CRAN package denguedatahub (file note: 'Derived from CRAN denguedatahub; verify source labels and coverage') |
| URL | https://cran.r-project.org/package=denguedatahub |
| Access date | 2026-12-27 |
| Period / geography | 2011-01-01 to 2025-12-19; 26 units |
| Format | CSV |
| Licence / terms | Check package licence (CRAN) and the underlying Ministry of Health source terms |
| Transformations | Names standardised via district_aliases; dates used as key; source week labels kept as text |
| Limitations | Saturday-Friday weeks; year/week labels drift against the calendar; no deaths; different counting system from NDCU NaDSys weekly reports |
### SRC-WX-NASAPOWER-2011-2025 (weather)

| Field | Value |
|---|---|
| Title | Daily weather per RDHS reporting unit, 2011-2025 (NASA POWER) |
| Organisation / owner | NASA Langley Research Center, POWER Project |
| URL | https://power.larc.nasa.gov/ |
| Access date | 2026-12-27 |
| Period / geography | 2011-01-01 to 2025-12-31; 26 units, one grid point each |
| Format | CSV |
| Licence / terms | NASA POWER: free and open; citation requested |
| Transformations | Daily values aggregated to the dengue file's Saturday-Friday weeks (min 5 valid days) |
| Limitations | Gridded reanalysis/satellite estimates at one point per unit, not station observations; a single point may not represent the whole RDHS area |


## Not available / pending

- **Population** — not yet supplied. Fill `01_raw_sources/population/population_rdhs_TEMPLATE.csv` with official figures (Department of Census and Statistics mid-year estimates; RDHS populations from the Annual Health Bulletin) and rename it, then re-run the pipeline. Incidence per 100,000 is not computed until then.
- **Deaths** — not in the weekly RDHS dataset (field kept as NULL in `weekly_dengue`).
- **Sex, age, hospital categories, mosquito breeding / premise inspections, irrigation, drainage, town-level data** — not available as comparable weekly series; treated as context / future work (roadmap Stage 9). They are not invented.
