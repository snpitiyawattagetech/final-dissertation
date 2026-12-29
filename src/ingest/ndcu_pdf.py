"""Extract Table 1 ("Reported dengue cases in week N and week N-1") from an NDCU
*Weekly Dengue Update* PDF.

Table 1 layout (one row per district / RDHS):
    District | <prev year> wk A | <prev year> wk B | <year> wk A | <year> wk B | cum <prev year> | cum <year>
e.g. Colombo  300  260  579  604  11703  26834     (report 2026 W48: A=47, B=48)

Values: digits, optionally followed by '*' (week total may change after duplicate
removal), or 'Nil' (no cases reported).

Method: locate the table by the "District/" heading on page 1, crop to it, read
its text lines and parse each with a regular expression. Text-line parsing is
used rather than table detection because cell borders split some rows.
Every extraction is validated (see `Extraction.checks`) before it can be saved.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd
import pdfplumber

TOKEN = r"(?:\d[\d,]*\*?|[Nn][Ii][Ll]{0,2}|-)"          # 'Ni' / 'Nill' typos occur in 2026 reports
ROW_RE = re.compile(rf"^\s*([A-Za-z][A-Za-z .'\-/()]*?)\s*\*?\s+((?:{TOKEN}\s+){{5}}{TOKEN})\s*$")
# "Week 48 (23rd – 29th November 2026)", "Week 49 (30th November – 06th December 2026)",
# "Week 1 (29th December 2025 – 04th January 2026)": the start month / year are printed only when they differ.
_ORD = r"(?:st|nd|rd|th)?"
HEADER_RE = re.compile(
    rf"Week\s+(?P<week>\d{{1,2}})\s*\(\s*(?P<d1>\d{{1,2}})\s*{_ORD}\s*(?P<m1>[A-Za-z]{{3,}})?\s*(?P<y1>\d{{4}})?\s*"
    rf"[–—\-]\s*(?P<d2>\d{{1,2}})\s*{_ORD}\s+(?P<m2>[A-Za-z]{{3,}})\s*,?\s+(?P<y2>\d{{4}})\s*\)")
YEAR_RE = re.compile(r"Year:\s*(\d{4})")
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july",
                                       "august", "september", "october", "november", "december"], 1)}
VALUE_COLS = ["prev_wk_a", "prev_wk_b", "cur_wk_a", "cur_wk_b", "cum_prev", "cum_cur"]


@dataclass
class Check:
    name: str
    ok: bool
    severity: str          # 'error' blocks saving, 'warning' is reported only
    detail: str = ""


@dataclass
class Extraction:
    filename: str
    report_year: int | None = None
    report_week: int | None = None
    period_text: str = ""
    years: tuple[int, int] | None = None          # (previous year, current year)
    weeks: tuple[int, int] | None = None          # (week A, week B)
    rows: pd.DataFrame = field(default_factory=pd.DataFrame)   # raw strings per district
    total: dict | None = None
    checks: list[Check] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks if c.severity == "error")

    @property
    def report_week_start(self) -> str | None:
        if self.report_year and self.report_week:
            return date.fromisocalendar(self.report_year, self.report_week, 1).isoformat()
        return None


def parse_value(raw: str | None) -> tuple[int | None, str | None]:
    """'345*' -> (345, 'asterisk'), 'Nil' -> (0, 'nil'), '-' -> (None, 'dash')."""
    if raw is None:
        return None, "missing"
    s = raw.strip()
    if s.lower() in ("nil", "ni", "nill"):
        return 0, "nil"
    if s == "-":
        return None, "dash"
    star = s.endswith("*")
    s = s.rstrip("*").replace(",", "")
    if not s.isdigit():
        return None, "invalid"
    return int(s), ("asterisk" if star else None)


def _table_text(page) -> str:
    words = page.extract_words()
    anchor = next((w for w in words if w["text"].lower().startswith("district/")), None)
    if anchor is None:
        return page.extract_text() or ""
    totals = [w for w in words if w["text"].lower().startswith("total") and w["x0"] >= anchor["x0"] - 5
              and w["top"] > anchor["top"]]
    bottom = (totals[0]["bottom"] + 4) if totals else page.height
    crop = page.crop((max(anchor["x0"] - 6, 0), max(anchor["top"] - 30, 0), page.width, min(bottom, page.height)))
    return crop.extract_text() or ""


def _month(name: str) -> int:
    """Month number from a full or abbreviated English month name ('December', 'Dec', 'Sept')."""
    return next(i for full, i in MONTHS.items() if full.startswith(name.lower()[:3]))


def parse_header(text: str) -> dict | None:
    """Report week, year and printed start/end dates from the report header (None if not found).

    The year is the ISO year of the week: the printed 'Year: YYYY' if present, else the year of the end date
    (a week-53 report can end in January of the following year)."""
    m = HEADER_RE.search(text)
    if not m:
        return None
    try:
        m2 = _month(m["m2"])
        m1 = _month(m["m1"]) if m["m1"] else m2
        y2 = int(m["y2"])
        y1 = int(m["y1"]) if m["y1"] else (y2 - 1 if m1 > m2 else y2)
        start, end = date(y1, m1, int(m["d1"])), date(y2, m2, int(m["d2"]))
    except (StopIteration, TypeError, ValueError):
        return None
    y = YEAR_RE.search(text)
    year = int(y.group(1)) if y else (start + timedelta(days=3)).year     # Thursday decides the ISO year
    return {"week": int(m["week"]), "year": year, "start": start, "end": end, "text": m.group(0)}


def extract(pdf: bytes | str, filename: str | None = None) -> Extraction:
    data = pdf if isinstance(pdf, bytes) else open(pdf, "rb").read()
    ex = Extraction(filename=filename or (pdf if isinstance(pdf, str) else "upload.pdf"))
    try:
        doc = pdfplumber.open(io.BytesIO(data))
    except Exception as e:                                       # not a PDF / corrupted
        ex.checks.append(Check("PDF can be opened", False, "error", str(e)))
        return ex
    page = doc.pages[0]
    full = page.extract_text() or ""

    # ---- report header
    h = parse_header(full)
    if h:
        ex.report_week, ex.report_year, ex.period_text = h["week"], h["year"], h["text"]
    elif (y := YEAR_RE.search(full)):
        ex.report_year = int(y.group(1))
    ex.checks.append(Check("Report year and week found in header", bool(ex.report_year and ex.report_week), "error",
                           ex.period_text or "header 'Week N (dd [Month] – dd Month YYYY)' not found"))
    if not (ex.report_year and ex.report_week):
        return ex

    # ---- ISO week convention check: printed dates should be the ISO Monday..Sunday
    try:
        iso_start = date.fromisocalendar(ex.report_year, ex.report_week, 1)
        ok = (h["start"], h["end"]) == (iso_start, iso_start + timedelta(days=6))
        ex.checks.append(Check("Report week matches ISO 8601 week (Mon–Sun)", ok, "warning",
                               f"printed {h['start']} – {h['end']}, ISO {iso_start} – {iso_start + timedelta(days=6)}"))
    except Exception as e:
        ex.checks.append(Check("Report week matches ISO 8601 week (Mon–Sun)", False, "warning", str(e)))

    # ---- table
    text = _table_text(page)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    # Year labels are "2025 2026", or "2024/2025 2025/2026" in week-1 reports (week 52 of the earlier
    # year next to week 1 of the later one): then the year of each pair is its later year.
    yrs = next(([int(m.group(2) or m.group(1)) for m in re.finditer(r"\b(20\d\d)(?:/(20\d\d))?\b", ln)]
                for ln in lines if ln.lower().startswith("district") and len(re.findall(r"\b20\d\d\b", ln)) >= 2),
               None)
    wks = next((list(map(int, ln.replace("*", "").split())) for ln in lines
                if re.fullmatch(r"(\d{1,2}\*{0,2}\s+){3}\d{1,2}\*{0,2}", ln)), None)
    ex.years = (yrs[0], yrs[1]) if yrs else (ex.report_year - 1, ex.report_year)
    ex.weeks = (wks[2], wks[3]) if wks else ((ex.report_week - 1) or 52, ex.report_week)
    ex.checks.append(Check("Table column years/weeks found", bool(yrs and wks), "warning",
                           f"years {ex.years}, weeks {ex.weeks}"))
    ex.checks.append(Check("Table's latest week equals report week", ex.weeks[1] == ex.report_week, "error",
                           f"table week {ex.weeks[1]} vs report week {ex.report_week}"))

    rows = []
    for ln in lines:
        mm = ROW_RE.match(ln)
        if not mm:
            continue
        name = mm.group(1).strip().rstrip("*").strip()
        vals = mm.group(2).split()
        if name.lower().startswith("total"):
            ex.total = dict(zip(VALUE_COLS, vals))
        else:
            rows.append({"raw_name": name, **dict(zip(VALUE_COLS, vals))})
    ex.rows = pd.DataFrame(rows, columns=["raw_name"] + VALUE_COLS)
    ex.checks.append(Check("District rows found", len(ex.rows) >= 20, "error", f"{len(ex.rows)} rows (expected 26)"))
    ex.checks.append(Check("Total row found", ex.total is not None, "warning", "" if ex.total else "no 'Total' row"))

    # ---- totals cross-check (sum of districts == printed total)
    if ex.total is not None and len(ex.rows):
        bad = []
        for c in VALUE_COLS:
            s = sum((parse_value(v)[0] or 0) for v in ex.rows[c])
            t = parse_value(ex.total[c])[0]
            if t is not None and s != t:
                bad.append(f"{c}: sum {s} ≠ total {t}")
        ex.checks.append(Check("District values add up to the printed totals", not bad, "warning",
                               "; ".join(bad) or "all 6 columns match"))
    # ---- plausibility: cumulative >= the latest week's value
    if len(ex.rows):
        bad = [r.raw_name for r in ex.rows.itertuples()
               if (parse_value(r.cum_cur)[0] or 0) < (parse_value(r.cur_wk_b)[0] or 0)]
        ex.checks.append(Check("Cumulative totals ≥ weekly values", not bad, "warning", ", ".join(bad) or "ok"))
    return ex


def column_periods(ex: Extraction) -> dict[str, tuple[int, int]]:
    """Map each weekly column to its (ISO year, ISO week). Week A may belong to the
    previous year when the report is for week 1 (A = 52/53, B = 1)."""
    (py, cy), (wa, wb) = ex.years, ex.weeks
    shift = 1 if wa > wb else 0
    return {"prev_wk_a": (py - shift, wa), "prev_wk_b": (py, wb),
            "cur_wk_a": (cy - shift, wa), "cur_wk_b": (cy, wb)}


def to_weekly(ex: Extraction, aliases: dict[str, str]) -> tuple[pd.DataFrame, list[dict]]:
    """Long table: one row per (reporting unit, ISO week) with raw text and parsed value.
    The 26 RDHS rows map one-to-one to the reporting units (Kalmunai RDHS is its own unit).
    Returns (rows, notes) where notes describe mappings for the QA log."""
    notes, recs = [], []
    periods = column_periods(ex)
    for r in ex.rows.itertuples():
        norm = r.raw_name.strip().lower()
        code = aliases.get(norm)
        if code is None:
            notes.append({"issue_type": "UNKNOWN_NAME", "action": "EXCLUDED", "raw": r.raw_name,
                          "detail": "Add to 03_database/reference/district_aliases.csv if legitimate"})
            continue
        for col, (yy, ww) in periods.items():
            raw = getattr(r, col)
            val, flag = parse_value(raw)
            recs.append({"district_code": code, "raw_name": r.raw_name, "iso_year": yy, "iso_week": ww,
                         "raw_value": raw, "cases": val, "flag": flag})
            if flag == "nil":
                notes.append({"issue_type": "OTHER", "action": "MAPPED", "raw": f"{r.raw_name} {yy}-W{ww}: Nil",
                              "detail": "'Nil' interpreted as 0 reported cases"})
            elif flag in ("dash", "invalid"):
                notes.append({"issue_type": "INVALID_VALUE", "action": "SET_NULL", "raw": f"{r.raw_name} {yy}-W{ww}: {raw}"})
    df = pd.DataFrame(recs)
    if df.empty:
        return df, notes
    agg = (df.groupby(["district_code", "iso_year", "iso_week"])
             .agg(raw_name=("raw_name", " + ".join), raw_value=("raw_value", "+".join),
                  cases=("cases", lambda s: None if s.isna().any() else int(s.sum())),
                  flag=("flag", lambda s: ",".join(sorted({f for f in s if isinstance(f, str)}))))
             .reset_index())
    agg["week_start"] = [date.fromisocalendar(int(y), int(w), 1).isoformat() for y, w in zip(agg.iso_year, agg.iso_week)]
    return agg, notes


def cumulative(ex: Extraction, aliases: dict[str, str]) -> pd.DataFrame:
    recs = []
    for r in ex.rows.itertuples():
        norm = r.raw_name.strip().lower()
        code = aliases.get(norm)
        if code:
            for col, yy in (("cum_prev", ex.years[0]), ("cum_cur", ex.years[1])):
                recs.append({"district_code": code, "year": yy, "value": parse_value(getattr(r, col))[0]})
    df = pd.DataFrame(recs)
    return df.groupby(["district_code", "year"], as_index=False).value.sum(min_count=1) if len(df) else df


# ----------------------------------------------------------------------------- Table 3: sentinel hospitals
HOSP_ENTRY = re.compile(r"((?:[A-Z]{2,5}\s*[–\-]\s*)?[A-Z][A-Za-z.'’()/&]*(?:\s+[A-Z][A-Za-z.'’()/&]*)*?)"
                        r"\s+(\d+|Nil|-)\s+(\d+|Nil|-)(?=\s|$)")


def hospital_key(name: str) -> str:
    """'TH – Colombo South' / 'TH-Colombo South' / 'TH - Colombo South' -> 'th colombo south'."""
    return re.sub(r"\s+", " ", re.sub(r"[–\-]", " ", name)).strip().lower()


def sentinel_hospitals(pdf: bytes | str) -> pd.DataFrame:
    """Table 3 'Sentinel hospitals with high average midnight totals': one row per hospital with the
    two weekly values as printed (columns week_a, week_b = the table's two weeks)."""
    with pdfplumber.open(io.BytesIO(pdf) if isinstance(pdf, bytes) else pdf) as doc:
        text = "\n".join((pg.extract_text() or "") for pg in doc.pages[:2])
    i = text.find("Table 3:")
    if i < 0:
        return pd.DataFrame(columns=["raw_name", "week_a", "week_b"])
    j = text.find("Table 4", i)
    seg = text[i: j if j > i else i + 4000]
    rows = []
    for m in HOSP_ENTRY.finditer(seg):
        name = re.sub(r"\s+", " ", m.group(1)).strip()
        if re.match(r"^(?:[A-Z]{2,5}\s*[–\-]\s*\S|[A-Z]{3,6}$)", name):
            rows.append((name, m.group(2), m.group(3)))
    return pd.DataFrame(rows, columns=["raw_name", "week_a", "week_b"]).drop_duplicates("raw_name")
