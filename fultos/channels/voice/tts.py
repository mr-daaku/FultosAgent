"""Speak task results on the PC. Telegram can change the saved preference."""

from __future__ import annotations

import asyncio
import re
from threading import Event

from fultos.core.event_bus import Event as TaskEvent
from fultos.core.logger import get_logger
from fultos.drivers.windows import speech
from fultos.security.secrets import redact
from fultos.storage.db import Database
from fultos.storage.repositories import settings_repo

log = get_logger("agent")
SETTING = "voice.play_on_pc"
MAX_SPOKEN_CHARS = 400
_CODE_BLOCK = re.compile(r"\x60{3}.*?(?:\x60{3}|\Z)", re.DOTALL)
_URL = re.compile(r"https?://\S+", re.IGNORECASE)


class Speaker:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._play_lock = asyncio.Lock()
        self._interrupted = Event()
        self._job: asyncio.Task[None] | None = None

    async def status(self) -> str:
        if not speech.available():
            return "unavailable"
        return "off" if await settings_repo.get(self.db, SETTING) is False else "on"

    async def command(self, option: str) -> str:
        if option not in ("", "on", "off"):
            return "Use /voice on or /voice off."
        if option == "on" and not speech.available():
            return "Windows speech is unavailable on this PC."
        if option:
            await settings_repo.set(self.db, SETTING, option == "on")
            if option == "off":
                self._interrupted.set()
        return f"PC voice is {await self.status()}."

    async def on_task(self, event: TaskEvent) -> None:
        if event.data.get("status") in ("done", "failed", "cancelled", "paused"):
            await self.say(str(event.data.get("summary") or ""))

    async def say(self, text: str) -> None:
        text = _URL.sub("", _CODE_BLOCK.sub("", redact(text)))
        text = " ".join(text.split())[:MAX_SPOKEN_CHARS]
        if not text or await self.status() != "on":
            return
        self._interrupted.set()
        self._interrupted = Event()
        self._job = asyncio.create_task(self._play(text, self._interrupted))

    async def _play(self, text: str, interrupted: Event) -> None:
        async with self._play_lock:
            if interrupted.is_set():
                return
            try:
                await asyncio.to_thread(speech.speak, text, interrupted)
            except Exception as exc:  # noqa: BLE001 — text controls still work
                log.warning(f"PC speech failed: {type(exc).__name__}: {exc}")

    async def stop(self) -> None:
        self._interrupted.set()
        if self._job is not None:
            await self._job
