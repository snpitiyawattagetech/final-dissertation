# Mock Data — Data Dictionary

> **ALL FILES IN THIS FOLDER ARE SYNTHETIC.** They copy the structure and common problems of the real public sources so the pipeline can be built before the real data arrives. Never present them as real surveillance data. Swap them out by following *PROJECT_PLAN.md §6.4*.

Regenerate (deterministic): `python3 scripts/generate_mock_data.py --seed 42`

## Files

| File | Grain | Rows (seed 42) | Imitates |
|---|---|---|---|
| `dengue_weekly_raw.csv` | district × epi-week (+ revisions) | ~4,180 | NDCU weekly report tables, after PDF extraction |
| `weather_daily_raw.csv` | station × day | ~29,170 | Dept. of Meteorology daily station records |
| `population_district_raw.csv` | district × year | 80 | DCS mid-year estimates / 2024 census |
| `districts.csv` | district | 10 | Controlled district list (ISO 3166-2:LK codes) |
| `district_aliases.csv` | alias | ~22 | Name-standardisation lookup |
| `data_sources.csv` | source | 3 | Provenance register (seed rows) |
| `_truth/dengue_weekly_truth.csv` | district × ISO week | 4,180 | Clean ground truth, for **testing the cleaner only** |
| `_truth/weather_daily_truth.csv` | station × day | 29,220 | Clean ground truth |
| `_truth/injected_issues.json` | — | — | Log of every injected data-quality problem |

## Columns

**dengue_weekly_raw.csv**: `district_name` (free text, may be a variant), `year`, `epi_week` (ISO 8601 week, Mon–Sun; 2020 has week 53), `week_end` (Sunday), `reported_cases` (text; may be invalid), `report_version` (1 = original, 2 = revised), `source_doc`, `extracted_on`.

**weather_daily_raw.csv**: `station_id`, `station_name`, `district_hint`, `obs_date`, `rainfall_mm` (24 h total; `-999` = missing sentinel), `tmax_c`, `tmin_c`, `rh_mean_pct`.

**population_district_raw.csv**: `district_name`, `year`, `population`, `estimate_type`.

## Injected data-quality problems (what the audit and cleaner must catch)

| Problem | Where | Expected handling |
|---|---|---|
| District-name variants (`COLOMBO`, `Kaluthara`, `Rathnapura`, `Batticalo`, `Colombo RDHS` …) | dengue | Map via `district_aliases` → `district_code`; fail loudly on unknown names |
| ~1% missing district-weeks + a 3-week gap (Jaffna 2021 W20–22) | dengue | Keep as missing; flag; do **not** invent values for the target |
| 40 revised rows (`report_version = 2`) | dengue | Keep the latest version; store both in `dengue_reports` |
| 12 exact duplicate rows | dengue | Drop; count in the QA report |
| Invalid values `-1`, `-3`, `99999`, `88888`, `""`, `n/a`, `1O5` (OCR) | dengue | Coerce → NULL with reason code; never "fix" by guessing |
| 2% random NaN per weather column | weather | Weekly aggregation with a minimum of 5 of 7 days; otherwise NULL |
| 30 `-999` rainfall sentinels | weather | Convert to NULL |
| Station outage (Batticaloa, 1–25 Nov 2022) | weather | Weekly rows → NULL; imputation fitted on training data only |
| 6 implausible `tmax_c` values (3.2, 48.5, 51.0 °C) | weather | Range check (10–42 °C) → NULL |

## How the data was simulated

- **Weather:** stylised monthly rainfall climatology per district (SW monsoon peak May–Jun for the wet zone, NE monsoon peak Oct–Dec for the dry zone), wet/dry days drawn as Bernoulli with gamma-distributed amounts, a year-to-year wetness anomaly, seasonal temperature (warmest Apr–May), and humidity tied to rainfall.
- **Dengue:** AR(1) latent log-intensity (ρ = 0.85), driven by 4-week rainfall lagged about 4–7 weeks and temperature lagged 3 weeks. It is scaled so annual totals follow a national pattern (2019 ≈ 2× baseline, 2020–21 low, 2022–23 high), and counts are drawn from a negative binomial (k = 12).
- **Sanity checks (seed 42):** correlation of log cases with 4-week rainfall peaks at a lag of about 6 weeks (r ≈ 0.47); lag-1 autocorrelation is about 0.77; annual rainfall ranges from 1,330 mm (Jaffna) to 4,200 mm (Ratnapura).
- District case shares and population totals are approximate. They are there for realism, not accuracy.
