from pathlib import Path
from types import SimpleNamespace

import pytest

from fultos.brain import agent_loop, context_builder
from fultos.core.settings_types import AgentCfg, DesktopCfg, OrientCfg, PlanCfg, ScreenCfg
from fultos.drivers.desktop.agent_desktop import AgentDesktop
from fultos.integrations.openai_compat import ToolCall
from fultos.storage.db import Database
from fultos.storage.repositories import audit_repo
from fultos.tools.base import Risk, ToolContext
from fultos.tools.registry import ToolRegistry
from tests.fakes.fake_llm import ScriptedLLM, text_reply, tool_call_reply

FAKE = Path(__file__).resolve().parents[3] / "fakes" / "fake_agent_desktop.py"
DESKTOP_TOOLS = {"desktop.snapshot", "desktop.find", "desktop.get", "desktop.wait"}


@pytest.fixture
async def backend() -> AgentDesktop:
    cfg = DesktopCfg(binary=str(FAKE), backend="agent_desktop", snapshot_max_rows=1)
    adapter = AgentDesktop(cfg)
    assert (await adapter.probe()).status == "ok"
    return adapter


@pytest.fixture
def registry() -> ToolRegistry:
    registry = ToolRegistry()
    assert not registry.discover()
    return registry


async def test_snapshot_bounded_and_untrusted(
    backend: AgentDesktop, registry: ToolRegistry,
) -> None:
    ctx = ToolContext(drivers=backend)
    call = ToolCall("s", "desktop.snapshot", {"app": "Notepad", "skeleton": True})
    result = await registry.execute(call.name, call.arguments, ctx)
    assert result.ok and result.data["truncated"] is True
    assert len(result.data["rows"]) == 1
    assert set(result.data["rows"][0]) == {"ref", "name", "role"}
    text = context_builder.tool_message(call, result)["content"]
    assert text.startswith('<untrusted_data source="desktop.snapshot">')
    assert text.count("</untrusted_data>") == 1
    assert "private fixture text" not in text


async def test_find_get_wait_and_per_task_refs(
    backend: AgentDesktop, registry: ToolRegistry,
) -> None:
    ctx = ToolContext(drivers=backend)
    found = await registry.execute("desktop.find", {"role": "Edit"}, ctx)
    assert found.ok and found.data["rows"][0]["ref"] == "@snap:e2"
    args = {"ref": "@snap:e2"}
    result = await registry.execute("desktop.get", args, ctx)
    assert result.ok and result.data["element"]["role"] == "Edit"
    assert "value" not in result.data["element"]
    foreign = await registry.execute("desktop.get", args, ToolContext(drivers=backend))
    assert not foreign.ok and "STALE_REF" in foreign.error
    ctx.settings = SimpleNamespace(screen=ScreenCfg(share_with_models=True))
    result = await registry.execute("desktop.get", args, ctx)
    assert result.data["element"]["value"] == "private fixture text"
    good = await registry.execute("desktop.wait", {"ref": "@snap:e2", "timeout_s": 15}, ctx)
    bad = await registry.execute("desktop.wait", {"ref": "@snap:e2", "timeout_s": 16}, ctx)
    assert good.ok and good.data["matched"] and not bad.ok


async def test_missing_backend_hidden_and_falls_back(registry: ToolRegistry) -> None:
    settings = SimpleNamespace(agent=AgentCfg(plan=PlanCfg(enabled=False),
                                              orient=OrientCfg(enabled=False)))
    llm = ScriptedLLM([text_reply("Ready")])
    await agent_loop.run("hello", llm=llm, db=None, settings=settings, registry=registry)
    names = {schema["function"]["name"] for schema in llm.calls[0]["tools"]}
    assert not DESKTOP_TOOLS.intersection(names)
    assert {"windows.ui_tree", "windows.ui_click"} <= names
    missing = await registry.execute("desktop.snapshot", {"app": "Notepad"}, ToolContext())
    assert not missing.ok and "native Windows tools" in missing.error


async def test_fake_backend_tools_are_advertised_and_gated(
    backend: AgentDesktop, registry: ToolRegistry, tmp_path: Path,
) -> None:
    assert all(registry.get(name).risk is Risk.SAFE for name in DESKTOP_TOOLS)
    settings = SimpleNamespace(agent=AgentCfg(plan=PlanCfg(enabled=False),
                                              orient=OrientCfg(enabled=False)))
    llm = ScriptedLLM([
        tool_call_reply("desktop.snapshot", {"app": "Notepad"}),
        tool_call_reply("desktop.get", {"ref": "@snap:e1"}, call_id="read"),
        tool_call_reply("meta.done", {"summary": "Read UI"}, call_id="end"),
    ])
    db = Database(tmp_path / "desktop.db")
    await db.connect()
    try:
        result = await agent_loop.run("Read Notepad controls", llm=llm, db=db, settings=settings,
                                      registry=registry, ctx=ToolContext(drivers=backend))
        audit = await audit_repo.query(db, action="gate.allow", limit=10)
    finally:
        await db.close()
    assert result.status == "done"
    names = {schema["function"]["name"] for schema in llm.calls[0]["tools"]}
    assert DESKTOP_TOOLS <= names
    assert {row["target"] for row in audit} >= {"desktop.snapshot", "desktop.get"}
    assert '<untrusted_data source="desktop.get">' in llm.calls[2]["messages"][-1]["content"]
