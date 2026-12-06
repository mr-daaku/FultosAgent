"""T1.4 — meta.ask_user: bus request + future resolution + timeout (06 §2)."""

from __future__ import annotations

import asyncio
from typing import Any

from fultos.core.event_bus import EventBus
from fultos.tools.base import ToolContext
from fultos.tools.meta import ask_user as ask_mod


async def test_ask_user_publishes_request_and_returns_answer() -> None:
    bus = EventBus()
    seen: list[Any] = []

    async def responder(event: Any) -> None:
        seen.append(event)
        ask_mod.resolve(ctx.extra["ask_user_pending"], event.data["id"], "yes, go ahead")

    bus.subscribe("ask_user.requested", responder)
    ctx = ToolContext(bus=bus, task_id="t-1")
    result = await ask_mod.TOOL.run(
        ask_mod.AskUserParams(question="Delete temp files?", timeout_s=5), ctx
    )
    assert result.ok and result.data["answer"] == "yes, go ahead"
    assert result.data["timed_out"] is False
    assert seen and seen[0].data["question"] == "Delete temp files?"
    assert seen[0].task_id == "t-1"
    assert ctx.extra["ask_user_pending"] == {}  # future cleaned up


async def test_ask_user_times_out_with_none_answer() -> None:
    ctx = ToolContext(bus=EventBus(), task_id="t-1")
    result = await ask_mod.TOOL.run(
        ask_mod.AskUserParams(question="anyone there?", timeout_s=1), ctx
    )
    assert result.ok
    assert result.data["answer"] is None and result.data["timed_out"] is True
    assert ctx.extra["ask_user_pending"] == {}


async def test_ask_user_works_without_bus() -> None:
    ctx = ToolContext(task_id="t-1")  # bus None → no publish, just timeout path
    result = await ask_mod.TOOL.run(
        ask_mod.AskUserParams(question="q?", timeout_s=1), ctx
    )
    assert result.ok and result.data["timed_out"] is True


async def test_resolve_returns_false_for_unknown_or_done_future() -> None:
    pending: dict[str, asyncio.Future[str]] = {}
    assert ask_mod.resolve(pending, "nope", "a") is False
    fut: asyncio.Future[str] = asyncio.get_running_loop().create_future()
    pending["x"] = fut
    assert ask_mod.resolve(pending, "x", "first") is True
    assert ask_mod.resolve(pending, "x", "second") is False  # already answered
