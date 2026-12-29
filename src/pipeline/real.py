"""Pipeline for the REAL dataset (roadmap Stages 2-12).

    init DB -> ingest dengue CSV + NASA POWER weather (+ population if supplied)
            -> align weather to the Saturday-Friday weeks -> audit / inclusion rule
            -> [NDCU weekly PDFs: cross-check only] -> features -> train (+ ablation)
            -> explain -> reports & figures (04_reports, 05_figures, 07_model_results)

Primary sources are re-ingested only when their SHA-256 changes, so uploading NDCU reports
from the dashboard does not reload 20k rows each time. Training needs at least
`real_data.min_history_weeks` weeks of history (12 warm-up + 52 for the same-week-last-year
lag + validation + test).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pandas as pd

from src.config import PROJECT_ROOT, file_sha256, load_config, use_source
from src.db.connection import get_connection


@dataclass
class Readiness:
    ready: bool
    n_reports: int               # dengue sources loaded (dataset + NDCU reports)
    n_weeks: int                 # distinct weeks with at least one usable value
    first_week: str | None
    last_week: str | None
    span_weeks: int
    needed_weeks: int
    districts_ok: int
    n_districts: int
    message: str


def readiness(conn, cfg) -> Readiness:
    rc = cfg["real_data"]
    n_reports = conn.execute("SELECT COUNT(*) FROM data_sources WHERE dataset='dengue'").fetchone()[0]
    d = pd.read_sql("SELECT district_code, week_start FROM v_dengue_current WHERE reported_cases IS NOT NULL", conn)
    n_districts = conn.execute("SELECT COUNT(*) FROM districts").fetchone()[0]
    need = rc["min_history_weeks"]
    if d.empty:
        return Readiness(False, n_reports, 0, None, None, 0, need, 0, n_districts,
                         "No dengue data yet: put weekly_dengue_2011_2025.csv in 01_raw_sources/dengue/.")
    first, last = d.week_start.min(), d.week_start.max()
    span = (pd.Timestamp(last) - pd.Timestamp(first)).days // 7 + 1
    per = d.groupby("district_code").week_start.nunique() / span * 100
    ok_d = int((per >= rc["min_unit_completeness_pct"]).sum())
    n_weeks = d.week_start.nunique()
    ready = span >= need and ok_d >= 2
    if ready:
        msg = f"Enough history: {span} weeks ({first} → {last}); {ok_d}/{n_districts} districts ≥ {rc['min_unit_completeness_pct']}% complete."
    else:
        msg = (f"Not enough history to train and evaluate models yet: data covers {n_weeks} distinct weeks "
               f"(span {span} weeks, {first} → {last}); at least {need} consecutive weeks (~{need / 52:.1f} years) "
               f"are needed, with ≥ {rc['min_unit_completeness_pct']}% of weeks present per reporting unit.")
    return Readiness(ready, n_reports, n_weeks, first, last, span, need, ok_d, n_districts, msg)


def find_local_pdfs() -> list[Path]:
    """NDCU weekly report PDFs in 01_raw_sources/dengue/ (copied manually or archived uploads)."""
    d = PROJECT_ROOT / "01_raw_sources" / "dengue"
    cfg = load_config("real")
    found = [*d.glob("*.pdf"), *(d / "ndcu_archive").glob("*.pdf"),          # copied / uploaded via the dashboard
             *(Path(cfg["data"]["ndcu_dir"]).glob("*.pdf") if cfg["data"].get("ndcu_dir") else [])]
    return sorted(p for p in found if p.is_file())


def _loaded(conn, sha: str) -> bool:
    return conn.execute("SELECT 1 FROM data_sources WHERE file_sha256=?", (sha,)).fetchone() is not None


def ingest_primary_sources(conn, cfg, log: Callable[[str], None] = print, force: bool = False) -> bool:
    """Load the dengue CSV, weather CSV and any population file; True if anything was (re)loaded."""
    from src.ingest.real_csv import ingest_dengue_csv, ingest_population_csv, ingest_weather_csv, write_population_template
    from src.pipeline.align import align_weather
    changed = False
    d = cfg["data"]
    if d["dengue_csv"].exists() and (force or not _loaded(conn, file_sha256(d["dengue_csv"]))):
        log(f"Dengue: {ingest_dengue_csv(conn, cfg)}")
        changed = True
    wx_new = False
    if d["weather_csv"].exists() and (force or not _loaded(conn, file_sha256(d["weather_csv"]))):
        log(f"Weather: {ingest_weather_csv(conn, cfg)}")
        changed = wx_new = True
    ext = d.get("weather_extension_csv")
    if ext and ext.exists() and (force or wx_new or not _loaded(conn, file_sha256(ext))):
        log(f"Weather extension ({ext.name}): {ingest_weather_csv(conn, cfg, extension=True)}")
        wx_new = True                                   # later period only: evaluation data unchanged
    if wx_new:
        log(f"Weather aligned to reporting weeks: {align_weather(conn)}")
    write_population_template(cfg)
    from src.ingest.context_csv import ingest_context_folders
    ingest_context_folders(conn, cfg, log, force)      # age/sex, hospitals, demand ratios: not model inputs
    for f in sorted(d["population_dir"].glob("*.csv")):
        if "TEMPLATE" not in f.name and (force or not _loaded(conn, file_sha256(f))):
            log(f"Population ({f.name}): {ingest_population_csv(conn, f, cfg)}")
            changed = True
    return changed


def run_real_pipeline(log: Callable[[str], None] = print, train: bool = True, reports: bool = True,
                      force: bool = False) -> Readiness:
    from src.features.build import build_and_store
    from src.ingest.store import ensure_real_db, import_folder
    from src.quality.audit import apply_inclusion_rule

    with use_source("real") as cfg:
        db = ensure_real_db(cfg)
        conn = get_connection(db)
        try:
            data_changed = ingest_primary_sources(conn, cfg, log, force)
            pdfs = find_local_pdfs()
            if pdfs:
                res = import_folder(conn, pdfs, cfg)
                new = [r for r in res if r.get("status") == "saved"]
                log(f"NDCU reports: {len(pdfs)} found, {len(new)} new")
            from src.ingest.store import promote_ndcu
            log(f"NDCU role: {promote_ndcu(conn, cfg)}")
            from src.ingest.store import import_hospital_tables
            log(f"Sentinel hospitals (NDCU Table 3): {import_hospital_tables(conn, pdfs, cfg)}")
            r = readiness(conn, cfg)
            log(f"Dengue weeks with data: {r.n_weeks} ({r.first_week} → {r.last_week})")
            if r.n_weeks == 0:
                log(r.message)
                return r

            comp = apply_inclusion_rule(conn)
            n_out = int(conn.execute("SELECT COUNT(*) FROM districts WHERE in_study=0").fetchone()[0])
            log(f"Audit: {len(comp)} reporting units, {n_out} excluded by the completeness rule")

            f = build_and_store(conn)
            log(f"Features: {f['n_features']} features × {f['n_rows_wide']} unit-weeks stored ({f['feature_set']})")

            log(r.message)
            has_models = conn.execute("SELECT COUNT(*) FROM experiments").fetchone()[0] > 0
            if r.ready and train and has_models and not (data_changed or force):
                log("Models are up to date (primary data unchanged since the last training run) — training skipped. "
                    "Use `make rebuild` to retrain from scratch.")
            elif r.ready and train:
                from src.evaluation.run_experiments import run_all_experiments
                from src.explain.run_explain import run_explain
                log("Training all models with rolling-origin evaluation (+ feature-set ablation)…")
                run_all_experiments(conn)
                log("Computing explanations (permutation importance, SHAP)…")
                run_explain(conn)
                log("Done: forecasts and explanations are available on the Forecasts page.")
            elif not r.ready:
                log("Training skipped (not enough history). All data is stored and audited.")
            if reports:
                from src.reports.generate import generate_all
                log(f"Reports: {generate_all(conn, cfg)}")
            return r
        finally:
            conn.close()
