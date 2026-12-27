"""Pipeline-run tracking and QA-issue logging shared by all stages."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass, field

from src.config import git_commit


@dataclass
class PipelineRun:
    conn: sqlite3.Connection
    stage: str
    config: dict = field(default_factory=dict)
    run_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    _issues: list = field(default_factory=list)

    def __enter__(self) -> "PipelineRun":
        self.conn.execute(
            "INSERT INTO pipeline_runs (run_id, stage, git_commit, config_json) VALUES (?,?,?,?)",
            (self.run_id, self.stage, git_commit(), json.dumps(self.config, default=str)))
        return self

    def issue(self, table: str, key: str, issue_type: str, action: str, raw=None, detail: str | None = None):
        self._issues.append((self.run_id, table, key, issue_type,
                             None if raw is None else str(raw), action, detail))

    def finish(self, rows_in: int, rows_out: int, message: str = ""):
        self.conn.executemany(
            """INSERT INTO qa_issues (pipeline_run_id, table_name, record_key, issue_type, raw_value, action, detail)
               VALUES (?,?,?,?,?,?,?)""", self._issues)
        self.conn.execute(
            """UPDATE pipeline_runs SET status='success', finished_at=datetime('now'),
               rows_in=?, rows_out=?, message=? WHERE run_id=?""",
            (rows_in, rows_out, message, self.run_id))

    def __exit__(self, exc_type, exc, tb):
        if exc_type is not None:
            self.conn.rollback()
            self.conn.execute(
                "INSERT OR REPLACE INTO pipeline_runs (run_id, stage, status, message) VALUES (?,?, 'failed', ?)",
                (self.run_id, self.stage, f"{exc_type.__name__}: {exc}"))
            self.conn.commit()
        return False
