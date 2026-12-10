import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from fultos.brain import agent_loop, planner
from fultos.brain.orientation import Observation
from fultos.core.settings_types import AgentCfg, OrientCfg, PlanCfg
from fultos.storage.db import Database
from fultos.storage.repositories import audit_repo, task_plans_repo, tasks_repo
from fultos.tools.registry import ToolRegistry
from tests.fakes.fake_llm import ScriptedLLM, text_reply, tool_call_reply


def _task(*goals: str) -> str:
    return json.dumps({
        "kind": "task",
        "assumptions": ["Keep existing files"],
        "steps": [{"id": i, "goal": goal} for i, goal in enumerate(goals, start=1)],
    })


@pytest.mark.parametrize("text", ["hii!", "screenshot lo", "open Notepad", "what is SQLite?"])
def test_needs_no_plan(text: str) -> None:
    assert not planner.needs_plan(text)


@pytest.mark.parametrize(
    "text", ["notepad kholo aur hello likho", "save a copy", "Downloads kholo"],
)
def test_needs_plan_on_pc_action(text: str) -> None:
    assert planner.needs_plan(text)


async def test_planner_repairs_json_and_includes_observation() -> None:
    fenced = f'```json\n{_task("Open app", "Read result")}\n```'
    llm = ScriptedLLM([text_reply("malformed"), text_reply(fenced)])
    context = planner.PlannerContext([], Observation(title="<Editor>"), ["Saved preference"])
    result = await planner.make_plan(llm, PlanCfg(), "Open editor and read result", context)
    assert result is not None and len(result.steps) == 2
    first, repair = llm.calls
    assert first["role"] == "reasoning" and first["temperature"] == 0.2
    assert "&lt;Editor&gt;" in first["messages"][1]["content"]
    assert "Saved preference" in first["messages"][1]["content"]
    assert "Repair" in repair["messages"][-1]["content"]


@pytest.fixture
async def stored_task(tmp_path: Path):
    db = Database(tmp_path / "planner.db")
    await db.connect()
    await tasks_repo.create(db, id="plan", channel="test", input_text="Read the PC and report")
    try:
        yield db
    finally:
        await db.close()


async def _run(llm: ScriptedLLM, db: Database) -> agent_loop.LoopOutcome:
    registry = ToolRegistry()
    assert not registry.discover()
    return await agent_loop.run(
        "Read the PC and report", llm=llm, registry=registry, db=db, task_id="plan",
        settings=SimpleNamespace(agent=AgentCfg(orient=OrientCfg(enabled=False))),
    )


async def test_invalid_plan_falls_back_to_executor(stored_task: Database) -> None:
    llm = ScriptedLLM([
        text_reply(_task("Too small")), text_reply("oops"),
        tool_call_reply("windows.list_windows", {}, "fallback-read"),
        tool_call_reply("meta.plan_update", {"step_id": 1, "status": "done",
                                             "note": "Read the open windows."}, "fallback-check"),
        tool_call_reply("meta.done", {"summary": "Reported"}, "fallback-done"),
    ])
    outcome = await _run(llm, stored_task)
    assert outcome.status == "done" and outcome.steps == 3
    assert len(llm.calls) == 5 and "[>] 1" in llm.calls[2]["messages"][0]["content"]


def test_native_json_array_does_not_drop_a_step_with_a_repeated_check() -> None:
    check = {"type": "window_title_contains", "value": "Calculator"}
    steps = [{"id": 1, "goal": "Open Calculator", "check": check},
             {"id": 2, "goal": "Enter the expression", "check": check}]
    result = planner._parse(json.dumps(steps), 2, 12)
    assert result.steps[0].check and result.steps[1].check is None


async def test_meta_tools_update_and_revise_only_remaining_steps(stored_task: Database) -> None:
    llm = ScriptedLLM([
        text_reply(_task("First result", "Old approach")),
        tool_call_reply("windows.list_windows", {}, "observe-first"),
        tool_call_reply("meta.plan_update", {"step_id": 1, "status": "done", "note": "Read"}),
        tool_call_reply("meta.replan", {"reason": "Second approach unavailable"}, call_id="c2"),
        text_reply(_task("New approach")),
        tool_call_reply("system.system_info", {}, "observe-second"),
        tool_call_reply("meta.plan_update", {"step_id": 3, "status": "done", "note": "Observed"}),
        tool_call_reply("meta.done", {"summary": "Reported"}, call_id="c3"),
    ])
    assert (await _run(llm, stored_task)).status == "done"
    saved = await task_plans_repo.get(stored_task, "plan")
    assert saved and saved["state"]["replans"] == 1
    first, second = saved["state"]["steps"]
    assert (first["status"], first["note"], second["goal"]) == ("done", "Read", "New approach")
    rows = await audit_repo.query(stored_task, action="gate.allow", limit=10)
    assert {row["target"] for row in rows} >= {"meta.plan_update", "meta.replan"}


async def test_planner_and_executor_see_playbooks(stored_task: Database) -> None:
    registry = ToolRegistry()
    registry.discover()
    llm = ScriptedLLM([text_reply(_task("Open Notepad", "Verify")), text_reply("Reported")])
    await agent_loop.run(
        "Notepad kholo aur hello likho, phir wahi text verify karo",
        llm=llm, registry=registry, db=stored_task,
        settings=SimpleNamespace(agent=AgentCfg(orient=OrientCfg(enabled=False))), task_id="plan",
    )
    assert "notepad-write-save" in llm.calls[0]["messages"][1]["content"]
    assert "HINTS: notepad-write-save" in llm.calls[1]["messages"][0]["content"]
