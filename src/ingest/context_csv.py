"""Optional context data: dengue cases by age group / sex, hospital admissions, and planning ratios
for expected hospital demand (roadmap Stage 9).

The project contains NO such figures. This module writes empty templates and loads files the
researcher fills from official sources (e.g. Annual Health Bulletin, Epidemiology Unit, NDCU,
Indoor Morbidity and Mortality Returns, hospital/RDHS requests). A file whose name contains
"TEMPLATE" is never loaded. Re-loading a changed file replaces the rows of its previous version.

Folders (config data.raw_dir):
    01_raw_sources/demographics/   cases by age group / sex
    01_raw_sources/hospital/       admissions by hospital; demand assumptions
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date
from pathlib import Path

import pandas as pd

from src.config import file_sha256, load_config
from src.pipeline.clean import alias_map
from src.pipeline.runs import PipelineRun

BREAKDOWN_COLS = ["reporting_unit", "year", "dimension", "category", "cases", "source"]
HOSPITAL_COLS = ["hospital_name", "hospital_type", "reporting_unit", "year", "admissions", "deaths", "source"]
ASSUMPTION_COLS = ["parameter", "reporting_unit", "value", "unit", "source"]
PARAMETERS = {
    "admission_rate": ("share of reported cases admitted to hospital (0-1)", "fraction"),
    "mean_length_of_stay_days": ("mean hospital stay of a dengue admission", "days"),
    "hdu_share_of_admissions": ("share of admissions needing high-dependency care (0-1)", "fraction"),
    "fbc_tests_per_admission": ("full blood counts per admission", "tests"),
    "ns1_tests_per_case": ("NS1 antigen tests per reported case", "tests"),
}
NATIONAL = {"", "sri lanka", "national", "all", "lk", "nan"}
SEX = {"m": "Male", "male": "Male", "men": "Male", "f": "Female", "female": "Female", "women": "Female"}

README = {
    "demographics": """# Dengue cases by age group and sex (optional)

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
""",
    "hospital": """# Hospital admissions and demand assumptions (optional)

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
""",
}


def write_templates(cfg: dict | None = None) -> list[Path]:
    cfg = cfg or load_config("real")
    raw = Path(cfg["data"]["raw_dir"])
    out = []
    for folder, name, cols, rows in [
        ("demographics", "dengue_cases_by_age_sex_TEMPLATE.csv", BREAKDOWN_COLS, []),
        ("hospital", "dengue_admissions_by_hospital_TEMPLATE.csv", HOSPITAL_COLS, []),
        ("hospital", "hospital_demand_assumptions_TEMPLATE.csv", ASSUMPTION_COLS,
         [{"parameter": p, "reporting_unit": "", "value": "", "unit": u, "source": ""} for p, (_, u) in PARAMETERS.items()]),
    ]:
        d = raw / folder
        d.mkdir(parents=True, exist_ok=True)
        if not (d / "README.md").exists():
            (d / "README.md").write_text(README[folder])
        p = d / name
        if not p.exists():
            pd.DataFrame(rows, columns=cols).to_csv(p, index=False)
        out.append(p)
    return out


def _kind(df: pd.DataFrame) -> str | None:
    cols = set(c.strip().lower() for c in df.columns)
    if {"dimension", "category", "cases"} <= cols:
        return "breakdown"
    if {"hospital_name", "admissions"} <= cols:
        return "hospital"
    if {"parameter", "value"} <= cols:
        return "assumptions"
    return None


def _unit(name, aliases: dict) -> tuple[bool, str | None]:
    """(is_valid, code). National labels -> (True, None)."""
    n = "" if name is None or (isinstance(name, float) and pd.isna(name)) else str(name).strip().lower()
    if n in NATIONAL:
        return True, None
    code = aliases.get(n)
    return (code is not None), code


def _register(conn, path: Path, kind: str, titles: dict) -> str:
    """Register a context file; drop rows of an older version of the same file (cascade)."""
    sha = file_sha256(path)
    sid = f"SRC-CTX-{sha[:10]}"
    old = conn.execute("SELECT source_id FROM data_sources WHERE title=? AND source_id<>?", (titles[kind] + path.name, sid)).fetchall()
    for (o,) in old:
        conn.execute("DELETE FROM data_sources WHERE source_id=?", (o,))
    conn.execute("""INSERT OR REPLACE INTO data_sources (source_id, dataset, title, publisher, access_date, format,
                    file_sha256, transformations, limitations, is_synthetic)
                    VALUES (?, 'other', ?, 'see source column of the file', ?, 'CSV', ?, ?, ?, 0)""",
                 (sid, titles[kind] + path.name, date.fromtimestamp(path.stat().st_mtime).isoformat(), sha,
                  "names standardised via district_aliases; rows with unknown units or invalid values skipped (qa_issues)",
                  "context data supplied by the researcher; comparability with the weekly RDHS series to be checked"))
    return sid


TITLES = {"breakdown": "Dengue cases by age group / sex: ", "hospital": "Dengue admissions by hospital: ",
          "assumptions": "Hospital demand assumptions: "}


def ingest_context_file(conn: sqlite3.Connection, path: Path) -> dict:
    path = Path(path)
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df.columns = [c.strip().lower() for c in df.columns]
    kind = _kind(df)
    if kind is None:
        raise ValueError(f"{path.name}: columns not recognised (use one of the templates)")
    aliases = alias_map(conn)
    loaded, skipped = 0, 0
    with PipelineRun(conn, "ingest", {"dataset": f"context_{kind}", "file": path.name}) as run:
        sid = _register(conn, path, kind, TITLES)
        conn.execute("DELETE FROM case_breakdown WHERE source_id=?", (sid,))
        conn.execute("DELETE FROM hospitals WHERE source_id=?", (sid,))
        conn.execute("DELETE FROM demand_assumptions WHERE source_id=?", (sid,))

        def bad(i, why, raw=None):
            nonlocal skipped
            skipped += 1
            run.issue("context", f"{path.name} row {i + 2}", "INVALID_VALUE", "EXCLUDED", raw, why)

        for i, r in df.iterrows():
            if all(str(v).strip() == "" for v in r.values):
                continue
            ok, code = _unit(r.get("reporting_unit"), aliases)
            if not ok:
                bad(i, "unknown reporting unit (add it to district_aliases.csv)", r.get("reporting_unit"))
                continue
            if kind == "breakdown":
                dim = str(r.dimension).strip().lower().replace(" ", "_")
                dim = {"age": "age_group", "agegroup": "age_group", "gender": "sex"}.get(dim, dim)
                cat = str(r.category).strip()
                if dim == "sex":
                    cat = SEX.get(cat.lower(), cat)
                yr, cs = pd.to_numeric(r.year, errors="coerce"), pd.to_numeric(r.cases, errors="coerce")
                if dim not in ("age_group", "sex") or not cat or pd.isna(yr) or pd.isna(cs) or cs < 0:
                    bad(i, "need dimension age_group|sex, a category, a year and cases >= 0", ",".join(map(str, r.values)))
                    continue
                conn.execute("""INSERT OR REPLACE INTO case_breakdown (source_id, district_code, year, dimension, category, cases)
                                VALUES (?,?,?,?,?,?)""", (sid, code, int(yr), dim, cat, int(cs)))
            elif kind == "hospital":
                if code is None:
                    bad(i, "a hospital needs its reporting unit", r.get("reporting_unit"))
                    continue
                yr, ad = pd.to_numeric(r.year, errors="coerce"), pd.to_numeric(r.admissions, errors="coerce")
                de = pd.to_numeric(r.get("deaths", ""), errors="coerce")
                name = str(r.hospital_name).strip()
                if not name or pd.isna(yr) or pd.isna(ad) or ad < 0:
                    bad(i, "need hospital_name, year and admissions >= 0", ",".join(map(str, r.values)))
                    continue
                hid = f"{code}:{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')}"
                conn.execute("""INSERT INTO hospitals (hospital_id, hospital_name, hospital_type, district_code, source_id)
                                VALUES (?,?,?,?,?) ON CONFLICT (hospital_id) DO UPDATE SET hospital_name=excluded.hospital_name,
                                hospital_type=excluded.hospital_type, source_id=excluded.source_id""",
                             (hid, name, str(r.get("hospital_type", "")).strip() or None, code, sid))
                conn.execute("""INSERT OR REPLACE INTO hospital_admissions (hospital_id, year, admissions, deaths, source_id)
                                VALUES (?,?,?,?,?)""", (hid, int(yr), int(ad), None if pd.isna(de) else int(de), sid))
            else:
                p = str(r.parameter).strip()
                v = pd.to_numeric(r.value, errors="coerce")
                src = str(r.get("source", "")).strip()
                if p not in PARAMETERS:
                    bad(i, f"unknown parameter (allowed: {', '.join(PARAMETERS)})", p)
                    continue
                if pd.isna(v):
                    continue                                 # blank template row: not supplied
                if not src or v < 0 or (p in ("admission_rate", "hdu_share_of_admissions") and v > 1):
                    bad(i, "need a value in range and a source / assumption note", ",".join(map(str, r.values)))
                    continue
                conn.execute("""INSERT OR REPLACE INTO demand_assumptions (parameter, district_code, value, unit, source, source_id)
                                VALUES (?,?,?,?,?,?)""", (p, code, float(v), PARAMETERS[p][1], src, sid))
            loaded += 1
        run.finish(len(df), loaded, f"{skipped} rows skipped")
    conn.commit()
    return {"file": path.name, "kind": kind, "rows_loaded": loaded, "rows_skipped": skipped}


def ingest_context_folders(conn: sqlite3.Connection, cfg: dict | None = None, log=print, force: bool = False) -> bool:
    """Load every filled (non-template) context CSV whose content is new. True if anything changed."""
    from src.db.init_db import create_schema
    cfg = cfg or load_config("real")
    create_schema(conn)                                     # older databases get the context tables
    write_templates(cfg)
    changed = False
    raw = Path(cfg["data"]["raw_dir"])
    for f in sorted([*raw.joinpath("demographics").glob("*.csv"), *raw.joinpath("hospital").glob("*.csv")]):
        if "TEMPLATE" in f.name.upper():
            continue
        known = conn.execute("SELECT 1 FROM data_sources WHERE file_sha256=?", (file_sha256(f),)).fetchone()
        if known and not force:
            continue
        try:
            log(f"Context data ({f.name}): {ingest_context_file(conn, f)}")
            changed = True
        except ValueError as e:
            log(f"Context data ({f.name}) not loaded: {e}")
    return changed
