"""T1.6 e2e — Telegram message → task → reply (09 T1.6 check, 14 §1).

Real TaskManager + real agent loop + real gate + real registry; only the LLM
(scripted) and the Telegram transport (collected) are fakes. Covers the owner
flow, the non-owner silent drop, and a command round-trip.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from telegram import Chat, Message, Update, User

from fultos.channels.telegram import handlers as h
from fultos.channels.telegram.bot import TelegramChannel
from fultos.channels.voice.tts import Speaker
from fultos.core.event_bus import EventBus
from fultos.core.task_manager import TaskManager
from fultos.drivers.windows import speech
from fultos.security import auth as sec_auth
from fultos.storage.db import Database
from fultos.tools.registry import ToolRegistry
from fultos.tools.screen import screenshot
from tests.fakes.fake_llm import ScriptedLLM, tool_call_reply

OWNER_ID = 424242


class FakeSettings:
    def __init__(self) -> None:
        self.agent = SimpleNamespace(
            max_steps=10, max_task_seconds=60.0, progress_mode="key_steps"
        )
        self.security = SimpleNamespace(mode="normal")
        self.screen = SimpleNamespace(max_image_edge=320)


class FakeChannel(TelegramChannel):
    """Transport faked: collects sent/edited text instead of Telegram (14 §2)."""

    def __init__(self, *, bus: EventBus, deps: h.Deps) -> None:
        super().__init__(bus=bus, deps=deps)
        self.sent: list[str] = []
        self.edits: list[str] = []

    async def _out_text(self, chat_id: int, text: str) -> int | None:
        self.sent.append(text)
        return len(self.sent)

    async def _out_edit(self, chat_id: int, message_id: int, text: str) -> bool:
        self.edits.append(text)
        return True

    async def _out_image(self, chat_id: int, path: str) -> None:
        self.sent.append(f"IMG:{path}")

    async def _out_typing(self, chat_id: int) -> None:
        self.sent.append("TYPING")


def make_update(text: str, *, user_id: int = OWNER_ID, chat_type: str = "private") -> Update:
    return Update(
        update_id=1,
        message=Message(
            message_id=1,
            date=datetime.now(UTC),
            chat=Chat(id=OWNER_ID if chat_type == "private" else -100, type=chat_type),
            from_user=User(id=user_id, is_bot=False, first_name="Owner"),
            text=text,
        ),
    )


@pytest.fixture(autouse=True)
def owner_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OWNER_TELEGRAM_ID", str(OWNER_ID))
    sec_auth.reset_denied()


@pytest.fixture
async def db(tmp_path: Path):
    database = Database(tmp_path / "e2e.db")
    await database.connect()
    yield database
    await database.close()


async def _wait_status(db: Database, *statuses: str, timeout: float = 5.0) -> dict:
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        row = await db.fetchone(
            "SELECT * FROM tasks ORDER BY created_at DESC, id DESC LIMIT 1"
        )
        if row and row["status"] in statuses:
            return dict(row)
        await asyncio.sleep(0.01)
    raise AssertionError(f"task never reached {statuses}")


def build_stack(db: Database, llm: ScriptedLLM) -> tuple[TaskManager, FakeChannel]:
    bus = EventBus()
    registry = ToolRegistry()
    assert registry.discover() == []
    manager = TaskManager(
        db, settings=FakeSettings(), bus=bus, llm=llm, registry=registry
    )

    async def on_inbound(message) -> None:
        await manager.submit(
            message.text, channel=message.channel, user_ref=message.user_ref
        )

    async def status() -> str:
        return "Fultos: idle"

    deps = h.Deps(
        db=db,
        on_inbound=on_inbound,
        status=status,
        deliver=manager.deliver_answer,
        is_busy=lambda: manager.active_task_id() is not None,
    )
    channel = FakeChannel(bus=bus, deps=deps)
    return manager, channel


async def _wait_reply(channel: FakeChannel, timeout: float = 5.0) -> str:
    """Wait for the ✅/❌/⏹ owner reply (task.finished is emitted after the DB row)."""
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        for text in [*channel.edits, *channel.sent]:
            if text.startswith(("✅", "❌", "⏹")):
                return text
        await asyncio.sleep(0.01)
    raise AssertionError(f"no reply; edits={channel.edits} sent={channel.sent}")


async def test_message_to_task_to_reply(db: Database) -> None:
    """The T1.6 check: owner message → task runs →✅ reply lands in the chat."""
    llm = ScriptedLLM([
        tool_call_reply("windows.list_windows", {}),
        tool_call_reply("meta.done", {"summary": "Listed your open windows."}, "c2"),
    ])
    manager, channel = build_stack(db, llm)
    await channel.start(polling=False)
    manager.start()
    try:
        await channel._dispatch(make_update("list my windows"), None)
        row = await _wait_status(db, "done", "failed")
        reply = await _wait_reply(channel)
    finally:
        await manager.stop()
        await channel.stop()

    assert row["status"] == "done", row["error"]
    assert row["summary"] == "Listed your open windows."
    assert any("👀 On it" in text for text in channel.sent)  # task.created anchor
    assert reply.startswith("✅ Done") and "Listed your open windows." in reply
    assert channel._notifier.chat_id == OWNER_ID


async def test_stranger_message_gets_silent_drop_and_audit(db: Database) -> None:
    llm = ScriptedLLM([])
    manager, channel = build_stack(db, llm)
    await channel.start(polling=False)
    manager.start()
    try:
        await channel._dispatch(make_update("hack me", user_id=999), None)
        await asyncio.sleep(0.05)
    finally:
        await manager.stop()
        await channel.stop()

    assert channel.sent == [] and channel.edits == []
    assert channel._notifier.chat_id is None  # stranger never becomes the chat
    assert manager.active_task_id() is None
    row = await db.fetchone(
        "SELECT * FROM audit_log WHERE action = 'auth.denied' ORDER BY id DESC LIMIT 1"
    )
    assert row is not None and row["target"] == "999"


async def test_status_command_round_trip(db: Database) -> None:
    llm = ScriptedLLM([])
    manager, channel = build_stack(db, llm)
    await channel.start(polling=False)
    try:
        await channel._dispatch(make_update("/status"), None)
    finally:
        await channel.stop()
    assert channel.sent == ["Fultos: idle"]  # command answered, no task created
    row = await db.fetchone("SELECT COUNT(*) AS n FROM tasks")
    assert row is not None and row["n"] == 0


async def test_screenshot_tool_saves_to_pc(db: Database, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(screenshot.capture, "grab", lambda _region: Image.new("RGB", (24, 24)))
    monkeypatch.setattr(screenshot.paths, "screenshot_dir", lambda _date: tmp_path)
    llm = ScriptedLLM([
        tool_call_reply("screen.screenshot", {}),
        tool_call_reply("meta.done", {"summary": "Screenshot captured."}, "c2"),
    ])
    manager, channel = build_stack(db, llm)
    await channel.start(polling=False)
    manager.start()
    try:
        await channel._dispatch(make_update("capture the screen and tell me when done"), None)
        assert "Screenshot captured." in await _wait_reply(channel)
    finally:
        await manager.stop()
        await channel.stop()

    assert not any(text.startswith("IMG:") for text in channel.sent)
    photos = list(tmp_path.glob("*.png"))
    assert len(photos) == 1
    with Image.open(photos[0]) as photo:
        assert photo.size == (24, 24)


async def test_voice_toggle_controls_pc_playback(db: Database, monkeypatch) -> None:
    spoken: list[str] = []
    monkeypatch.setattr(speech, "available", lambda: True)
    monkeypatch.setattr(speech, "speak", lambda text, interrupted: spoken.append(text))
    bus = EventBus()
    speaker = Speaker(db)
    bus.subscribe("task.finished", speaker.on_task)
    channel = FakeChannel(bus=bus, deps=h.Deps(db=db, voice=speaker.command))
    await channel.start(polling=False)
    try:
        assert await speaker.status() == "on"
        await channel._dispatch(make_update("/voice off"), None)
        await bus.emit("task.finished", status="done", summary="Muted.")
        await channel._dispatch(make_update("/voice on"), None)
        await bus.emit("task.finished", status="done", channel="telegram",
                       summary="Notepad is open. https://example.invalid/")
        assert speaker._job is not None
        await speaker._job
    finally:
        await speaker.stop()
        await channel.stop()

    assert spoken == ["Notepad is open."]
