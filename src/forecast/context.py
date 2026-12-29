"""Context for a custom forecast (roadmap Stage 9), computed only from figures in the database.

* Age / sex / hospital breakdowns APPORTION forecast cases with the shares observed in official
  context files (latest `SHARE_YEARS` years). They are not models of age, sex or hospital and are
  shown only when such files were loaded (src/ingest/context_csv.py).
* Expected hospital demand converts forecast cases with planning ratios. Each ratio comes from the
  database (an official file, or an admission rate derived from hospital admissions / reported
  cases) or is typed by the user, and its origin is reported with the result.

Steady-state bed occupancy: beds ~= weekly admissions x mean length of stay / 7.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.ingest.context_csv import PARAMETERS

SHARE_YEARS = 3


def availability(conn: sqlite3.Connection) -> dict[str, int]:
    """Row counts of the optional context tables (0 = not available)."""
    out = {}
    for k, sql in {"age_group": "SELECT COUNT(*) FROM case_breakdown WHERE dimension='age_group'",
                   "sex": "SELECT COUNT(*) FROM case_breakdown WHERE dimension='sex'",
                   "hospital": "SELECT COUNT(*) FROM hospital_admissions",
                   "assumptions": "SELECT COUNT(*) FROM demand_assumptions",
                   "sentinel": "SELECT COUNT(*) FROM hospital_weekly"}.items():
        try:
            out[k] = conn.execute(sql).fetchone()[0]
        except sqlite3.OperationalError:                       # tables not created yet
            out[k] = 0
    return out


def _latest(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    top = df.groupby(by).year.transform("max")
    return df[df.year > top - SHARE_YEARS]


def breakdown_shares(conn: sqlite3.Connection, dimension: str, units: list[str]) -> pd.DataFrame:
    """Share of cases per category for each unit; units without their own figures use national ones.
    Columns: district_code, category, share, basis, years."""
    b = pd.read_sql("SELECT district_code, year, category, cases FROM case_breakdown WHERE dimension=?",
                    conn, params=(dimension,))
    if b.empty:
        return pd.DataFrame(columns=["district_code", "category", "share", "basis", "years"])
    b["key"] = b.district_code.fillna("LK")
    b = _latest(b, ["key"])
    tot = b.groupby(["key", "category"], as_index=False).cases.sum()
    tot["share"] = tot.cases / tot.groupby("key").cases.transform("sum")
    yrs = b.groupby("key").year.agg(lambda y: f"{y.min()}–{y.max()}" if y.min() != y.max() else str(y.min()))
    rows = []
    for u in units:
        k = u if u in set(tot.key) else ("LK" if "LK" in set(tot.key) else None)
        if k is None:
            continue
        t = tot[tot.key == k]
        rows.append(t.assign(district_code=u, basis="unit" if k == u else "national", years=yrs[k])
                    [["district_code", "category", "share", "basis", "years"]])
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(
        columns=["district_code", "category", "share", "basis", "years"])


def hospital_shares(conn: sqlite3.Connection, units: list[str]) -> pd.DataFrame:
    """Each hospital's share of its unit's dengue admissions (latest years)."""
    h = pd.read_sql("""SELECT h.district_code, h.hospital_id, h.hospital_name, h.hospital_type, a.year, a.admissions
                       FROM hospital_admissions a JOIN hospitals h USING (hospital_id)""", conn)
    h = h[h.district_code.isin(units)]
    if h.empty:
        return pd.DataFrame(columns=["district_code", "hospital_id", "hospital_name", "hospital_type", "share", "years"])
    h = _latest(h, ["district_code"])
    t = h.groupby(["district_code", "hospital_id", "hospital_name"], as_index=False, dropna=False).agg(
        hospital_type=("hospital_type", "first"), admissions=("admissions", "sum"),
        y0=("year", "min"), y1=("year", "max"))
    t["share"] = t.admissions / t.groupby("district_code").admissions.transform("sum")
    t["years"] = [f"{a}–{b}" if a != b else str(a) for a, b in zip(t.y0, t.y1)]
    return t[["district_code", "hospital_id", "hospital_name", "hospital_type", "share", "years"]]


def apportion(pred: pd.DataFrame, shares: pd.DataFrame, cat: str) -> pd.DataFrame:
    """Forecast (and interval) x share per category. Weekly rows."""
    if shares.empty:
        return pd.DataFrame()
    m = pred[["district_code", "district_name", "target_week", "kind", "y_pred", "y_lower", "y_upper"]].merge(
        shares, on="district_code")
    for c in ("y_pred", "y_lower", "y_upper"):
        m[c] = m[c] * m.share
    return m.rename(columns={cat: "category"}) if cat != "category" else m


def derived_admission_rate(conn: sqlite3.Connection, units: list[str]) -> dict[str, tuple[float, str]]:
    """Admissions / reported cases per unit for years where the hospital file covers the unit.
    Only a lower bound of the true rate when not every hospital in the unit is listed."""
    h = pd.read_sql("""SELECT h.district_code, a.year, SUM(a.admissions) AS adm FROM hospital_admissions a
                       JOIN hospitals h USING (hospital_id) GROUP BY 1, 2""", conn)
    if h.empty:
        return {}
    c = pd.read_sql("""SELECT district_code, CAST(substr(week_start, 1, 4) AS INTEGER) AS year,
                              SUM(reported_cases) AS cases FROM v_dengue_current GROUP BY 1, 2""", conn)
    m = h.merge(c, on=["district_code", "year"])
    m = _latest(m[m.district_code.isin(units) & (m.cases > 0)], ["district_code"])
    out = {}
    for u, g in m.groupby("district_code"):
        r = g.adm.sum() / g.cases.sum()
        if 0 < r <= 1.5:
            out[u] = (float(min(r, 1.0)), f"hospital admissions / reported cases {g.year.min()}–{g.year.max()} "
                                          "(listed hospitals only)")
    return out


@dataclass
class Ratios:
    """Planning ratios per unit: {parameter: {unit: (value, origin)}}."""
    values: dict[str, dict[str, tuple[float, str]]] = field(default_factory=dict)

    def get(self, p: str, u: str):
        return self.values.get(p, {}).get(u)


def stored_ratios(conn: sqlite3.Connection, units: list[str]) -> Ratios:
    """Ratios from the database: unit row > national row > rate derived from hospital admissions."""
    a = pd.read_sql("SELECT parameter, district_code, value, source FROM demand_assumptions", conn)
    der = derived_admission_rate(conn, units)
    r = Ratios()
    for p in PARAMETERS:
        r.values[p] = {}
        for u in units:
            own = a[(a.parameter == p) & (a.district_code == u)]
            nat = a[(a.parameter == p) & a.district_code.isna()]
            if len(own):
                r.values[p][u] = (float(own.value.iloc[0]), own.source.iloc[0])
            elif p == "admission_rate" and u in der:
                r.values[p][u] = der[u]
            elif len(nat):
                r.values[p][u] = (float(nat.value.iloc[0]), nat.source.iloc[0] + " (national)")
    return r


def with_user_values(r: Ratios, user: dict[str, float | None], units: list[str]) -> Ratios:
    """User-typed values fill parameters with no stored value (they never overwrite stored ones)."""
    out = Ratios({p: dict(v) for p, v in r.values.items()})
    for p, v in user.items():
        if v is None:
            continue
        for u in units:
            out.values.setdefault(p, {})
            if u not in out.values[p]:
                out.values[p][u] = (float(v), "user planning assumption (entered in the dashboard)")
    return out


def hospital_demand(pred: pd.DataFrame, r: Ratios) -> tuple[pd.DataFrame, list[str]]:
    """Weekly expected admissions, occupied beds, HDU beds and tests per unit (point and interval).
    Returns (table, list of missing parameters)."""
    rows, missing = [], set()
    for x in pred.itertuples():
        u = x.district_code
        adm = r.get("admission_rate", u)
        los = r.get("mean_length_of_stay_days", u)
        hdu = r.get("hdu_share_of_admissions", u)
        fbc = r.get("fbc_tests_per_admission", u)
        ns1 = r.get("ns1_tests_per_case", u)
        for p, v in [("admission_rate", adm), ("mean_length_of_stay_days", los), ("hdu_share_of_admissions", hdu),
                     ("fbc_tests_per_admission", fbc), ("ns1_tests_per_case", ns1)]:
            if v is None:
                missing.add(p)
        d = {"district_code": u, "district_name": x.district_name, "target_week": x.target_week, "kind": x.kind,
             "forecast_cases": x.y_pred}
        for tag, cases in (("", x.y_pred), ("_low", x.y_lower), ("_high", x.y_upper)):
            a = cases * adm[0] if adm and pd.notna(cases) else np.nan
            beds = a * los[0] / 7 if los and pd.notna(a) else np.nan
            d["admissions" + tag] = a
            d["occupied_beds" + tag] = beds
            d["hdu_beds" + tag] = beds * hdu[0] if hdu and pd.notna(beds) else np.nan
            d["fbc_tests" + tag] = a * fbc[0] if fbc and pd.notna(a) else np.nan
            d["ns1_tests" + tag] = cases * ns1[0] if ns1 and pd.notna(cases) else np.nan
        rows.append(d)
    return pd.DataFrame(rows), sorted(missing)


def ratio_table(r: Ratios, names: dict[str, str]) -> pd.DataFrame:
    rows = [{"parameter": p, "meaning": PARAMETERS[p][0], "unit": names.get(u, u), "value": v, "origin": o}
            for p, per in r.values.items() for u, (v, o) in per.items()]
    return pd.DataFrame(rows, columns=["parameter", "meaning", "unit", "value", "origin"])


# ----------------------------------------------------------------------------- sentinel hospitals (NDCU Table 3)
SENTINEL_WEEKS = 26


def sentinel_history(conn: sqlite3.Connection, units: list[str]) -> pd.DataFrame:
    q = ",".join("?" * len(units))
    return pd.read_sql(f"""SELECT h.hospital_id, h.hospital_name, h.hospital_type, h.district_code, h.week_start,
                                  h.avg_midnight_total, c.reported_cases AS unit_cases
                           FROM v_hospital_weekly h
                           LEFT JOIN v_dengue_current c ON c.district_code = h.district_code AND c.week_start = h.week_start
                           WHERE h.district_code IN ({q}) ORDER BY h.hospital_id, h.week_start""", conn, params=tuple(units))


def sentinel_ratios(hist: pd.DataFrame, weeks: int = SENTINEL_WEEKS) -> pd.DataFrame:
    """Dengue patients in the hospital's beds (average midnight total) per reported case in its unit
    that week, over the hospital's listed weeks among the last `weeks` weeks of data."""
    if hist.empty:
        return pd.DataFrame(columns=["hospital_id", "hospital_name", "hospital_type", "district_code", "ratio",
                                     "weeks_listed", "latest_week", "latest_total"])
    last = hist.week_start.max()
    start = (pd.Timestamp(last) - pd.Timedelta(weeks=weeks - 1)).strftime("%Y-%m-%d")
    h = hist[(hist.week_start >= start) & (hist.unit_cases > 0)]
    g = h.groupby(["hospital_id", "hospital_name", "hospital_type", "district_code"], as_index=False).agg(
        beds=("avg_midnight_total", "sum"), cases=("unit_cases", "sum"), weeks_listed=("week_start", "nunique"))
    g["ratio"] = g.beds / g.cases
    lat = hist.sort_values("week_start").groupby("hospital_id").tail(1)[["hospital_id", "week_start", "avg_midnight_total"]]
    g = g.merge(lat.rename(columns={"week_start": "latest_week", "avg_midnight_total": "latest_total"}), on="hospital_id")
    return g.drop(columns=["beds", "cases"])


def sentinel_forecast(pred: pd.DataFrame, ratios: pd.DataFrame) -> pd.DataFrame:
    """Expected average midnight total per hospital and week = unit forecast x hospital ratio."""
    if ratios.empty:
        return pd.DataFrame()
    m = pred[["district_code", "district_name", "target_week", "kind", "y_pred", "y_lower", "y_upper"]].merge(
        ratios[["hospital_id", "hospital_name", "hospital_type", "district_code", "ratio"]], on="district_code")
    for c in ("y_pred", "y_lower", "y_upper"):
        m["beds" + {"y_pred": "", "y_lower": "_low", "y_upper": "_high"}[c]] = m[c] * m.ratio
    return m.drop(columns=["y_pred", "y_lower", "y_upper"])
