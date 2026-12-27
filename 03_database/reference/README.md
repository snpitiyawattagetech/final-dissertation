# Reference data for the REAL dataset

- `districts.csv`: the 25 districts of Sri Lanka (ISO 3166-2:LK codes), province, broad climate zone, and an
  **approximate** centroid and area (used only for map bubbles). Replace these with values from a licensed boundary
  file (e.g. HDX/OCHA COD-AB) before using them for spatial analysis.
- `district_aliases.csv`: spellings seen in NDCU reports and other sources, mapped to district codes.
  `Kalmunai` (an RDHS region) maps to Ampara (LK-52): its cases are **added to Ampara** when reports are loaded
  (config: `real_data.aggregate_rdhs`).
