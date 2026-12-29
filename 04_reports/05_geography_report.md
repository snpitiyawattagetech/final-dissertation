# Geography report

_Generated 2026-12-29 09:18 from `03_database/dengue_real.db` by `src/reports/generate.py`._

## Spatial unit

The modelling unit is the **Regional Director of Health Services (RDHS) area**: 26 units. Twenty-four RDHS
areas coincide with an administrative district (code = ISO 3166-2:LK district code). Ampara district has **two** RDHS
areas, Ampara (`LK-52-AMP`) and Kalmunai (`LK-52-KAL`); they are kept separate (not added together) and both carry
`parent_district_code = LK-52`.

| code | reporting_unit | unit_type | admin_level | parent_district_code | district | province | climate_zone | lat | lon |
|---|---|---|---|---|---|---|---|---|---|
| LK-21 | Kandy | RDHS | RDHS (= administrative district) | LK-21 | Kandy | Central | intermediate | 7.29 | 80.64 |
| LK-22 | Matale | RDHS | RDHS (= administrative district) | LK-22 | Matale | Central | intermediate | 7.70 | 80.66 |
| LK-23 | Nuwara Eliya | RDHS | RDHS (= administrative district) | LK-23 | Nuwara Eliya | Central | wet | 6.95 | 80.79 |
| LK-51 | Batticaloa | RDHS | RDHS (= administrative district) | LK-51 | Batticaloa | Eastern | dry | 7.84 | 81.56 |
| LK-52-AMP | Ampara | RDHS | RDHS (part of Ampara district) | LK-52 | Ampara | Eastern | dry | 7.07 | 81.83 |
| LK-52-KAL | Kalmunai | RDHS | RDHS (part of Ampara district) | LK-52 | Ampara | Eastern | dry | 7.41 | 81.83 |
| LK-53 | Trincomalee | RDHS | RDHS (= administrative district) | LK-53 | Trincomalee | Eastern | dry | 8.59 | 81.22 |
| LK-71 | Anuradhapura | RDHS | RDHS (= administrative district) | LK-71 | Anuradhapura | North Central | dry | 8.34 | 80.41 |
| LK-72 | Polonnaruwa | RDHS | RDHS (= administrative district) | LK-72 | Polonnaruwa | North Central | dry | 7.94 | 81.02 |
| LK-61 | Kurunegala | RDHS | RDHS (= administrative district) | LK-61 | Kurunegala | North Western | intermediate | 7.49 | 80.36 |
| LK-62 | Puttalam | RDHS | RDHS (= administrative district) | LK-62 | Puttalam | North Western | dry | 8.04 | 79.83 |
| LK-41 | Jaffna | RDHS | RDHS (= administrative district) | LK-41 | Jaffna | Northern | dry | 9.67 | 80.01 |
| LK-42 | Kilinochchi | RDHS | RDHS (= administrative district) | LK-42 | Kilinochchi | Northern | dry | 9.38 | 80.41 |
| LK-43 | Mannar | RDHS | RDHS (= administrative district) | LK-43 | Mannar | Northern | dry | 8.98 | 79.90 |
| LK-44 | Vavuniya | RDHS | RDHS (= administrative district) | LK-44 | Vavuniya | Northern | dry | 8.75 | 80.50 |
| LK-45 | Mullaitivu | RDHS | RDHS (= administrative district) | LK-45 | Mullaitivu | Northern | dry | 9.27 | 80.81 |
| LK-91 | Ratnapura | RDHS | RDHS (= administrative district) | LK-91 | Ratnapura | Sabaragamuwa | wet | 6.68 | 80.40 |
| LK-92 | Kegalle | RDHS | RDHS (= administrative district) | LK-92 | Kegalle | Sabaragamuwa | wet | 7.11 | 80.32 |
| LK-31 | Galle | RDHS | RDHS (= administrative district) | LK-31 | Galle | Southern | wet | 6.03 | 80.22 |
| LK-32 | Matara | RDHS | RDHS (= administrative district) | LK-32 | Matara | Southern | wet | 5.95 | 80.55 |
| LK-33 | Hambantota | RDHS | RDHS (= administrative district) | LK-33 | Hambantota | Southern | dry | 6.12 | 81.12 |
| LK-81 | Badulla | RDHS | RDHS (= administrative district) | LK-81 | Badulla | Uva | intermediate | 6.99 | 81.06 |
| LK-82 | Monaragala | RDHS | RDHS (= administrative district) | LK-82 | Monaragala | Uva | dry | 6.87 | 81.35 |
| LK-11 | Colombo | RDHS | RDHS (= administrative district) | LK-11 | Colombo | Western | wet | 6.94 | 79.85 |
| LK-12 | Gampaha | RDHS | RDHS (= administrative district) | LK-12 | Gampaha | Western | wet | 7.12 | 79.92 |
| LK-13 | Kalutara | RDHS | RDHS (= administrative district) | LK-13 | Kalutara | Western | wet | 6.57 | 80.03 |

## Province assignment

| province | reporting units |
|---|---|
| Central | Kandy, Matale, Nuwara Eliya |
| Eastern | Batticaloa, Ampara, Kalmunai, Trincomalee |
| North Central | Anuradhapura, Polonnaruwa |
| North Western | Kurunegala, Puttalam |
| Northern | Jaffna, Kilinochchi, Mannar, Vavuniya, Mullaitivu |
| Sabaragamuwa | Ratnapura, Kegalle |
| Southern | Galle, Matara, Hambantota |
| Uva | Badulla, Monaragala |
| Western | Colombo, Gampaha, Kalutara |

## Original-to-standard label mapping

Labels found in the dengue source and the number of rows each one supplied:

| original_label | reporting_unit_code | rows |
|---|---|---|
| Colombo | LK-11 | 981 |
| Gampaha | LK-12 | 981 |
| Kalutara | LK-13 | 981 |
| Kandy | LK-21 | 981 |
| Matale | LK-22 | 981 |
| Nuwara Eliya | LK-23 | 200 |
| NuwaraEliya | LK-23 | 781 |
| Galle | LK-31 | 981 |
| Matara | LK-32 | 981 |
| Hambanthota | LK-33 | 781 |
| Hambantota | LK-33 | 200 |
| Jaffna | LK-41 | 981 |
| Kilinochchi | LK-42 | 981 |
| Mannar | LK-43 | 981 |
| Vavuniya | LK-44 | 981 |
| Mullaitivu | LK-45 | 981 |
| Batticaloa | LK-51 | 981 |
| Ampara | LK-52-AMP | 981 |
| Kalmunai | LK-52-KAL | 200 |
| Kalmune | LK-52-KAL | 781 |
| Trincomalee | LK-53 | 981 |
| Kurunegala | LK-61 | 981 |
| Puttalam | LK-62 | 981 |
| Anuradhapura | LK-71 | 981 |
| Polonnaruwa | LK-72 | 981 |
| Badulla | LK-81 | 981 |
| Monaragala | LK-82 | 981 |
| Ratnapura | LK-91 | 981 |
| Kegalle | LK-92 | 981 |

All accepted spellings (used to map any source, including NDCU PDFs and the weather file):

| original_label | reporting_unit_code | standard_reporting_unit | district | province |
|---|---|---|---|---|
| CMC | LK-11 | Colombo | Colombo | Western |
| Colombo | LK-11 | Colombo | Colombo | Western |
| Colombo MC | LK-11 | Colombo | Colombo | Western |
| Colombo RDHS | LK-11 | Colombo | Colombo | Western |
| Gampaha | LK-12 | Gampaha | Gampaha | Western |
| Kalutara | LK-13 | Kalutara | Kalutara | Western |
| Kaluthara | LK-13 | Kalutara | Kalutara | Western |
| NIHS Kalutara | LK-13 | Kalutara | Kalutara | Western |
| Kandy | LK-21 | Kandy | Kandy | Central |
| Matale | LK-22 | Matale | Matale | Central |
| N'Eliya | LK-23 | Nuwara Eliya | Nuwara Eliya | Central |
| Nuwara Eliya | LK-23 | Nuwara Eliya | Nuwara Eliya | Central |
| Nuwara-Eliya | LK-23 | Nuwara Eliya | Nuwara Eliya | Central |
| NuwaraEliya | LK-23 | Nuwara Eliya | Nuwara Eliya | Central |
| Galle | LK-31 | Galle | Galle | Southern |
| Matara | LK-32 | Matara | Matara | Southern |
| Hambanthota | LK-33 | Hambantota | Hambantota | Southern |
| Hambantota | LK-33 | Hambantota | Hambantota | Southern |
| Jaffna | LK-41 | Jaffna | Jaffna | Northern |
| Kilinochchi | LK-42 | Kilinochchi | Kilinochchi | Northern |
| Kilinochi | LK-42 | Kilinochchi | Kilinochchi | Northern |
| Mannar | LK-43 | Mannar | Mannar | Northern |
| Vavuniya | LK-44 | Vavuniya | Vavuniya | Northern |
| Mulativu | LK-45 | Mullaitivu | Mullaitivu | Northern |
| Mullaitivu | LK-45 | Mullaitivu | Mullaitivu | Northern |
| Mullativu | LK-45 | Mullaitivu | Mullaitivu | Northern |
| Batticalo | LK-51 | Batticaloa | Batticaloa | Eastern |
| Batticaloa | LK-51 | Batticaloa | Batticaloa | Eastern |
| Ampara | LK-52-AMP | Ampara | Ampara | Eastern |
| Ampara RDHS | LK-52-AMP | Ampara | Ampara | Eastern |
| Amparai | LK-52-AMP | Ampara | Ampara | Eastern |
| Kalmunai | LK-52-KAL | Kalmunai | Ampara | Eastern |
| Kalmunai RDHS | LK-52-KAL | Kalmunai | Ampara | Eastern |
| Kalmune | LK-52-KAL | Kalmunai | Ampara | Eastern |
| Trinco | LK-53 | Trincomalee | Trincomalee | Eastern |
| Trincomalee | LK-53 | Trincomalee | Trincomalee | Eastern |
| Kurunagala | LK-61 | Kurunegala | Kurunegala | North Western |
| Kurunegala | LK-61 | Kurunegala | Kurunegala | North Western |
| Puttalam | LK-62 | Puttalam | Puttalam | North Western |
| Puttlam | LK-62 | Puttalam | Puttalam | North Western |
| Anuradapura | LK-71 | Anuradhapura | Anuradhapura | North Central |
| Anuradhapura | LK-71 | Anuradhapura | Anuradhapura | North Central |
| Polonnaruwa | LK-72 | Polonnaruwa | Polonnaruwa | North Central |
| Badulla | LK-81 | Badulla | Badulla | Uva |
| Monaragala | LK-82 | Monaragala | Monaragala | Uva |
| Moneragala | LK-82 | Monaragala | Monaragala | Uva |
| Rathnapura | LK-91 | Ratnapura | Ratnapura | Sabaragamuwa |
| Ratnapura | LK-91 | Ratnapura | Ratnapura | Sabaragamuwa |
| Kegalla | LK-92 | Kegalle | Kegalle | Sabaragamuwa |
| Kegalle | LK-92 | Kegalle | Kegalle | Sabaragamuwa |

## Weather points

| station_id | station_name | reporting_unit_code | lat | lon |
|---|---|---|---|---|
| POWER-LK-11 | NASA POWER point 6.939,79.854 | LK-11 | 6.94 | 79.85 |
| POWER-LK-12 | NASA POWER point 7.119,79.916 | LK-12 | 7.12 | 79.92 |
| POWER-LK-13 | NASA POWER point 6.575,80.029 | LK-13 | 6.57 | 80.03 |
| POWER-LK-21 | NASA POWER point 7.293,80.635 | LK-21 | 7.29 | 80.64 |
| POWER-LK-22 | NASA POWER point 7.698,80.661 | LK-22 | 7.70 | 80.66 |
| POWER-LK-23 | NASA POWER point 6.950,80.789 | LK-23 | 6.95 | 80.79 |
| POWER-LK-31 | NASA POWER point 6.033,80.215 | LK-31 | 6.03 | 80.21 |
| POWER-LK-32 | NASA POWER point 5.948,80.548 | LK-32 | 5.95 | 80.55 |
| POWER-LK-33 | NASA POWER point 6.125,81.124 | LK-33 | 6.12 | 81.12 |
| POWER-LK-41 | NASA POWER point 9.665,80.009 | LK-41 | 9.67 | 80.01 |
| POWER-LK-42 | NASA POWER point 9.384,80.409 | LK-42 | 9.38 | 80.41 |
| POWER-LK-43 | NASA POWER point 8.981,79.904 | LK-43 | 8.98 | 79.90 |
| POWER-LK-44 | NASA POWER point 8.754,80.498 | LK-44 | 8.75 | 80.50 |
| POWER-LK-45 | NASA POWER point 9.270,80.815 | LK-45 | 9.27 | 80.81 |
| POWER-LK-51 | NASA POWER point 7.838,81.557 | LK-51 | 7.84 | 81.56 |
| POWER-LK-52-AMP | NASA POWER point 7.074,81.832 | LK-52-AMP | 7.07 | 81.83 |
| POWER-LK-52-KAL | NASA POWER point 7.413,81.827 | LK-52-KAL | 7.41 | 81.83 |
| POWER-LK-53 | NASA POWER point 8.587,81.215 | LK-53 | 8.59 | 81.22 |
| POWER-LK-61 | NASA POWER point 7.487,80.365 | LK-61 | 7.49 | 80.36 |
| POWER-LK-62 | NASA POWER point 8.036,79.828 | LK-62 | 8.04 | 79.83 |
| POWER-LK-71 | NASA POWER point 8.335,80.411 | LK-71 | 8.33 | 80.41 |
| POWER-LK-72 | NASA POWER point 7.940,81.019 | LK-72 | 7.94 | 81.02 |
| POWER-LK-81 | NASA POWER point 6.990,81.057 | LK-81 | 6.99 | 81.06 |
| POWER-LK-82 | NASA POWER point 6.873,81.351 | LK-82 | 6.87 | 81.35 |
| POWER-LK-91 | NASA POWER point 6.683,80.399 | LK-91 | 6.68 | 80.40 |
| POWER-LK-92 | NASA POWER point 7.113,80.322 | LK-92 | 7.11 | 80.32 |

![fig_reporting_units_map.png](../05_figures/fig_reporting_units_map.png)

Coordinates are the NASA POWER grid points used for each unit's weather, not polygon centroids.
