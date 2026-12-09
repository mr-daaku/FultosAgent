import json
from pathlib import Path
from types import SimpleNamespace

from fultos.brain import agent_loop
from fultos.core.settings_types import AgentCfg, OrientCfg, SecurityCfg
from fultos.storage.db import Database
from fultos.storage.repositories import task_plans_repo, tasks_repo
from fultos.tools.registry import ToolRegistry
from tests.fakes.fake_llm import ScriptedLLM, text_reply, tool_call_reply


async def test_failed_action_replans_and_persists_both_verified_outputs(tmp_path: Path) -> None:
    first, second = tmp_path / "first.txt", tmp_path / "second.txt"
    first.write_text("First report", encoding="utf-8")
    second.write_text("Second report", encoding="utf-8")
    goal = "Read the first and second report files and summarize both."
    draft = json.dumps({"kind": "task", "steps": [
        {"id": 1, "goal": "Read first report"}, {"id": 2, "goal": "Read second report"},
        {"id": 3, "goal": "Report the sentences from both file reads"},
    ]})
    reconsider = json.dumps({"diagnosis": "The path is wrong", "new_how": "Use the full path",
                             "replan": True})
    llm = ScriptedLLM([
        text_reply(draft),
        tool_call_reply("meta.done", {"summary": "Premature"}, "done-early"),
        tool_call_reply("files.read_file", {"path": str(tmp_path / "absent.txt")}, "read-bad-1"),
        tool_call_reply("files.read_file", {"path": str(tmp_path / "wrong.txt")}, "read-bad-2"),
        text_reply(reconsider), text_reply(draft),
        tool_call_reply("files.read_file", {"path": str(first)}, "read-first"),
        tool_call_reply("meta.plan_update", {"step_id": 4, "status": "done",
                                             "note": "First report"}, "step-first"),
        tool_call_reply("files.read_file", {"path": str(second)}, "read-second"),
        tool_call_reply("meta.plan_update", {"step_id": 5, "status": "done",
                                             "note": "Second report"}, "step-second"),
        tool_call_reply("meta.done", {"summary": "First report. Second report."}, "done"),
    ])
    settings = SimpleNamespace(agent=AgentCfg(orient=OrientCfg(enabled=False)),
                               security=SecurityCfg())
    registry = ToolRegistry()
    assert not registry.discover()
    db = Database(tmp_path / "qa.db")
    await db.connect()
    try:
        await tasks_repo.create(db, id="qa", channel="dev", input_text=goal)
        outcome = await agent_loop.run(goal, llm=llm, registry=registry, db=db,
                                       settings=settings, task_id="qa")
        row = await task_plans_repo.get(db, "qa")
        assert outcome.status == "done", outcome.summary
        assert row
        state = row["state"]
        assert state["replans"] == 1 and state["max_iterations"] == 15
        assert state["iteration_count"] == outcome.steps
        assert [row["result"] for row in state["steps"]] == [
            "First report", "Second report", "First report. Second report.",
        ]
        assert "incomplete steps" in state["history"][0]["observation"]
        failed = [entry for entry in state["history"] if not entry["ok"]]
        assert [entry["step_id"] for entry in failed] == [1, 1, 1]
        assert any("First report" in event["observation"] and event["arguments"]["path"]
                   for event in state["history"] if event["action"] == "files.read_file"
                   and event["ok"])
    finally:
        await db.close()
