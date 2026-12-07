"""core/app.py — application wiring: start/stop + `--check` entry (08 §7, 10 §4).

Owns settings, DB, event bus, tool registry, LLM client, task manager and the
Telegram channel (the documented channel-registration point). `--check` items
live in core/checks.py — split out at T1.6 for the ~200-line cap (09 rule 4);
`Check`/`run_check` are re-exported here so main.py and tests are unchanged.
"""

from __future__ import annotations

import asyncio
import signal
from pathlib import Path

from fultos.brain.llm_client import LLMClient
from fultos.channels.base import InboundMessage
from fultos.channels.telegram.bot import TelegramChannel
from fultos.channels.telegram.handlers import Deps
from fultos.channels.voice import tts
from fultos.core.checks import Check, run_check
from fultos.core.config import ConfigError, Settings, load_settings
from fultos.core.event_bus import Event, EventBus
from fultos.core.lifecycle import acquire_single_instance, release_single_instance
from fultos.core.logger import get_logger
from fultos.core.task_manager import TaskManager
from fultos.cursor.overlay_client import OverlayClient
from fultos.security import gate
from fultos.security.secrets import redact
from fultos.storage.db import Database
from fultos.storage.repositories import settings_repo
from fultos.tools.base import ToolContext
from fultos.tools.registry import ToolRegistry

log = get_logger("core")
CURSOR_SETTING = "cursor.visible"

__all__ = ["Check", "FultosApp", "run_check"]


class FultosApp:
    """Long-lived components. `start()` False = conflict/config error (exit 1)."""

    def __init__(self, *, debug: bool = False, db_path: Path | None = None) -> None:
        self.debug = debug
        self.db_path = db_path
        self.settings: Settings | None = None
        self.db: Database | None = None
        self.bus: EventBus | None = None
        self.registry: ToolRegistry | None = None
        self.llm: LLMClient | None = None
        self.manager: TaskManager | None = None
        self.overlay: OverlayClient | None = None
        self.speaker: tts.Speaker | None = None
        self.channel: TelegramChannel | None = None
        self._stop_event: asyncio.Event | None = None
        self._display_task: str | None = None

    async def start(self) -> bool:
        if not acquire_single_instance():
            return False
        try:
            self.settings = load_settings()
        except ConfigError as exc:
            log.error(f"config error: {exc}")
            release_single_instance()
            return False
        self.db = Database(self.db_path)
        await self.db.connect()
        self.bus = EventBus()
        self.speaker = tts.Speaker(self.db)
        self.bus.subscribe("task.finished", self.speaker.on_task)
        self.bus.subscribe("task.failed", self.speaker.on_task)
        self.registry = ToolRegistry()
        skipped = self.registry.discover()
        if skipped:
            log.warning(f"{len(skipped)} tool file(s) skipped — see logs/core.log")
        self.llm = LLMClient()
        cursor_on = await settings_repo.get(self.db, CURSOR_SETTING)
        self.overlay = OverlayClient(
            self.settings.cursor,
            visible=cursor_on if isinstance(cursor_on, bool) else self.settings.cursor.enabled,
            status_bar=True,
        )
        if not await self.overlay.start():
            log.warning("overlay unavailable — tools run without the cursor")
        self.overlay.set_status(agent="ready", telegram="offline", mic="off", task="")
        for kind in ("task.started", "task.finished", "task.failed", "channel.status"):
            self.bus.subscribe(kind, self._desktop_event)
        self.manager = TaskManager(
            self.db, settings=self.settings, bus=self.bus,
            llm=self.llm, registry=self.registry, overlay=self.overlay,
        )
        self.manager.start()
        log.info(f"FultosAgent started — tools={len(self.registry)}")
        return True

    async def stop(self) -> None:
        log.info("FultosAgent stopping")
        if self.overlay is not None:
            self.overlay.set_status(agent="stopped", task="")
        if self.channel is not None:
            await self.channel.stop()
            self.channel = None
        if self.manager is not None:
            await self.manager.stop()
            self.manager = None
        if self.speaker is not None:
            await self.speaker.stop()
            self.speaker = None
        if self.llm is not None:
            await self.llm.close()
        if self.overlay is not None:
            await self.overlay.stop()
            self.overlay = None
        if self.db is not None:
            await self.db.close()
        release_single_instance()
        log.info("FultosAgent stopped")

    def _desktop_event(self, event: Event) -> None:
        if self.overlay is None:
            return
        if event.type == "channel.status" and event.data.get("channel") == "telegram":
            self.overlay.set_status(telegram=str(event.data.get("state", "offline")))
        elif event.type == "task.started":
            self._display_task = event.task_id
            title = " ".join(redact(str(event.data.get("title", ""))).split())
            self.overlay.set_status(agent="running", task=title[:180])
        elif self._display_task is not None and event.task_id == self._display_task:
            self._display_task = None
            if event.data.get("status") == "cancelled":
                self.overlay.set_status(agent="stopped", task="Task stopped")
            else:
                self.overlay.set_status(agent="ready", task="")

    async def run(self) -> int:
        """Normal run loop: start, channels, wait for signal, stop cleanly."""
        if not await self.start():
            return 1
        loop = asyncio.get_running_loop()
        stop_event = asyncio.Event()
        self._stop_event = stop_event

        def _on_signal(signum: int, _frame: object) -> None:
            log.info(f"signal {signum} received — shutting down")
            loop.call_soon_threadsafe(stop_event.set)

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, _on_signal)
            except (ValueError, OSError):  # non-main thread
                pass
        try:
            await self._start_channels()
            await stop_event.wait()
        finally:
            await self.stop()
        return 0

    # --- channels (registered here per 10 §4) --------------------------------

    async def _start_channels(self) -> None:
        """Telegram first; a broken channel degrades instead of crashing (13 §10)."""
        assert self.settings is not None and self.bus is not None
        assert self.manager is not None
        if not self.settings.channels.telegram.enabled:
            log.info("telegram channel disabled in settings.yaml")
            return
        deps = Deps(
            db=self.db,
            on_inbound=self._on_inbound,
            status=self._status_text,
            stop=self._stop_task,
            screenshot=self._screenshot,
            voice=self.speaker.command if self.speaker else None,
            cursor=self._cursor_command,
            deliver=self.manager.deliver_answer,
            is_busy=lambda: self.manager is not None
            and self.manager.active_task_id() is not None,
        )
        self.channel = TelegramChannel(bus=self.bus, deps=deps)
        await self.channel.start()

    async def _on_inbound(self, message: InboundMessage) -> None:
        assert self.manager is not None
        await self.manager.submit(
            message.text, channel=message.channel, user_ref=message.user_ref
        )

    async def _status_text(self) -> str:
        assert self.manager is not None and self.registry is not None
        assert self.settings is not None
        active = self.manager.active_task_id()
        state = f"running {active[:8]}" if active else "idle"
        voice = await self.speaker.status() if self.speaker else "unavailable"
        return (
            f"Fultos: {state} | tools: {len(self.registry)} | "
            f"mode: {self.settings.security.mode} | "
            f"max_steps: {self.settings.agent.max_steps} | PC voice: {voice}"
            f" | cursor: {self._cursor_status()}"
        )

    async def _stop_task(self) -> str:
        assert self.manager is not None
        active = self.manager.active_task_id()
        if active is None:
            return "Nothing running."
        await self.manager.cancel(active)
        return f"Stopping task {active[:8]}."

    async def _screenshot(self) -> str | None:
        """Capture and save locally via the same tool used for queued tasks."""
        assert self.settings is not None and self.db is not None and self.registry is not None
        name, args = "screen.screenshot", {"fmt": self.settings.screen.capture_format}
        decision = await gate.check(
            name, args, db=self.db, mode=self.settings.security.mode,
            registry=self.registry, actor="telegram",
        )
        if not decision.allowed:
            return None
        ctx = ToolContext(settings=self.settings, db=self.db, bus=self.bus, actor="telegram")
        result = await self.registry.execute(name, args, ctx)
        if self.speaker:
            await self.speaker.say(
                "Screenshot saved on this PC." if result.ok else "Screenshot failed."
            )
        return result.screenshot_path if result.ok else None

    def _cursor_status(self) -> str:
        if self.overlay is None or not self.overlay.ready:
            return "unavailable"
        return "on" if self.overlay.visible else "off"

    async def _cursor_command(self, option: str) -> str:
        if option not in ("", "on", "off"):
            return "Use /cursor on or /cursor off."
        if option and self.db is not None and self.overlay is not None:
            visible = option == "on"
            await settings_repo.set(self.db, CURSOR_SETTING, visible)
            self.overlay.set_visible(visible)
        return f"Virtual cursor is {self._cursor_status()}."
