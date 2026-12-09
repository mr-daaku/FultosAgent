import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from fultos.brain import agent_loop, orientation
from fultos.brain.loop_guard import LoopGuard
from fultos.brain.recovery import Recovery
from fultos.brain.task_state import PlanStep, TaskState
from fultos.brain.verification_checks import Evidence
from fultos.core.event_bus import EventBus
from fultos.core.settings_types import AgentCfg, OrientCfg, PlanCfg, RecoverCfg, VerifyCfg
from fultos.drivers.windows import win_api
from fultos.storage.db import Database
from fultos.storage.repositories import audit_repo, task_plans_repo, tasks_repo
from fultos.tools.base import ToolContext, ToolResult
from fultos.tools.registry import ToolRegistry
from tests.fakes.fake_llm import ScriptedLLM, text_reply, tool_call_reply


@pytest.fixture
async def db(tmp_path: Path):
    database = Database(tmp_path / "recover.db")
    await database.connect()
    try:
        yield database
    finally:
        await database.close()


async def _run(goal: str, llm: ScriptedLLM, db: Database, *, plan: bool = False,
               bus: EventBus | None = None) -> agent_loop.LoopOutcome:
    registry = ToolRegistry()
    assert not registry.discover()
    settings = SimpleNamespace(agent=AgentCfg(
        plan=PlanCfg(enabled=plan), orient=OrientCfg(enabled=False), verify=VerifyCfg(poll_ms=0),
    ))
    await tasks_repo.create(db, id="recover", channel="test", input_text=goal)
    return await agent_loop.run(goal, llm=llm, registry=registry, db=db, settings=settings,
                                ctx=ToolContext(bus=bus), task_id="recover")


async def test_after_two_failures_reflect_and_escalate(
    db: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def sample() -> orientation.Observation:
        return orientation.Observation(title="Calculator")

    monkeypatch.setattr(orientation, "sample", sample)
    draft = json.dumps({"kind": "task", "steps": [
        {"id": 1, "goal": "Confirm Calculator",
         "check": {"type": "window_title_contains", "value": "Calculator"}},
        {"id": 2, "goal": "Report evidence"},
    ]})
    advice = json.dumps({"diagnosis": "Read approach failed", "new_how": "Wait for the window",
                         "switch_tool": "meta.wait"})
    llm = ScriptedLLM([
        text_reply(draft),
        tool_call_reply("files.read_file", {"path": str(tmp_path / "bad1.txt")}),
        tool_call_reply("files.read_file", {"path": str(tmp_path / "bad2.txt")}, call_id="b"),
        text_reply(advice),
        tool_call_reply("meta.wait", {"seconds": 0.01}, call_id="c"),
        tool_call_reply("windows.list_windows", {}, "observe"),
        tool_call_reply("meta.plan_update", {"step_id": 2, "status": "done",
                                             "note": "Checked the window list."}, "updated"),
        tool_call_reply("meta.done", {"summary": "Calculator verified"}, call_id="d"),
    ])
    outcome = await _run("Check Calculator and report", llm, db, plan=True)
    assert outcome.status == "done" and outcome.steps == 6
    assert llm.calls[3]["role"] == "reasoning"
    assert "files.read_file" in llm.calls[3]["messages"][1]["content"]
    assert llm.calls[4]["escalate"]
    assert "Wait for the window" in llm.calls[4]["messages"][0]["content"]
    saved = await task_plans_repo.get(db, "recover")
    assert saved and saved["state"]["verify_failures"] == 2


async def test_gate_denied_call_is_never_retried_and_reported(db: Database) -> None:
    args = {"command": "Remove-Item -LiteralPath missing-fultos-scratch.txt"}
    llm = ScriptedLLM([
        tool_call_reply("shell.run_command", args),
        tool_call_reply("shell.run_command", args, call_id="retry"),
        tool_call_reply("meta.done", {"summary": "Removed"}, call_id="last"),
    ])
    result = await _run("Remove this scratch file", llm, db)
    assert result.status == "failed" and "denied by security gate" in result.summary
    rows = await audit_repo.query(db, action="gate.deny", limit=10)
    assert [row["target"] for row in rows] == ["shell.run_command"]


async def test_recovery_policy_blocks_obvious_question(db: Database) -> None:
    bus = EventBus()
    questions: list[str] = []
    bus.subscribe("ask_user.requested", lambda event: questions.append(event.data["question"]))
    llm = ScriptedLLM([
        tool_call_reply("meta.ask_user", {"question": "Start menu khol dun?", "reason": "essential",
                                        "options": ["Open it", "Stop"]}),
        tool_call_reply("meta.done", {"summary": "Continued"}, call_id="last"),
    ])
    result = await _run("Continue", llm, db, bus=bus)
    assert result.status == "done" and questions == []
    assert "Normal actions need no permission" in llm.calls[1]["messages"][-1]["content"]


async def test_disappearing_window_requests_one_replan(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(win_api, "window_title", lambda hwnd: "")
    state = TaskState("Type into Notepad", steps=[
        PlanStep(1, "Write", check={"type": "text_visible", "text": "hello"}),
    ], facts={"target_hwnd": "42", "target_process": "notepad.exe"})
    reasons: list[str] = []

    async def revise(reason: str) -> ToolResult:
        reasons.append(reason)
        return ToolResult(ok=True)

    ctx = ToolContext(extra={"revise_plan": revise})
    env = Evidence(ctx, None, None, orientation.Observation())
    recovery = Recovery(RecoverCfg())
    guard = LoopGuard()
    await recovery.review(env, state, guard, [])
    await recovery.review(env, state, guard, [])
    assert len(reasons) == 1 and "notepad.exe window closed" in reasons[0]
    assert "target_hwnd" not in state.facts
