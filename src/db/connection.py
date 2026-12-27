"""SQLite connection helper.

Always open the database through `get_connection()`: SQLite enforces foreign keys
only on connections that run `PRAGMA foreign_keys = ON`.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = PROJECT_ROOT / "03_database" / "dengue_real.db"
SQL_DIR = PROJECT_ROOT / "03_database" / "sql"


def get_connection(db_path: str | Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")    # dashboard can read while the pipeline writes
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


@contextmanager
def transaction(db_path: str | Path = DEFAULT_DB_PATH) -> Iterator[sqlite3.Connection]:
    """Commit on success, roll back on any exception."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def sqlalchemy_url(db_path: str | Path = DEFAULT_DB_PATH) -> str:
    """URL for pandas.read_sql / SQLAlchemy. Change this to a postgresql:// URL to migrate later."""
    return f"sqlite:///{Path(db_path).resolve()}"
