"""Render owner task updates and link Telegram replies to their tasks."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

from fultos.core.event_bus import Event
from fultos.core.logger import get_logger

EDIT_GAP_S = 1.2
log = get_logger("telegram")


class Notifier:
    """Bus events → Telegram messages: anchor → progress edits → final (02 §4)."""

    def __init__(
        self,
        *,
        send_text: Callable[[int, str], Awaitable[int | None]],
        edit_text: Callable[[int, int, str], Awaitable[bool]],
        mirror_link: Callable[[], bool] | None = None,
        gap: Callable[[], float] | None = None,
    ) -> None:
        self._send_text = send_text
        self._edit_text = edit_text
        self._mirror_link = mirror_link
        self._gap = gap or (lambda: EDIT_GAP_S)
        self.chat_id: int | None = None
        self._anchors: dict[str, int] = {}  # task_id → message being edited
        self._results: dict[int, str] = {}
        self._last_edit = 0.0
        self._pending: dict[str, asyncio.Task[None]] = {}

    def enqueue(self, event: Event) -> None:
        task_id = event.task_id or ""
        previous = self._pending.get(task_id)

        async def publish() -> None:
            try:
                if previous is not None:
                    await asyncio.gather(previous, return_exceptions=True)
                await self.handle(event)
            except Exception as exc:  # noqa: BLE001 — transport failures are isolated
                log.warning(f"Telegram progress delivery failed: {type(exc).__name__}")
            finally:
                if self._pending.get(task_id) is asyncio.current_task():
                    self._pending.pop(task_id, None)

        self._pending[task_id] = asyncio.create_task(publish())

    async def close(self) -> None:
        pending = list(self._pending.values())
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

    def task_for(self, message_id: int | None) -> str | None:
        return self._results.get(message_id) if message_id is not None else None

    def _remember(self, message_id: int | None, task_id: str) -> None:
        if message_id is None:
            return
        self._results[message_id] = task_id
        if len(self._results) > 200:
            self._results.pop(next(iter(self._results)))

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
        if time.monotonic() - self._last_edit < self._gap():
            return  # over the rate limit — drop; the final edit still lands
        if await self._edit_text(self.chat_id, mid, text):
            self._last_edit = time.monotonic()

    async def _finalize(self, event: Event) -> None:
        status = str(event.data.get("status") or "")
        summary = str(event.data.get("summary") or "")
        if status == "cancelled":
            text = "⏹ Task stopped."
        elif status == "paused":
            text = f"⏸ {summary or 'Task paused.'}"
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
            self._remember(await self._send_text(chat, text), task_id)
            return
        wait = self._gap() - (time.monotonic() - self._last_edit)
        if wait > 0:
            await asyncio.sleep(wait)  # final message must land (not be dropped)
        if await self._edit_text(chat, mid, text):
            self._last_edit = time.monotonic()
            self._remember(mid, task_id)
        else:  # anchor deleted/unchanged → fall back to a fresh message
            self._remember(await self._send_text(chat, text), task_id)
