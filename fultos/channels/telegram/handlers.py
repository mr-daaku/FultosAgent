"""telegram/handlers.py — inbound routing + outbound task notifications (05 §5, 02 §4).

`route()` turns one authorized owner message into the OutboundEvents the bot
sends (pure async, no PTB types, no network): commands `/start /status /stop
/screenshot`, busy-queue notice, meta.ask_user answer delivery. `Notifier`
renders the task bus events: 👀 anchor on task.created, rate-limited ▶ progress
edits (≤1 per 1.2 s, 05 §5), ✅/❌/⏹ final edit on task.finished/failed.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fultos.channels.base import InboundMessage, OutboundEvent
from fultos.channels.telegram import auth as tg_auth
from fultos.core.event_bus import Event
from fultos.storage.db import Database

EDIT_GAP_S = 1.2  # 05 §5: progress message edits ≤ 1×/1.2 s

HELP = (
    "Fultos — your PC agent. Send a task as plain text.\n"
    "Commands:\n"
    "/status — current task + state\n"
    "/plan — show the active plan\n"
    "/stop — cancel the running task\n"
    "/screenshot — save a screenshot on the PC\n"
    "/voice on|off — turn PC speech on or off\n"
    "/cursor on|off — show or hide the virtual cursor\n"
    "/link status|regen|off — manage LAN Link\n"
    "/start — this help"
)
QUEUE_BUSY = "Task chal raha hai — queue karun, ya stop karke naya shuru karun?"
SCREENSHOT_REQUEST = re.compile(
    r"(?:please )?(?:take (?:a )?|send (?:me )?(?:a )?|ek )?"
    r"screen ?sh(?:ot|ort)(?: (?:lo|le lo|bhejo|bhej do|please))?"
)


@dataclass
class Deps:
    """Core-side callbacks wired by core/app.py (03 §3: channels talk to core)."""

    db: Database | None = None
    on_inbound: Callable[[InboundMessage], Awaitable[None]] | None = None
    status: Callable[[], Awaitable[str]] | None = None
    plan: Callable[[], Awaitable[str]] | None = None
    stop: Callable[[], Awaitable[str]] | None = None
    screenshot: Callable[[], Awaitable[str | None]] | None = None
    voice: Callable[[str], Awaitable[str]] | None = None
    cursor: Callable[[str], Awaitable[str]] | None = None
    link: Callable[[str], Awaitable[str]] | None = None
    mirror_link: Callable[[], bool] | None = None
    deliver: Callable[[str], bool] | None = None  # meta.ask_user reply (T1.6)
    is_busy: Callable[[], bool] | None = None


async def route(
    *,
    channel: str,
    user_ref: str,
    user_id: int | None,
    chat_type: str | None,
    text: str,
    deps: Deps,
) -> list[OutboundEvent]:
    """One inbound text → events to send (empty list = stay silent)."""
    if not await tg_auth.authorize(user_id, chat_type, deps.db):
        return []
    text = text.strip()
    if not text:
        return []
    if text.startswith("/"):
        return await command(text, deps)
    if SCREENSHOT_REQUEST.fullmatch(" ".join(text.casefold().rstrip(".!?").split())):
        return await command("/screenshot", deps)
    if deps.deliver is not None and deps.deliver(text):
        return []  # answered a parked meta.ask_user — silent, loop continues
    busy = deps.is_busy is not None and deps.is_busy()
    if deps.on_inbound is not None:
        await deps.on_inbound(
            InboundMessage(channel=channel, user_ref=user_ref, text=text)
        )
    if busy:
        return [OutboundEvent(kind="text", text=QUEUE_BUSY)]
    return []  # the task.created bus event sends the "👀 On it" anchor


async def command(text: str, deps: Deps) -> list[OutboundEvent]:
    """Owner slash-commands (09 T1.6)."""
    parts = text.split(maxsplit=1)
    name = parts[0].split("@")[0].lower()
    if name in ("/start", "/help"):
        return [OutboundEvent(kind="text", text=HELP)]
    if name in ("/status", "/plan"):
        view = deps.plan if name == "/plan" else deps.status
        fallback = "No active plan." if name == "/plan" else "Status not wired yet."
        body = await view() if view else fallback
        return [OutboundEvent(kind="text", text=body)]
    if name == "/stop":
        body = await deps.stop() if deps.stop else "Stop not wired yet."
        return [OutboundEvent(kind="text", text=body)]
    if name == "/screenshot":
        path = await deps.screenshot() if deps.screenshot else None
        if path:
            return [OutboundEvent(kind="text", text=f"Screenshot saved on the PC.\n{path}")]
        return [OutboundEvent(kind="error", text="Screenshot failed.")]
    if name in ("/voice", "/cursor", "/link"):
        option = parts[1].lower() if len(parts) == 2 else ""
        control = {"/voice": deps.voice, "/cursor": deps.cursor, "/link": deps.link}[name]
        body = await control(option) if control else f"{name[1:].capitalize()} is unavailable."
        return [OutboundEvent(kind="text", text=body)]
    return [OutboundEvent(kind="text", text=f"Unknown command: {name} — try /start")]


class Notifier:
    """Bus events → Telegram messages: anchor → progress edits → final (02 §4)."""

    def __init__(
        self,
        *,
        send_text: Callable[[int, str], Awaitable[int | None]],
        edit_text: Callable[[int, int, str], Awaitable[bool]],
        mirror_link: Callable[[], bool] | None = None,
    ) -> None:
        self._send_text = send_text
        self._edit_text = edit_text
        self._mirror_link = mirror_link
        self.chat_id: int | None = None
        self._anchors: dict[str, int] = {}  # task_id → message being edited
        self._last_edit = 0.0

    async def handle(self, event: Event) -> None:
        """Bus handler (03 §9). No chat yet → nothing to narrate."""
        if self.chat_id is None:
            return
        chat = self.chat_id
        channel = event.data.get("channel")
        if channel in ("link", "pc_voice", "voice"):
            if (channel == "link" and self._mirror_link and self._mirror_link()
                    and event.type in ("task.finished", "task.failed")):
                await self._finalize(event)
            return
        if event.type == "task.created":
            mid = await self._send_text(chat, "👀 On it…")
            if mid is not None and event.task_id:
                self._anchors[str(event.task_id)] = mid
        elif event.type == "task.progress":
            data = event.data
            tool = str(data.get("tool") or "").split(".")[-1].replace("_", " ")
            text = data.get("plan") or f"▶ {tool}… (step {data.get('step', '?')})"
            await self._edit(event, text)
        elif event.type in ("task.finished", "task.failed"):
            await self._finalize(event)
        elif event.type == "ask_user.requested":
            await self._send_text(chat, f"❓ {event.data.get('question', '')}")

    async def _edit(self, event: Event, text: str) -> None:
        mid = self._anchors.get(str(event.task_id))
        if mid is None or self.chat_id is None:
            return
        if time.monotonic() - self._last_edit < EDIT_GAP_S:
            return  # over the rate limit — drop; the final edit still lands
        if await self._edit_text(self.chat_id, mid, text):
            self._last_edit = time.monotonic()

    async def _finalize(self, event: Event) -> None:
        status = str(event.data.get("status") or "")
        summary = str(event.data.get("summary") or "")
        if status == "cancelled":
            text = "⏹ Task stopped."
        elif status == "paused":
            text = "⏸ Task paused."
        elif event.type == "task.failed":
            text = f"❌ Couldn't finish: {summary or 'unknown error'}"
        else:
            text = f"✅ Done — {summary}"
        task_id = str(event.task_id)
        chat = self.chat_id
        if chat is None:
            return
        mid = self._anchors.pop(task_id, None)
        if mid is None:
            await self._send_text(chat, text)  # no anchor → plain reply
            return
        wait = EDIT_GAP_S - (time.monotonic() - self._last_edit)
        if wait > 0:
            await asyncio.sleep(wait)  # final message must land (not be dropped)
        if await self._edit_text(chat, mid, text):
            self._last_edit = time.monotonic()
        else:  # anchor deleted/unchanged → fall back to a fresh message
            await self._send_text(chat, text)
