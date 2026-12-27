# Geography report

> **SYNTHETIC (MOCK) DATA — pipeline test only. Do not use these numbers as findings.**

_Generated 2026-12-27 18:59 from `03_database/dengue_mock.db` by `src/reports/generate.py`._

## Spatial unit

The modelling unit is the **Regional Director of Health Services (RDHS) area**: 10 units. Twenty-four RDHS
areas coincide with an administrative district (code = ISO 3166-2:LK district code). Ampara district has **two** RDHS
areas, Ampara (`LK-52-AMP`) and Kalmunai (`LK-52-KAL`); they are kept separate (not added together) and both carry
`parent_district_code = LK-52`.

| code | reporting_unit | unit_type | admin_level | parent_district_code | district | province | climate_zone | lat | lon |
|---|---|---|---|---|---|---|---|---|---|
| LK-21 | Kandy | district | district | LK-21 | Kandy | Central | intermediate | 7.29 | 80.64 |
| LK-51 | Batticaloa | district | district | LK-51 | Batticaloa | Eastern | dry | 7.73 | 81.67 |
| LK-61 | Kurunegala | district | district | LK-61 | Kurunegala | North Western | intermediate | 7.49 | 80.36 |
| LK-41 | Jaffna | district | district | LK-41 | Jaffna | Northern | dry | 9.66 | 80.03 |
| LK-91 | Ratnapura | district | district | LK-91 | Ratnapura | Sabaragamuwa | wet | 6.71 | 80.38 |
| LK-31 | Galle | district | district | LK-31 | Galle | Southern | wet | 6.05 | 80.22 |
| LK-32 | Matara | district | district | LK-32 | Matara | Southern | wet | 5.95 | 80.53 |
| LK-11 | Colombo | district | district | LK-11 | Colombo | Western | wet | 6.93 | 79.86 |
| LK-12 | Gampaha | district | district | LK-12 | Gampaha | Western | wet | 7.08 | 80.00 |
| LK-13 | Kalutara | district | district | LK-13 | Kalutara | Western | wet | 6.58 | 79.96 |

## Province assignment

| province | reporting units |
|---|---|
| Central | Kandy |
| Eastern | Batticaloa |
| North Western | Kurunegala |
| Northern | Jaffna |
| Sabaragamuwa | Ratnapura |
| Southern | Galle, Matara |
| Western | Colombo, Gampaha, Kalutara |

## Original-to-standard label mapping

Labels found in the dengue source and the number of rows each one supplied:

| original_label | reporting_unit_code | rows |
|---|---|---|
| COLOMBO | LK-11 | 3 |
| Colombo | LK-11 | 399 |
| Colombo  | LK-11 | 4 |
| Colombo RDHS | LK-11 | 10 |
| GAMPAHA | LK-12 | 22 |
| Gampaha | LK-12 | 392 |
| KALUTARA | LK-13 | 8 |
| Kalutara | LK-13 | 391 |
| Kaluthara | LK-13 | 13 |
| Kandy | LK-21 | 422 |
| Galle | LK-31 | 418 |
| Matara | LK-32 | 414 |
| Jaffna | LK-41 | 417 |
| BATTICALOA | LK-51 | 11 |
| Batticalo | LK-51 | 9 |
| Batticaloa | LK-51 | 396 |
| Kurunagala | LK-61 | 22 |
| Kurunegala | LK-61 | 396 |
| Rathnapura | LK-91 | 9 |
| Ratnapura | LK-91 | 396 |
| Ratnapura RDHS | LK-91 | 13 |

All accepted spellings (used to map any source, including NDCU PDFs and the weather file):

| original_label | reporting_unit_code | standard_reporting_unit | district | province |
|---|---|---|---|---|
| Colombo | LK-11 | Colombo | Colombo | Western |
| Colombo RDHS | LK-11 | Colombo | Colombo | Western |
| Gampaha | LK-12 | Gampaha | Gampaha | Western |
| Kalutara | LK-13 | Kalutara | Kalutara | Western |
| Kaluthara | LK-13 | Kalutara | Kalutara | Western |
| Kandy | LK-21 | Kandy | Kandy | Central |
| Galle | LK-31 | Galle | Galle | Southern |
| Matara | LK-32 | Matara | Matara | Southern |
| Jaffna | LK-41 | Jaffna | Jaffna | Northern |
| Batticalo | LK-51 | Batticaloa | Batticaloa | Eastern |
| Batticaloa | LK-51 | Batticaloa | Batticaloa | Eastern |
| Kurunagala | LK-61 | Kurunegala | Kurunegala | North Western |
| Kurunegala | LK-61 | Kurunegala | Kurunegala | North Western |
| Rathnapura | LK-91 | Ratnapura | Ratnapura | Sabaragamuwa |
| Ratnapura | LK-91 | Ratnapura | Ratnapura | Sabaragamuwa |
| Ratnapura RDHS | LK-91 | Ratnapura | Ratnapura | Sabaragamuwa |

## Weather points

| station_id | station_name | reporting_unit_code | lat | lon |
|---|---|---|---|---|
| ST-43466 | Colombo | LK-11 |  |  |
| ST-43450 | Katunayake | LK-12 |  |  |
| ST-43470 | Kalutara | LK-13 |  |  |
| ST-43495 | Galle | LK-31 |  |  |
| ST-43497 | Matara | LK-32 |  |  |
| ST-43473 | Ratnapura | LK-91 |  |  |
| ST-43444 | Kandy | LK-21 |  |  |
| ST-43441 | Kurunegala | LK-61 |  |  |
| ST-43404 | Jaffna | LK-41 |  |  |
| ST-43436 | Batticaloa | LK-51 |  |  |

![fig_reporting_units_map.png](../../05_figures/_mock/fig_reporting_units_map.png)

Coordinates are the NASA POWER grid points used for each unit's weather, not polygon centroids.
