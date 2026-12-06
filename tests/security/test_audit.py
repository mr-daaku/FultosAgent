"""T1.2 — audit: redacted append-only rows + history reader (11 §9, 04 §2)."""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from fultos.security import audit
from fultos.storage.db import Database
from fultos.storage.repositories import audit_repo


@pytest.fixture
async def db(tmp_path: Path):
    database = Database(tmp_path / "audit.db")
    await database.connect()
    yield database
    await database.close()


async def test_record_redacts_secrets_in_detail(db: Database) -> None:
    await audit.record(
        db, actor="agent", action="tool.run", target="shell.run_command",
        detail={"command": "curl -H 'Authorization: Bearer sk-abcdefghijkl' http://x"},
        risk=3, task_id="t-1",
    )
    (row,) = await audit_repo.query(db, action="tool.run")
    assert "sk-abcdefghijkl" not in row["detail_json"]  # secret gone…
    assert "***" in row["detail_json"]                 # …replaced by a mask
    assert row["risk"] == 3 and row["task_id"] == "t-1"


async def test_history_is_newest_first_and_filterable(db: Database) -> None:
    await audit.record(db, actor="owner", action="auth.ok", target="42")
    await audit.record(db, actor="agent", action="gate.allow", target="screen.screenshot")
    await audit.record(db, actor="agent", action="gate.deny", target="system.power")
    history = await audit.history(db, limit=10)
    assert [h["action"] for h in history] == ["gate.deny", "gate.allow", "auth.ok"]
    only_deny = await audit.history(db, action="gate.deny")
    assert [h["action"] for h in only_deny] == ["gate.deny"]
    only_agent = await audit.history(db, actor="agent")
    assert len(only_agent) == 2


async def test_audit_log_is_append_only(db: Database) -> None:
    public = {
        name
        for name, fn in inspect.getmembers(audit_repo, inspect.isfunction)
        if fn.__module__ == audit_repo.__name__
    }
    assert public == {"add", "query"}  # no update/delete ever (04 §2)
