# Dengue cases by age group and sex (optional)

Fill `dengue_cases_by_age_sex_TEMPLATE.csv` with **official** figures, save it under a new name (without
"TEMPLATE"), and run `make real`. One row per unit x year x category:

| column | meaning |
|---|---|
| reporting_unit | RDHS / district name as in the dengue data, or `Sri Lanka` for national figures |
| year | calendar year of the figures |
| dimension | `age_group` or `sex` |
| category | the age band exactly as in the source (e.g. `0-4`, `15-24`, `65+`) or `Male` / `Female` |
| cases | reported dengue cases |
| source | citation (publisher, table, year, URL / page) |

Possible sources: Annual Health Bulletin (Ministry of Health), Epidemiology Unit publications, a data request to
NDCU / the Epidemiology Unit. The dashboard uses the latest 3 years of shares to break a forecast down; units without
their own figures use national shares. These are **apportioned estimates**, not a model of age or sex.

## Loaded file: `dengue_cases_by_age_sex_published.csv`

National figures taken from published sources (full citations in its `source` column):

| Dimension | Year | Figures | Source |
|---|---|---|---|
| sex | 2024 | 28,260 male / 21,610 female (of 49,870 notifications) | Annual Health Bulletin 2024, as cited in Perera et al., Ceylon Med J 2026;71:99-107 |
| age_group | 2012, 2018 | share of cases < 9 and < 19 years | Malavige et al., PLoS NTD 2021;15(8):e0009624 (CC BY 4.0) |

Limitations: the figures are **national only**, so every RDHS unit uses the same shares. The age figures are from 2018,
the latest year with printed numbers that I found, and have only three bands. The 0-8 / 9-18 / 19+ counts are derived
from the printed count and percentages. Both sources are secondary citations of Ministry of Health data. Replace or
extend this file with Annual Health Bulletin or Epidemiology Unit tables by RDHS, year and finer age bands when you
can get them.
