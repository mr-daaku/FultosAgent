"""tests/agent/test_scenarios.py — runs tests/agent/scenarios/*.yaml (14 §4).

Each YAML is an end-to-end task script: input text → scripted fake-LLM tool
calls → expected executed tool sequence + final reply + step budget. Fresh
temp DB and a real ToolRegistry per scenario; the gate runs for real.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from fultos.brain import agent_loop, orientation, verification_checks
from fultos.core.settings_types import AgentCfg, OrientCfg, PlanCfg
from fultos.storage.db import Database
from fultos.tools.base import ToolResult
from fultos.tools.registry import ToolRegistry
from tests.fakes.fake_llm import ScriptedLLM, text_reply, tool_call_reply

SCENARIOS = sorted((Path(__file__).parent / "scenarios").glob("*.yaml"))


class FakeSettings:
    def __init__(self) -> None:
        self.agent = SimpleNamespace(max_steps=40, max_task_seconds=600.0)
        self.security = SimpleNamespace(mode="normal")
        self.screen = SimpleNamespace(max_image_edge=320)


@pytest.mark.parametrize("path", SCENARIOS, ids=lambda p: p.stem)
async def test_scenario(path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec = yaml.safe_load(path.read_text(encoding="utf-8").replace("{tmp}", tmp_path.as_posix()))
    planned = spec.get("planner")
    replies = [text_reply(json.dumps(planned))] if planned else []
    replies.extend(
        tool_call_reply(step["tool"], step.get("args") or {}, call_id=f"c{i}")
        for i, step in enumerate(spec["fake_llm"], start=1)
    )
    llm = ScriptedLLM(replies)
    registry = ToolRegistry()
    assert registry.discover() == [], "tool discovery failed"

    executed: list[str] = []
    original = registry.execute
    simulated = spec.get("simulate", {})

    async def sample() -> orientation.Observation:
        return orientation.Observation(hwnd=42, title="Notepad", process="notepad.exe")

    if simulated:
        monkeypatch.setattr(orientation, "sample", sample)
        monkeypatch.setattr(verification_checks.win_api, "window_title", lambda hwnd: "Notepad")
        monkeypatch.setattr(verification_checks.uia_walk, "contains_text",
                            lambda hwnd, text: text == simulated.get("editor_text"))

    async def spy(name, args, ctx, timeout_s=None):  # type: ignore[no-untyped-def]
        executed.append(name)
        if name in simulated.get("tools", []):
            if name == "keyboard.hotkey" and args.get("keys") == ["ctrl", "s"]:
                (tmp_path / "test.txt").write_text(simulated["editor_text"], encoding="utf-8")
            return ToolResult(ok=True)
        return await original(name, args, ctx, timeout_s)

    registry.execute = spy  # type: ignore[method-assign]

    db = Database(tmp_path / "scenario.db")
    await db.connect()
    settings = FakeSettings()
    if spec.get("intelligence"):
        settings.agent = AgentCfg(plan=PlanCfg(enabled=bool(planned)),
                                  orient=OrientCfg(enabled=False))
    try:
        outcome = await agent_loop.run(
            spec["input"], llm=llm, registry=registry, db=db,
            settings=settings, task_id="scenario",
        )
    finally:
        await db.close()

    expect = spec["expect"]
    assert outcome.status == expect.get("status", "done"), outcome.summary
    assert executed == expect["tool_sequence"], f"executed: {executed}"
    assert expect["final_contains"] in outcome.summary
    assert outcome.steps <= expect["max_steps"], f"steps: {outcome.steps}"
    assert len(llm.calls) <= expect["max_steps"] + int(bool(planned))
