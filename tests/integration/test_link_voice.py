from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from fultos.channels.telegram.handlers import Deps, Notifier, command
from fultos.core.event_bus import EventBus
from fultos.security import gate
from fultos.storage.db import Database
from fultos.tools.base import Risk


@pytest.mark.parametrize("actor", ["link", "pc_voice", "voice"])
async def test_voice_and_link_cannot_approve_high_risk(tmp_path: Path, actor: str) -> None:
    db = Database(tmp_path / "link.db")
    await db.connect()
    try:
        decision = await gate.check("windows.close_app", {}, db=db, actor=actor,
                                    mode="trusted", base_risk=Risk.HIGH)
        assert not decision.allowed
        assert "Telegram or desktop approval" in decision.reason
    finally:
        await db.close()


async def test_link_controls_and_opt_in_mirroring() -> None:
    control = AsyncMock(return_value="Link is off.")
    messages = await command("/link off", Deps(link=control))
    control.assert_awaited_once_with("off")
    assert messages[0].text == "Link is off."
    send = AsyncMock()
    enabled = False
    notifier = Notifier(send_text=send, edit_text=AsyncMock(), mirror_link=lambda: enabled)
    notifier.chat_id = 1
    bus = EventBus()
    for topic in ("task.created", "task.finished", "ask_user.requested"):
        bus.subscribe(topic, notifier.handle)
    await bus.emit("task.created", channel="link")
    await bus.emit("ask_user.requested", channel="link", question="Private?")
    await bus.emit("task.finished", channel="link", status="done", summary="Done")
    send.assert_not_called()
    enabled = True
    await bus.emit("task.created", channel="link")
    await bus.emit("task.finished", channel="link", status="done", summary="Done")
    send.assert_awaited_once()
