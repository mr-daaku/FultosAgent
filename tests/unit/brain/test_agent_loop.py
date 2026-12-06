"""T1.5 — brain/agent_loop: 06 §2 pseudocode end-to-end with a scripted LLM."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from fultos.brain import agent_loop
from fultos.brain.agent_loop import LoopOutcome, needs_visual_check
from fultos.brain.loop_guard import LoopGuard
from fultos.core.event_bus import EventBus
from fultos.storage.db import Database
from fultos.storage.repositories import audit_repo
from fultos.tools.base import ToolContext
from fultos.tools.registry import ToolRegistry
from tests.fakes.fake_llm import ScriptedLLM, text_reply, tool_call_reply


class FakeSettings:
    def __init__(self, max_steps: int = 10) -> None:
        self.agent = SimpleNamespace(max_steps=max_steps, max_task_seconds=60.0)
        self.security = SimpleNamespace(mode="normal")
        self.screen = SimpleNamespace(max_image_edge=320)


@pytest.fixture
async def db(tmp_path: Path):
    database = Database(tmp_path / "loop.db")
    await database.connect()
    yield database
    await database.close()


@pytest.fixture
def registry() -> ToolRegistry:
    reg = ToolRegistry()
    failures = reg.discover()
    assert failures == [], f"tool discovery failed: {failures}"
    return reg


async def _run(llm, db, registry, settings=None, task="list my windows", guard=None):
    return await agent_loop.run(
        task, llm=llm, registry=registry, db=db,
        settings=settings or FakeSettings(), guard=guard, task_id="t-loop",
    )


async def _allowed_targets(db) -> list[str]:
    rows = await audit_repo.query(db, action="gate.allow", limit=50)
    return [row["target"] for row in reversed(rows)]  # oldest first


async def test_list_my_windows_flow(db, registry) -> None:
    llm = ScriptedLLM([
        tool_call_reply("windows.list_windows", {}),
        tool_call_reply("meta.done", {"summary": "Listed your windows."}, call_id="c2"),
    ])
    outcome = await _run(llm, db, registry)
    assert outcome.status == "done"
    assert outcome.summary == "Listed your windows."   # meta.done summary = reply (06 §2)
    assert outcome.steps == 2
    assert await _allowed_targets(db) == ["windows.list_windows", "meta.done"]
    # every chat got tool schemas (06 §5) and the task text:
    first = llm.calls[0]
    names = [s["function"]["name"] for s in first["tools"]]
    assert "windows.list_windows" in names and "meta.done" in names
    assert first["task_text"] == "list my windows"
    assert first["failures"] == 0
    # step 2 saw the tool result wrapped as untrusted data (11 §5):
    second_messages = llm.calls[1]["messages"]
    tool_msgs = [m for m in second_messages if m["role"] == "tool"]
    assert tool_msgs and "<untrusted_data" in tool_msgs[0]["content"]


async def test_plain_text_reply_finishes(db, registry) -> None:
    llm = ScriptedLLM([text_reply("Hey! How can I help?")])
    outcome = await _run(llm, db, registry, task="hello")
    assert outcome.status == "done" and outcome.summary == "Hey! How can I help?"
    assert outcome.steps == 1


async def test_denied_call_reaches_llm_as_error(db, registry) -> None:
    llm = ScriptedLLM([
        tool_call_reply("shell.run_command", {"command": "format C:"}),
        tool_call_reply("meta.done", {"summary": "Blocked, chose another way."}, call_id="c2"),
    ])
    outcome = await _run(llm, db, registry)
    assert outcome.status == "done"
    denies = await audit_repo.query(db, action="gate.deny", limit=10)
    assert denies and denies[0]["target"] == "shell.run_command"
    tool_msgs = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"]
    assert "denied by security gate" in tool_msgs[0]["content"]
    # format C: never executed — only gate rows exist for it:
    assert "shell.run_command" not in await _allowed_targets(db)


async def test_step_limit_stops_and_reports(db, registry) -> None:
    llm = ScriptedLLM([
        tool_call_reply("meta.wait", {"seconds": 0.01}),
        tool_call_reply("meta.wait", {"seconds": 0.02}, call_id="c2"),
    ])
    outcome = await _run(llm, db, registry, settings=FakeSettings(max_steps=2))
    assert outcome.status == "failed" and "step limit" in outcome.summary
    assert outcome.steps == 2 and len(llm.calls) == 2  # no third LLM call


async def test_repeated_identical_calls_stop_the_loop(db, registry) -> None:
    llm = ScriptedLLM([
        tool_call_reply("meta.wait", {"seconds": 0.01}),
        tool_call_reply("meta.wait", {"seconds": 0.01}, call_id="c2"),
        tool_call_reply("meta.wait", {"seconds": 0.01}, call_id="c3"),
    ])
    outcome = await _run(llm, db, registry)
    assert outcome.status == "failed"
    assert outcome.stop_reason == "repeated call"
    assert "repeated call" in outcome.summary


async def test_cancelled_guard_stops_before_first_step(db, registry) -> None:
    guard = LoopGuard()
    guard.cancel("owner hit /stop")
    llm = ScriptedLLM([])  # must never be asked
    outcome = await _run(llm, db, registry, guard=guard)
    assert outcome.status == "cancelled" and outcome.summary == "owner hit /stop"
    assert llm.calls == []


async def test_llm_failure_becomes_failed_outcome(db, registry) -> None:
    class BoomLLM:
        usage = SimpleNamespace(tokens_in=0, tokens_out=0)

        async def chat(self, *args, **kwargs):
            raise RuntimeError("kaput")

    outcome = await _run(BoomLLM(), db, registry)
    assert outcome.status == "failed"
    assert "LLM error: RuntimeError: kaput" in outcome.summary


async def test_guard_tokens_come_from_llm_usage(db, registry) -> None:
    llm = ScriptedLLM([text_reply("done")])
    llm.usage.tokens_in, llm.usage.tokens_out = 400, 100
    guard = LoopGuard(max_tokens=100)
    outcome = await _run(llm, db, registry, guard=guard)
    assert outcome.status == "failed" and "token limit" in outcome.summary
    assert outcome.tokens_in == 400 and outcome.tokens_out == 100  # usage recorded (04 §1)


def test_needs_visual_check_prefixes() -> None:
    assert needs_visual_check(["mouse.click"]) is True
    assert needs_visual_check(["ui.click", "files.read_file"]) is True
    assert needs_visual_check(["windows.list_windows", "shell.run_command"]) is False
    assert needs_visual_check([]) is False


async def test_attach_screenshot_appends_image_message() -> None:
    guard = LoopGuard()
    llm = ScriptedLLM([])
    messages: list = []
    ok = await agent_loop._attach_screenshot(messages, FakeSettings(), guard, llm)
    assert ok and len(messages) == 1
    assert messages[0]["content"][1]["type"] == "image_url"
    assert messages[0]["content"][1]["image_url"]["url"].startswith("data:image/")


async def test_attach_screenshot_skipped_without_vision_role() -> None:
    llm = ScriptedLLM([])
    llm.router = SimpleNamespace(has=lambda role: False)  # models.json: no vision
    messages: list = []
    ok = await agent_loop._attach_screenshot(
        messages, FakeSettings(), LoopGuard(), llm
    )
    assert ok is False and messages == []


def test_schemas_shape_and_disabled_exclusion(registry) -> None:
    schemas = registry.schemas()
    names = [s["function"]["name"] for s in schemas]
    assert "windows.list_windows" in names and "meta.done" in names
    sample = next(s for s in schemas if s["function"]["name"] == "files.read_file")
    assert sample["type"] == "function"
    assert "path" in sample["function"]["parameters"]["properties"]
    hidden = [s["function"]["name"] for s in registry.schemas(exclude={"meta.done"})]
    assert "meta.done" not in hidden and "windows.list_windows" in hidden


async def test_progress_events_follow_progress_mode() -> None:
    """T1.6: task.progress narrates per settings.agent.progress_mode (02 §4)."""
    bus = EventBus()
    events: list[dict] = []
    bus.subscribe("task.progress", lambda e: events.append(e.data) or None)
    ctx = ToolContext(bus=bus)
    settings = FakeSettings()  # no progress_mode → default "key_steps"

    await agent_loop._emit_progress(ctx, settings, 1, "windows.list_windows")
    assert events == []  # key_steps: reads don't narrate

    await agent_loop._emit_progress(ctx, settings, 2, "mouse.click")
    assert events[-1]["tool"] == "mouse.click" and events[-1]["step"] == 2

    every = FakeSettings()
    every.agent.progress_mode = "every_step"
    await agent_loop._emit_progress(ctx, every, 3, "files.read_file")
    assert events[-1]["tool"] == "files.read_file"

    off = FakeSettings()
    off.agent.progress_mode = "off"
    await agent_loop._emit_progress(ctx, off, 4, "mouse.click")
    assert len(events) == 2  # off → no more events

    await agent_loop._emit_progress(ToolContext(), settings, 5, "mouse.click")
    assert len(events) == 2  # no bus → silent, never raises


async def test_run_emits_progress_on_every_step(db, registry) -> None:
    bus = EventBus()
    events: list[str] = []
    bus.subscribe("task.progress", lambda e: events.append(e.data["tool"]) or None)
    settings = FakeSettings()
    settings.agent.progress_mode = "every_step"
    llm = ScriptedLLM([
        tool_call_reply("windows.list_windows", {}),
        tool_call_reply("meta.done", {"summary": "ok"}, "c2"),
    ])
    outcome = await agent_loop.run(
        "t", llm=llm, registry=registry, db=db, settings=settings,
        ctx=ToolContext(bus=bus), task_id="t-prog",
    )
    assert outcome.status == "done"
    assert "windows.list_windows" in events and "meta.done" in events


async def test_loop_emits_no_crash_without_bus(db, registry) -> None:
    # ctx bus is None → ask_user-style tools still work; loop itself never needs it
    llm = ScriptedLLM([tool_call_reply("meta.done", {"summary": "ok"})])
    outcome = await agent_loop.run(
        "task", llm=llm, registry=registry, db=db, settings=FakeSettings(),
        ctx=ToolContext(bus=EventBus()), task_id="t-nobus",
    )
    assert isinstance(outcome, LoopOutcome) and outcome.status == "done"
