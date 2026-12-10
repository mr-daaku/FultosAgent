"""T0.4 — Database: connect, PRAGMAs, migration runner, helpers, logging."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from fultos.storage.db import MIGRATIONS_DIR, Database

ROOT = Path(__file__).resolve().parents[3]

EXPECTED_TABLES = {
    "schema_version",
    "tasks",
    "task_steps",
    "task_plans",
    "messages",
    "memories",
    "memories_fts",
    "confirmations",
    "audit_log",
    "schedules",
    "watchers",
    "settings",
    "tool_stats",
}


@pytest.fixture
async def db(tmp_path: Path):
    database = Database(tmp_path / "test.db")
    await database.connect()
    yield database
    await database.close()


async def test_connect_applies_both_migrations(db: Database) -> None:
    rows = await db.fetchall("SELECT name FROM sqlite_master WHERE type = 'table'")
    names = {r["name"] for r in rows}
    assert EXPECTED_TABLES <= names, f"missing tables: {EXPECTED_TABLES - names}"
    versions = await db.fetchall("SELECT version FROM schema_version ORDER BY version")
    assert [v["version"] for v in versions] == [1, 2, 3, 4]


async def test_pragmas(db: Database) -> None:
    assert (await db.fetchone("PRAGMA journal_mode"))["journal_mode"] == "wal"
    assert (await db.fetchone("PRAGMA foreign_keys"))["foreign_keys"] == 1
    assert (await db.fetchone("PRAGMA busy_timeout"))["timeout"] == 5000


async def test_migrations_are_idempotent(tmp_path: Path) -> None:
    database = Database(tmp_path / "idem.db")
    await database.connect()
    assert await database.migrate() == []  # nothing pending on second run
    versions = await database.fetchall("SELECT version FROM schema_version")
    assert {row["version"] for row in versions} == {1, 2, 3, 4}
    await database.close()


async def test_002_upgrades_existing_tasks(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript((MIGRATIONS_DIR / "001_init.sql").read_text(encoding="utf-8"))
    conn.execute("INSERT INTO schema_version VALUES (1, 'old')")
    conn.execute(
        "INSERT INTO tasks(id, channel, input_text, status, created_at)"
        " VALUES ('old', 'cli', 'old task', 'queued', 'old')"
    )
    conn.commit()
    conn.close()
    db = Database(path)
    try:
        await db.connect()
        row = await db.fetchone("SELECT replans, verify_failures FROM tasks WHERE id = 'old'")
        assert row == {"replans": 0, "verify_failures": 0}
    finally:
        await db.close()


async def test_helpers_fetchone_fetchall_execute(db: Database) -> None:
    cur = await db.execute(
        "INSERT INTO settings(key, value_json, updated_at) VALUES ('a', '1', 't')"
    )
    assert cur.rowcount == 1
    row = await db.fetchone("SELECT value_json FROM settings WHERE key = ?", ("a",))
    assert row == {"value_json": "1"}
    assert await db.fetchone("SELECT 1 WHERE 0") is None
    assert await db.fetchall("SELECT key FROM settings") == [{"key": "a"}]


async def test_not_connected_gives_clear_error(tmp_path: Path) -> None:
    database = Database(tmp_path / "nc.db")
    with pytest.raises(RuntimeError, match="not connected"):
        await database.fetchall("SELECT 1")


async def test_storage_log_line_written() -> None:
    content = (ROOT / "logs" / "storage.log").read_text(encoding="utf-8")
    assert "database ready" in content
    assert "applied migration: 001_init.sql" in content
