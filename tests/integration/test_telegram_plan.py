import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from fultos.channels.telegram import handlers
from fultos.core.app import FultosApp
from fultos.core.event_bus import EventBus
from fultos.core.settings_types import AgentCfg, OrientCfg
from fultos.core.task_manager import TaskManager
from fultos.core.telegram_commands import TelegramCommands
from fultos.integrations.openai_compat import ChatReply
from fultos.security import auth
from fultos.storage.db import Database
from fultos.tools.registry import ToolRegistry
from tests.fakes.fake_llm import ScriptedLLM, text_reply, tool_call_reply
from tests.integration.test_telegram_flow import OWNER_ID, FakeChannel, _wait_reply, make_update


async def test_owner_sees_checklist_plan_and_position(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OWNER_TELEGRAM_ID", str(OWNER_ID))
    monkeypatch.setattr(handlers, "EDIT_GAP_S", 0)
    auth.reset_denied()
    held = asyncio.Event()
    release = asyncio.Event()

    class HeldLLM(ScriptedLLM):
        async def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> ChatReply:
            if len(self.calls) == 3:
                held.set()
                await release.wait()
            return await super().chat(messages, **kwargs)

    draft = json.dumps({"kind": "task", "steps": [
        {"id": 1, "goal": "Inspect window list"},
        {"id": 2, "goal": "Report open apps from the window list"},
    ]})
    llm = HeldLLM([
        text_reply(draft),
        tool_call_reply("windows.list_windows", {}, "observe"),
        tool_call_reply("meta.plan_update", {"step_id": 1, "status": "done", "note": "Listed"}),
        tool_call_reply("meta.done", {"summary": "Checked"}, call_id="last"),
    ])
    app = FultosApp()
    app.db = Database(tmp_path / "tg-plan.db")
    app.bus = EventBus()
    app.registry = ToolRegistry()
    app.registry.discover()
    app.settings = SimpleNamespace(agent=AgentCfg(orient=OrientCfg(enabled=False)),
                                   security=SimpleNamespace(mode="normal"))
    await app.db.connect()
    app.manager = TaskManager(
        app.db, settings=app.settings, bus=app.bus, llm=llm, registry=app.registry,
    )
    channel = FakeChannel(bus=app.bus, deps=TelegramCommands(app).deps())
    await channel.start(polling=False)
    app.manager.start()
    try:
        await channel._dispatch(make_update("Inspect windows and report open apps"), None)
        await asyncio.wait_for(held.wait(), 5)
        assert any("✅ 1 Inspect window list\n▶ 2" in text for text in channel.edits)
        await channel._dispatch(make_update("/plan"), None)
        assert "<task_state>" in channel.sent[-1] and "[>] 2" in channel.sent[-1]
        await channel._dispatch(make_update("/status"), None)
        assert "step 2/2" in channel.sent[-1]
        assert channel.sent.count("👀 On it…") == 1
        release.set()
        assert await _wait_reply(channel) == "✅ Done — Checked"
    finally:
        await channel.stop()
        await app.manager.stop()
        await app.db.close()
