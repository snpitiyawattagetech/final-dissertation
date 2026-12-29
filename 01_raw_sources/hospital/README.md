# Hospital admissions and demand assumptions (optional)

## `dengue_admissions_by_hospital_TEMPLATE.csv`

| column | meaning |
|---|---|
| hospital_name | name as in the source |
| hospital_type | e.g. NH, TH, PGH, DGH, BH, DH (as in the source; optional) |
| reporting_unit | RDHS the hospital belongs to |
| year | calendar year |
| admissions | dengue / DHF admissions in that year |
| deaths | deaths (optional) |
| source | citation, e.g. Indoor Morbidity and Mortality Return (IMMR) table, Annual Health Bulletin, hospital request |

Shares of each hospital in its unit's admissions (latest 3 years) split the expected admissions by hospital.
If the file has both admissions and matching years of reported cases, an admission rate per unit is derived from the data.

## `hospital_demand_assumptions_TEMPLATE.csv`

Planning ratios used for expected hospital demand. Leave `reporting_unit` empty for a national value, or add rows per
unit. Every value needs a `source` (a citation, or "planning assumption: <who agreed it>"). The dashboard lets you
type values too; they are labelled as user assumptions.

Expected demand per week = forecast cases x admission rate; occupied beds ~= weekly admissions x length of stay / 7
(steady-state approximation); HDU beds = beds x HDU share; tests = admissions or cases x tests per unit.
