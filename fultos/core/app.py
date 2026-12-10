"""Compose the agent, local UI and channel services."""

from __future__ import annotations

import asyncio
import signal
from pathlib import Path

from fultos.brain.llm_client import LLMClient
from fultos.channels.telegram.bot import TelegramChannel
from fultos.channels.voice import tts
from fultos.channels.voice.stt import SpeechToText
from fultos.core.checks import Check, run_check
from fultos.core.config import ConfigError, Settings, load_settings
from fultos.core.connection_quality import ConnectionQuality
from fultos.core.desktop_status import DesktopStatus
from fultos.core.event_bus import EventBus
from fultos.core.lifecycle import acquire_single_instance, release_single_instance
from fultos.core.link_runtime import LinkRuntime
from fultos.core.logger import get_logger
from fultos.core.task_manager import TaskManager
from fultos.core.telegram_commands import CURSOR_SETTING, TelegramCommands
from fultos.core.voice_runtime import VoiceRuntime
from fultos.cursor.overlay_client import OverlayClient
from fultos.drivers.desktop.agent_desktop import AgentDesktop
from fultos.link.bridge import LinkBridge
from fultos.storage.db import Database
from fultos.storage.repositories import settings_repo
from fultos.tools.registry import ToolRegistry

log = get_logger("core")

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
        self.desktop: AgentDesktop | None = None
        self.speaker: tts.Speaker | None = None
        self.channel: TelegramChannel | None = None
        self.link: LinkRuntime | None = None
        self.voice: VoiceRuntime | None = None
        self.network: ConnectionQuality | None = None
        self._stop_event = asyncio.Event()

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
        self.speaker.subscribe(self.bus)
        self.registry = ToolRegistry()
        skipped = self.registry.discover()
        if skipped:
            log.warning(f"{len(skipped)} tool file(s) skipped — see logs/core.log")
        self.llm = LLMClient()
        bench_passed = await settings_repo.get(self.db, "desktop.bench_passed")
        self.desktop = AgentDesktop(self.settings.desktop, bench_passed=bench_passed is True)
        desktop_status = await self.desktop.probe()
        log.info(f"desktop {desktop_status.status}: {desktop_status.detail}")
        cursor_on = await settings_repo.get(self.db, CURSOR_SETTING)
        self.overlay = OverlayClient(
            self.settings.cursor,
            visible=cursor_on if isinstance(cursor_on, bool) else self.settings.cursor.enabled,
            status_bar=True,
            on_stop_requested=self.request_stop,
        )
        if not await self.overlay.start():
            log.warning("overlay unavailable — tools run without the cursor")
        self.overlay.set_status(agent="ready", telegram="offline", mic="off", task="")
        self.network = ConnectionQuality(self.overlay.set_status)
        self.network.start()
        DesktopStatus(self.overlay, self.bus)
        self.manager = TaskManager(
            self.db, settings=self.settings, bus=self.bus,
            llm=self.llm, registry=self.registry, overlay=self.overlay, desktop=self.desktop,
        )
        self.manager.start()
        self.link = LinkRuntime(self.settings.link, self.db, self._link_panel)
        stt = SpeechToText(self.settings.voice.stt)
        self.link.bridge = LinkBridge(self.manager, self.bus, stt)
        self.voice = VoiceRuntime(self.settings.voice, self.link.bridge, self.db,
                                  self.overlay.set_status, self.speaker)
        self.overlay.on_ui = self._ui
        await self.voice.start()
        await self.link.start()
        log.info(f"FultosAgent started — tools={len(self.registry)}")
        return True

    async def stop(self) -> None:
        log.info("FultosAgent stopping")
        self._stop_event.set()
        if self.overlay is not None:
            self.overlay.set_status(agent="stopping", task="")
        if self.network is not None:
            await self.network.stop()
        if self.voice is not None:
            await self.voice.stop()
        if self.link is not None:
            await self.link.stop()
        if self.manager is not None:
            await self.manager.stop()
            self.manager = None
        if self.channel is not None:
            await self.channel.stop()
            self.channel = None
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

    def _link_panel(self, state: dict) -> None:
        if self.overlay and not self._stop_event.is_set():
            self.overlay.set_status(link=state)

    def _ui(self, event: dict) -> None:
        action = event.get("action", "")
        if isinstance(action, str) and action.startswith("voice.") and self.voice:
            self.voice.local_event(event)
        elif self.link:
            self.link.local_event(event)

    def request_stop(self) -> None:
        if not self._stop_event.is_set():
            log.info("Stop requested from the status pill")
            self._stop_event.set()

    async def wait_for_stop(self) -> None:
        await self._stop_event.wait()

    async def run(self) -> int:
        """Normal run loop: start, channels, wait for signal, stop cleanly."""
        if not await self.start():
            return 1
        loop = asyncio.get_running_loop()
        def _on_signal(signum: int, _frame: object) -> None:
            log.info(f"signal {signum} received — shutting down")
            loop.call_soon_threadsafe(self._stop_event.set)

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, _on_signal)
            except (ValueError, OSError):  # non-main thread
                pass
        try:
            if not self._stop_event.is_set():
                await self._serve_channels()
        finally:
            await self.stop()
        return 0

    async def _serve_channels(self) -> None:
        startup = asyncio.create_task(self._start_channels())
        stopping = asyncio.create_task(self.wait_for_stop())
        try:
            done, _ = await asyncio.wait((startup, stopping), return_when=asyncio.FIRST_COMPLETED)
            if startup in done:
                startup.result()
                await stopping
        finally:
            startup.cancel()
            stopping.cancel()
            await asyncio.gather(startup, stopping, return_exceptions=True)

    async def _start_channels(self) -> None:
        """Telegram first; a broken channel degrades instead of crashing (13 §10)."""
        assert self.settings is not None and self.bus is not None
        assert self.manager is not None
        if not self.settings.channels.telegram.enabled:
            log.info("telegram channel disabled in settings.yaml")
            return
        self.channel = TelegramChannel(bus=self.bus, deps=TelegramCommands(self).deps())
        await self.channel.start()
