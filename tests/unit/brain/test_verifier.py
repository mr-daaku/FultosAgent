import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from fultos.brain import agent_loop, orientation, verification_checks, verifier
from fultos.brain.task_state import PlanStep, TaskState
from fultos.brain.verification_checks import Evidence
from fultos.core.settings_types import AgentCfg, OrientCfg, VerifyCfg
from fultos.integrations.openai_compat import ToolCall
from fultos.storage.db import Database
from fultos.storage.repositories import task_plans_repo, tasks_repo
from fultos.tools.base import ToolContext, ToolResult
from fultos.tools.registry import ToolRegistry
from tests.fakes.fake_llm import ScriptedLLM, text_reply, tool_call_reply


@pytest.fixture
async def env(tmp_path: Path):
    db = Database(tmp_path / "verify.db")
    await db.connect()
    registry = ToolRegistry()
    assert not registry.discover()
    settings = SimpleNamespace(agent=AgentCfg(
        orient=OrientCfg(enabled=False), verify=VerifyCfg(poll_ms=0),
    ))
    try:
        yield Evidence(ToolContext(settings=settings, db=db), registry, ScriptedLLM([]),
                       orientation.Observation(title="Desktop", screen_hash="old"))
    finally:
        await db.close()


async def test_polls_when_title_appears_late(
    env: Evidence, monkeypatch: pytest.MonkeyPatch,
) -> None:
    samples = iter(orientation.Observation(title=title) for title in ("Explorer", "Notes"))

    async def sample() -> orientation.Observation:
        return next(samples)

    monkeypatch.setattr(orientation, "sample", sample)
    spec = {"type": "window_title_contains", "value": "notes"}
    verdict = await verifier.run_check(spec, env, orientation.Observation(title="Starting"))
    assert verdict.status == "ok"
    assert list(samples) == []


async def test_verify_file_and_gate_denied_file(env: Evidence, tmp_path: Path) -> None:
    owner_file = tmp_path / "hello.txt"
    owner_file.write_text("hello world", encoding="utf-16")
    before = env.before
    spec = {"type": "file_contains", "path": str(owner_file), "text": "hello"}
    assert (await verifier.run_check(spec, env, before)).status == "ok"
    spec["path"] = str(tmp_path / ".env")
    verdict = await verifier.run_check(spec, env, before)
    assert verdict.status == "uncertain" and "denied" in verdict.reason


async def test_screen_check_requires_two_hashes(env: Evidence) -> None:
    check = {"type": "screen_changed"}
    after = orientation.Observation(screen_hash="new")
    assert (await verifier.run_check(check, env, after)).status == "ok"
    assert (await verifier.run_check(check, env, orientation.Observation())).status == "uncertain"


async def test_vision_disabled_does_not_capture_or_call_provider(env: Evidence) -> None:
    check = {"type": "llm_judge", "question": "Is the editor open?"}
    verdict = await verifier.run_check(check, env, env.before)
    assert verdict.status == "uncertain" and "sharing is off" in verdict.reason
    assert env.llm.calls == []


async def test_ui_text_is_read_locally(env: Evidence, monkeypatch: pytest.MonkeyPatch) -> None:
    def contains(hwnd: int, text: str) -> bool:
        assert (hwnd, text) == (20, "84")
        return True

    monkeypatch.setattr(verification_checks.uia_walk, "contains_text", contains)
    monkeypatch.setattr(verification_checks.win_api, "window_title", lambda hwnd: "Calculator")
    after = orientation.Observation(hwnd=20, title="Calculator")
    verdict = await verifier.run_check({"type": "text_visible", "text": "84"}, env, after)
    assert verdict.status == "ok" and '"84"' in verdict.reason


async def test_failed_action_increments_attempts(
    env: Evidence, monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def sample() -> orientation.Observation:
        return env.before

    monkeypatch.setattr(orientation, "sample", sample)
    state = TaskState("Open the editor", steps=[PlanStep(1, "Open it")])
    failure = ToolResult(ok=False, error="not found")
    call = ToolCall("c", "windows.open_app", {})
    verdict = await verifier.verify_action(state, call, failure, env)
    assert verdict and verdict.status == "failed"
    assert (state.steps[0].attempts, state.verify_failures) == (1, 1)


async def test_loop_requires_check_and_advances_automatically(
    env: Evidence, monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def sample() -> orientation.Observation:
        return orientation.Observation(title="Calculator")

    monkeypatch.setattr(orientation, "sample", sample)
    state = json.dumps({"kind": "task", "steps": [
        {"id": 1, "goal": "Find Calculator",
         "check": {"type": "window_title_contains", "value": "Calculator"}},
        {"id": 2, "goal": "Report"},
    ]})
    llm = ScriptedLLM([
        text_reply(state),
        tool_call_reply("meta.done", {"summary": "Premature"}),
        tool_call_reply("meta.wait", {"seconds": 0.01}, call_id="c2"),
        tool_call_reply("meta.done", {"summary": "Second step still pending"}, call_id="c3"),
        tool_call_reply("windows.list_windows", {}, call_id="c4"),
        tool_call_reply("meta.plan_update", {"step_id": 2, "status": "done",
                                             "note": "Checked the visible windows."}, "c5"),
        tool_call_reply("meta.done", {"summary": "Verified Calculator"}, call_id="c6"),
    ])
    goal = "Find Calculator and tell me what you see"
    await tasks_repo.create(env.ctx.db, id="verify", channel="test", input_text=goal)
    result = await agent_loop.run(goal, llm=llm, registry=env.registry, db=env.ctx.db,
                                  settings=env.ctx.settings, task_id="verify")
    assert result.summary.splitlines() == [
        "Verified Calculator", 'Verified: Foreground title includes "Calculator".',
    ]
    saved = await task_plans_repo.get(env.ctx.db, "verify")
    assert saved and saved["state"]["steps"][0]["status"] == "done"
    assert saved["state"]["steps"][1]["status"] == "done"
    assert "outstanding checks" in llm.calls[2]["messages"][-1]["content"]
    assert "VERIFY: ok" in llm.calls[3]["messages"][-1]["content"]
    assert "incomplete steps" in llm.calls[4]["messages"][-1]["content"]
