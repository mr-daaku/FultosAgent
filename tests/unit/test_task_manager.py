"""T1.5 — core/task_manager: queue, run, cancel/pause, statuses, events (03 §5, 06 §9)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from fultos.brain.agent_loop import LoopOutcome
from fultos.core.event_bus import EventBus
from fultos.core.task_manager import TaskManager
from fultos.storage.db import Database
from fultos.storage.repositories import tasks_repo


class FakeSettings:
    def __init__(self, max_steps: int = 10) -> None:
        self.agent = SimpleNamespace(max_steps=max_steps, max_task_seconds=60.0)
        self.security = SimpleNamespace(mode="normal")
        self.screen = SimpleNamespace(max_image_edge=320)


@pytest.fixture
async def db(tmp_path: Path):
    database = Database(tmp_path / "tm.db")
    await database.connect()
    yield database
    await database.close()


async def _wait_status(db: Database, task_id: str, *statuses: str, timeout: float = 3.0) -> str:
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        row = await tasks_repo.get(db, task_id)
        if row and row["status"] in statuses:
            return str(row["status"])
        await asyncio.sleep(0.01)
    row = await tasks_repo.get(db, task_id)
    return str(row["status"]) if row else "missing"


def _runner(calls: list[str], delay: float = 0.0):
    async def runner(task_id: str, text: str, guard, ctx) -> LoopOutcome:
        calls.append(text)
        if delay:
            await asyncio.sleep(delay)
        return LoopOutcome("done", f"ran {text}", steps=1)

    return runner


async def test_submit_creates_queued_row_and_event(db) -> None:
    bus = EventBus()
    events: list[str] = []
    bus.subscribe("task.created", lambda e: events.append(e.type) or None)
    manager = TaskManager(db, settings=FakeSettings(), bus=bus, runner=_runner([]))
    task_id = await manager.submit("do it", channel="api", user_ref="u1")
    row = await tasks_repo.get(db, task_id)
    assert row["status"] == "queued" and row["input_text"] == "do it"
    assert row["channel"] == "api" and row["user_ref"] == "u1"
    assert events == ["task.created"]


async def test_run_now_executes_and_records_usage(db) -> None:
    bus = EventBus()
    events: list[tuple[str, object]] = []
    bus.subscribe("task.finished", lambda e: events.append((e.type, e)) or None)
    manager = TaskManager(db, settings=FakeSettings(), bus=bus, runner=_runner([]))
    task_id = await manager.submit("hello", channel="telegram")
    outcome = await manager.run_now(task_id)
    assert outcome is not None and outcome.status == "done"
    row = await tasks_repo.get(db, task_id)
    assert row["status"] == "done"
    assert row["summary"] == "ran hello"
    assert row["started_at"] and row["finished_at"]
    assert row["steps_count"] == 1
    assert events and events[0][0] == "task.finished"
    assert events[0][1].task_id == task_id
    # already run → second run_now is a no-op:
    assert await manager.run_now(task_id) is None
    assert await manager.run_now("no-such-task") is None


async def test_worker_runs_submitted_tasks_serially(db) -> None:
    order: list[str] = []
    manager = TaskManager(db, settings=FakeSettings(), runner=_runner(order, delay=0.02))
    manager.start()
    try:
        first = await manager.submit("first", channel="api")
        second = await manager.submit("second", channel="api")
        assert await _wait_status(db, first, "done") == "done"
        assert await _wait_status(db, second, "done") == "done"
    finally:
        await manager.stop()
    assert order == ["first", "second"]  # FIFO, one at a time (06 §9)
    assert manager.active_task_id() is None


async def test_cancel_running_task_via_guard(db) -> None:
    started = asyncio.Event()

    async def runner(task_id: str, text: str, guard, ctx) -> LoopOutcome:
        started.set()
        for _ in range(500):
            if guard.cancelled:
                return LoopOutcome("cancelled", guard.stop_detail, steps=1,
                                   stop_reason="cancelled")
            await asyncio.sleep(0.01)
        return LoopOutcome("done", "finished anyway", steps=500)

    manager = TaskManager(db, settings=FakeSettings(), runner=runner)
    manager.start()
    try:
        task_id = await manager.submit("long task", channel="telegram")
        await asyncio.wait_for(started.wait(), timeout=2)
        assert manager.active_task_id() == task_id
        assert await manager.cancel(task_id) is True
        assert await _wait_status(db, task_id, "cancelled") == "cancelled"
    finally:
        await manager.stop()
    row = await tasks_repo.get(db, task_id)
    assert row["summary"] == "cancelled by owner"
    assert await manager.cancel(task_id) is False  # not cancellable twice


async def test_shutdown_cancels_active_and_queued_tasks(db: Database) -> None:
    manager = TaskManager(db, settings=FakeSettings(), runner=_runner([], delay=120))
    manager.start()
    try:
        active = await manager.submit("Running task", channel="dev")
        queued = await manager.submit("Queued task", channel="dev")
        assert await _wait_status(db, active, "running") == "running"
    finally:
        await asyncio.wait_for(manager.stop(), timeout=2)
    for task_id in (active, queued):
        task = await tasks_repo.get(db, task_id)
        assert task and task["status"] == "cancelled" and task["finished_at"]
    assert manager.active_task_id() is None


async def test_cancel_queued_row_without_worker(db) -> None:
    manager = TaskManager(db, settings=FakeSettings(), runner=_runner([]))
    task_id = await manager.submit("queued", channel="api")
    assert await manager.cancel(task_id) is True
    row = await tasks_repo.get(db, task_id)
    assert row["status"] == "cancelled"
    # worker skips non-queued rows: run_now refuses it too
    assert await manager.run_now(task_id) is None


async def test_pause_queued_row(db) -> None:
    manager = TaskManager(db, settings=FakeSettings(), runner=_runner([]))
    task_id = await manager.submit("later", channel="api")
    assert await manager.pause(task_id) is True
    row = await tasks_repo.get(db, task_id)
    assert row["status"] == "paused"
    assert await manager.pause(task_id) is False


async def test_runner_crash_becomes_failed_task(db) -> None:
    async def runner(task_id: str, text: str, guard, ctx) -> LoopOutcome:
        raise RuntimeError("boom")

    manager = TaskManager(db, settings=FakeSettings(), runner=runner)
    task_id = await manager.submit("x", channel="api")
    outcome = await manager.run_now(task_id)
    assert outcome is not None and outcome.status == "failed"
    row = await tasks_repo.get(db, task_id)
    assert row["status"] == "failed" and "boom" in (row["error"] or "")


async def test_manager_without_runner_or_llm_fails_task_cleanly(db) -> None:
    manager = TaskManager(db, settings=FakeSettings())  # no runner, no llm/registry
    task_id = await manager.submit("x", channel="api")
    outcome = await manager.run_now(task_id)
    assert outcome is not None and outcome.status == "failed"
    assert "runner" in outcome.summary or "llm" in outcome.summary


async def test_deliver_answer_resolves_parked_ask_user(db) -> None:
    """T1.6: the channel hands the owner's reply to the waiting meta.ask_user."""
    started = asyncio.Event()

    async def runner(task_id: str, text: str, guard, ctx) -> LoopOutcome:
        future: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        ctx.extra.setdefault("ask_user_pending", {})["q1"] = future
        started.set()
        answer = await asyncio.wait_for(future, timeout=3)
        return LoopOutcome("done", f"answer={answer}", steps=1)

    manager = TaskManager(db, settings=FakeSettings(), runner=runner)
    assert manager.deliver_answer("early") is False  # nothing parked yet

    task_id = await manager.submit("choose", channel="telegram")
    run = asyncio.create_task(manager.run_now(task_id))
    await asyncio.wait_for(started.wait(), timeout=2)
    assert manager.deliver_answer("option B") is True
    outcome = await run
    assert outcome is not None and outcome.status == "done"
    assert outcome.summary == "answer=option B"
    assert manager.deliver_answer("late") is False  # future popped after the runner
