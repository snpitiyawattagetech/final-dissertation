# Data-quality report (dengue)

> **SYNTHETIC (MOCK) DATA — pipeline test only. Do not use these numbers as findings.**

_Generated 2026-12-27 18:59 from `03_database/dengue_mock.db` by `src/reports/generate.py`._

Created before any model is trained (roadmap Stage 3). Study period: **2018-01-01 → 2025-12-22**.

## Checks on the original file

| Check | Result |
|---|---|
| Standard reporting units | 10 |
| Provinces | 7 |



**Rules applied.** A missing row is never treated as a zero-case week (zeros come only from explicit zeros in the
source). There must be one row per standard reporting unit × reporting week; duplicate keys would be investigated
(identical → dropped, conflicting → flagged) before any aggregation.

## Name standardisation (spelling differences)

| original_label | detail |
|---|---|
| BATTICALOA | -> Batticaloa |
| Batticalo | -> Batticaloa |
| COLOMBO | -> Colombo |
| Colombo  | -> Colombo |
| Colombo RDHS | -> Colombo |
| GAMPAHA | -> Gampaha |
| KALUTARA | -> Kalutara |
| Kaluthara | -> Kalutara |
| Kurunagala | -> Kurunegala |
| Rathnapura | -> Ratnapura |
| Ratnapura RDHS | -> Ratnapura |

## Label mismatches by year

_none_

Full list: `qa_issues` table (issue_type = LABEL_MISMATCH).

## All logged QA issues

| table_name | issue_type | action | n_issues |
|---|---|---|---|
| dengue_reports | NAME_VARIANT | MAPPED | 124 |
| dengue_reports | MISSING_RECORD | FLAGGED | 53 |
| dengue_reports | REVISED_RECORD | KEPT_LATEST | 40 |
| dengue_reports | EXACT_DUPLICATE | DROPPED | 12 |
| dengue_reports | INVALID_VALUE | SET_NULL | 5 |
| dengue_reports | IMPLAUSIBLE_VALUE | SET_NULL | 2 |
| dengue_reports | NEGATIVE_VALUE | SET_NULL | 2 |
| dengue_reports | REPORTING_GAP | FLAGGED | 1 |
| weather_daily | SENTINEL_VALUE | SET_NULL | 30 |
| weather_daily | OUT_OF_RANGE | SET_NULL | 6 |
| weather_records | INSUFFICIENT_DAYS | SET_NULL | 4 |

## Missing weeks and coverage per reporting unit

| reporting_unit | province | expected_weeks | observed_weeks | missing_weeks | coverage_pct |
|---|---|---|---|---|---|
| Colombo | Western | 417 | 412 | 5 | 98.80 |
| Gampaha | Western | 417 | 406 | 11 | 97.40 |
| Kalutara | Western | 417 | 410 | 7 | 98.30 |
| Kandy | Central | 417 | 414 | 3 | 99.30 |
| Galle | Southern | 417 | 414 | 3 | 99.30 |
| Matara | Southern | 417 | 411 | 6 | 98.60 |
| Jaffna | Northern | 417 | 412 | 5 | 98.80 |
| Batticaloa | Eastern | 417 | 411 | 6 | 98.60 |
| Kurunegala | North Western | 417 | 415 | 2 | 99.50 |
| Ratnapura | Sabaragamuwa | 417 | 412 | 5 | 98.80 |
