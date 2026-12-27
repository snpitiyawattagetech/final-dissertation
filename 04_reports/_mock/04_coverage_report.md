# Coverage report

> **SYNTHETIC (MOCK) DATA — pipeline test only. Do not use these numbers as findings.**

_Generated 2026-12-27 18:59 from `03_database/dengue_mock.db` by `src/reports/generate.py`._

Expected, observed and missing weeks for each reporting unit over the study period **2018-01-01 → 2025-12-22**
(417 weeks). Inclusion rule: a unit is modelled if ≥ 90% of its weeks are observed.

| reporting_unit_code | reporting_unit | province | expected_weeks | observed_weeks | missing_weeks | coverage_pct | weather_coverage_pct | zero_weeks |
|---|---|---|---|---|---|---|---|---|
| LK-11 | Colombo | Western | 417 | 412 | 5 | 98.80 | 100.00 | 0 |
| LK-12 | Gampaha | Western | 417 | 406 | 11 | 97.40 | 100.00 | 0 |
| LK-13 | Kalutara | Western | 417 | 410 | 7 | 98.30 | 100.00 | 0 |
| LK-21 | Kandy | Central | 417 | 414 | 3 | 99.30 | 100.00 | 0 |
| LK-31 | Galle | Southern | 417 | 414 | 3 | 99.30 | 100.00 | 0 |
| LK-32 | Matara | Southern | 417 | 411 | 6 | 98.60 | 100.00 | 1 |
| LK-41 | Jaffna | Northern | 417 | 412 | 5 | 98.80 | 100.00 | 0 |
| LK-51 | Batticaloa | Eastern | 417 | 411 | 6 | 98.60 | 99.00 | 0 |
| LK-61 | Kurunegala | North Western | 417 | 415 | 2 | 99.50 | 100.00 | 0 |
| LK-91 | Ratnapura | Sabaragamuwa | 417 | 412 | 5 | 98.80 | 100.00 | 1 |

**Units excluded by the rule:** none — every unit meets the rule.

![fig_coverage_heatmap.png](../../05_figures/_mock/fig_coverage_heatmap.png)

![fig_zero_weeks_heatmap.png](../../05_figures/_mock/fig_zero_weeks_heatmap.png)

Zero-case weeks are explicit zeros in the source, not missing rows. CSV: `02_processed_data/coverage_by_unit.csv`.
