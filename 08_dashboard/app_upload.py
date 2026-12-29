"""Upload page: add NDCU Weekly Dengue Update PDFs, check them, save them, run the pipeline.

Uploads always go to the REAL dataset (03_database/dengue_real.db); the mock database is never touched. Weeks the
primary CSV covers are cross-checked; later weeks extend the data (config real_data.ndcu_role = extend).
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from src.config import load_config
from src.db.connection import get_connection
from src.ingest import ndcu_pdf
from src.ingest.store import already_loaded, ensure_real_db, save_report
from src.pipeline.real import find_local_pdfs, readiness, run_real_pipeline


@st.cache_data(show_spinner="Reading PDF…")
def _extract(data: bytes, name: str) -> ndcu_pdf.Extraction:
    return ndcu_pdf.extract(data, name)


def _rq(sql: str, params: tuple = ()) -> pd.DataFrame:
    """Fresh (uncached) read from the real DB: it changes while the page is open."""
    with sqlite3.connect(load_config("real")["data"]["db_path"]) as c:
        return pd.read_sql(sql, c, params=params)


def _numeric_table(ex: ndcu_pdf.Extraction) -> pd.DataFrame:
    (py, cy), (wa, wb) = ex.years, ex.weeks
    t = ex.rows.copy()
    t.columns = ["District / RDHS", f"{py} W{wa}", f"{py} W{wb}", f"{cy} W{wa}", f"{cy} W{wb}",
                 f"{py} cumulative", f"{cy} cumulative"]
    return t


def collected_data_summary() -> None:
    cfg = load_config("real")
    if not cfg["data"]["db_path"].exists():
        st.info("No real data collected yet.")
        return
    with get_connection(cfg["data"]["db_path"]) as conn:
        r = readiness(conn, cfg)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Dengue sources loaded", r.n_reports)
    c2.metric("Weeks with data", r.n_weeks)
    c3.metric("Period covered", "—" if not r.first_week else f"{r.first_week} → {r.last_week}")
    c4.metric("Reporting units", r.n_districts)
    st.progress(min(r.span_weeks / r.needed_weeks, 1.0),
                text=f"History for model training: {r.span_weeks} of {r.needed_weeks} weeks needed")
    (st.success if r.ready else st.info)(r.message)
    if r.n_weeks == 0:
        return

    cur = _rq("""SELECT d.district_name AS unit, v.week_start, v.epi_year, v.epi_week, v.reported_cases
                 FROM v_dengue_current v JOIN districts d USING (district_code)""")
    cur["week"] = cur.epi_year.astype(str) + "-W" + cur.epi_week.astype(str).str.zfill(2)
    st.markdown("**Reported cases by reporting unit — latest 8 weeks of the primary dataset**")
    pv = cur.pivot_table(index="unit", columns="week", values="reported_cases", aggfunc="first")
    pv = pv[sorted(pv.columns)[-8:]]
    pv.loc[f"Total ({len(pv)} units)"] = pv.sum()
    st.dataframe(pv.astype("Int64"), width="stretch")

    tot = cur.groupby("week_start", as_index=False).reported_cases.sum()
    fig = px.bar(tot, x="week_start", y="reported_cases", labels={"week_start": "Week starting",
                 "reported_cases": "Reported cases (all units)"}, title="Weekly reported cases in the database")
    fig.update_layout(height=320, margin=dict(t=40))
    st.plotly_chart(fig, width="stretch")

    xc = _rq("SELECT district_name AS unit, week_start, ndcu_week, ndcu_cases, primary_cases, difference "
             "FROM v_ndcu_crosscheck ORDER BY week_start DESC, unit")
    if len(xc):
        st.markdown("**NDCU reports vs the primary dataset** (weeks covered by the CSV)")
        st.dataframe(xc, hide_index=True, width="stretch", height=260)
    with st.expander("Loaded sources (provenance register)"):
        st.dataframe(_rq("""SELECT source_id, title, access_date, coverage, file_sha256, limitations
                            FROM data_sources WHERE dataset='dengue' ORDER BY source_id"""),
                     hide_index=True, width="stretch")
    with st.expander("Data-quality log"):
        st.dataframe(_rq("SELECT * FROM v_qa_summary"), hide_index=True, width="stretch")
        st.dataframe(_rq("""SELECT issue_type, action, raw_value, detail FROM qa_issues
                            WHERE issue_type IN ('REVISED_RECORD','TOTAL_MISMATCH','UNKNOWN_NAME','NAME_VARIANT','CROSSCHECK_DIFF')
                            ORDER BY issue_id DESC LIMIT 200"""), hide_index=True, width="stretch")


def upload_page() -> None:
    cfg = load_config("real")
    db = ensure_real_db(cfg)
    st.header("📄 Upload NDCU weekly dengue reports")
    st.markdown(
        "Upload one or more **Weekly Dengue Update** PDFs from the National Dengue Control Unit "
        "([dengue.health.gov.lk/weekly-report](https://www.dengue.health.gov.lk/weekly-report/)). "
        "Table 1 (cases by RDHS) is read from each report and checked. Valid reports are saved to the **real** "
        "database: each ISO week is matched to the overlapping Saturday–Friday week. For weeks the primary RDHS CSV "
        "covers (to 2025-12-13), NDCU values are only **compared** with it. For later weeks they **become the data** "
        "used for forecasting (newest report revision wins), so uploading the next week's report moves the custom "
        "forecast forward. The sentinel-hospital table (Table 3) is read as well. Uploads never touch the mock data.")

    files = st.file_uploader("Weekly Dengue Update PDF(s)", type=["pdf"], accept_multiple_files=True)
    with get_connection(db) as conn:
        local = [p for p in find_local_pdfs()
                 if not already_loaded(conn, hashlib.sha256(Path(p).read_bytes()).hexdigest())]
    use_local = False
    if local:
        use_local = st.checkbox(f"Also import {len(local)} new PDF(s) found in 01_raw_sources/dengue/: "
                                + ", ".join(p.name for p in local), value=not files)

    candidates = [(f.name, f.getvalue()) for f in (files or [])]
    if use_local:
        candidates += [(p.name, p.read_bytes()) for p in local]

    exs = []
    for name, data in candidates:
        ex = _extract(data, name)
        with get_connection(db) as conn:
            dup = already_loaded(conn, hashlib.sha256(data).hexdigest())
        exs.append((ex, data, dup))
        icon = "♻️" if dup else ("✅" if ex.ok else "❌")
        title = f"{icon} {name} — " + (ex.period_text or "header not recognised")
        with st.expander(title, expanded=not dup):
            if dup:
                st.info(f"Already in the database as `{dup}`; it will be skipped.")
            checks = pd.DataFrame([{"": "✅" if c.ok else ("❌" if c.severity == "error" else "⚠️"),
                                    "check": c.name, "detail": c.detail, "severity": c.severity} for c in ex.checks])
            st.dataframe(checks, hide_index=True, width="stretch")
            if len(ex.rows):
                st.dataframe(_numeric_table(ex), hide_index=True, width="stretch", height=280)
                st.caption("`*` = week total may change after duplicate removal (NDCU footnote); 'Nil' = 0 cases. "
                           "Ampara and Kalmunai RDHS are kept as separate reporting units.")

    to_save = [(ex, data) for ex, data, dup in exs if ex.ok and not dup]
    blocked = [ex.filename for ex, _, dup in exs if not ex.ok and not dup]
    if blocked:
        st.error("Not saved (failed checks): " + ", ".join(blocked))

    label = f"💾 Save {len(to_save)} report(s) and update the data" if to_save else "▶️ Refresh data checks"
    if st.button(label, type="primary", disabled=not to_save and readiness_is_empty()):
        with st.status("Working…", expanded=True) as status:
            to_save.sort(key=lambda t: (t[0].report_year, t[0].report_week))     # oldest first
            with get_connection(db) as conn:
                for ex, data in to_save:
                    r = save_report(conn, ex, data, cfg)
                    st.write(f"Saved **{ex.filename}** ({r['source_id']}): {r['stored']} values; "
                             f"{r['matches_primary']} match the primary dataset, {r['differs_from_primary']} differ, "
                             f"{r['no_primary_value']} have no primary value (e.g. weeks after the dataset ends).")
            # primary data unchanged -> no retraining needed; ingest/audit/features only.
            run_real_pipeline(log=st.write, train=False, reports=False)
            st.write("Models were not retrained (the modelling data did not change). Full rebuild: `make real`.")
            status.update(label="Finished", state="complete")
        st.cache_data.clear()

    st.divider()
    st.subheader("Real data collected so far")
    collected_data_summary()


def readiness_is_empty() -> bool:
    try:
        return _rq("SELECT COUNT(*) n FROM dengue_reports").n[0] == 0
    except Exception:
        return True
