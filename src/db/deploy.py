"""Deployment snapshots of the databases (for Streamlit Community Cloud and other hosts).

The databases are not in git (`03_database/*.db`), and training the real models takes ~40 minutes,
which a hosted app cannot do at start-up. `make deploy-db` writes a compressed, consistent copy of
each database to 03_database/deploy/<name>.db.gz (the real one is ~22 MB, under GitHub's 100 MB
file limit). The dashboard restores it on start when its database is missing or has no trained
models; a database that already has trained models is never replaced.

    python -m src.db.deploy            # write snapshots of the real and mock databases
"""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from src.config import PROJECT_ROOT, load_config

DEPLOY_DIR = PROJECT_ROOT / "03_database" / "deploy"


def snapshot_path(db: Path) -> Path:
    return DEPLOY_DIR / f"{Path(db).name}.gz"


def _has_models(db: Path) -> bool:
    try:
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
            return c.execute("SELECT COUNT(*) FROM experiments").fetchone()[0] > 0
    except sqlite3.Error:
        return False


def _scrub_paths(conn: sqlite3.Connection) -> int:
    """Replace this machine's absolute project path with '.' in every text column of the copy."""
    root, n = str(PROJECT_ROOT), 0
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        for col in [r[1] for r in conn.execute(f'PRAGMA table_info("{t}")') if r[2].upper() in ("TEXT", "")]:
            n += conn.execute(f'UPDATE "{t}" SET "{col}" = REPLACE("{col}", ?, \'.\') WHERE instr("{col}", ?) > 0',
                              (root, root)).rowcount
    conn.commit()
    return n


def write_snapshot(db: Path) -> dict:
    """Consistent copy (sqlite backup API, includes the WAL), vacuumed, gzip-compressed."""
    db = Path(db)
    DEPLOY_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DEPLOY_DIR / (db.name + ".tmp")
    tmp.unlink(missing_ok=True)
    src, dst = sqlite3.connect(db), sqlite3.connect(tmp)
    src.backup(dst)
    src.close()
    dst.execute("PRAGMA journal_mode=DELETE")
    _scrub_paths(dst)
    dst.execute("VACUUM")
    ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
    dst.close()
    if ok != "ok":
        tmp.unlink()
        raise RuntimeError(f"integrity check failed for {db}: {ok}")
    out = snapshot_path(db)
    with open(tmp, "rb") as f, gzip.open(out, "wb", compresslevel=9) as g:
        shutil.copyfileobj(f, g, length=1 << 20)
    info = {"database": db.name, "created": datetime.now().isoformat(timespec="seconds"),
            "bytes": tmp.stat().st_size, "gz_bytes": out.stat().st_size,
            "sha256": hashlib.sha256(tmp.read_bytes()).hexdigest()}
    tmp.unlink()
    out.with_suffix(".json").write_text(json.dumps(info, indent=2))
    return info


def restore_if_needed(db: Path) -> str | None:
    """Restore the snapshot when `db` is missing or has no trained models. Returns a message or None."""
    db, snap = Path(db), snapshot_path(db)
    if not snap.exists() or (db.exists() and _has_models(db)):
        return None
    db.parent.mkdir(parents=True, exist_ok=True)
    tmp = db.with_name(db.name + ".restoring")
    with gzip.open(snap, "rb") as g, open(tmp, "wb") as f:
        shutil.copyfileobj(g, f, length=1 << 20)
    for suffix in ("-wal", "-shm"):
        Path(str(db) + suffix).unlink(missing_ok=True)
    tmp.replace(db)
    meta = snap.with_suffix(".json")
    created = json.loads(meta.read_text())["created"] if meta.exists() else "unknown date"
    return f"Database restored from the deployment snapshot ({snap.name}, created {created})."


def main() -> None:
    for source in ("real", "mock"):
        db = load_config(source)["data"]["db_path"]
        if db.exists():
            print(source, write_snapshot(db))
        else:
            print(source, "database not found, skipped")


if __name__ == "__main__":
    main()
