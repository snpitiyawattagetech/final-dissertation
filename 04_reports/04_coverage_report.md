# Coverage report

_Generated 2026-12-27 19:39 from `03_database/dengue_real.db` by `src/reports/generate.py`._

Expected, observed and missing weeks for each reporting unit over the study period **2011-01-01 → 2025-12-13**
(781 weeks). Inclusion rule: a unit is modelled if ≥ 90% of its weeks are observed.

| reporting_unit_code | reporting_unit | province | expected_weeks | observed_weeks | missing_weeks | coverage_pct | weather_coverage_pct | zero_weeks |
|---|---|---|---|---|---|---|---|---|
| LK-11 | Colombo | Western | 781 | 781 | 0 | 100.00 | 100.00 | 5 |
| LK-12 | Gampaha | Western | 781 | 781 | 0 | 100.00 | 100.00 | 17 |
| LK-13 | Kalutara | Western | 781 | 781 | 0 | 100.00 | 100.00 | 15 |
| LK-21 | Kandy | Central | 781 | 781 | 0 | 100.00 | 100.00 | 14 |
| LK-22 | Matale | Central | 781 | 781 | 0 | 100.00 | 100.00 | 33 |
| LK-23 | Nuwara Eliya | Central | 781 | 781 | 0 | 100.00 | 100.00 | 71 |
| LK-31 | Galle | Southern | 781 | 781 | 0 | 100.00 | 100.00 | 32 |
| LK-32 | Matara | Southern | 781 | 781 | 0 | 100.00 | 100.00 | 33 |
| LK-33 | Hambantota | Southern | 781 | 781 | 0 | 100.00 | 100.00 | 30 |
| LK-41 | Jaffna | Northern | 781 | 781 | 0 | 100.00 | 100.00 | 26 |
| LK-42 | Kilinochchi | Northern | 781 | 781 | 0 | 100.00 | 100.00 | 295 |
| LK-43 | Mannar | Northern | 781 | 781 | 0 | 100.00 | 100.00 | 266 |
| LK-44 | Vavuniya | Northern | 781 | 781 | 0 | 100.00 | 100.00 | 212 |
| LK-45 | Mullaitivu | Northern | 781 | 781 | 0 | 100.00 | 100.00 | 333 |
| LK-51 | Batticaloa | Eastern | 781 | 781 | 0 | 100.00 | 100.00 | 10 |
| LK-52-AMP | Ampara | Eastern | 781 | 781 | 0 | 100.00 | 100.00 | 203 |
| LK-52-KAL | Kalmunai | Eastern | 781 | 781 | 0 | 100.00 | 100.00 | 102 |
| LK-53 | Trincomalee | Eastern | 781 | 781 | 0 | 100.00 | 100.00 | 78 |
| LK-61 | Kurunegala | North Western | 781 | 781 | 0 | 100.00 | 100.00 | 5 |
| LK-62 | Puttalam | North Western | 781 | 781 | 0 | 100.00 | 100.00 | 38 |
| LK-71 | Anuradhapura | North Central | 781 | 781 | 0 | 100.00 | 100.00 | 30 |
| LK-72 | Polonnaruwa | North Central | 781 | 781 | 0 | 100.00 | 100.00 | 97 |
| LK-81 | Badulla | Uva | 781 | 781 | 0 | 100.00 | 100.00 | 33 |
| LK-82 | Monaragala | Uva | 781 | 781 | 0 | 100.00 | 100.00 | 110 |
| LK-91 | Ratnapura | Sabaragamuwa | 781 | 781 | 0 | 100.00 | 100.00 | 5 |
| LK-92 | Kegalle | Sabaragamuwa | 781 | 781 | 0 | 100.00 | 100.00 | 9 |

**Units excluded by the rule:** none — every unit meets the rule.

![fig_coverage_heatmap.png](../05_figures/fig_coverage_heatmap.png)

![fig_zero_weeks_heatmap.png](../05_figures/fig_zero_weeks_heatmap.png)

Zero-case weeks are explicit zeros in the source, not missing rows. CSV: `02_processed_data/coverage_by_unit.csv`.
