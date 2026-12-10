"""Speak task results on the PC. Telegram can change the saved preference."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from threading import Event
from time import monotonic

from fultos.channels.voice import spoken_progress
from fultos.channels.voice.spoken_progress import Language
from fultos.core.event_bus import Event as TaskEvent
from fultos.core.event_bus import EventBus
from fultos.core.link_settings import TtsCfg
from fultos.core.logger import get_logger
from fultos.drivers.windows import speech
from fultos.security.secrets import redact
from fultos.storage.db import Database
from fultos.storage.repositories import settings_repo

log = get_logger("voice")
SETTING = "voice.play_on_pc"
MAX_SPOKEN_CHARS = 400
PROGRESS_INTERVAL_S = 1.7
_CODE_BLOCK = re.compile(r"\x60{3}.*?(?:\x60{3}|\Z)", re.DOTALL)
_URL = re.compile(r"https?://\S+", re.IGNORECASE)


class Speaker:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._play_lock = asyncio.Lock()
        self._interrupted = Event()
        self._job: asyncio.Task[None] | None = None
        self.enabled = True
        self.config = TtsCfg()
        self.voices: tuple[speech.Voice, ...] = ()
        self.on_change: Callable[[], None] | None = None
        self._task_id: str | None = None
        self._language: Language = "en"
        self._last_cue = ""
        self._last_progress = float("-inf")

    def subscribe(self, bus: EventBus) -> None:
        bus.subscribe("task.started", self.on_start)
        bus.subscribe("tool.started", self.on_tool)
        bus.subscribe("task.finished", self.on_task)
        bus.subscribe("task.failed", self.on_task)

    async def load(self) -> None:
        self.enabled = await settings_repo.get(self.db, SETTING) is not False
        try:
            self.voices = await asyncio.to_thread(speech.voices)
        except Exception as exc:  # noqa: BLE001 — SAPI can be unavailable in headless sessions
            log.warning(f"Windows voice listing failed: {type(exc).__name__}")

    def output_status(self) -> str:
        if not self.voices:
            return "No Windows speech voices detected."
        language = self.config.language
        preferred = "hi" if language == "hi" else "en"
        voice = speech.choose(self.voices, preferred, self.config.gender)
        if voice is None:
            return ""
        if preferred == "hi" and "hi" not in voice.languages:
            return f"Hindi voice unavailable. Speaking Hinglish with {voice.name}."
        if preferred not in voice.languages:
            return f"English voice unavailable. Using {voice.name}."
        if self.config.gender != "auto" and voice.gender != self.config.gender:
            return f"{self.config.gender.capitalize()} voice unavailable. Using {voice.name}."
        if language == "auto":
            return f"Detected language when available. Default is {voice.name}."
        return f"Using {voice.name}."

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
            self.enabled = option == "on"
            await settings_repo.set(self.db, SETTING, self.enabled)
            if option == "off":
                self._interrupted.set()
            if self.on_change:
                self.on_change()
        return f"PC voice is {await self.status()}."

    async def on_start(self, event: TaskEvent) -> None:
        self._task_id = event.task_id
        self._language = spoken_progress.detect(str(event.data.get("title", "")))
        self._last_cue = ""
        self._last_progress = float("-inf")
        language, voice = self._output()
        if self.config.progress:
            await self.say(spoken_progress.starting(language), voice)

    async def on_tool(self, event: TaskEvent) -> None:
        if not self.enabled or not self.config.progress:
            return
        tool = str(event.data.get("tool", ""))
        language, voice = self._output()
        cue = spoken_progress.tool_progress(tool, language)
        now = monotonic()
        if cue and cue != self._last_cue and now - self._last_progress >= PROGRESS_INTERVAL_S:
            self._last_cue, self._last_progress = cue, now
            if await self.say(cue, voice):
                log.info(f"PC speech progress tool={tool} language={language}")

    async def on_task(self, event: TaskEvent) -> None:
        if self._task_id and event.task_id != self._task_id:
            return
        language, voice = self._output()
        summary = str(event.data.get("summary") or "")
        status = str(event.data.get("status", ""))
        if summary:
            await self.say(spoken_progress.task_result(status, summary, language), voice)
        self._task_id = None

    def _output(self) -> tuple[Language, speech.Voice | None]:
        language = self._language if self.config.language == "auto" else self.config.language
        preferred = "hi" if language == "hi" else "en"
        voice = speech.choose(self.voices, preferred, self.config.gender)
        if language == "hi" and (voice is None or preferred not in voice.languages):
            language = "hinglish"
        return language, voice

    async def say(self, text: str, voice: speech.Voice | None = None) -> bool:
        text = _URL.sub("", _CODE_BLOCK.sub("", redact(text)))
        text = " ".join(text.split())[:MAX_SPOKEN_CHARS]
        if not text or not self.enabled or not speech.available():
            return False
        voice = voice or self._output()[1]
        self._interrupted.set()
        self._interrupted = Event()
        self._job = asyncio.create_task(self._play(text, self._interrupted, voice))
        return True

    async def _play(self, text: str, interrupted: Event, voice: speech.Voice | None) -> None:
        async with self._play_lock:
            if interrupted.is_set():
                return
            try:
                token = (voice.token,) if voice else ()
                await asyncio.to_thread(speech.speak, text, interrupted, *token)
            except Exception as exc:  # noqa: BLE001 — text controls still work
                log.warning(f"PC speech failed: {type(exc).__name__}")

    async def stop(self) -> None:
        self._interrupted.set()
        if self._job is not None:
            await self._job
