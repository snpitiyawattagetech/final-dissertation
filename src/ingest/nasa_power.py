"""Download daily NASA POWER weather for the 26 reporting units, in the same layout as
01_raw_sources/weather/weather_daily_nasa_power_2011_2025.csv (same grid point per unit).

NASA POWER (https://power.larc.nasa.gov/) is free and open; citation requested. Only the
coordinates are sent. Recent days can be missing (-999) because of the data latency; those are
dropped here and the week-alignment rule (>= 5 valid days) handles incomplete weeks.

    python -m src.ingest.nasa_power --start 2025-12-28 --end 2026-12-26 \
        --out 01_raw_sources/weather/weather_daily_nasa_power_2026.csv
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

from src.config import PROJECT_ROOT, load_config

API = "https://power.larc.nasa.gov/api/temporal/daily/point"
PARAMS = {"PRECTOTCORR": "rainfall_mm", "T2M": "mean_temperature_c", "T2M_MAX": "max_temperature_c",
          "T2M_MIN": "min_temperature_c", "RH2M": "relative_humidity_pct"}
COLS = ["date", "geographical_reporting_unit", "latitude", "longitude", "rainfall_mm", "mean_temperature_c",
        "max_temperature_c", "min_temperature_c", "relative_humidity_pct", "year", "epi_week"]


def unit_points(cfg: dict | None = None) -> pd.DataFrame:
    """One (name, lat, lon) per unit, taken from the existing weather file so the grid points match."""
    cfg = cfg or load_config("real")
    w = pd.read_csv(cfg["data"]["weather_csv"], usecols=["geographical_reporting_unit", "latitude", "longitude"])
    return w.drop_duplicates("geographical_reporting_unit").reset_index(drop=True)


def fetch_point(lat: float, lon: float, start: date, end: date, retries: int = 3) -> pd.DataFrame:
    q = urllib.parse.urlencode({"parameters": ",".join(PARAMS), "community": "AG", "latitude": lat, "longitude": lon,
                                "start": start.strftime("%Y%m%d"), "end": end.strftime("%Y%m%d"), "format": "JSON"})
    for i in range(retries):
        try:
            req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "dengue-forecast-research/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                data = json.load(r)["properties"]["parameter"]
            break
        except Exception:                                    # noqa: BLE001 - retry transient errors
            if i == retries - 1:
                raise
            time.sleep(5 * (i + 1))
    df = pd.DataFrame({PARAMS[k]: pd.Series(v) for k, v in data.items()})
    df.index = pd.to_datetime(df.index, format="%Y%m%d")
    df = df.where(df > -900)                                 # -999 = missing
    return df.dropna(how="all").rename_axis("date").reset_index()


def fetch_all(start: date, end: date, cfg: dict | None = None, log=print) -> pd.DataFrame:
    from src.db.init_db import build_epi_weeks
    cfg = cfg or load_config("real")
    out = []
    for p in unit_points(cfg).itertuples():
        d = fetch_point(p.latitude, p.longitude, start, end)
        out.append(d.assign(geographical_reporting_unit=p.geographical_reporting_unit, latitude=p.latitude,
                            longitude=p.longitude))
        log(f"  {p.geographical_reporting_unit}: {len(d)} days")
    df = pd.concat(out, ignore_index=True)
    weeks = pd.DataFrame(build_epi_weeks(date.fromisoformat(cfg["data"]["calendar_start"]),
                                         date.fromisoformat(cfg["data"]["calendar_end"]), cfg["data"]["calendar"]))
    weeks = weeks.iloc[:, :4].set_axis(["week_start", "week_end", "year", "epi_week"], axis=1)
    weeks["week_start"] = pd.to_datetime(weeks.week_start)
    df = pd.merge_asof(df.sort_values("date"), weeks[["week_start", "year", "epi_week"]], left_on="date",
                       right_on="week_start").drop(columns="week_start")
    df["date"] = df.date.dt.strftime("%Y-%m-%d")
    for c in PARAMS.values():
        df[c] = df[c].round(2)
    return df[COLS].sort_values(["geographical_reporting_unit", "date"]).reset_index(drop=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--out", default=str(PROJECT_ROOT / "01_raw_sources/weather/weather_daily_nasa_power_2026.csv"))
    a = ap.parse_args()
    df = fetch_all(date.fromisoformat(a.start), date.fromisoformat(a.end))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.out, index=False)
    print(f"wrote {len(df):,} rows, {df.date.min()} → {df.date.max()}, to {a.out}")


if __name__ == "__main__":
    main()
