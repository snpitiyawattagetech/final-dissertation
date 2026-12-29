"""Deployment snapshot: restored when the database is missing or untrained, never over a trained one."""

import sqlite3

import pytest

from src.db.deploy import restore_if_needed, snapshot_path


@pytest.mark.skipif(not snapshot_path("dengue_mock.db").exists(), reason="run `make deploy-db` first")
def test_restore_missing_and_untrained_but_not_trained(tmp_path):
    db = tmp_path / "dengue_mock.db"
    assert "restored" in restore_if_needed(db)                       # missing -> restored
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT COUNT(*) FROM experiments").fetchone()[0] > 0
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert restore_if_needed(db) is None                              # trained -> left alone
    db.unlink()
    sqlite3.connect(db).execute("CREATE TABLE experiments (x)").connection.close()
    assert "restored" in restore_if_needed(db)                       # empty/untrained -> restored


def test_no_snapshot_means_no_restore(tmp_path):
    assert restore_if_needed(tmp_path / "nothing_here.db") is None
