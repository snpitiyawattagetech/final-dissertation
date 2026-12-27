"""Generate the reports required before final writing (roadmap section 13) from the database.

    04_reports/        Markdown reports (data inventory, dictionary, quality, coverage, geography,
                       weather alignment, descriptive, model-ready, model evaluation, explanation)
    05_figures/        PNG figures referenced by the reports
    02_processed_data/ cleaned / aligned / model-ready tables as CSV
    07_model_results/  leaderboard, per-unit metrics, ablation, folds, predictions

Everything is computed from what is actually in the database; nothing is typed in by hand.
Outputs for the mock dataset go to the `_mock` sub-folders and must not be used as findings.

Usage:  python -m src.cli --source real reports
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.config import PROJECT_ROOT, file_sha256, load_config, software_versions  # noqa: E402
from src.features.build import feature_columns, feature_group, load_model_matrix  # noqa: E402

# ----------------------------------------------------------------------------- figure style
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
MODEL_COLOR = {"persistence": SERIES[0], "seasonal_naive": SERIES[1], "sarimax": SERIES[2],
               "random_forest": SERIES[6], "lightgbm": SERIES[5]}
MODEL_LABEL = {"persistence": "Previous-week baseline", "seasonal_naive": "Seasonal-naive baseline",
               "sarimax": "SARIMAX", "random_forest": "Random Forest", "lightgbm": "LightGBM (gradient boosting)"}
MODEL_ORDER = ["persistence", "seasonal_naive", "sarimax", "random_forest", "lightgbm"]
SEQ = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
POS, NEG = "#ec4647", "#257de0"          # diverging: raises / lowers the forecast

plt.rcParams.update({
    "figure.dpi": 150, "savefig.dpi": 150, "font.size": 9, "axes.titlesize": 10, "axes.titleweight": "bold",
    "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "axes.spines.top": False, "axes.spines.right": False, "text.color": INK, "legend.frameon": False,
    "lines.linewidth": 2,
})


class Ctx:
    def __init__(self, conn: sqlite3.Connection, cfg: dict):
        self.conn, self.cfg = conn, cfg
        o = cfg["outputs"]
        self.rep, self.fig, self.proc, self.res = (Path(o[k]) for k in
                                                   ("reports_dir", "figures_dir", "processed_dir", "model_results_dir"))
        for d in (self.rep, self.fig, self.proc, self.res):
            d.mkdir(parents=True, exist_ok=True)
        self.real = cfg["data"]["source"] == "real"
        self.written: list[str] = []

    def q(self, sql, params=()):
        return pd.read_sql(sql, self.conn, params=params)

    def save_fig(self, fig, name) -> str:
        fig.savefig(self.fig / name, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        return f"![{name}]({_rel(self.fig / name, self.rep)})"

    def write(self, name: str, title: str, body: str):
        banner = ("" if self.real else
                  "> **SYNTHETIC (MOCK) DATA — pipeline test only. Do not use these numbers as findings.**\n\n")
        txt = (f"# {title}\n\n{banner}_Generated {datetime.now():%Y-%m-%d %H:%M} from "
               f"`{_rel(self.cfg['data']['db_path'], PROJECT_ROOT)}` by `src/reports/generate.py`._\n\n{body.strip()}\n")
        (self.rep / name).write_text(txt)
        self.written.append(name)


def _rel(p: Path, base: Path) -> str:
    try:
        return str(Path(p).resolve().relative_to(Path(base).resolve()))
    except ValueError:
        import os
        return os.path.relpath(p, base)


def md(df: pd.DataFrame, floatfmt: str = ".2f", index: bool = False) -> str:
    """DataFrame -> GitHub markdown table (no tabulate dependency)."""
    if index:
        df = df.reset_index()
    if df.empty:
        return "_none_"

    def f(v):
        if isinstance(v, (float, np.floating)):
            return "" if pd.isna(v) else format(v, floatfmt)
        return "" if v is None or (not isinstance(v, str) and pd.isna(v)) else str(v)
    head = "| " + " | ".join(map(str, df.columns)) + " |"
    sep = "|" + "|".join("---" for _ in df.columns) + "|"
    rows = ["| " + " | ".join(f(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join([head, sep, *rows])


def _study(ctx):
    s = ctx.cfg["study"]
    return s["start_week"], s["end_week"]


# ============================================================================= 1. data inventory
def data_inventory(ctx: Ctx):
    src = ctx.q("""SELECT source_id, dataset, title, publisher, url, access_date, coverage, format, licence,
                          file_sha256, transformations, limitations FROM data_sources ORDER BY dataset, source_id""")
    raw_root = ctx.cfg["data"]["raw_dir"] if ctx.real else ctx.cfg["data"]["data_dir"]
    files = []
    for p in sorted(Path(raw_root).rglob("*")):
        if p.is_file() and not p.name.startswith(".") and "_truth" not in p.parts:
            sha = file_sha256(p)
            reg = src.loc[src.file_sha256 == sha, "source_id"]
            files.append({"file": _rel(p, PROJECT_ROOT), "size_kb": round(p.stat().st_size / 1024, 1),
                          "sha256 (first 12)": sha[:12], "registered_as": reg.iloc[0] if len(reg) else ""})
    files = pd.DataFrame(files)
    files.to_csv(ctx.proc / "source_files_inventory.csv", index=False)
    src.to_csv(ctx.proc / "data_sources_register.csv", index=False)
    blocks = []
    for r in src.itertuples():
        blocks.append(f"### {r.source_id} ({r.dataset})\n\n"
                      f"| Field | Value |\n|---|---|\n| Title | {r.title} |\n| Organisation / owner | {r.publisher} |\n"
                      f"| URL | {r.url or '—'} |\n| Access date | {r.access_date} |\n| Period / geography | {r.coverage or '—'} |\n"
                      f"| Format | {r.format or '—'} |\n| Licence / terms | {r.licence or '—'} |\n"
                      f"| Transformations | {r.transformations or '—'} |\n| Limitations | {r.limitations or '—'} |\n")
    pop_n = ctx.conn.execute("SELECT COUNT(*) FROM population_records").fetchone()[0]
    missing = []
    if pop_n == 0:
        missing.append("**Population** — not yet supplied. Fill `01_raw_sources/population/population_rdhs_TEMPLATE.csv` "
                       "with official figures (Department of Census and Statistics mid-year estimates; RDHS populations "
                       "from the Annual Health Bulletin) and rename it, then re-run the pipeline. Incidence per 100,000 "
                       "is not computed until then.")
    missing += ["**Deaths** — not in the weekly RDHS dataset (field kept as NULL in `weekly_dengue`).",
                "**Sex, age, hospital categories, mosquito breeding / premise inspections, irrigation, drainage, "
                "town-level data** — not available as comparable weekly series; treated as context / future work "
                "(roadmap Stage 9). They are not invented."]
    ctx.write("01_data_inventory.md", "Data inventory", f"""
Every source used by the prototype, as registered in the `data_sources` table (the source register). Original files
are kept unchanged in `01_raw_sources/`; their SHA-256 hash links each file to its register entry.

## Files in the raw-source folders

{md(files)}

## Source register

{''.join(blocks)}

## Not available / pending

""" + "\n".join(f"- {m}" for m in missing))


# ============================================================================= 2. data dictionary
DICTIONARY = [
    # table, field, meaning, type, units, missing rule, source
    ("weekly_dengue", "year, epi_week", "Reporting year / week number of the period (calendar rule: year containing the middle day of the period)", "INTEGER", "—", "never missing", "derived from dates"),
    ("weekly_dengue", "week_start_date, week_end_date", "First / last day of the 7-day reporting period (Saturday–Friday for the real data)", "TEXT (ISO date)", "date", "never missing", "dengue source"),
    ("weekly_dengue", "reporting_unit_code", "Standard reporting-unit code: ISO 3166-2:LK district code, or LK-52-AMP / LK-52-KAL for the two Ampara RDHS", "TEXT", "—", "never missing", "03_database/reference/districts.csv"),
    ("weekly_dengue", "reporting_unit", "Standard reporting-unit (RDHS) name", "TEXT", "—", "never missing", "geography table"),
    ("weekly_dengue", "district, province", "Administrative district and province of the unit", "TEXT", "—", "never missing", "geography table"),
    ("weekly_dengue", "cases", "Reported dengue cases in the week", "INTEGER", "cases/week", "NULL = not reported or invalid; a missing row is never treated as 0; 0 only when the source says 0", "dengue source"),
    ("weekly_dengue", "deaths", "Dengue deaths in the week", "INTEGER", "deaths/week", "not available in the source (always NULL)", "—"),
    ("weekly_dengue", "source_week_label", "Year-week label exactly as printed in the source (kept for audit; dates are the key)", "TEXT", "—", "as in source", "dengue source"),
    ("weekly_dengue", "source_id, report_version", "Source register entry and version of the value (revisions)", "TEXT / INTEGER", "—", "never missing", "pipeline"),
    ("geography", "original_label", "Unit name as it appears in any source (spelling variants included)", "TEXT", "—", "—", "sources"),
    ("geography", "standard_reporting_unit, unit_type, administrative_level", "Standardised name and level of the unit", "TEXT", "—", "—", "reference table"),
    ("population", "population, reference_year, estimate_type", "Official population of the unit for a year", "INTEGER", "persons", "NULL until official figures are loaded", "DCS / Annual Health Bulletin"),
    ("weather_records", "rain_mm", "Weekly rainfall = mean daily rainfall over valid days × 7", "REAL", "mm/week", "NULL if < 5 valid days", "NASA POWER (daily)"),
    ("weather_records", "rainy_days", "Days in the week with rainfall ≥ 1 mm", "INTEGER", "days", "NULL if < 5 valid days", "NASA POWER (daily)"),
    ("weather_records", "tmean_c", "Mean of daily mean 2 m air temperature", "REAL", "°C", "NULL if < 5 valid days", "NASA POWER (daily)"),
    ("weather_records", "tmax_c / tmin_c", "Highest daily maximum / lowest daily minimum temperature in the week", "REAL", "°C", "NULL if < 5 valid days", "NASA POWER (daily)"),
    ("weather_records", "rh_pct", "Mean daily relative humidity (2 m)", "REAL", "%", "NULL if < 5 valid days", "NASA POWER (daily)"),
    ("weather_records", "valid_days", "Number of days with observations in the week", "INTEGER", "days", "0 if no data", "pipeline"),
    ("features", "y_target", "Target: reported cases in week t+1 (one week ahead of the origin week t)", "REAL", "cases/week", "row excluded from training/scoring if NULL", "weekly_dengue"),
]


def data_dictionary(ctx: Ctx):
    dic = pd.DataFrame(DICTIONARY, columns=["table", "field", "meaning", "type", "units", "missing rule", "source"])
    df = load_model_matrix(ctx.conn)
    feats = []
    for c in feature_columns(df) + ["district_code"]:
        g = feature_group(c)
        feats.append(("features", c, _feature_meaning(c), "REAL" if c != "district_code" else "category",
                      _feature_unit(c), "NULL where history is too short or input missing (models impute / handle)",
                      g))
    fdf = pd.DataFrame(feats, columns=["table", "field", "meaning", "type", "units", "missing rule", "source"])
    fdf = fdf.rename(columns={"source": "feature group"})
    pd.concat([dic, fdf.rename(columns={"feature group": "source"})]).to_csv(ctx.proc / "data_dictionary.csv", index=False)
    ctx.write("02_data_dictionary.md", "Data dictionary", f"""
Field definitions for the roadmap tables (`weekly_dengue`, `geography`, `population` are SQL views over the
normalised tables in `03_database/sql/schema.sql`) and every model feature. Also saved as
`02_processed_data/data_dictionary.csv`.

## Data tables

{md(dic)}

## Model features (origin week = t, target week = t+1)

{md(fdf)}
""")


def _feature_meaning(c: str) -> str:
    import re
    if c == "cases_current_week":
        return "Cases in the origin week t (latest known week)"
    if c == "cases_same_week_last_year":
        return "Cases in the target week one year earlier (week t+1−52)"
    if m := re.fullmatch(r"cases_lag_(\d+)_week", c):
        return f"Cases in week t−{m[1]}"
    if m := re.fullmatch(r"cases_rolling_(\d+)_week_mean", c):
        return f"Mean cases over weeks t−{int(m[1]) - 1}..t"
    if c == "cases_rolling_4_week_std":
        return "Std of cases over weeks t−3..t"
    if c == "cases_growth":
        return "log(1+cases_t) − log(1+cases_{t−1})"
    if c == "incidence_current_week":
        return "Cases in week t per 100,000 population (needs population)"
    if c == "rainfall_current_week":
        return "Rainfall in week t"
    if m := re.fullmatch(r"rainfall_lag_(\d+)_week", c):
        return f"Rainfall in week t−{m[1]}"
    if m := re.fullmatch(r"rainfall_rolling_(\d+)_week", c):
        return f"Rainfall summed over weeks t−{int(m[1]) - 1}..t"
    if m := re.fullmatch(r"rainfall_rolling_(\d+)_week_lag_(\d+)_week", c):
        return f"{m[1]}-week rainfall total ending week t−{m[2]}"
    if c == "rainy_days":
        return "Rain days (≥1 mm) in week t"
    if m := re.fullmatch(r"rainy_days_lag_(\d+)_week", c):
        return f"Rain days in week t−{m[1]}"
    if c == "mean_temperature":
        return "Mean temperature in week t"
    if m := re.fullmatch(r"mean_temperature_lag_(\d+)_week", c):
        return f"Mean temperature in week t−{m[1]}"
    if c in ("temperature_max", "temperature_min"):
        return f"Weekly {c.split('_')[1]}imum temperature in week t"
    if c == "mean_humidity":
        return "Mean relative humidity in week t"
    if m := re.fullmatch(r"mean_humidity_lag_(\d+)_week", c):
        return f"Mean relative humidity in week t−{m[1]}"
    if c in ("season_sin", "season_cos"):
        return "Day-of-year of the target week on a circle (known in advance)"
    if c == "monsoon_sw":
        return "1 if the target week is in the South-West monsoon (May–Sep)"
    if c == "monsoon_ne":
        return "1 if the target week is in the North-East monsoon (Dec–Feb)"
    if c.startswith("zone_"):
        return f"1 if the unit is in the {c[5:]} climate zone"
    if c == "district_code":
        return "Reporting-unit identity (categorical)"
    return c


def _feature_unit(c: str) -> str:
    if c.startswith("cases") and "growth" not in c:
        return "cases"
    if c.startswith("incidence"):
        return "per 100,000"
    if c.startswith("rainfall"):
        return "mm"
    if c.startswith("rainy_days"):
        return "days"
    if "temperature" in c:
        return "°C"
    if "humidity" in c:
        return "%"
    return "—"


# ============================================================================= 3. data quality
def data_quality(ctx: Ctx):
    start, end = _study(ctx)
    dq = []
    raw_note = ""
    path = ctx.cfg["data"].get("dengue_csv")
    if ctx.real and path and Path(path).exists():
        raw = pd.read_csv(path, dtype=str, keep_default_na=False)
        num = pd.to_numeric(raw.cases, errors="coerce")
        wk = pd.to_numeric(raw.week, errors="coerce")
        length = (pd.to_datetime(raw.week_end_date) - pd.to_datetime(raw.week_start_date)).dt.days + 1
        mand = ["year", "week", "week_start_date", "week_end_date", "geographical_reporting_unit", "cases"]
        dq = [
            ("Source file", _rel(path, PROJECT_ROOT)),
            ("Total rows × columns", f"{len(raw):,} × {raw.shape[1]}"),
            ("First / last date", f"{raw.week_start_date.min()} / {raw.week_end_date.max()}"),
            ("Reporting units (original labels)", raw.geographical_reporting_unit.nunique()),
            ("Minimum / maximum weekly cases", f"{int(num.min())} / {int(num.max()):,}"),
            ("Zero-case rows (explicit 0 in source)", f"{int((num == 0).sum()):,} ({(num == 0).mean():.1%})"),
            ("Blank mandatory fields", int((raw[mand] == "").any(axis=1).sum())),
            ("Duplicate keys (unit × period start)", int(raw.duplicated(["geographical_reporting_unit", "week_start_date"]).sum())),
            ("Duplicate keys (unit × source year-week label)", int(raw.duplicated(["geographical_reporting_unit", "year", "week"]).sum())),
            ("Negative values", int((num < 0).sum())),
            ("Non-numeric case values", int(num.isna().sum())),
            ("Invalid epidemiological weeks (not 1–53)", int((~wk.between(1, 53)).sum())),
            ("Unusual reporting periods (not 7 days)", int((length != 7).sum())),
            ("Weeks per source year (labels)", ", ".join(f"{y}: {n}" for y, n in
                                                         raw.groupby("year").week.nunique().items())),
        ]
        raw_note = ("The source's own year/week labels drift against the 7-day periods (e.g. some years have 51 or 53 "
                    "labels). The **dates are therefore used as the key** and each label is stored unchanged in "
                    "`source_week_label`; every period whose label differs from the database calendar is logged as "
                    "`LABEL_MISMATCH`.")
    units = ctx.q("SELECT COUNT(*) n, COUNT(DISTINCT province) p FROM districts").iloc[0]
    dq += [("Standard reporting units", int(units.n)), ("Provinces", int(units.p))]
    qa = ctx.q("SELECT table_name, issue_type, action, n_issues FROM v_qa_summary")
    variants = ctx.q("""SELECT raw_value AS original_label, detail FROM qa_issues WHERE issue_type='NAME_VARIANT'
                        AND table_name='dengue_reports' GROUP BY raw_value, detail""")
    lab = ctx.q("""SELECT record_key AS period_start, raw_value AS source_label, detail FROM qa_issues
                   WHERE issue_type='LABEL_MISMATCH' ORDER BY record_key""")
    lab_by_year = (lab.assign(year=lab.period_start.str[:4]).groupby("year").size().rename("periods with label mismatch")
                   .reset_index()) if len(lab) else lab
    cov = coverage_table(ctx)
    ctx.write("03_data_quality_report.md", "Data-quality report (dengue)", f"""
Created before any model is trained (roadmap Stage 3). Study period: **{start} → {end}**.

## Checks on the original file

{md(pd.DataFrame(dq, columns=["Check", "Result"]))}

{raw_note}

**Rules applied.** A missing row is never treated as a zero-case week (zeros come only from explicit zeros in the
source). There must be one row per standard reporting unit × reporting week; duplicate keys would be investigated
(identical → dropped, conflicting → flagged) before any aggregation.

## Name standardisation (spelling differences)

{md(variants)}

## Label mismatches by year

{md(lab_by_year)}

Full list: `qa_issues` table (issue_type = LABEL_MISMATCH).

## All logged QA issues

{md(qa)}

## Missing weeks and coverage per reporting unit

{md(cov[["reporting_unit", "province", "expected_weeks", "observed_weeks", "missing_weeks", "coverage_pct"]])}
""")


# ============================================================================= 4. coverage
def coverage_table(ctx: Ctx) -> pd.DataFrame:
    start, end = _study(ctx)
    return ctx.q("""
        SELECT p.district_code AS reporting_unit_code, p.district_name AS reporting_unit, d.province,
               COUNT(*) AS expected_weeks, SUM(p.reported_cases IS NOT NULL) AS observed_weeks,
               SUM(p.reported_cases IS NULL) AS missing_weeks,
               ROUND(100.0 * SUM(p.reported_cases IS NOT NULL) / COUNT(*), 1) AS coverage_pct,
               ROUND(100.0 * SUM(p.rain_mm IS NOT NULL) / COUNT(*), 1) AS weather_coverage_pct,
               SUM(p.reported_cases = 0) AS zero_weeks, d.in_study, d.exclusion_reason
        FROM v_weekly_panel p JOIN districts d ON d.district_code = p.district_code
        WHERE p.week_start BETWEEN ? AND ? GROUP BY p.district_code ORDER BY p.district_code""", (start, end))


def coverage(ctx: Ctx):
    start, end = _study(ctx)
    cov = coverage_table(ctx)
    cov.to_csv(ctx.proc / "coverage_by_unit.csv", index=False)
    yr = ctx.q("""SELECT district_name AS unit, epi_year AS year,
                         ROUND(100.0 * SUM(reported_cases IS NOT NULL) / COUNT(*), 1) AS pct,
                         SUM(reported_cases = 0) AS zeros
                  FROM v_weekly_panel WHERE week_start BETWEEN ? AND ? GROUP BY unit, year""", (start, end))
    piv = yr.pivot(index="unit", columns="year", values="pct")
    zer = yr.pivot(index="unit", columns="year", values="zeros")
    figs = [_heatmap(ctx, piv, "Dengue reporting coverage (% of weeks observed)", "fig_coverage_heatmap.png", "{:.0f}", vmin=0, vmax=100),
            _heatmap(ctx, zer, "Explicit zero-case weeks per year", "fig_zero_weeks_heatmap.png", "{:.0f}")]
    thr = ctx.cfg["study"]["min_completeness_pct"]
    exc = cov[cov.in_study == 0]
    ctx.write("04_coverage_report.md", "Coverage report", f"""
Expected, observed and missing weeks for each reporting unit over the study period **{start} → {end}**
({int(cov.expected_weeks.max())} weeks). Inclusion rule: a unit is modelled if ≥ {thr}% of its weeks are observed.

{md(cov.drop(columns=["in_study", "exclusion_reason"]))}

**Units excluded by the rule:** {", ".join(exc.reporting_unit) if len(exc) else "none — every unit meets the rule."}

{figs[0]}

{figs[1]}

Zero-case weeks are explicit zeros in the source, not missing rows. CSV: `02_processed_data/coverage_by_unit.csv`.
""")


def _heatmap(ctx, piv: pd.DataFrame, title: str, name: str, fmt: str, vmin=None, vmax=None) -> str:
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list("seq", ["#f4f8fd"] + SEQ)
    h = max(3.0, 0.24 * len(piv) + 1.2)
    fig, ax = plt.subplots(figsize=(min(1.0 + 0.55 * piv.shape[1], 11), h))
    vals = piv.values.astype(float)
    im = ax.imshow(vals, aspect="auto", cmap=cmap, vmin=vmin if vmin is not None else np.nanmin(vals),
                   vmax=vmax if vmax is not None else np.nanmax(vals))
    ax.set_xticks(range(piv.shape[1]), [str(c) for c in piv.columns], rotation=90 if piv.shape[1] > 12 else 0)
    ax.set_yticks(range(len(piv)), piv.index)
    ax.grid(False)
    hi = np.nanmax(vals) if np.isfinite(np.nanmax(vals)) else 1
    lo = np.nanmin(vals) if vmin is None else vmin
    for i in range(vals.shape[0]):
        for j in range(vals.shape[1]):
            if np.isfinite(vals[i, j]):
                dark = (vals[i, j] - lo) / max(hi - lo, 1e-9) > 0.55
                ax.text(j, i, fmt.format(vals[i, j]), ha="center", va="center", fontsize=6,
                        color="white" if dark else INK)
    ax.set_title(title, loc="left")
    fig.colorbar(im, ax=ax, fraction=0.025, pad=0.01)
    return ctx.save_fig(fig, name)


# ============================================================================= 5. geography
def geography(ctx: Ctx):
    units = ctx.q("""SELECT district_code AS code, district_name AS reporting_unit, unit_type, admin_level,
                            parent_district_code, parent_district_name AS district, province, climate_zone,
                            centroid_lat AS lat, centroid_lon AS lon FROM districts ORDER BY province, district_code""")
    al = ctx.q("""SELECT original_label, reporting_unit_code, standard_reporting_unit, district, province
                  FROM geography ORDER BY reporting_unit_code, original_label""")
    used = ctx.q("""SELECT raw_district_name AS original_label, district_code AS reporting_unit_code, COUNT(*) AS rows
                    FROM dengue_reports GROUP BY raw_district_name, district_code ORDER BY district_code""")
    wx = ctx.q("SELECT station_id, station_name, district_code AS reporting_unit_code, lat, lon FROM weather_stations")
    units.to_csv(ctx.proc / "geography_units.csv", index=False)
    al.to_csv(ctx.proc / "geography_label_mapping.csv", index=False)
    prov = units.groupby("province").reporting_unit.apply(", ".join).reset_index(name="reporting units")

    fig, ax = plt.subplots(figsize=(5, 7))
    zones = {"wet": SERIES[0], "intermediate": SERIES[2], "dry": SERIES[1]}
    for z, c in zones.items():
        s = units[units.climate_zone == z]
        ax.scatter(s.lon, s.lat, s=40, color=c, edgecolor="white", linewidth=1.5, label=f"{z} zone", zorder=3)
    for r in units.itertuples():
        ax.annotate(r.reporting_unit, (r.lon, r.lat), xytext=(4, 2), textcoords="offset points", fontsize=6.5, color=INK)
    ax.set_title("Reporting units (NASA POWER grid points) by climate zone", loc="left")
    ax.set_xlabel("longitude"), ax.set_ylabel("latitude"), ax.set_aspect("equal")
    ax.legend(loc="lower right")
    f = ctx.save_fig(fig, "fig_reporting_units_map.png")
    ctx.write("05_geography_report.md", "Geography report", f"""
## Spatial unit

The modelling unit is the **Regional Director of Health Services (RDHS) area**: {len(units)} units. Twenty-four RDHS
areas coincide with an administrative district (code = ISO 3166-2:LK district code). Ampara district has **two** RDHS
areas, Ampara (`LK-52-AMP`) and Kalmunai (`LK-52-KAL`); they are kept separate (not added together) and both carry
`parent_district_code = LK-52`.

{md(units)}

## Province assignment

{md(prov)}

## Original-to-standard label mapping

Labels found in the dengue source and the number of rows each one supplied:

{md(used)}

All accepted spellings (used to map any source, including NDCU PDFs and the weather file):

{md(al)}

## Weather points

{md(wx) if len(wx) else "_none_"}

{f}

Coordinates are the NASA POWER grid points used for each unit's weather, not polygon centroids.
""")


# ============================================================================= 6. weather alignment
def weather_alignment(ctx: Ctx):
    start, end = _study(ctx)
    fc = ctx.cfg["features"]
    cl = ctx.cfg["cleaning"]
    summ = ctx.q("""SELECT COUNT(*) unit_weeks, SUM(valid_days=7) full_weeks, SUM(valid_days BETWEEN 1 AND 6) partial_weeks,
                           SUM(valid_days=0) empty_weeks, SUM(rain_mm IS NULL) rain_null, SUM(tmean_c IS NULL) temp_null,
                           SUM(rh_pct IS NULL) rh_null, MIN(week_start) first_week, MAX(week_start) last_week
                    FROM weather_records""").T.rename(columns={0: "value"})
    daily = ctx.q("""SELECT COUNT(*) n, MIN(obs_date) first, MAX(obs_date) last, SUM(rainfall_mm IS NULL) rain_null,
                            SUM(tmax_c IS NULL) tmax_null, SUM(rh_mean_pct IS NULL) rh_null FROM weather_daily""").T
    stats = ctx.q("""SELECT AVG(rain_mm) rain_mm, AVG(rainy_days) rainy_days, AVG(tmean_c) tmean_c, MAX(tmax_c) tmax_c,
                            MIN(tmin_c) tmin_c, AVG(rh_pct) rh_pct FROM weather_records WHERE week_start BETWEEN ? AND ?""",
                  (start, end)).T.rename(columns={0: "mean (max/min for extremes)"})
    wq = ctx.q("SELECT table_name, issue_type, action, n_issues FROM v_qa_summary WHERE table_name LIKE 'weather%'")
    nat = ctx.q("""SELECT week_start, SUM(reported_cases) cases, AVG(rain_mm) rain FROM v_weekly_panel
                   WHERE week_start BETWEEN ? AND ? GROUP BY week_start ORDER BY week_start""", (start, end))
    nat["week_start"] = pd.to_datetime(nat.week_start)
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 4.6), sharex=True)
    a1.fill_between(nat.week_start, nat.rain, color=SEQ[1], linewidth=0)
    a1.plot(nat.week_start, nat.rain, color=SERIES[0], linewidth=1)
    a1.set_title("Mean weekly rainfall across units (mm/week)", loc="left")
    a2.plot(nat.week_start, nat.cases, color=SERIES[1], linewidth=1.4)
    a2.set_title("Total reported dengue cases per week (all units)", loc="left")
    f = ctx.save_fig(fig, "fig_rainfall_and_cases.png")
    wk = ctx.q("SELECT * FROM weather_records ORDER BY district_code, week_start")
    wk.to_csv(ctx.proc / "weekly_weather_by_unit.csv", index=False)
    ctx.write("06_weather_alignment_report.md", "Weather-alignment report", f"""
## Source and station assignment

{"Daily NASA POWER values at **one grid point per reporting unit** (see geography report for coordinates). Each unit is assigned its own point (`weather_stations.station_id = POWER-<unit code>`); there is no station-to-district interpolation." if ctx.real else "Synthetic daily station data, one station per district."}

Units: rainfall mm/day, temperature °C (2 m), relative humidity % (2 m).

## Aggregation to reporting weeks

* Each day is assigned to the dengue reporting period that contains it (database calendar `epi_weeks`;
  {"Saturday–Friday" if ctx.cfg["data"]["calendar"] == "sat_fri" else "ISO Monday–Sunday"} weeks). The weather file's own week labels are ignored.
* Weekly rainfall = mean daily rainfall over valid days × 7; rain days = days with ≥ {cl.get("rainy_day_mm", 1.0)} mm.
* Mean temperature / humidity = mean over valid days; maximum / minimum = highest daily max / lowest daily min.
* A variable is NULL for a week with fewer than {cl["min_valid_days_per_week"]} valid days; weeks with no data are still stored (NULL).

## Lags (no future weather)

For a forecast made at the end of week t for week t+1, weather features use weeks ≤ t only:
rainfall lags {fc["rain_lags"]} weeks, {fc["rain_rolling_window"]}-week rolling rainfall (and its lags {fc["rain_rolling_lags"]}),
rain-day lags {fc["rainy_days_lags"]}, temperature lags {fc["temp_lags"]}, humidity lags {fc["rh_lags"]}.
`tests/test_features.py` changes all data after t and checks that no feature at t changes.

## Daily input

{md(daily.rename(columns={0: "value"}), index=True)}

## Weekly result

{md(summ, index=True)}

{md(stats, index=True)}

## Weather QA issues

{md(wq)}

{f}

The two panels share the time axis but have separate scales (no dual axis). The figure shows co-variation only.
CSV: `02_processed_data/weekly_weather_by_unit.csv`.
""")


# ============================================================================= 7. descriptive
def descriptive(ctx: Ctx):
    start, end = _study(ctx)
    p = ctx.q("""SELECT v.district_code, v.district_name, d.province, v.week_start, v.epi_year, v.reported_cases,
                        v.population FROM v_weekly_panel v JOIN districts d ON d.district_code = v.district_code
                 WHERE v.week_start BETWEEN ? AND ?""", (start, end))
    p.to_csv(ctx.proc / "weekly_dengue_clean.csv", index=False)
    ctx.q("SELECT * FROM v_weekly_panel ORDER BY district_code, week_start").to_csv(ctx.proc / "weekly_panel_dengue_weather.csv", index=False)
    annual_u = p.pivot_table(index="district_name", columns="epi_year", values="reported_cases", aggfunc="sum")
    annual_p = p.pivot_table(index="province", columns="epi_year", values="reported_cases", aggfunc="sum")
    annual_u.to_csv(ctx.proc / "annual_cases_by_unit.csv")
    annual_p.to_csv(ctx.proc / "annual_cases_by_province.csv")
    nat = p.groupby("week_start", as_index=False).reported_cases.sum()
    nat["week_start"] = pd.to_datetime(nat.week_start)
    rank = p.groupby(["district_name", "province"]).reported_cases.sum().sort_values(ascending=False).reset_index()
    rank["share_pct"] = (100 * rank.reported_cases / rank.reported_cases.sum()).round(1)
    has_pop = p.population.notna().any()
    figs = []

    fig, ax = plt.subplots(figsize=(10, 3.2))
    ax.plot(nat.week_start, nat.reported_cases, color=SERIES[0], linewidth=1.2)
    top = nat.nlargest(3, "reported_cases")
    for r in top.itertuples():
        ax.annotate(f"{r.week_start:%Y-%m-%d}: {r.reported_cases:,.0f}", (r.week_start, r.reported_cases),
                    xytext=(6, -4), textcoords="offset points", fontsize=7, color=INK2)
    ax.set_title("Weekly reported dengue cases, all reporting units", loc="left"), ax.set_ylabel("cases / week")
    figs.append(ctx.save_fig(fig, "fig_weekly_national_trend.png"))
    figs.append(_heatmap(ctx, annual_p, "Annual reported cases by province", "fig_annual_cases_by_province.png", "{:,.0f}"))
    figs.append(_heatmap(ctx, annual_u, "Annual reported cases by reporting unit", "fig_annual_cases_by_unit.png", "{:,.0f}"))

    fig, ax = plt.subplots(figsize=(6, 0.22 * len(rank) + 1))
    ax.barh(rank.district_name[::-1], rank.reported_cases[::-1], color=SERIES[0], height=0.7)
    for i, v in enumerate(rank.reported_cases[::-1]):
        ax.text(v, i, f" {v:,.0f}", va="center", fontsize=6.5, color=INK2)
    ax.set_title(f"Total reported cases {start[:4]}–{end[:4]} by reporting unit", loc="left"), ax.grid(axis="y", visible=False)
    figs.append(ctx.save_fig(fig, "fig_unit_ranking_total_cases.png"))

    p["month"] = pd.to_datetime(p.week_start).dt.month
    p["yearly_share"] = p.reported_cases / p.groupby(["district_code", "epi_year"]).reported_cases.transform("sum")
    month = p.groupby(["epi_year", "month"]).reported_cases.sum().reset_index()
    month["share"] = month.reported_cases / month.groupby("epi_year").reported_cases.transform("sum")
    mstat = month.groupby("month").share.agg(["median", lambda s: s.quantile(0.25), lambda s: s.quantile(0.75)])
    mstat.columns = ["median", "q25", "q75"]
    fig, ax = plt.subplots(figsize=(6.5, 3))
    ax.bar(mstat.index, 100 * mstat["median"], color=SERIES[0], width=0.7)
    ax.errorbar(mstat.index, 100 * mstat["median"], yerr=[100 * (mstat["median"] - mstat.q25), 100 * (mstat.q75 - mstat["median"])],
                fmt="none", ecolor=INK2, elinewidth=1, capsize=2)
    ax.set_xticks(range(1, 13), ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"])
    ax.set_title("Share of each year's cases by month (median, IQR across years)", loc="left"), ax.set_ylabel("% of annual cases")
    ax.grid(axis="x", visible=False)
    figs.append(ctx.save_fig(fig, "fig_monthly_pattern.png"))

    yearly = p.groupby("epi_year").reported_cases.sum()
    nat["year"] = nat.week_start.dt.year
    hi_thr = nat.reported_cases.quantile(0.90)
    hi_weeks = nat[nat.reported_cases >= hi_thr]
    hi_by_year = hi_weeks.groupby("year").size().rename("weeks ≥ 90th percentile").reset_index()
    peak = nat.loc[nat.groupby("year").reported_cases.idxmax(), ["year", "week_start", "reported_cases"]]
    peak["week_start"] = peak.week_start.dt.strftime("%Y-%m-%d")
    zero = p.groupby("district_name").agg(zero_weeks=("reported_cases", lambda s: int((s == 0).sum())),
                                          missing_weeks=("reported_cases", lambda s: int(s.isna().sum()))).reset_index()
    zero = zero.sort_values("zero_weeks", ascending=False)
    if has_pop:
        inc = (p.groupby("district_name").apply(lambda g: 1e5 * g.reported_cases.sum() / g.groupby("epi_year").population.first().mean()
                                                / g.epi_year.nunique(), include_groups=False)
               .sort_values(ascending=False).round(1).rename("mean annual incidence per 100,000").reset_index())
        inc_txt = md(inc)
    else:
        inc_txt = ("**Pending — official population figures have not been loaded yet** (see data inventory). "
                   "Incidence = (reported cases / population) × 100,000 will be computed automatically when "
                   "`01_raw_sources/population/` contains the filled template.")
    ctx.write("07_descriptive_report.md", "Descriptive analysis", f"""
Study period **{start} → {end}**; {p.district_code.nunique()} reporting units; {int(p.reported_cases.sum()):,} reported cases in total.

## Weekly national trend

{figs[0]}

## Annual cases

{md(yearly.rename("cases").reset_index().rename(columns={"epi_year": "year"}), ",.0f")}

{figs[1]}

{figs[2]}

CSV: `02_processed_data/annual_cases_by_unit.csv`, `annual_cases_by_province.csv`.

## Ranking by total cases

{md(rank, ",.1f")}

{figs[3]}

## Ranking by incidence

{inc_txt}

## Seasonal / monthly pattern

{figs[4]}

## High-incidence periods

Weeks in which the all-unit total reached the 90th percentile ({hi_thr:,.0f} cases/week), per year, and the peak week of each year:

{md(hi_by_year)}

{md(peak, ",.0f")}

## Zero-case and missing-data pattern

{md(zero)}

See also the coverage report (heatmaps of coverage and zero weeks per year).
""")


# ============================================================================= 8. model-ready
def model_ready(ctx: Ctx):
    from src.evaluation.splits import make_folds, resolve_periods
    df = load_model_matrix(ctx.conn)
    v = ctx.cfg["validation"]
    per = resolve_periods(ctx.cfg, df)
    cols = feature_columns(df)
    feats = pd.DataFrame({"feature": cols + ["district_code"]})
    feats["group"] = feats.feature.map(feature_group)
    feats["meaning"] = feats.feature.map(_feature_meaning)
    feats["missing_pct"] = [round(100 * df[c].isna().mean(), 1) if c in df else 0 for c in feats.feature]
    sets = ctx.cfg["features"]["sets"]
    for s, groups in sets.items():
        feats[s] = feats.group.isin(groups).map({True: "✓", False: ""})
    feats.to_csv(ctx.proc / "model_feature_list.csv", index=False)
    phases = []
    for ph, (a, b) in {"validation": (per["validation_start"], per["test_start"]),
                       "test": (per["test_start"], (pd.Timestamp(per["test_end"]) + pd.Timedelta(days=7)).strftime("%Y-%m-%d"))}.items():
        end_excl = (pd.Timestamp(b) - pd.Timedelta(days=7)).strftime("%Y-%m-%d") if ph == "validation" else b
        folds = make_folds(df, a, end_excl, v["refit_every_weeks"], v["warmup_weeks"], v["window_type"])
        for f in folds:
            phases.append({"phase": ph, "fold": f.fold_id, "train_start": f.train_start, "train_end (last target)": f.train_end,
                           "first_origin": f.test_origins[0], "last_origin": f.test_origins[-1]})
    folds = pd.DataFrame(phases)
    folds.to_csv(ctx.res / "rolling_origin_folds.csv", index=False)
    n_rows = int(df.y_target.notna().sum())
    ex = ctx.q("SELECT district_name, exclusion_reason FROM districts WHERE in_study=0")
    df.to_csv(ctx.proc / "model_ready_features.csv.gz", index=False, compression="gzip")
    fsum = folds.groupby("phase").agg(folds=("fold", "count"), first_origin=("first_origin", "min"),
                                      last_origin=("last_origin", "max")).reset_index()
    ctx.write("08_model_ready_report.md", "Model-ready dataset", f"""
## Target and forecast-origin rule

* **Target (`y_target`)**: reported dengue cases of a reporting unit in week **t+1**.
* **Forecast origin**: the end of week t. Every feature uses only data from weeks ≤ t (calendar features describe
  the target week, which is known in advance). Tested in `tests/test_features.py` (future-perturbation test).
* Rows: {len(df):,} unit-weeks; {n_rows:,} with an observed target; {df.district_code.nunique()} units modelled.
* Excluded units: {", ".join(ex.district_name) if len(ex) else "none"}.

## Chronological evaluation design

Rolling-origin, {v["window_type"]} window: the model is refitted every {v["refit_every_weeks"]} weeks on all rows whose
target week is ≤ the refit origin, then produces 1-week-ahead forecasts for the next {v["refit_every_weeks"]} origins.
The first {v["warmup_weeks"]} weeks with data are a warm-up (no training rows).

| Period | Dates |
|---|---|
| Training history from | {df.origin_week.min()} |
| Validation (model selection) | {per["validation_start"]} → {per["test_start"]} (exclusive) |
| Test (final, reported) | {per["test_start"]} → {per["test_end"]} |

{md(fsum)}

Exact dates of every fold: `07_model_results/rolling_origin_folds.csv`.

## Feature list and ablation sets

Feature set version `{ctx.cfg["features"]["version"]}`. Sets: {", ".join(f"**{k}** = {' + '.join(g)}" for k, g in sets.items())}.

{md(feats, ".1f")}

Model-ready table: `02_processed_data/model_ready_features.csv.gz`. Software: {", ".join(f"{k} {v}" for k, v in software_versions().items())}.
""")


# ============================================================================= 9. model evaluation
def _metric(ctx, scope_like="pooled"):
    return ctx.q("""SELECT e.experiment_id, e.model_name, e.phase, e.feature_set, r.scope, r.fold_id, r.metric, r.value, r.n_obs
                    FROM evaluation_results r JOIN experiments e ON e.experiment_id = r.experiment_id
                    WHERE r.scope LIKE ?""", (scope_like,))


def model_evaluation(ctx: Ctx) -> str | None:
    lb = ctx.q("SELECT * FROM v_leaderboard")
    if lb.empty:
        ctx.write("09_model_evaluation_report.md", "Model evaluation", "_No models have been trained yet._")
        return None
    all_m = ctx.q("""SELECT e.model_name, e.phase, e.feature_set, r.scope, r.fold_id, r.metric, r.value, r.n_obs
                     FROM evaluation_results r JOIN experiments e ON e.experiment_id = r.experiment_id""")
    all_m.to_csv(ctx.res / "evaluation_metrics_all.csv", index=False)
    main = all_m[all_m.feature_set == ctx.cfg["features"]["main_set"]]

    def table(phase):
        m = main[(main.phase == phase) & (main.scope == "pooled") & (main.fold_id == 0)].pivot(index="model_name", columns="metric", values="value")
        m = m.reindex([x for x in MODEL_ORDER if x in m.index])
        out = pd.DataFrame({"Model": [MODEL_LABEL[i] for i in m.index], "Overall MAE": m.MAE.values, "Overall RMSE": m.RMSE.values,
                            "MASE": m.MASE.values,
                            "MAE vs previous-week (%)": 100 * (1 - m.REL_MAE_PERSIST.values),
                            "MAE vs seasonal-naive (%)": 100 * (1 - m.REL_MAE_SNAIVE.values),
                            "Fold MAE std": m.MAE_FOLD_STD.values,
                            "DM p (vs s-naive)": m.get("DM_PVALUE", pd.Series(np.nan, index=m.index)).values,
                            "80% interval coverage": m.get("COVERAGE", pd.Series(np.nan, index=m.index)).values})
        out["DM p (vs s-naive)"] = [("—" if pd.isna(v) else "<0.001" if v < 0.001 else f"{v:.3f}")
                                    for v in out["DM p (vs s-naive)"]]
        return out, m
    test_tab, test_m = table("test")
    val_tab, val_m = table("validation")
    test_tab.to_csv(ctx.res / "leaderboard_test.csv", index=False)
    val_tab.to_csv(ctx.res / "leaderboard_validation.csv", index=False)
    ml = [m for m in ("lightgbm", "random_forest", "sarimax") if m in val_m.index]
    best = min(ml, key=lambda m: val_m.loc[m, "MAE"]) if ml else None
    best_expl = min([m for m in ("lightgbm", "random_forest") if m in val_m.index], key=lambda m: val_m.loc[m, "MAE"], default=None)

    # fold MAE over time
    folds = pd.read_csv(ctx.res / "rolling_origin_folds.csv") if (ctx.res / "rolling_origin_folds.csv").exists() else None
    fm = main[(main.phase == "test") & (main.scope == "pooled") & (main.metric == "MAE") & (main.fold_id > 0)]
    fig, ax = plt.subplots(figsize=(9, 3.4))
    for m in MODEL_ORDER:
        g = fm[fm.model_name == m].sort_values("fold_id")
        if len(g):
            x = g.fold_id
            if folds is not None:
                fo = folds[folds.phase == "test"].set_index("fold")["first_origin"]
                x = pd.to_datetime(fo.loc[g.fold_id].values)
            ax.plot(x, g.value, color=MODEL_COLOR[m], label=MODEL_LABEL[m], marker="o", markersize=3, linewidth=1.6)
    ax.set_title("Test MAE per rolling-origin fold (4-week blocks)", loc="left"), ax.set_ylabel("MAE (cases)")
    ax.legend(ncol=3, fontsize=7, loc="upper left")
    f_fold = ctx.save_fig(fig, "fig_fold_mae_test.png")

    fig, ax = plt.subplots(figsize=(6, 2.6))
    order = [m for m in MODEL_ORDER if m in test_m.index]
    ax.barh([MODEL_LABEL[m] for m in order][::-1], test_m.loc[order, "MAE"][::-1],
            color=[MODEL_COLOR[m] for m in order][::-1], height=0.6)
    for i, v in enumerate(test_m.loc[order, "MAE"][::-1]):
        ax.text(v, i, f" {v:.2f}", va="center", fontsize=7, color=INK2)
    ax.set_title("Test-period MAE (all units, all folds)", loc="left"), ax.grid(axis="y", visible=False)
    f_bar = ctx.save_fig(fig, "fig_model_mae_test.png")

    # per unit
    unit = main[(main.phase == "test") & (main.fold_id == 0) & main.scope.str.match(r"^LK-")]
    names = dict(ctx.conn.execute("SELECT district_code, district_name FROM districts").fetchall())
    upiv = unit[unit.metric.isin(["MAE", "RMSE"])].pivot_table(index="scope", columns=["model_name", "metric"], values="value")
    upiv.columns = [f"{MODEL_LABEL[a].split(' (')[0]} {b}" for a, b in upiv.columns]
    upiv.index = [names.get(i, i) for i in upiv.index]
    upiv.to_csv(ctx.res / "metrics_by_unit_test.csv")
    ref = best or "persistence"
    rel = unit[(unit.metric == "REL_MAE_SNAIVE") & (unit.model_name == ref)].set_index("scope").value
    umae = unit[(unit.metric == "MAE") & (unit.model_name == ref)].set_index("scope").value
    pmae = unit[(unit.metric == "MAE") & (unit.model_name == "persistence")].set_index("scope").value
    cases = ctx.q("""SELECT p.district_code, AVG(reported_cases) mean_cases FROM v_weekly_panel p
                     WHERE week_start >= ? GROUP BY p.district_code""", (ctx.cfg["validation"]["test_start"],)).set_index("district_code").mean_cases
    ut = pd.DataFrame({"unit": [names.get(i, i) for i in umae.index], f"{ref} MAE": umae.values,
                       "previous-week MAE": pmae.reindex(umae.index).values,
                       "MAE / mean weekly cases": (umae / cases.reindex(umae.index)).values,
                       "rel. MAE vs seasonal-naive": rel.reindex(umae.index).values}).sort_values(f"{ref} MAE")
    fig, ax = plt.subplots(figsize=(6.5, 0.22 * len(ut) + 1))
    u2 = ut.sort_values("MAE / mean weekly cases")
    ax.barh(u2.unit, u2["MAE / mean weekly cases"], color=SERIES[0], height=0.7)
    ax.set_title(f"{MODEL_LABEL[ref]}: test MAE relative to each unit's mean weekly cases", loc="left")
    ax.grid(axis="y", visible=False)
    f_unit = ctx.save_fig(fig, "fig_unit_relative_error.png")

    sub = main[(main.phase == "test") & (main.fold_id == 0) & (main.metric == "MAE") &
               main.scope.isin(["pooled", "high_incidence", "low_incidence", "season_NE", "season_FIM", "season_SW", "season_SIM"])]
    by_period = sub.pivot(index="model_name", columns="scope", values="value").reindex([m for m in MODEL_ORDER if m in sub.model_name.unique()])
    by_period.index = pd.Index([MODEL_LABEL[i] for i in by_period.index], name="Model")
    by_period = by_period[[c for c in ["pooled", "high_incidence", "low_incidence", "season_NE", "season_FIM", "season_SW", "season_SIM"] if c in by_period]]
    by_period.to_csv(ctx.res / "mae_by_period_test.csv")

    # coverage effect
    cov = coverage_table(ctx).set_index("reporting_unit_code")
    zero_share = cov.zero_weeks / cov.observed_weeks
    ce = pd.DataFrame({"coverage_pct": cov.coverage_pct, "zero_week_share": zero_share, "rel_mae": rel}).dropna()
    if cov.coverage_pct.nunique() > 1 and len(ce) > 3:
        from scipy import stats
        rho = stats.spearmanr(ce.coverage_pct, ce.rel_mae).statistic
        cov_txt = f"Spearman correlation between unit coverage and relative MAE: {rho:.2f} (n={len(ce)})."
    else:
        cov_txt = (f"All units have {cov.coverage_pct.iloc[0]:.0f}% coverage of the dengue series, so coverage cannot explain error "
                   "differences in this dataset; the effect of missing data could only be studied by masking weeks (future work).")
    if len(ce) > 3:
        from scipy import stats
        rz = stats.spearmanr(ce.zero_week_share, ce.rel_mae).statistic
        cov_txt += f" Spearman correlation between the share of zero-case weeks and relative MAE: {rz:.2f}."

    # ablation
    ab = ctx.q("SELECT * FROM v_ablation")
    ab_txt, f_ab = "_Ablation not run._", ""
    if ab.feature_set.nunique() > 1:
        sets = list(ctx.cfg["features"]["sets"])
        ab.to_csv(ctx.res / "ablation.csv", index=False)
        abt = ab[ab.phase == "test"].pivot(index="feature_set", columns="model_name", values="mae").reindex(sets)
        abv = ab[ab.phase == "validation"].pivot(index="feature_set", columns="model_name", values="mae").reindex(sets)
        ab_txt = ("Test MAE:\n\n" + md(abt.rename(columns=lambda c: MODEL_LABEL.get(c, c)), index=True) +
                  "\n\nValidation MAE:\n\n" + md(abv.rename(columns=lambda c: MODEL_LABEL.get(c, c)), index=True))
        fig, ax = plt.subplots(figsize=(6.5, 3))
        ms = [m for m in ("random_forest", "lightgbm") if m in abt]
        w = 0.38
        for k, m in enumerate(ms):
            xs = np.arange(len(sets)) + (k - (len(ms) - 1) / 2) * (w + 0.02)
            ax.bar(xs, abt[m], width=w, color=MODEL_COLOR[m], label=MODEL_LABEL[m])
            for x, val in zip(xs, abt[m]):
                ax.text(x, val, f"{val:.1f}", ha="center", va="bottom", fontsize=6.5, color=INK2)
        ax.set_xticks(range(len(sets)), [s.replace("_", " ") for s in sets])
        ax.set_title("Feature-set ablation: test MAE", loc="left"), ax.legend(fontsize=7), ax.grid(axis="x", visible=False)
        lo = np.nanmin(abt.values)
        ax.set_ylim(lo * 0.9, np.nanmax(abt.values) * 1.04)
        ax.text(0, -0.2, "y-axis does not start at 0", transform=ax.transAxes, fontsize=6.5, color=INK2)
        f_ab = ctx.save_fig(fig, "fig_ablation_test_mae.png")

    preds = ctx.q("""SELECT model_name, phase, fold_id, district_code, district_name, origin_week, target_week,
                            y_pred, y_lower, y_upper, y_true FROM v_predictions_actuals ORDER BY model_name, target_week""")
    preds.to_csv(ctx.res / "predictions_main_models.csv.gz", index=False, compression="gzip")
    best_units, worst_units = ut.nsmallest(5, "MAE / mean weekly cases"), ut.nlargest(5, "MAE / mean weekly cases")
    ctx.write("09_model_evaluation_report.md", "Model evaluation", f"""
All numbers are 1-week-ahead forecasts from rolling-origin evaluation (see model-ready report). Lower MAE is better;
"MAE vs …" is the percentage reduction in MAE relative to the baseline (positive = better than the baseline).
DM p = two-sided Diebold–Mariano test (HLN correction) on weekly errors against the seasonal-naive baseline.

## Minimum results table — test period

{md(test_tab)}

{f_bar}

## Validation period (model selection)

{md(val_tab)}

Model with the lowest validation MAE among SARIMAX / Random Forest / LightGBM: **{MODEL_LABEL.get(best, "—")}**.
Explained model (best tree model on validation): **{MODEL_LABEL.get(best_expl, "—")}**.

## Rolling folds

{f_fold}

## Error by period

High-incidence weeks = weeks above each unit's {int(100 * ctx.cfg["validation"]["high_incidence_quantile"])}th percentile in
the pre-test history; low-incidence weeks = at or below its {int(100 * ctx.cfg["validation"].get("low_incidence_quantile", 0.25))}th percentile.
Seasons: NE = Dec–Feb, FIM = Mar–Apr, SW = May–Sep, SIM = Oct–Nov (by target week).

{md(by_period, index=True)}

## Error by reporting unit ({MODEL_LABEL[ref]})

{md(ut)}

Best five units (lowest error relative to their case level): {", ".join(best_units.unit)}.
Worst five: {", ".join(worst_units.unit)}.

{f_unit}

MAE and RMSE for every model and unit: `07_model_results/metrics_by_unit_test.csv`.

## Effect of coverage

{cov_txt}

## Cases-only versus weather-enhanced models (ablation)

{ab_txt}

{f_ab}

All metrics: `07_model_results/evaluation_metrics_all.csv`; predictions: `07_model_results/predictions_main_models.csv.gz`.
""")
    return best_expl


# ============================================================================= 10. explanations
def explanation(ctx: Ctx, model: str | None):
    if not model:
        return
    exp_id = f"{model}_test"
    glob = ctx.q("""SELECT method, feature_name, mean_importance, n_folds FROM v_global_importance
                    WHERE experiment_id=? ORDER BY method, mean_importance DESC""", (exp_id,))
    if glob.empty:
        ctx.write("10_explanation_report.md", "Explanation report", "_Explanations have not been computed yet._")
        return
    glob.to_csv(ctx.res / f"global_importance_{model}.csv", index=False)
    stab_path = ctx.res / "explainability" / "stability.csv"
    stab = pd.read_csv(stab_path) if stab_path.exists() else pd.DataFrame()
    perm = glob[glob.method == "permutation"].nlargest(15, "mean_importance")
    grp = glob[glob.method == "permutation_group"].sort_values("mean_importance", ascending=False)
    shp = glob[glob.method == "shap_global"].nlargest(15, "mean_importance")

    def hbar(d, title, name, xlabel):
        fig, ax = plt.subplots(figsize=(6.5, 0.26 * len(d) + 1))
        ax.barh(d.feature_name[::-1], d.mean_importance[::-1], color=SERIES[0], height=0.65)
        ax.set_title(title, loc="left"), ax.set_xlabel(xlabel), ax.grid(axis="y", visible=False)
        return ctx.save_fig(fig, name)
    f1 = hbar(perm, f"{MODEL_LABEL[model]}: permutation importance (top 15)", "fig_global_permutation_importance.png",
              "increase in test MAE when the feature is shuffled (cases)")
    f2 = hbar(grp, f"{MODEL_LABEL[model]}: grouped permutation importance", "fig_grouped_importance.png",
              "increase in test MAE when the whole group is shuffled (cases)")
    f3 = hbar(shp, f"{MODEL_LABEL[model]}: mean |SHAP| (top 15)", "fig_global_shap.png",
              "mean absolute contribution" + (" (log scale, Poisson raw score)" if model == "lightgbm" else " (log1p cases)"))

    local = ctx.q("""SELECT x.district_code, d.district_name, x.target_week, x.feature_name, x.value, x.feature_value
                     FROM explanations x JOIN model_runs m ON m.run_id = x.run_id JOIN districts d ON d.district_code = x.district_code
                     WHERE m.experiment_id = ? AND x.method = 'shap_local'""", (exp_id,))
    pa = ctx.q("""SELECT district_code, target_week, y_pred, y_true FROM v_predictions_actuals WHERE experiment_id=?""", (exp_id,))
    cases_txt, figs = [], []
    if len(local):
        cand = pa.dropna(subset=["y_true"])
        hi = cand.loc[cand.y_pred.idxmax()]
        lo_pool = cand[cand.y_true <= cand.y_true.quantile(0.10)]
        lo = lo_pool.loc[(lo_pool.y_pred - lo_pool.y_true).abs().idxmin()] if len(lo_pool) else cand.loc[cand.y_pred.idxmin()]
        for tag, r in (("high", hi), ("low", lo)):
            l = local[(local.district_code == r.district_code) & (local.target_week == r.target_week)]
            base = l[l.feature_name == "_base_value"].value.iloc[0]
            c = l[l.feature_name != "_base_value"].copy()
            c["abs"] = c.value.abs()
            top = c.nlargest(10, "abs")
            rest = c.value.sum() - top.value.sum()
            figs.append(_waterfall(ctx, top, base, rest, model,
                                   f"{tag.capitalize()}-case forecast: {l.district_name.iloc[0]}, week of {r.target_week} "
                                   f"(forecast {r.y_pred:.0f}, observed {r.y_true:.0f})", f"fig_shap_{tag}_case_forecast.png"))
            cases_txt.append(md(top[["feature_name", "feature_value", "value"]].rename(
                columns={"feature_name": "feature", "feature_value": "input value", "value": "SHAP contribution"})))
        # selected unit: the one with most cases in test
        sel = pa.groupby("district_code").y_true.sum().idxmax()
        lu = local[local.district_code == sel]
        lu = lu[lu.feature_name != "_base_value"]
        lu = lu.assign(group=lu.feature_name.map(feature_group))
        gshare = lu.groupby("group").value.apply(lambda s: s.abs().mean()).sort_values(ascending=False)
        top_unit = lu.groupby("feature_name").value.apply(lambda s: s.abs().mean()).nlargest(5)
        rain = lu[lu.group == "rainfall"].groupby("feature_name").value.mean().sort_values()
        sel_name = lu.district_name.iloc[0]
        unit_txt = (f"**{sel_name}** (the unit with the most cases in the test period). Mean |SHAP| by feature group: "
                    + ", ".join(f"{g} {v:.3g}" for g, v in gshare.items()) + ". Strongest single features: "
                    + ", ".join(f"`{k}`" for k in top_unit.index) + ". "
                    + (f"Among rainfall features, `{rain.index[-1]}` has the most positive average contribution "
                       f"({rain.iloc[-1]:+.3g}) and `{rain.index[0]}` the most negative ({rain.iloc[0]:+.3g})." if len(rain) else ""))
    else:
        unit_txt = "_No local explanations stored._"
    ctx.write("10_explanation_report.md", "Explanation report", f"""
Explained model: **{MODEL_LABEL[model]}** (best tree-based model on the validation period), test-period folds.
Permutation importance and global SHAP are averaged over the evaluated folds; stability across folds tests H2.

> Importance shows **predictive association within this model**, not causation. A high rainfall importance does not
> show that rainfall caused dengue cases; drainage, irrigation, vector control and reporting practice are not measured.

## Global importance

{f1}

{f2}

{f3}

## Stability of explanations across folds

{md(stab) if len(stab) else "_not available_"}

## One high-case forecast

{figs[0] if figs else ""}

{cases_txt[0] if cases_txt else ""}

## One low-case forecast

{figs[1] if len(figs) > 1 else ""}

{cases_txt[1] if len(cases_txt) > 1 else ""}

## Interpretation for a selected reporting unit

{unit_txt}

SHAP values are on the model's log scale ({"LightGBM Poisson raw score: forecast = exp(baseline + sum of contributions)" if model == "lightgbm" else "Random Forest trained on log1p(cases): forecast = exp(baseline + sum) − 1"}); positive values push the forecast up.
""")


def _waterfall(ctx, top: pd.DataFrame, base: float, rest: float, model: str, title: str, name: str) -> str:
    rows = list(top.itertuples())
    labels = ["baseline (mean)"] + [f"{r.feature_name} = {r.feature_value:.3g}" if pd.notna(r.feature_value) else r.feature_name
                                    for r in rows] + ["other features", "model output"]
    vals = [base] + [r.value for r in rows] + [rest]
    fig, ax = plt.subplots(figsize=(7.5, 0.33 * len(labels) + 1))
    cum = base
    y = len(labels) - 1
    ax.barh(y, base, color="#c2c2c2", height=0.6)
    for i, v in enumerate(vals[1:], start=1):
        y = len(labels) - 1 - i
        ax.barh(y, v, left=cum, color=POS if v >= 0 else NEG, height=0.6)
        ax.text(max(cum, cum + v), y, f" {v:+.3g}", va="center", fontsize=6.5, color=INK2)
        cum += v
    ax.barh(0, cum, color=INK2, height=0.6)
    ax.text(cum, 0, f" {cum:.3g}", va="center", fontsize=7, color=INK)
    ax.set_yticks(range(len(labels)), labels[::-1], fontsize=7)
    ax.set_title(title, loc="left", fontsize=9)
    ax.set_xlabel("contribution " + ("(model raw score; Poisson log-link)" if model == "lightgbm" else "(log1p cases)"))
    ax.grid(axis="y", visible=False)
    return ctx.save_fig(fig, name)


# ============================================================================= main
def generate_all(conn: sqlite3.Connection, cfg: dict | None = None) -> list[str]:
    cfg = cfg or load_config()
    ctx = Ctx(conn, cfg)
    for fn in (data_inventory, data_dictionary, data_quality, coverage, geography, weather_alignment, descriptive, model_ready):
        fn(ctx)
    best = model_evaluation(ctx)
    explanation(ctx, best)
    index = "\n".join(f"- [{n}]({n})" for n in ctx.written)
    (ctx.rep / "README.md").write_text(f"# Reports\n\nGenerated by `python -m src.cli --source {cfg['data']['source']} reports`.\n\n{index}\n")
    (ctx.res / "run_info.json").write_text(json.dumps({"generated": datetime.now().isoformat(timespec="seconds"),
                                                       "source": cfg["data"]["source"], "software": software_versions()}, indent=2))
    return ctx.written
