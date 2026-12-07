"""T1.6 — telegram/handlers.py: routing, commands, Notifier progress edits (05 §5, 02 §4)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from fultos.channels.base import InboundMessage, OutboundEvent
from fultos.channels.telegram import handlers as h
from fultos.core.event_bus import Event
from fultos.storage.db import Database
from fultos.storage.repositories import audit_repo

OWNER_ID = 777


@pytest.fixture(autouse=True)
def owner_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OWNER_TELEGRAM_ID", str(OWNER_ID))


@pytest.fixture
async def db(tmp_path: Path):
    database = Database(tmp_path / "tg.db")
    await database.connect()
    yield database
    await database.close()


class Recorder:
    def __init__(self) -> None:
        self.inbound: list[InboundMessage] = []
        self.sent: list[tuple[int, str]] = []
        self.edits: list[tuple[int, int, str]] = []

    async def on_inbound(self, message: InboundMessage) -> None:
        self.inbound.append(message)

    async def send_text(self, chat_id: int, text: str) -> int | None:
        self.sent.append((chat_id, text))
        return len(self.sent)

    async def edit_text(self, chat_id: int, message_id: int, text: str) -> bool:
        self.edits.append((chat_id, message_id, text))
        return True


def make_deps(rec: Recorder, db: Database | None = None, **extra) -> h.Deps:
    return h.Deps(db=db, on_inbound=rec.on_inbound, **extra)


async def route_text(text: str, deps: h.Deps, *, user_id: int = OWNER_ID) -> list[OutboundEvent]:
    return await h.route(
        channel="telegram", user_ref="1", user_id=user_id,
        chat_type="private", text=text, deps=deps,
    )


# --- auth -------------------------------------------------------------------


async def test_stranger_is_dropped_and_audited(db: Database) -> None:
    rec = Recorder()
    events = await route_text("do something", make_deps(rec, db), user_id=999)
    assert events == [] and rec.inbound == []
    rows = await audit_repo.query(db, action="auth.denied")
    assert rows and rows[0]["target"] == "999"


async def test_group_chat_is_dropped_even_for_owner_id(db: Database) -> None:
    rec = Recorder()
    events = await h.route(
        channel="telegram", user_ref="-1", user_id=OWNER_ID,
        chat_type="group", text="hi", deps=make_deps(rec, db),
    )
    assert events == [] and rec.inbound == []


# --- text routing -----------------------------------------------------------


async def test_plain_text_submits_task_and_stays_silent(db: Database) -> None:
    rec = Recorder()
    events = await route_text("list my windows", make_deps(rec, db))
    assert events == []  # the task.created bus event sends the anchor
    assert len(rec.inbound) == 1
    assert rec.inbound[0].text == "list my windows"
    assert rec.inbound[0].channel == "telegram"
    assert await route_text("   ", make_deps(rec, db)) == []  # empty → silent


async def test_busy_task_queues_with_notice(db: Database) -> None:
    rec = Recorder()
    deps = make_deps(rec, db, is_busy=lambda: True)
    events = await route_text("second task", deps)
    assert len(events) == 1 and events[0].text == h.QUEUE_BUSY
    assert len(rec.inbound) == 1  # still queued (FIFO, 06 §9)


async def test_ask_user_answer_is_delivered_silently(db: Database) -> None:
    rec = Recorder()
    answers: list[str] = []
    deps = make_deps(rec, db, deliver=lambda text: answers.append(text) is None)
    events = await route_text("option B", deps)
    assert events == [] and answers == ["option B"]
    assert rec.inbound == []  # not a new task


# --- commands ---------------------------------------------------------------


async def test_status_stop_screenshot_and_help_commands(db: Database) -> None:
    async def status() -> str:
        return "Fultos: idle"

    async def stop() -> str:
        return "Nothing running."

    async def screenshot() -> str | None:
        return "data/screenshots/2026-12-06/x.png"

    rec = Recorder()
    deps = make_deps(rec, db, status=status, stop=stop, screenshot=screenshot)
    assert (await route_text("/start", deps))[0].text == h.HELP
    assert (await route_text("/status", deps))[0].text == "Fultos: idle"
    assert (await route_text("/stop", deps))[0].text == "Nothing running."
    saved = (await route_text("/screenshot", deps))[0]
    assert saved.kind == "text" and "x.png" in (saved.text or "")
    assert saved.image_path is None
    assert rec.inbound == []  # commands never become tasks


async def test_screenshot_failure_and_unknown_command(db: Database) -> None:
    rec = Recorder()
    failed = (await route_text("/screenshot", make_deps(rec, db)))[0]
    assert failed.kind == "error"
    unknown = (await route_text("/frobnicate", make_deps(rec, db)))[0]
    assert "Unknown command" in (unknown.text or "")


@pytest.mark.parametrize("message", ["Screen short  lo!", "Send me a screenshot"])
async def test_plain_text_screenshot_bypasses_llm(db: Database, message: str) -> None:
    rec = Recorder()
    screenshot = AsyncMock(return_value="data/screenshots/captured.png")
    events = await route_text(message, make_deps(rec, db, screenshot=screenshot))

    screenshot.assert_awaited_once_with()
    assert events[0].kind == "text" and screenshot.return_value in (events[0].text or "")
    assert events[0].image_path is None
    assert rec.inbound == []


@pytest.mark.parametrize("command_name", ["voice", "cursor"])
async def test_owner_can_toggle_pc_controls(db: Database, command_name: str) -> None:
    control = AsyncMock(return_value="PC setting changed.")
    deps = make_deps(Recorder(), db, **{command_name: control})
    assert await route_text(f"/{command_name} off", deps, user_id=999) == []
    events = await route_text(f"/{command_name} off", deps)
    control.assert_awaited_once_with("off")
    assert events[0].text == "PC setting changed."


# --- Notifier (02 §4 task flow) ---------------------------------------------


async def test_notifier_anchor_progress_and_final_edit() -> None:
    rec = Recorder()
    notifier = h.Notifier(send_text=rec.send_text, edit_text=rec.edit_text)
    notifier.chat_id = 5

    await notifier.handle(Event(type="task.created", task_id="t1"))
    assert rec.sent == [(5, "👀 On it…")]
    assert "t1" in notifier._anchors

    notifier._last_edit = 0.0  # pretend the rate-limit window has passed
    await notifier.handle(
        Event(type="task.progress", task_id="t1",
              data={"step": 3, "tool": "mouse.click", "msg": "mouse.click"})
    )
    assert len(rec.edits) == 1 and "click" in rec.edits[0][2] and "step 3" in rec.edits[0][2]

    # second progress inside the 1.2 s window is dropped (05 §5 rate limit)
    await notifier.handle(
        Event(type="task.progress", task_id="t1", data={"step": 4, "tool": "mouse.click"})
    )
    assert len(rec.edits) == 1

    notifier._last_edit = 0.0  # avoid sleeping in the test
    await notifier.handle(
        Event(type="task.finished", task_id="t1",
              data={"status": "done", "summary": "Listed your windows."})
    )
    assert rec.edits[-1][2].startswith("✅ Done")
    assert "Listed your windows." in rec.edits[-1][2]
    assert "t1" not in notifier._anchors  # anchor consumed


async def test_notifier_failed_and_cancelled_statuses() -> None:
    rec = Recorder()
    notifier = h.Notifier(send_text=rec.send_text, edit_text=rec.edit_text)
    notifier.chat_id = 5
    await notifier.handle(Event(type="task.failed", task_id="t2",
                                data={"status": "failed", "summary": "LLM error: boom"}))
    assert rec.sent[-1][1].startswith("❌ Couldn't finish: LLM error: boom")
    await notifier.handle(Event(type="task.finished", task_id="t3",
                                data={"status": "cancelled", "summary": "x"}))
    assert rec.sent[-1][1] == "⏹ Task stopped."


async def test_notifier_without_chat_anchor_and_ask_user() -> None:
    rec = Recorder()
    notifier = h.Notifier(send_text=rec.send_text, edit_text=rec.edit_text)
    await notifier.handle(Event(type="task.created", task_id="t1"))
    assert rec.sent == []  # no chat yet → silent
    notifier.chat_id = 5
    await notifier.handle(Event(type="task.finished", task_id="ghost",
                                data={"status": "done", "summary": "ok"}))
    assert rec.sent[-1][1] == "✅ Done — ok"  # no anchor → plain reply
    await notifier.handle(
        Event(type="ask_user.requested", task_id="t1", data={"question": "Retry?"})
    )
    assert rec.sent[-1][1] == "❓ Retry?"  # question reaches the owner too
