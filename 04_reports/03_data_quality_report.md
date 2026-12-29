# Data-quality report (dengue)

_Generated 2026-12-28 14:54 from `03_database/dengue_real.db` by `src/reports/generate.py`._

Created before any model is trained (roadmap Stage 3). Study period: **2011-01-01 → 2025-12-13**.

## Checks on the original file

| Check | Result |
|---|---|
| Source file | 01_raw_sources/dengue/weekly_dengue_2011_2025.csv |
| Total rows × columns | 20,306 × 9 |
| First / last date | 2011-01-01 / 2025-12-19 |
| Reporting units (original labels) | 26 |
| Minimum / maximum weekly cases | 0 / 2,631 |
| Zero-case rows (explicit 0 in source) | 2,102 (10.4%) |
| Blank mandatory fields | 0 |
| Duplicate keys (unit × period start) | 0 |
| Duplicate keys (unit × source year-week label) | 0 |
| Negative values | 0 |
| Non-numeric case values | 0 |
| Invalid epidemiological weeks (not 1–53) | 0 |
| Unusual reporting periods (not 7 days) | 0 |
| Weeks per source year (labels) | 2011: 52, 2012: 52, 2013: 52, 2014: 52, 2015: 52, 2016: 53, 2017: 52, 2018: 52, 2019: 52, 2020: 52, 2021: 53, 2022: 52, 2023: 51, 2024: 52, 2025: 52 |
| Standard reporting units | 26 |
| Provinces | 9 |

The source's own year/week labels drift against the 7-day periods (e.g. some years have 51 or 53 labels). The **dates are therefore used as the key** and each label is stored unchanged in `source_week_label`; every period whose label differs from the database calendar is logged as `LABEL_MISMATCH`.

**Rules applied.** A missing row is never treated as a zero-case week (zeros come only from explicit zeros in the
source). There must be one row per standard reporting unit × reporting week; duplicate keys would be investigated
(identical → dropped, conflicting → flagged) before any aggregation.

## Name standardisation (spelling differences)

| original_label | detail |
|---|---|
| Hambanthota | -> Hambantota (781 rows) |
| Kalmune | -> Kalmunai (781 rows) |
| NuwaraEliya | -> Nuwara Eliya (781 rows) |

## Label mismatches by year

| year | periods with label mismatch |
|---|---|
| 2013 | 1 |
| 2014 | 52 |
| 2015 | 52 |
| 2016 | 52 |
| 2019 | 1 |
| 2020 | 52 |
| 2021 | 52 |
| 2023 | 2 |
| 2024 | 52 |
| 2025 | 50 |

Full list: `qa_issues` table (issue_type = LABEL_MISMATCH).

## All logged QA issues

| table_name | issue_type | action | n_issues |
|---|---|---|---|
| dengue_reports | CROSSCHECK_DIFF | FLAGGED | 2334 |
| dengue_reports | OTHER | MAPPED | 254 |
| dengue_reports | TOTAL_MISMATCH | FLAGGED | 12 |
| dengue_reports | NAME_VARIANT | MAPPED | 3 |
| epi_weeks | LABEL_MISMATCH | FLAGGED | 366 |

## Missing weeks and coverage per reporting unit

| reporting_unit | province | expected_weeks | observed_weeks | missing_weeks | coverage_pct |
|---|---|---|---|---|---|
| Colombo | Western | 781 | 781 | 0 | 100.00 |
| Gampaha | Western | 781 | 781 | 0 | 100.00 |
| Kalutara | Western | 781 | 781 | 0 | 100.00 |
| Kandy | Central | 781 | 781 | 0 | 100.00 |
| Matale | Central | 781 | 781 | 0 | 100.00 |
| Nuwara Eliya | Central | 781 | 781 | 0 | 100.00 |
| Galle | Southern | 781 | 781 | 0 | 100.00 |
| Matara | Southern | 781 | 781 | 0 | 100.00 |
| Hambantota | Southern | 781 | 781 | 0 | 100.00 |
| Jaffna | Northern | 781 | 781 | 0 | 100.00 |
| Kilinochchi | Northern | 781 | 781 | 0 | 100.00 |
| Mannar | Northern | 781 | 781 | 0 | 100.00 |
| Vavuniya | Northern | 781 | 781 | 0 | 100.00 |
| Mullaitivu | Northern | 781 | 781 | 0 | 100.00 |
| Batticaloa | Eastern | 781 | 781 | 0 | 100.00 |
| Ampara | Eastern | 781 | 781 | 0 | 100.00 |
| Kalmunai | Eastern | 781 | 781 | 0 | 100.00 |
| Trincomalee | Eastern | 781 | 781 | 0 | 100.00 |
| Kurunegala | North Western | 781 | 781 | 0 | 100.00 |
| Puttalam | North Western | 781 | 781 | 0 | 100.00 |
| Anuradhapura | North Central | 781 | 781 | 0 | 100.00 |
| Polonnaruwa | North Central | 781 | 781 | 0 | 100.00 |
| Badulla | Uva | 781 | 781 | 0 | 100.00 |
| Monaragala | Uva | 781 | 781 | 0 | 100.00 |
| Ratnapura | Sabaragamuwa | 781 | 781 | 0 | 100.00 |
| Kegalle | Sabaragamuwa | 781 | 781 | 0 | 100.00 |
