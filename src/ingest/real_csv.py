"""Load the REAL source files into the database (roadmap Stages 2, 3 and 5).

* Weekly dengue cases by RDHS, 2011-2025 (file notes: "Derived from CRAN denguedatahub").
  - weeks are Saturday-Friday periods; the file's own year/week labels drift against the
    calendar, so the DATES are used as the key and the labels are kept as `source_week_label`.
  - a missing row is never treated as zero; a zero is stored only where the source has 0.
* Daily weather per RDHS from NASA POWER (one grid point per reporting unit).

Every correction, mapping or flag is written to qa_issues.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import numpy as np
import pandas as pd

from src.config import file_sha256, load_config
from src.pipeline.clean import alias_map
from src.pipeline.runs import PipelineRun

DENGUE_SOURCE_ID = "SRC-DEN-DDH-2011-2025"
WEATHER_SOURCE_ID = "SRC-WX-NASAPOWER-2011-2025"


def _register(conn, source_id, dataset, title, publisher, url, path, coverage, variables, units, fmt, licence,
              transformations, limitations):
    conn.execute("""INSERT OR REPLACE INTO data_sources (source_id, dataset, title, publisher, url, access_date,
                    coverage, variables, units, format, licence, file_sha256, transformations, limitations, is_synthetic)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
                 (source_id, dataset, title, publisher, url, date.fromtimestamp(path.stat().st_mtime).isoformat(),
                  coverage, variables, units, fmt, licence, file_sha256(path), transformations, limitations))


# ----------------------------------------------------------------------------- dengue
def ingest_dengue_csv(conn: sqlite3.Connection, cfg: dict | None = None) -> dict:
    cfg = cfg or load_config("real")
    path = cfg["data"]["dengue_csv"]
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    aliases = alias_map(conn)
    names = dict(conn.execute("SELECT district_code, district_name FROM districts").fetchall())
    cal = pd.read_sql("SELECT week_start, week_end, epi_year, epi_week FROM epi_weeks", conn).set_index("week_start")

    with PipelineRun(conn, "ingest", {"dataset": "dengue", "file": path.name}) as run:
        _register(conn, DENGUE_SOURCE_ID, "dengue",
                  "Weekly reported dengue cases by RDHS reporting unit, 2011-2025", "CRAN package denguedatahub "
                  "(file note: 'Derived from CRAN denguedatahub; verify source labels and coverage')",
                  "https://cran.r-project.org/package=denguedatahub", path,
                  f"{raw.week_start_date.min()} to {raw.week_end_date.max()}; {raw.geographical_reporting_unit.nunique()} units",
                  "year, week, week_start_date, week_end_date, geographical_reporting_unit, cases", "cases per week",
                  "CSV", "Check package licence (CRAN) and the underlying Ministry of Health source terms",
                  "Names standardised via district_aliases; dates used as key; source week labels kept as text",
                  "Saturday-Friday weeks; year/week labels drift against the calendar; no deaths; "
                  "different counting system from NDCU NaDSys weekly reports")
        n_in = len(raw)
        blank = (raw[["year", "week", "week_start_date", "week_end_date", "geographical_reporting_unit", "cases"]] == "").any(axis=1)
        for i in raw.index[blank]:
            run.issue("dengue_reports", f"row {i + 2}", "INVALID_VALUE", "EXCLUDED", None, "blank mandatory field")
        raw = raw[~blank].copy()

        # names
        raw["norm"] = raw.geographical_reporting_unit.str.strip().str.lower()
        raw["code"] = raw.norm.map(aliases)
        for nm in sorted(raw.loc[raw.code.isna(), "geographical_reporting_unit"].unique()):
            run.issue("dengue_reports", nm, "UNKNOWN_NAME", "EXCLUDED", nm, "add to 03_database/reference/district_aliases.csv")
        raw = raw[raw.code.notna()].copy()
        for nm, code in raw.loc[raw.geographical_reporting_unit != raw.code.map(names),
                                ["geographical_reporting_unit", "code"]].drop_duplicates().itertuples(index=False):
            n = int((raw.geographical_reporting_unit == nm).sum())
            run.issue("dengue_reports", nm, "NAME_VARIANT", "MAPPED", nm, f"-> {names[code]} ({n} rows)")

        # periods
        raw["len"] = (pd.to_datetime(raw.week_end_date) - pd.to_datetime(raw.week_start_date)).dt.days + 1
        bad_len = raw.len != 7
        for r in raw[bad_len].itertuples():
            run.issue("dengue_reports", f"{r.code}|{r.week_start_date}", "OUT_OF_RANGE", "EXCLUDED",
                      f"{r.week_start_date}..{r.week_end_date}", f"unusual reporting period ({r.len} days)")
        not_cal = ~raw.week_start_date.isin(cal.index)
        for r in raw[not_cal & ~bad_len].itertuples():
            run.issue("dengue_reports", f"{r.code}|{r.week_start_date}", "OUT_OF_RANGE", "EXCLUDED",
                      r.week_start_date, "period start not in the Saturday-Friday calendar")
        wk_num = pd.to_numeric(raw.week, errors="coerce")
        bad_week = wk_num.isna() | ~wk_num.between(1, 53)
        for r in raw[bad_week].itertuples():
            run.issue("dengue_reports", f"{r.code}|{r.week_start_date}", "INVALID_VALUE", "FLAGGED", r.week,
                      "invalid epidemiological week label")
        raw = raw[~bad_len & ~not_cal].copy()

        # source labels vs calendar labels (flag once per period, not per unit)
        lab = raw[["week_start_date", "year", "week"]].drop_duplicates().reset_index(drop=True)
        lab["cal_year"] = cal.loc[lab.week_start_date, "epi_year"].values
        lab["cal_week"] = cal.loc[lab.week_start_date, "epi_week"].values
        mism = lab[(pd.to_numeric(lab.year, errors="coerce") != lab.cal_year) |
                   (pd.to_numeric(lab.week, errors="coerce") != lab.cal_week)]
        for r in mism.itertuples():
            run.issue("epi_weeks", r.week_start_date, "LABEL_MISMATCH", "FLAGGED", f"{r.year}-W{r.week}",
                      f"calendar label {r.cal_year}-W{r.cal_week:02d} (dates are used as the key)")

        # values
        num = pd.to_numeric(raw.cases, errors="coerce")
        neg, nonnum = num < 0, num.isna()
        too_big = num > cfg["cleaning"]["dengue_max_plausible"]
        for r in raw[nonnum].itertuples():
            run.issue("dengue_reports", f"{r.code}|{r.week_start_date}", "INVALID_VALUE", "SET_NULL", r.cases)
        for r in raw[neg].itertuples():
            run.issue("dengue_reports", f"{r.code}|{r.week_start_date}", "NEGATIVE_VALUE", "SET_NULL", r.cases)
        for r in raw[too_big].itertuples():
            run.issue("dengue_reports", f"{r.code}|{r.week_start_date}", "IMPLAUSIBLE_VALUE", "SET_NULL", r.cases)
        raw["value"] = num.where(~neg & ~too_big)

        # duplicate keys: one row per (period, unit) expected
        dup = raw.duplicated(["code", "week_start_date"], keep=False)
        for (c, wk), g in raw[dup].groupby(["code", "week_start_date"]):
            same = g.value.nunique(dropna=False) == 1
            run.issue("dengue_reports", f"{c}|{wk}", "EXACT_DUPLICATE" if same else "OTHER",
                      "DROPPED" if same else "FLAGGED", ",".join(g.cases),
                      "identical duplicate dropped" if same else "conflicting duplicates: first kept, investigate")
        raw = raw.drop_duplicates(["code", "week_start_date"], keep="first")

        conn.execute("DELETE FROM dengue_reports WHERE source_id=?", (DENGUE_SOURCE_ID,))
        rows = [(r.code, r.week_start_date, r.geographical_reporting_unit, r.cases,
                 None if pd.isna(r.value) else int(r.value), 1, 1, DENGUE_SOURCE_ID,
                 f"{path.name} row", f"{r.year}-W{r.week}", run.run_id) for r in raw.itertuples()]
        conn.executemany("""INSERT INTO dengue_reports (district_code, week_start, raw_district_name, raw_value,
                            reported_cases, report_version, is_current, source_id, source_doc, source_week_label,
                            pipeline_run_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)""", rows)

        # expected district-weeks that are absent
        study = cal.loc[cfg["study"]["start_week"]:cfg["study"]["end_week"]].index
        have = set(zip(raw.code, raw.week_start_date))
        missing = [(c, w) for c in names for w in study if (c, w) not in have]
        for c, w in missing:
            run.issue("dengue_reports", f"{c}|{w}", "MISSING_RECORD", "FLAGGED")
        run.finish(n_in, len(rows), f"{len(missing)} expected unit-weeks absent; {int((raw.value == 0).sum())} explicit zeros")
    conn.commit()
    return {"rows_in": n_in, "rows_loaded": len(rows), "units": raw.code.nunique(), "missing_unit_weeks": len(missing),
            "label_mismatches": len(mism), "zero_rows": int((raw.value == 0).sum())}


# ----------------------------------------------------------------------------- weather
WEATHER_EXT_SOURCE_ID = "SRC-WX-NASAPOWER-EXT"


def ingest_weather_csv(conn: sqlite3.Connection, cfg: dict | None = None, extension: bool = False) -> dict:
    """Main NASA POWER file, or (extension=True) the later-period file written by src.ingest.nasa_power.
    Extension days already in the main file are skipped (the main file wins)."""
    cfg = cfg or load_config("real")
    path = cfg["data"]["weather_extension_csv" if extension else "weather_csv"]
    w = pd.read_csv(path)
    if extension:
        return _ingest_weather_extension(conn, cfg, path, w)
    aliases = alias_map(conn)
    ranges, sentinels = cfg["cleaning"]["weather_ranges"], set(cfg["cleaning"]["sentinels"])

    with PipelineRun(conn, "ingest", {"dataset": "weather", "file": path.name}) as run:
        _register(conn, WEATHER_SOURCE_ID, "weather", "Daily weather per RDHS reporting unit, 2011-2025 (NASA POWER)",
                  "NASA Langley Research Center, POWER Project", "https://power.larc.nasa.gov/", path,
                  f"{w.date.min()} to {w.date.max()}; {w.geographical_reporting_unit.nunique()} units, one grid point each",
                  "rainfall_mm, mean/max/min temperature (2 m), relative humidity (2 m)", "mm/day, degC, %",
                  "CSV", "NASA POWER: free and open; citation requested",
                  "Daily values aggregated to the dengue file's Saturday-Friday weeks (min 5 valid days)",
                  "Gridded reanalysis/satellite estimates at one point per unit, not station observations; "
                  "a single point may not represent the whole RDHS area")
        w["code"] = w.geographical_reporting_unit.str.strip().str.lower().map(aliases)
        for nm in sorted(w.loc[w.code.isna(), "geographical_reporting_unit"].unique()):
            run.issue("weather_daily", nm, "UNKNOWN_NAME", "EXCLUDED", nm)
        w = w[w.code.notna()].copy()

        st = w.groupby("code", as_index=False)[["latitude", "longitude"]].first()
        conn.execute("DELETE FROM weather_daily WHERE source_id=?", (WEATHER_SOURCE_ID,))
        conn.execute("DELETE FROM weather_stations WHERE source_id=?", (WEATHER_SOURCE_ID,))
        conn.executemany("""INSERT INTO weather_stations (station_id, station_name, district_code, lat, lon, source_id)
                            VALUES (?,?,?,?,?,?)""",
                         [(f"POWER-{r.code}", f"NASA POWER point {r.latitude:.3f},{r.longitude:.3f}", r.code,
                           r.latitude, r.longitude, WEATHER_SOURCE_ID) for r in st.itertuples()])

        w = w.rename(columns={"max_temperature_c": "tmax_c", "min_temperature_c": "tmin_c",
                              "mean_temperature_c": "tmean_c", "relative_humidity_pct": "rh_mean_pct"})
        n_in = len(w)
        w = w.drop_duplicates(["code", "date"])
        for col, (lo, hi) in {**ranges, "tmean_c": [10, 40]}.items():
            s = w[col]
            bad_s = s.isin(sentinels)
            bad_r = s.notna() & ~bad_s & ((s < lo) | (s > hi))
            for i in w.index[bad_s]:
                run.issue("weather_daily", f"{w.at[i, 'code']}|{w.at[i, 'date']}|{col}", "SENTINEL_VALUE", "SET_NULL", s[i])
            for i in w.index[bad_r]:
                run.issue("weather_daily", f"{w.at[i, 'code']}|{w.at[i, 'date']}|{col}", "OUT_OF_RANGE", "SET_NULL",
                          s[i], f"allowed [{lo}, {hi}]")
            w.loc[bad_s | bad_r, col] = np.nan
        inv = w.tmax_c.notna() & w.tmin_c.notna() & (w.tmax_c < w.tmin_c)
        w.loc[inv, ["tmax_c", "tmin_c"]] = np.nan

        rows = [(f"POWER-{r.code}", r.date, *[None if pd.isna(v) else float(v)
                 for v in (r.rainfall_mm, r.tmax_c, r.tmin_c, r.tmean_c, r.rh_mean_pct)], WEATHER_SOURCE_ID, run.run_id)
                for r in w.itertuples()]
        conn.executemany("""INSERT INTO weather_daily (station_id, obs_date, rainfall_mm, tmax_c, tmin_c, tmean_c,
                            rh_mean_pct, source_id, pipeline_run_id) VALUES (?,?,?,?,?,?,?,?,?)""", rows)
        run.finish(n_in, len(rows))
    conn.commit()
    return {"rows_in": n_in, "rows_loaded": len(rows), "units": w.code.nunique()}


def _ingest_weather_extension(conn, cfg, path, w) -> dict:
    aliases = alias_map(conn)
    ranges, sentinels = cfg["cleaning"]["weather_ranges"], set(cfg["cleaning"]["sentinels"])
    with PipelineRun(conn, "ingest", {"dataset": "weather_extension", "file": path.name}) as run:
        _register(conn, WEATHER_EXT_SOURCE_ID, "weather",
                  f"Daily weather per RDHS reporting unit, {w.date.min()[:4]}-{w.date.max()[:4]} (NASA POWER, extension)",
                  "NASA Langley Research Center, POWER Project", "https://power.larc.nasa.gov/", path,
                  f"{w.date.min()} to {w.date.max()}; {w.geographical_reporting_unit.nunique()} units, same grid points",
                  "PRECTOTCORR, T2M, T2M_MAX, T2M_MIN, RH2M (daily API, community AG)", "mm/day, degC, %",
                  "CSV", "NASA POWER: free and open; citation requested",
                  "Downloaded with src/ingest/nasa_power.py; verified identical to the main file on overlapping days",
                  "Recent days may be revised by NASA POWER; same point limitations as the main file")
        w["code"] = w.geographical_reporting_unit.str.strip().str.lower().map(aliases)
        w = w[w.code.notna()].rename(columns={"max_temperature_c": "tmax_c", "min_temperature_c": "tmin_c",
                                              "mean_temperature_c": "tmean_c", "relative_humidity_pct": "rh_mean_pct"})
        w = w.drop_duplicates(["code", "date"])
        for col, (lo, hi) in {**ranges, "tmean_c": [10, 40]}.items():
            bad = w[col].isin(sentinels) | (w[col].notna() & ((w[col] < lo) | (w[col] > hi)))
            for i in w.index[bad]:
                run.issue("weather_daily", f"{w.at[i, 'code']}|{w.at[i, 'date']}|{col}", "OUT_OF_RANGE", "SET_NULL", w.at[i, col])
            w.loc[bad, col] = np.nan
        conn.execute("DELETE FROM weather_daily WHERE source_id=?", (WEATHER_EXT_SOURCE_ID,))
        before = conn.total_changes
        conn.executemany("""INSERT OR IGNORE INTO weather_daily (station_id, obs_date, rainfall_mm, tmax_c, tmin_c, tmean_c,
                            rh_mean_pct, source_id, pipeline_run_id) VALUES (?,?,?,?,?,?,?,?,?)""",
                         [(f"POWER-{r.code}", r.date, *[None if pd.isna(v) else float(v)
                           for v in (r.rainfall_mm, r.tmax_c, r.tmin_c, r.tmean_c, r.rh_mean_pct)],
                           WEATHER_EXT_SOURCE_ID, run.run_id) for r in w.itertuples()])
        n = conn.total_changes - before
        run.finish(len(w), n, f"{len(w) - n} days already in the main file skipped")
    conn.commit()
    return {"rows_in": len(w), "rows_loaded": n, "units": w.code.nunique(), "last_day": w.date.max()}


# ----------------------------------------------------------------------------- population
POP_TEMPLATE_COLS = ["reporting_unit", "year", "population", "estimate_type", "source"]


def write_population_template(cfg: dict | None = None) -> None:
    cfg = cfg or load_config("real")
    d = cfg["data"]["population_dir"]
    d.mkdir(parents=True, exist_ok=True)
    t = d / "population_rdhs_TEMPLATE.csv"
    if not t.exists():
        units = pd.read_csv(cfg["data"]["reference_dir"] / "districts.csv").district_name
        rows = [{"reporting_unit": u, "year": y, "population": "", "estimate_type": "mid-year estimate",
                 "source": "DCS mid-year estimate / Annual Health Bulletin RDHS population"}
                for u in units for y in range(2011, 2026)]
        pd.DataFrame(rows, columns=POP_TEMPLATE_COLS).to_csv(t, index=False)


def ingest_population_csv(conn: sqlite3.Connection, path, cfg: dict | None = None) -> dict:
    """Load official population figures (reporting_unit, year, population, estimate_type, source)."""
    cfg = cfg or load_config("real")
    pop = pd.read_csv(path)
    missing_cols = set(POP_TEMPLATE_COLS[:3]) - set(pop.columns)
    if missing_cols:
        raise ValueError(f"population file needs columns {POP_TEMPLATE_COLS[:3]}; missing {sorted(missing_cols)}")
    pop = pop[pd.to_numeric(pop.population, errors="coerce") > 0].copy()
    aliases = alias_map(conn)
    pop["code"] = pop.reporting_unit.str.strip().str.lower().map(aliases)
    sid = f"SRC-POP-{file_sha256(path)[:8]}"
    with PipelineRun(conn, "ingest", {"dataset": "population", "file": str(path)}) as run:
        _register(conn, sid, "population", f"Population by reporting unit ({path.name})",
                  ", ".join(sorted(pop.get("source", pd.Series(["user supplied"])).astype(str).unique()))[:300],
                  None, path, f"{pop.year.min()}-{pop.year.max()}, {pop.code.nunique()} units", "population", "persons",
                  "CSV", "Official statistics; check terms", "loaded as supplied", "Reference-year alignment to be checked")
        for nm in pop.loc[pop.code.isna(), "reporting_unit"].unique():
            run.issue("population_records", nm, "UNKNOWN_NAME", "EXCLUDED", nm)
        pop = pop[pop.code.notna()]
        et = pop.get("estimate_type", pd.Series("mid-year estimate", index=pop.index)).fillna("mid-year estimate")
        et = et.where(et.isin(["census", "mid-year estimate", "projection"]), "mid-year estimate")
        conn.executemany("INSERT OR REPLACE INTO population_records VALUES (?,?,?,?,?)",
                         [(c, int(y), int(float(p)), e, sid) for c, y, p, e in zip(pop.code, pop.year, pop.population, et)])
        run.finish(len(pop), len(pop))
    conn.commit()
    return {"rows": len(pop), "units": pop.code.nunique(), "source_id": sid}
