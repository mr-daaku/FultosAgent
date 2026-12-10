import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from fultos.brain import compiler, executor, fast_path, parallel_plan, plan_hooks, skills
from fultos.brain.loop_guard import LoopGuard
from fultos.brain.loop_outcome import LoopOutcome
from fultos.brain.program import Program, Step
from fultos.core.resource_locks import ResourceLocks
from fultos.core.settings_types import AgentCfg, FastPathCfg
from fultos.integrations.openai_compat import ChatReply, ToolCall
from fultos.storage.db import Database
from fultos.storage.repositories import intent_cache_repo
from fultos.tools.base import ToolContext
from fultos.tools.registry import ToolRegistry


@pytest.mark.parametrize("text, apps", [
    ("noteped khol do", ["Notepad"]),
    ("notepaad khol do", ["Notepad"]),
    ("notepad, calculator aur edge teeno ek saath kholo",
     ["Notepad", "Calculator", "Microsoft Edge"]),
    ("Notepad, Colo", ["Notepad"]),
])
def test_known_app_registry(text: str, apps: list[str]) -> None:
    plan = skills.match(text)
    assert plan and plan.confidence == 1
    assert [step.args["app_path"] for step in plan.steps] == apps
    assert all(not step.after for step in plan.steps)


def test_program_rejects_cycles_before_dispatch() -> None:
    first = Step(id="a", do="windows.open_app", args={"app_path": "Notepad"}, after=["b"])
    second = Step(id="b", do="windows.open_app", args={"app_path": "Calculator"}, after=["a"])
    with pytest.raises(ValueError, match="cycle"):
        Program(confidence=1, steps=[first, second])


async def test_ambiguous_reference_does_not_open_anything() -> None:
    ctx = ToolContext()
    llm = SimpleNamespace(chat=AsyncMock())
    legacy = AsyncMock()
    outcome = await fast_path.run(
        "usko khol do", ctx, ToolRegistry(), llm, LoopGuard(), FastPathCfg(enabled=True), legacy,
    )
    assert outcome.status == "paused" and "Which app" in outcome.summary
    llm.chat.assert_not_called()
    legacy.assert_not_called()


async def test_compiler_calls_the_model_once() -> None:
    draft = {"confidence": .6, "missing": ["Which button?"], "steps": []}
    reply = ChatReply(tool_calls=[ToolCall("c1", "run_program", draft)])
    llm = SimpleNamespace(chat=AsyncMock(return_value=reply))
    program = await compiler.compile_goal("Click the button", llm, [], 1)
    assert program and program.confidence == .6
    llm.chat.assert_awaited_once()


async def test_invalid_program_does_not_dispatch(tmp_path: Path) -> None:
    registry = ToolRegistry()
    registry.discover()
    draft = Program(confidence=.9, steps=[
        Step(id="a", do="windows.open_app", args={"app_path": "Notepad"}),
    ])
    llm = SimpleNamespace(chat=AsyncMock(return_value=ChatReply(
        tool_calls=[ToolCall("id", "run_program", draft.model_dump())],
    )))
    ctx = ToolContext(settings=SimpleNamespace(agent=AgentCfg()))
    outcome = await fast_path.run(
        "Calculator me 12 guna 7 karo", ctx, registry, llm, LoopGuard(),
        FastPathCfg(enabled=True, cache=False), AsyncMock(),
    )
    assert outcome.status == "paused" and outcome.steps == 0


async def test_cache_preserves_the_case_of_a_slot(tmp_path: Path) -> None:
    db = Database(tmp_path / "cache.db")
    await db.connect()
    try:
        await intent_cache_repo.save(db, "write Hello", '{"confidence":1}')
        assert await intent_cache_repo.read(db, "write Hello") == '{"confidence":1}'
        assert await intent_cache_repo.read(db, "write hello") is None
    finally:
        await db.close()


async def test_verified_recovery_unblocks_dependent_action(monkeypatch: pytest.MonkeyPatch) -> None:
    first = Step(id="first", do="windows.open_app", args={"app_path": "Notepad"})
    second = Step(id="second", do="system.volume", args={"level": 20}, after=["first"])
    called: list[str] = []

    async def execute(text, program, ctx, registry, llm, guard):
        step = program.steps[0]
        called.append(step.id)
        if step.id == "first":
            return executor.Run(LoopOutcome("failed", "Unverified", steps=2), step)
        return executor.Run(LoopOutcome("done", "Verified volume", steps=1))

    async def recover(result: executor.Run, ctx: ToolContext) -> executor.Run:
        async with ctx.extra["locks"].hold({"input"}):
            called.append("recovery")
        return executor.Run(LoopOutcome("done", "Verified window", steps=3))

    monkeypatch.setattr(executor, "execute", execute)
    ctx = ToolContext(settings=SimpleNamespace(agent=AgentCfg()), extra={"locks": ResourceLocks()})
    async with asyncio.timeout(1):
        result = await parallel_plan.run("test", Program(confidence=1, steps=[first, second]),
                                         ctx, None, None, LoopGuard(), recover)
    assert result.outcome.status == "done" and called == ["first", "recovery", "second"]


def test_recovery_cannot_change_the_approved_target() -> None:
    call = ("windows.open_app", {"app_path": "Notepad"})
    ctx = ToolContext(extra={"recovery_call": call})
    assert plan_hooks.allowed_recovery(ctx, ToolCall("one", *call))
    assert plan_hooks.allowed_recovery(ctx, ToolCall("read", "windows.list_windows", {}))
    assert not plan_hooks.allowed_recovery(
        ctx, ToolCall("redirect", "windows.open_app", {"app_path": "Edge"}),
    )
