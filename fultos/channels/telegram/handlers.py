"""telegram/handlers.py — inbound routing + outbound task notifications (05 §5, 02 §4).

`route()` turns one authorized owner message into the OutboundEvents the bot
sends. It handles commands, the busy notice and owner answers. `Notifier`
renders the task bus events: 👀 anchor on task.created, rate-limited ▶ progress
edits (≤1 per 1.2 s, 05 §5), ✅/❌/⏹ final edit on task.finished/failed.
"""

from __future__ import annotations

import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fultos.channels.base import InboundMessage, OutboundEvent
from fultos.channels.telegram import auth as tg_auth
from fultos.channels.telegram.notifier import Notifier as Notifier
from fultos.core import feedback
from fultos.storage.db import Database
from fultos.storage.repositories import perf_repo

EDIT_GAP_S = 1.2  # 05 §5: progress message edits ≤ 1×/1.2 s

HELP = (
    "Fultos — your PC agent. Send a task as plain text.\n"
    "Commands:\n"
    "/status — current task + state\n"
    "/plan — show the active plan\n"
    "/perf — timings for the last ten tasks\n"
    "/bad — reply to a result to report a wrong action\n"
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
    approve: Callable[[str, bool], bool] | None = None


async def route(
    *,
    channel: str,
    user_ref: str,
    user_id: int | None,
    chat_type: str | None,
    text: str,
    deps: Deps,
    feedback_task: str | None = None,
) -> list[OutboundEvent]:
    """One inbound text → events to send (empty list = stay silent)."""
    received = time.perf_counter_ns()
    if not await tg_auth.authorize(user_id, chat_type, deps.db):
        return []
    text = text.strip()
    if not text:
        return []
    if text.casefold() in {"stop", "ruko", "रुको"}:
        return await command("/stop", deps)
    if text.startswith("/"):
        return await command(text, deps, feedback_task=feedback_task)
    if SCREENSHOT_REQUEST.fullmatch(" ".join(text.casefold().rstrip(".!?").split())):
        return await command("/screenshot", deps)
    if deps.deliver is not None and deps.deliver(text):
        return []  # answered a parked meta.ask_user — silent, loop continues
    busy = deps.is_busy is not None and deps.is_busy()
    if deps.on_inbound is not None:
        await deps.on_inbound(
            InboundMessage(channel=channel, user_ref=user_ref, text=text, received_ns=received)
        )
    if busy:
        return [OutboundEvent(kind="text", text=QUEUE_BUSY)]
    return []  # the task.created bus event sends the "👀 On it" anchor


async def command(
    text: str, deps: Deps, *, feedback_task: str | None = None,
) -> list[OutboundEvent]:
    """Owner slash-commands (09 T1.6)."""
    parts = text.split(maxsplit=1)
    name = parts[0].split("@")[0].lower()
    if name in ("/start", "/help"):
        return [OutboundEvent(kind="text", text=HELP)]
    if name == "/perf":
        return [OutboundEvent(kind="text", text=await perf_repo.recent(deps.db))]
    if name == "/bad":
        note = parts[1] if len(parts) > 1 else ""
        response = await feedback.save(deps.db, feedback_task, note)
        return [OutboundEvent(kind="text", text=response)]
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
