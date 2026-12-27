"""Command-line entry point: python -m src.cli [--source real|mock] <stage> [<stage> ...]

Real data (default source; files in 01_raw_sources/):
  python -m src.cli --source real pipeline   init DB if needed -> ingest dengue CSV + NASA POWER weather
                                             (+ population, + NDCU PDFs as cross-check) -> align -> audit
                                             -> features -> train (+ ablation) -> explain -> reports
  python -m src.cli --source real rebuild    same, but delete and rebuild 03_database/dengue_real.db first
  python -m src.cli --source real reports    regenerate 04_reports / 05_figures / 02_processed_data / 07_model_results
  python -m src.cli --source real backup     copy the validated database to 03_database/backups/
  python -m src.cli --source real ingest     import NDCU PDFs from 01_raw_sources/dengue/ (cross-check only)

Mock-data stages (synthetic, for pipeline testing; outputs go to the _mock sub-folders):
  init clean align audit features train explain reports      or `all` for every stage
"""

from __future__ import annotations

import sys
import time

from src.config import load_config
from src.db.connection import get_connection


def stage_init():
    from src.db.init_db import init_from_config
    cfg = load_config()
    print(init_from_config(cfg))


def stage_clean():
    from src.pipeline.clean import run_all
    with get_connection(load_config()["data"]["db_path"]) as conn:
        print(run_all(conn))


def stage_align():
    from src.pipeline.align import align_weather
    with get_connection(load_config()["data"]["db_path"]) as conn:
        print(align_weather(conn))


def stage_audit():
    from src.quality.audit import print_audit
    with get_connection(load_config()["data"]["db_path"]) as conn:
        print_audit(conn)


def stage_features():
    from src.features.build import build_and_store
    with get_connection(load_config()["data"]["db_path"]) as conn:
        print(build_and_store(conn))


def stage_train():
    from src.evaluation.run_experiments import run_all_experiments
    with get_connection(load_config()["data"]["db_path"]) as conn:
        run_all_experiments(conn)


def stage_explain():
    from src.explain.run_explain import run_explain
    with get_connection(load_config()["data"]["db_path"]) as conn:
        run_explain(conn)


def stage_ingest():
    from src.ingest.store import ensure_real_db, import_folder
    from src.pipeline.real import find_local_pdfs
    cfg = load_config("real")
    db = ensure_real_db(cfg)
    pdfs = find_local_pdfs()
    print(f"{len(pdfs)} PDF(s) found")
    with get_connection(db) as conn:
        for r in import_folder(conn, pdfs, cfg):
            print(" ", r)


def stage_pipeline():
    from src.pipeline.real import run_real_pipeline
    run_real_pipeline(log=lambda m: print(" ", m))


def stage_rebuild():
    from src.db.init_db import init_from_config
    from src.pipeline.real import run_real_pipeline
    print(init_from_config(load_config("real"), reset=True))
    run_real_pipeline(log=lambda m: print(" ", m))


def stage_reports():
    from src.reports.generate import generate_all
    cfg = load_config()
    with get_connection(cfg["data"]["db_path"]) as conn:
        for name in generate_all(conn, cfg):
            print(" ", cfg["outputs"]["reports_dir"] / name)


def stage_backup():
    import sqlite3
    from datetime import datetime
    cfg = load_config()
    src = cfg["data"]["db_path"]
    dest_dir = cfg["outputs"]["backup_dir"]
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{src.stem}_{datetime.now():%Y%m%d_%H%M%S}.db"
    with sqlite3.connect(src) as a, sqlite3.connect(dest) as b:
        a.backup(b)                      # consistent online copy (safe with WAL)
        ok = b.execute("PRAGMA integrity_check").fetchone()[0]
    print(f"Backup written: {dest} (integrity: {ok})")


STAGES = {"ingest": stage_ingest, "pipeline": stage_pipeline, "rebuild": stage_rebuild,
          "reports": stage_reports, "backup": stage_backup,
          "init": stage_init, "clean": stage_clean, "align": stage_align, "audit": stage_audit,
          "features": stage_features, "train": stage_train, "explain": stage_explain}


def main(argv: list[str]) -> None:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    if argv[0] == "--source":
        import os
        os.environ["DENGUE_SOURCE"], argv = argv[1], argv[2:]
    mock_stages = ["init", "clean", "align", "audit", "features", "train", "explain", "reports"]
    names = mock_stages if argv[0] == "all" else argv
    for name in names:
        t0 = time.time()
        print(f"\n=== {name} ===")
        STAGES[name]()
        print(f"--- {name} done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main(sys.argv[1:])
