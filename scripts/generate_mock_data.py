"""
Generate realistic SYNTHETIC (mock) datasets for the Sri Lanka district-level
dengue forecasting prototype.

!! ALL DATA PRODUCED BY THIS SCRIPT IS SYNTHETIC. !!
It imitates the *shape* and *quirks* of the real public sources (NDCU weekly
reports, Department of Meteorology station data, DCS population estimates) so
the pipeline, database, models and dashboard can be built and tested before
the real data is collected. It must never be reported as real surveillance data.

Design notes
------------
* 10 districts across the wet, intermediate and dry climate zones.
* Daily station weather 2018-01-01 .. 2025-12-31 with monsoon climatology
  (SW monsoon May-Sep for the wet zone, NE monsoon Oct-Jan for the dry zone).
* Weekly dengue cases driven by (a) lagged 4-week rainfall, (b) lagged
  temperature, (c) autoregressive persistence, (d) year-level outbreak factors
  loosely following the national pattern (2019 & 2023 high, 2020-21 low),
  drawn from a negative-binomial distribution (over-dispersed counts).
* Deliberately injected data-quality problems (name variants, missing weeks,
  duplicate/revised rows, impossible values, sentinel values, a station outage)
  so the data-audit and cleaning stages have something real to detect.
  A clean "truth" copy is written to 01_raw_sources/mock_synthetic/_truth/ for testing the cleaner.

Usage:  python3 scripts/generate_mock_data.py [--seed 42] [--out 01_raw_sources/mock_synthetic]
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

START = date(2018, 1, 1)   # a Monday -> ISO week 1 of 2018
END = date(2025, 12, 28)   # a Sunday -> end of ISO week 52 of 2025

# --------------------------------------------------------------------------
# Reference data (approximate, for realism only)
# --------------------------------------------------------------------------
DISTRICTS = [
    # code, name, province, zone, lat, lon, area_km2, pop_2024, dengue_share
    ("LK-11", "Colombo",    "Western",       "wet",          6.927, 79.861,  699, 2_374_000, 0.180),
    ("LK-12", "Gampaha",    "Western",       "wet",          7.084, 79.999, 1387, 2_433_000, 0.160),
    ("LK-13", "Kalutara",   "Western",       "wet",          6.585, 79.960, 1598, 1_305_000, 0.070),
    ("LK-21", "Kandy",      "Central",       "intermediate", 7.291, 80.636, 1940, 1_461_000, 0.070),
    ("LK-31", "Galle",      "Southern",      "wet",          6.053, 80.221, 1652, 1_096_000, 0.040),
    ("LK-32", "Matara",     "Southern",      "wet",          5.948, 80.535, 1283,   846_000, 0.030),
    ("LK-41", "Jaffna",     "Northern",      "dry",          9.661, 80.026, 1025,   594_000, 0.050),
    ("LK-51", "Batticaloa", "Eastern",       "dry",          7.731, 81.674, 2854,   586_000, 0.040),
    ("LK-61", "Kurunegala", "North Western", "intermediate", 7.487, 80.365, 4816, 1_760_000, 0.050),
    ("LK-91", "Ratnapura",  "Sabaragamuwa",  "wet",          6.705, 80.384, 3275, 1_147_000, 0.040),
]

# Monthly mean rainfall (mm / month), Jan..Dec - stylised climatology
RAIN_CLIM = {
    "Colombo":    [ 80,  90, 130, 250, 380, 220, 140, 120, 250, 370, 320, 170],
    "Gampaha":    [ 75,  85, 125, 240, 340, 200, 130, 110, 230, 360, 310, 160],
    "Kalutara":   [ 95, 100, 150, 280, 420, 260, 170, 150, 270, 390, 330, 180],
    "Galle":      [ 95, 100, 140, 260, 360, 230, 170, 160, 260, 360, 300, 170],
    "Matara":     [ 85,  85, 120, 220, 290, 190, 140, 130, 220, 300, 270, 160],
    "Ratnapura":  [140, 150, 240, 380, 520, 420, 330, 300, 380, 470, 390, 220],
    "Kandy":      [130,  80, 110, 200, 170, 130, 110, 110, 150, 300, 280, 200],
    "Kurunegala": [ 90,  70, 120, 230, 170,  90,  70,  70, 130, 320, 280, 160],
    "Jaffna":     [ 90,  30,  25,  50,  50,  20,  25,  40,  80, 280, 420, 280],
    "Batticaloa": [220, 110,  80,  60,  50,  30,  50,  70,  80, 220, 380, 400],
}
TEMP_MEAN = {"Colombo": 27.6, "Gampaha": 27.4, "Kalutara": 27.2, "Galle": 27.0,
             "Matara": 27.1, "Ratnapura": 26.8, "Kandy": 24.6, "Kurunegala": 27.6,
             "Jaffna": 28.3, "Batticaloa": 28.0}
RH_MEAN = {"wet": 80.0, "intermediate": 77.0, "dry": 75.0}

STATIONS = {  # one representative met station per district (names stylised)
    "Colombo": ("ST-43466", "Colombo"), "Gampaha": ("ST-43450", "Katunayake"),
    "Kalutara": ("ST-43470", "Kalutara"), "Galle": ("ST-43495", "Galle"),
    "Matara": ("ST-43497", "Matara"), "Ratnapura": ("ST-43473", "Ratnapura"),
    "Kandy": ("ST-43444", "Kandy"), "Kurunegala": ("ST-43441", "Kurunegala"),
    "Jaffna": ("ST-43404", "Jaffna"), "Batticaloa": ("ST-43436", "Batticaloa"),
}

# National outbreak level per year relative to a ~50k-cases/year baseline
YEAR_FACTOR = {2018: 1.00, 2019: 2.00, 2020: 0.62, 2021: 0.50,
               2022: 1.50, 2023: 1.75, 2024: 0.97, 2025: 0.90}
NATIONAL_BASELINE_PER_YEAR = 50_000

# Name variants seen in PDF/manual extraction
NAME_VARIANTS = {
    "Colombo": ["COLOMBO", "Colombo ", "Colombo RDHS"],
    "Kalutara": ["Kaluthara", "KALUTARA"],
    "Ratnapura": ["Rathnapura", "Ratnapura RDHS"],
    "Batticaloa": ["Batticalo", "BATTICALOA"],
    "Kurunegala": ["Kurunagala"],
    "Gampaha": ["GAMPAHA"],
}


# --------------------------------------------------------------------------
# Weather
# --------------------------------------------------------------------------
def simulate_daily_weather(rng: np.random.Generator) -> pd.DataFrame:
    days = pd.date_range(START, END, freq="D")
    doy = days.dayofyear.values
    rows = []
    zone_of = {d[1]: d[3] for d in DISTRICTS}
    for name, clim in RAIN_CLIM.items():
        zone = zone_of[name]
        month_mm = np.array(clim, dtype=float)[days.month.values - 1]
        mean_daily = month_mm / days.days_in_month.values
        # wet-day probability rises with monthly total
        p_wet = np.clip(0.15 + month_mm / 600.0, 0.10, 0.85)
        # inter-annual wetness anomaly (some years wetter)
        year_anom = {y: rng.lognormal(0, 0.18) for y in range(START.year, END.year + 1)}
        ya = np.array([year_anom[y] for y in days.year])
        wet = rng.random(len(days)) < p_wet
        amount = rng.gamma(shape=0.8, scale=(mean_daily * ya / p_wet) / 0.8)
        rain = np.where(wet, amount, 0.0).round(1)

        tmean = (TEMP_MEAN[name]
                 + 1.0 * np.sin(2 * np.pi * (doy - 30) / 365.25)      # warmest ~Apr-May
                 - 0.004 * month_mm / 10                                # cooler in heavy-rain months
                 + rng.normal(0, 0.6, len(days)))
        dtr = np.where(zone == "dry", 7.5, 7.0) - 0.006 * month_mm / 10 + rng.normal(0, 0.8, len(days))
        tmax = (tmean + dtr / 2).round(1)
        tmin = (tmean - dtr / 2).round(1)
        # wetter months -> more humid; rainy days a bit more humid still
        rh = np.clip(RH_MEAN[zone] + (month_mm - 150) / 40 + np.where(wet, 2.0, -1.0)
                     + rng.normal(0, 3.0, len(days)), 55, 98).round(0)
        sid, sname = STATIONS[name]
        rows.append(pd.DataFrame({
            "station_id": sid, "station_name": sname, "district_hint": name,
            "obs_date": days.date, "rainfall_mm": rain,
            "tmax_c": tmax, "tmin_c": tmin, "rh_mean_pct": rh,
        }))
    return pd.concat(rows, ignore_index=True)


def weekly_from_daily(daily: pd.DataFrame) -> pd.DataFrame:
    d = daily.copy()
    d["obs_date"] = pd.to_datetime(d["obs_date"])
    iso = d["obs_date"].dt.isocalendar()
    d["iso_year"], d["iso_week"] = iso["year"].astype(int), iso["week"].astype(int)
    d["tmean_c"] = (d["tmax_c"] + d["tmin_c"]) / 2
    w = (d.groupby(["district_hint", "iso_year", "iso_week"])
           .agg(rain_mm=("rainfall_mm", "sum"), tmean_c=("tmean_c", "mean"),
                rh_pct=("rh_mean_pct", "mean"))
           .reset_index())
    return w


# --------------------------------------------------------------------------
# Dengue
# --------------------------------------------------------------------------
def simulate_dengue(rng: np.random.Generator, wx_weekly: pd.DataFrame) -> pd.DataFrame:
    out = []
    for code, name, *_rest, share in DISTRICTS:
        w = wx_weekly[wx_weekly.district_hint == name].sort_values(["iso_year", "iso_week"]).reset_index(drop=True)
        rain4 = w["rain_mm"].rolling(4, min_periods=1).sum()
        rain_driver = ((rain4 - rain4.mean()) / rain4.std()).shift(4).fillna(0)   # ~4-7 week lag
        temp_driver = ((w["tmean_c"] - w["tmean_c"].mean()) / w["tmean_c"].std()).shift(3).fillna(0)
        driver = 0.45 * rain_driver + 0.15 * temp_driver

        # AR(1) latent log-intensity with weather forcing + noise
        n = len(w)
        x = np.zeros(n)
        eps = rng.normal(0, 0.12, n)
        for t in range(1, n):
            x[t] = 0.85 * x[t - 1] + 0.15 * driver.iloc[t] * 3 + eps[t]

        # smooth year-level outbreak factor (interpolate mid-year anchors)
        t_year = w["iso_year"] + (w["iso_week"] - 0.5) / 52.0
        anchors_x = np.array([y + 0.5 for y in YEAR_FACTOR])
        anchors_y = np.log(np.array(list(YEAR_FACTOR.values())))
        year_level = np.exp(np.interp(t_year, anchors_x, anchors_y))

        mu = np.exp(x) * year_level
        # rescale so the district's annual totals ~ share * national * year factor
        w = w.assign(mu=mu)
        for y, f in YEAR_FACTOR.items():
            m = w.iso_year == y
            target = share * NATIONAL_BASELINE_PER_YEAR * f
            w.loc[m, "mu"] *= target / w.loc[m, "mu"].sum()

        k = 12.0  # NB dispersion
        p = k / (k + w["mu"].values)
        cases = rng.negative_binomial(k, p)
        out.append(pd.DataFrame({
            "district_code": code, "district": name,
            "iso_year": w.iso_year, "iso_week": w.iso_week,
            "reported_cases": cases,
        }))
    df = pd.concat(out, ignore_index=True)
    wk = df.apply(lambda r: date.fromisocalendar(int(r.iso_year), int(r.iso_week), 1), axis=1)
    df.insert(4, "week_start", wk)
    df.insert(5, "week_end", pd.to_datetime(wk) + pd.Timedelta(days=6))
    df["week_end"] = df["week_end"].dt.date
    return df


# --------------------------------------------------------------------------
# Inject realistic data-quality problems
# --------------------------------------------------------------------------
def dirty_dengue(rng, truth: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    log = []
    raw = truth.rename(columns={"district": "district_name", "iso_year": "year", "iso_week": "epi_week"}).copy()
    raw = raw.drop(columns=["district_code", "week_start"])
    raw["report_version"] = 1
    raw["source_doc"] = raw.apply(lambda r: f"NDCU_weekly_{r.year}_wk{r.epi_week:02d}.pdf", axis=1)
    raw["reported_cases"] = raw["reported_cases"].astype("object")

    # 1. district-name variants (~6% of rows for affected districts)
    for canon, variants in NAME_VARIANTS.items():
        idx = raw.index[(raw.district_name == canon) & (rng.random(len(raw)) < 0.06)]
        raw.loc[idx, "district_name"] = rng.choice(variants, size=len(idx))
        log.append({"issue": "name_variant", "district": canon, "rows": int(len(idx))})

    # 2. missing weeks (~1% rows dropped) + one 3-week reporting gap
    drop = raw.sample(frac=0.01, random_state=int(rng.integers(1e9))).index
    log.append({"issue": "missing_week_row", "rows": int(len(drop))})
    gap = raw.index[(raw.district_name.str.startswith("Jaff")) & (raw.year == 2021) & raw.epi_week.between(20, 22)]
    log.append({"issue": "reporting_gap", "district": "Jaffna", "year": 2021, "weeks": "20-22", "rows": int(len(gap))})
    raw = raw.drop(drop.union(gap))

    # 3. revised duplicates: later report_version with a corrected count
    dup = raw.sample(n=40, random_state=int(rng.integers(1e9))).copy()
    dup["report_version"] = 2
    dup["reported_cases"] = (dup["reported_cases"].astype(int) * rng.uniform(1.02, 1.15, len(dup))).round().astype(int)
    dup["source_doc"] = dup["source_doc"].str.replace(".pdf", "_revised.pdf", regex=False)
    log.append({"issue": "revised_duplicate", "rows": int(len(dup))})
    raw = pd.concat([raw, dup])

    # 4. exact duplicate rows (copy-paste extraction errors)
    exact = raw.sample(n=12, random_state=int(rng.integers(1e9)))
    log.append({"issue": "exact_duplicate", "rows": 12})
    raw = pd.concat([raw, exact])

    # 5. impossible / blank values
    bad = raw.sample(n=8, random_state=int(rng.integers(1e9))).index
    vals = ["-1", "99999", "", "n/a", "-3", "", "1O5", "88888"]   # '1O5' = OCR letter-O error
    for i, v in zip(bad, vals):
        raw.loc[i, "reported_cases"] = v
    log.append({"issue": "impossible_or_blank_value", "rows": 8, "examples": vals})

    raw = raw.sample(frac=1.0, random_state=int(rng.integers(1e9))).sort_values(["year", "epi_week"], kind="stable")
    raw["extracted_on"] = "2026-02-10"
    return raw.reset_index(drop=True), log


def dirty_weather(rng, daily: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    log = []
    w = daily.copy()
    for col in ["rainfall_mm", "tmax_c", "tmin_c", "rh_mean_pct"]:
        idx = w.sample(frac=0.02, random_state=int(rng.integers(1e9))).index
        w.loc[idx, col] = np.nan
        log.append({"issue": "random_missing", "column": col, "rows": int(len(idx))})
    # -999 sentinel values
    idx = w.sample(n=30, random_state=int(rng.integers(1e9))).index
    w.loc[idx, "rainfall_mm"] = -999.0
    log.append({"issue": "sentinel_-999", "column": "rainfall_mm", "rows": 30})
    # station outage: Batticaloa, 2022-11-01..2022-11-25
    m = (w.district_hint == "Batticaloa") & (pd.to_datetime(w.obs_date).between("2022-11-01", "2022-11-25"))
    w = w[~m]
    log.append({"issue": "station_outage", "station": "Batticaloa", "from": "2022-11-01", "to": "2022-11-25",
                "rows_removed": int(m.sum())})
    # implausible temperature spikes
    idx = w.sample(n=6, random_state=int(rng.integers(1e9))).index
    w.loc[idx, "tmax_c"] = rng.choice([48.5, 51.0, 3.2], size=6)
    log.append({"issue": "implausible_temperature", "rows": 6})
    return w.reset_index(drop=True), log


# --------------------------------------------------------------------------
# Population & lookups
# --------------------------------------------------------------------------
def population_table() -> pd.DataFrame:
    rows = []
    for code, name, prov, *_x, pop24, _s in DISTRICTS:
        for y in range(2018, 2026):
            growth = 0.0055 if name not in ("Jaffna", "Batticaloa") else 0.0075
            pop = pop24 * (1 + growth) ** (y - 2024)
            rows.append({"district_name": name, "year": y,
                         "population": int(round(pop, -2)),
                         "estimate_type": "census" if y == 2024 else "mid-year estimate"})
    return pd.DataFrame(rows)


def districts_table() -> pd.DataFrame:
    return pd.DataFrame([{
        "district_code": c, "district_name": n, "province": p, "climate_zone": z,
        "centroid_lat": la, "centroid_lon": lo, "area_km2": a,
    } for c, n, p, z, la, lo, a, _pop, _s in DISTRICTS])


def aliases_table() -> pd.DataFrame:
    rows = [{"alias": n, "district_code": c} for c, n, *_ in DISTRICTS]
    code = {d[1]: d[0] for d in DISTRICTS}
    for canon, vs in NAME_VARIANTS.items():
        rows += [{"alias": v.strip(), "district_code": code[canon]} for v in vs]
    df = pd.DataFrame(rows)
    df["alias_normalised"] = df["alias"].str.strip().str.lower()
    return df.drop_duplicates("alias_normalised")


def provenance_register() -> pd.DataFrame:
    return pd.DataFrame([
        {"source_id": "SRC-DEN-MOCK", "dataset": "Dengue surveillance (weekly)", "publisher": "SYNTHETIC - mimics NDCU weekly reports",
         "url": "https://www.dengue.health.gov.lk/weekly-report/ (real source to replace mock)", "access_date": "2026-02-10",
         "coverage": "2018-W01..2025-W52, 10 districts", "format": "CSV (real: PDF tables)", "licence": "N/A (synthetic)",
         "is_synthetic": True, "notes": "Contains injected name variants, gaps, duplicates, invalid values"},
        {"source_id": "SRC-WX-MOCK", "dataset": "Daily station weather", "publisher": "SYNTHETIC - mimics Dept. of Meteorology",
         "url": "https://www.meteo.gov.lk/ (or documented alternative, e.g. ERA5 / CHIRPS)", "access_date": "2026-02-10",
         "coverage": "2018-01-01..2025-12-28, 10 stations", "format": "CSV", "licence": "N/A (synthetic)",
         "is_synthetic": True, "notes": "Contains NaNs, -999 sentinels, station outage, temperature spikes"},
        {"source_id": "SRC-POP-MOCK", "dataset": "District population", "publisher": "SYNTHETIC - approximates DCS estimates",
         "url": "https://www.statistics.gov.lk/", "access_date": "2026-02-10",
         "coverage": "2018..2025", "format": "CSV", "licence": "N/A (synthetic)",
         "is_synthetic": True, "notes": "Approximate magnitudes only; replace with official estimates"},
    ])


# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="01_raw_sources/mock_synthetic")
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    out = Path(args.out)
    (out / "_truth").mkdir(parents=True, exist_ok=True)

    daily = simulate_daily_weather(rng)
    wx_weekly = weekly_from_daily(daily)
    dengue_truth = simulate_dengue(rng, wx_weekly)

    dengue_raw, dlog = dirty_dengue(rng, dengue_truth)
    weather_raw, wlog = dirty_weather(rng, daily)

    dengue_raw.to_csv(out / "dengue_weekly_raw.csv", index=False)
    weather_raw.to_csv(out / "weather_daily_raw.csv", index=False)
    population_table().to_csv(out / "population_district_raw.csv", index=False)
    districts_table().to_csv(out / "districts.csv", index=False)
    aliases_table().to_csv(out / "district_aliases.csv", index=False)
    provenance_register().to_csv(out / "data_sources.csv", index=False)

    dengue_truth.to_csv(out / "_truth" / "dengue_weekly_truth.csv", index=False)
    daily.to_csv(out / "_truth" / "weather_daily_truth.csv", index=False)
    with open(out / "_truth" / "injected_issues.json", "w") as f:
        json.dump({"seed": args.seed, "dengue": dlog, "weather": wlog}, f, indent=2)

    print(f"Wrote mock data to {out.resolve()}")
    print(f"  dengue_weekly_raw.csv      {len(dengue_raw):>7,} rows")
    print(f"  weather_daily_raw.csv      {len(weather_raw):>7,} rows")
    tot = dengue_truth.groupby("iso_year")["reported_cases"].sum()
    print("  Annual cases (10 districts, truth):", tot.to_dict())


if __name__ == "__main__":
    main()
