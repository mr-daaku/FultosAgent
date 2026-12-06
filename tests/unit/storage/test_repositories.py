"""T0.4 — repositories: round-trips for every table (04 §1)."""

from __future__ import annotations

import inspect
from pathlib import Path
from uuid import uuid4

import pytest

from fultos.storage.db import Database
from fultos.storage.repositories import (
    audit_repo,
    confirmations_repo,
    memories_repo,
    messages_repo,
    schedules_repo,
    settings_repo,
    steps_repo,
    tasks_repo,
    tool_stats_repo,
    watchers_repo,
)


@pytest.fixture
async def db(tmp_path: Path):
    database = Database(tmp_path / "repo.db")
    await database.connect()
    yield database
    await database.close()


async def _task(db: Database, text: str = "do it") -> str:
    task_id = str(uuid4())
    await tasks_repo.create(db, id=task_id, channel="telegram", input_text=text)
    return task_id


async def test_tasks_create_get_list_start_finish_usage(db: Database) -> None:
    task_id = await _task(db, "open notepad")
    row = await tasks_repo.get(db, task_id)
    assert row["status"] == "queued" and row["input_text"] == "open notepad"
    await tasks_repo.mark_started(db, task_id, model_used="fast-main")
    assert (await tasks_repo.get(db, task_id))["status"] == "running"
    await tasks_repo.add_usage(db, task_id, steps=3, tokens_in=100, tokens_out=50)
    used = await tasks_repo.get(db, task_id)
    assert (used["steps_count"], used["tokens_in"], used["tokens_out"]) == (3, 100, 50)
    await tasks_repo.finish(db, task_id, status="done", summary="typed hello")
    done = await tasks_repo.get(db, task_id)
    assert done["status"] == "done" and done["finished_at"] is not None
    assert await tasks_repo.list_tasks(db, status="done") == [done]


async def test_steps_roundtrip_and_fk_cascade(db: Database) -> None:
    task_id = await _task(db)
    await steps_repo.add(db, task_id=task_id, idx=0, role="assistant", tool_name="meta.done")
    await steps_repo.add(
        db, task_id=task_id, idx=1, role="tool", ok=True, duration_ms=42, args_json="{}"
    )
    steps = await steps_repo.list_for_task(db, task_id)
    assert [s["idx"] for s in steps] == [0, 1]
    assert steps[1]["duration_ms"] == 42
    await db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    assert await steps_repo.list_for_task(db, task_id) == []  # FK ON delete cascade


async def test_messages_recent_keeps_last_n_oldest_first(db: Database) -> None:
    for i in range(1, 26):
        await messages_repo.add(db, channel="telegram", role="user", content=f"msg{i}")
    recent = await messages_repo.recent(db, "telegram", limit=20)
    assert len(recent) == 20
    assert recent[0]["content"] == "msg6" and recent[-1]["content"] == "msg25"


async def test_memories_add_search_touch_delete_fts_sync(db: Database) -> None:
    mid = await memories_repo.add(db, kind="fact", content="owner likes chai every morning")
    await memories_repo.add(db, kind="preference", content="prefers dark mode")
    found = await memories_repo.search(db, "chai")
    assert [m["id"] for m in found] == [mid]
    await memories_repo.touch(db, mid)
    assert (await memories_repo.get(db, mid))["use_count"] == 1
    hits = await db.fetchall("SELECT rowid FROM memories_fts WHERE memories_fts MATCH 'chai'")
    assert [h["rowid"] for h in hits] == [mid]
    assert await memories_repo.delete(db, mid) == 1
    hits = await db.fetchall("SELECT rowid FROM memories_fts WHERE memories_fts MATCH 'chai'")
    assert hits == []
    assert await memories_repo.get(db, mid) is None


async def test_confirmations_lifecycle(db: Database) -> None:
    task_id = await _task(db)
    conf_id = str(uuid4())
    await confirmations_repo.create(
        db, id=conf_id, task_id=task_id, tool_name="shell.run_command", args_json="{}", risk=3
    )
    assert len(await confirmations_repo.pending(db, task_id)) == 1
    await confirmations_repo.resolve(db, conf_id, "denied")
    assert await confirmations_repo.pending(db, task_id) == []
    row = await confirmations_repo.get(db, conf_id)
    assert row["status"] == "denied" and row["resolved_at"] is not None


async def test_audit_append_only_and_query(db: Database) -> None:
    await audit_repo.add(db, actor="agent", action="tool.run", target="mouse.click", risk=2)
    await audit_repo.add(db, actor="owner", action="auth.denied", target="42")
    assert len(await audit_repo.query(db, limit=10)) == 2
    assert len(await audit_repo.query(db, action="auth.denied")) == 1
    assert len(await audit_repo.query(db, actor="agent")) == 1


def test_audit_repo_exposes_only_add_and_query() -> None:
    own = {
        name
        for name, fn in inspect.getmembers(audit_repo, inspect.isfunction)
        if fn.__module__ == audit_repo.__name__
    }
    assert own == {"add", "query"}  # append-only: no update/delete (04 §2)


async def test_schedules_and_watchers_crud(db: Database) -> None:
    sid = str(uuid4())
    await schedules_repo.create(db, id=sid, name="daily", prompt="check mail", cron="0 9 * * *")
    assert (await schedules_repo.get(db, sid))["enabled"] == 1
    await schedules_repo.mark_run(db, sid)
    await schedules_repo.set_enabled(db, sid, False)
    assert (await schedules_repo.get(db, sid))["enabled"] == 0
    assert await schedules_repo.delete(db, sid) == 1

    wid = str(uuid4())
    await watchers_repo.create(
        db, id=wid, name="dl", condition="text_contains:Done", on_match="notify"
    )
    assert len(await watchers_repo.list_all(db, enabled_only=True)) == 1
    await watchers_repo.set_enabled(db, wid, False)
    assert await watchers_repo.list_all(db, enabled_only=True) == []
    assert await watchers_repo.delete(db, wid) == 1


async def test_settings_json_roundtrip(db: Database) -> None:
    assert await settings_repo.get(db, "missing") is None
    await settings_repo.set(db, "narration", {"mode": "key_steps", "shots": True})
    assert await settings_repo.get(db, "narration") == {"mode": "key_steps", "shots": True}
    expected = {"narration": {"mode": "key_steps", "shots": True}}
    assert await settings_repo.all_settings(db) == expected
    assert await settings_repo.delete(db, "narration") == 1


async def test_tool_stats_upsert(db: Database) -> None:
    await tool_stats_repo.record_call(db, "mouse.click", ok=True, duration_ms=100)
    await tool_stats_repo.record_call(
        db, "mouse.click", ok=False, duration_ms=300, error="boom"
    )
    (stats,) = await tool_stats_repo.list_stats(db)
    assert stats["tool_name"] == "mouse.click"
    assert stats["calls"] == 2 and stats["failures"] == 1
    assert stats["avg_ms"] == 200.0 and stats["last_error"] == "boom"
    assert stats["last_called_at"] is not None
