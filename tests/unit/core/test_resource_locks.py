import asyncio
from pathlib import Path
from types import SimpleNamespace

from fultos.brain.loop_outcome import LoopOutcome
from fultos.core.event_bus import Event, EventBus
from fultos.core.resource_locks import ResourceLocks
from fultos.core.settings_types import AgentCfg, FastPathCfg
from fultos.core.task_manager import TaskManager
from fultos.security.confirmation import Confirmations
from fultos.storage.db import Database
from fultos.storage.repositories import tasks_repo


async def test_disjoint_work_enters_while_shared_input_waits() -> None:
    locks = ResourceLocks()
    started: list[str] = []

    async def enter(name: str, key: str) -> None:
        async with locks.hold({key}):
            started.append(name)

    async with locks.hold({"input"}):
        pending = asyncio.create_task(enter("second UI", "input"))
        await enter("audio", "audio")
        assert started == ["audio"] and not pending.done()
    await pending
    assert started == ["audio", "second UI"]


async def test_independent_worker_lanes_and_stop_all(tmp_path: Path) -> None:
    started = asyncio.Event()
    entered: list[str] = []
    release = asyncio.Event()

    async def run(_, text, guard, _ctx):
        entered.append(text)
        if len(entered) == 3:
            started.set()
        await release.wait()
        return LoopOutcome("cancelled" if guard.check(0) == "cancelled" else "done", text)

    db = Database(tmp_path / "workers.db")
    await db.connect()
    cfg = AgentCfg(fast_path=FastPathCfg(enabled=True, parallel=True))
    worker = TaskManager(db, settings=SimpleNamespace(agent=cfg), runner=run)
    worker.start()
    try:
        ids = [await worker.submit(str(i), channel="dev") for i in range(4)]
        await asyncio.wait_for(started.wait(), 2)
        assert await worker.cancel_all() == 4
        assert (await tasks_repo.get(db, ids[-1]))["status"] == "cancelled"
        release.set()
    finally:
        await worker.stop()
        await db.close()


async def test_one_card_and_permit_binds_each_exact_action(tmp_path: Path) -> None:
    db = Database(tmp_path / "approval.db")
    await db.connect()
    try:
        await tasks_repo.create(db, id="task", channel="link", input_text="close test windows")
        bus = EventBus()
        service = Confirmations(db, bus)
        cards: list[Event] = []

        def owner(event: Event) -> None:
            cards.append(event)
            assert service.resolve(event.data["id"], True)

        bus.subscribe("approval.requested", owner)
        actions = [("windows.close_app", {"name": "notepad.exe"}, 3),
                   ("windows.close_app", {"name": "calculator.exe"}, 3)]
        permit = await service.request("task", actions, 2)
        assert permit and len(cards) == 1
        assert not permit.take("other", *actions[0])
        assert not permit.take("task", actions[0][0], {"name": "edge"}, 3)
        assert permit.take("task", *actions[0]) and not permit.take("task", *actions[0])
        assert permit.take("task", *actions[1])
    finally:
        await db.close()


async def test_stop_all_cancels_task_during_admission(tmp_path: Path, monkeypatch) -> None:
    db = Database(tmp_path / "dequeue.db")
    await db.connect()
    checking, resume = asyncio.Event(), asyncio.Event()
    read = tasks_repo.get

    async def intercepted(*args):
        row = await read(*args)
        checking.set()
        await resume.wait()
        return row

    async def unexpected(*_args):
        pytest.fail("A task admitted before stop must not execute.")

    from unittest.mock import AsyncMock

    import pytest

    runner = AsyncMock(side_effect=unexpected)
    worker = TaskManager(db, settings=SimpleNamespace(agent=AgentCfg()), runner=runner)
    try:
        task_id = await worker.submit("open Calculator", channel="dev")
        monkeypatch.setattr(tasks_repo, "get", intercepted)
        worker.start()
        await asyncio.wait_for(checking.wait(), 2)
        await worker.cancel_all()
        resume.set()
        async with asyncio.timeout(2):
            while (await read(db, task_id))["status"] == "queued":
                await asyncio.sleep(0)
        assert (await read(db, task_id))["status"] == "cancelled"
        runner.assert_not_called()
    finally:
        await worker.stop()
        await db.close()
