"""Coordinate the PC microphone, its settings and the shared STT route."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import asdict

from fultos.channels.voice import mic_pc
from fultos.channels.voice.audio_in import Utterance
from fultos.channels.voice.mic_stream import MicStream
from fultos.channels.voice.tts import Speaker
from fultos.core.event_bus import Event
from fultos.core.link_settings import VoiceCfg
from fultos.core.logger import get_logger
from fultos.link.bridge import LinkBridge
from fultos.link.protocol import Json
from fultos.storage.db import Database
from fultos.storage.repositories import settings_repo

log = get_logger("voice")
PREFERENCES = "voice.preferences"


class VoiceRuntime:
    def __init__(self, config: VoiceCfg, bridge: LinkBridge, db: Database,
                 publish: Callable[..., None], speaker: Speaker) -> None:
        self.config, self.bridge, self.db, self.publish = config, bridge, db, publish
        self.speaker = speaker
        self.speaker.on_change = self._publish
        self.stream = MicStream(self._meter, self._heard)
        self._settings_lock = asyncio.Lock()
        self.devices: list[mic_pc.Device] = []
        self._closed = False
        self._level = 0
        self._state = "off"
        self._tasks: set[asyncio.Task[None]] = set()
        self._speech: asyncio.Task[None] | None = None
        self._warmup: asyncio.Task[None] | None = None
        self.bridge.bus.subscribe("voice.provider", self._provider_changed)

    async def start(self) -> None:
        saved = await settings_repo.get(self.db, PREFERENCES)
        if isinstance(saved, dict):
            try:
                self.config = VoiceCfg.model_validate(saved)
            except ValueError:
                log.warning("Ignored invalid saved Voice preferences")
        self.bridge.stt.config = self.config.stt
        self.speaker.config = self.config.tts
        await self.speaker.load()
        await self._probe_stt()
        await self.probe()

    async def _probe_stt(self) -> None:
        await self.bridge.stt.probe()
        if self.bridge.stt.local_ready and self._warmup is None:
            self._warmup = asyncio.create_task(self.bridge.stt.warm_up())
            self._tasks.add(self._warmup)
            self._warmup.add_done_callback(self._tasks.discard)

    async def probe(self) -> None:
        self.devices = await asyncio.to_thread(mic_pc.devices)
        self.bridge.pc_mic = bool(self.devices and self.config.mic_enabled)
        log.info(f"PC microphone inputs={len(self.devices)}")
        await self._meter("idle", 0)

    async def stop(self) -> None:
        self._closed = True
        self.speaker.on_change = None
        await self.stream.stop(discard=True)
        if self._speech:
            self._speech.cancel()
        await asyncio.gather(*self._tasks, *([self._speech] if self._speech else []),
                             return_exceptions=True)
        await self.bridge.stt.close()

    def local_event(self, event: Json) -> None:
        if not self._closed:
            task = asyncio.create_task(self._action(event))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _action(self, event: Json) -> None:
        action = event.get("action")
        if action in ("voice.press", "voice.test"):
            if not self.bridge.pc_mic:
                await self.probe()
            if self.bridge.pc_mic and not self._closed:
                self.stream.start(self.config.mic_device, self.config.stt.language,
                                  test=action == "voice.test",
                                  endpoint_ms=self.config.mic_endpoint_ms)
        elif action == "voice.release":
            await self.stream.stop()
        elif action == "voice.playback":
            if isinstance(enabled := event.get("enabled"), bool):
                await self.speaker.command("on" if enabled else "off")
                self._publish()
        elif action == "voice.configure":
            try:
                async with self._settings_lock:
                    await self._configure(VoiceCfg.model_validate(event.get("values")))
            except (ValueError, OSError):
                log.warning("Voice settings update failed")

    async def _configure(self, config: VoiceCfg) -> None:
        before = self.config
        await settings_repo.set(self.db, PREFERENCES, config.model_dump())
        self.config, self.bridge.stt.config = config, config.stt
        self.speaker.config = config.tts
        if (before.stt, before.mic_device, before.mic_enabled, before.mic_endpoint_ms) != (
            config.stt, config.mic_device, config.mic_enabled, config.mic_endpoint_ms,
        ):
            await self.stream.stop(discard=True)
            await self._probe_stt()
            await self.probe()
        else:
            self._publish()

    async def _meter(self, state: str, level: int) -> None:
        baseline = ("off" if not self.config.mic_enabled else "pc" if self.devices else "no mic")
        self._state = baseline if state == "idle" else state
        self._level = level
        self._publish()
        await self.bridge.bus.emit("voice.baseline", state=baseline)

    def _publish(self) -> None:
        self.publish(mic=self._state, level=self._level, voice={
            **self.config.model_dump(), "devices": [asdict(device) for device in self.devices],
            "available": self.bridge.stt.available, "issue": self.bridge.stt.issue,
            "state": self._state, "level": self._level,
            "play_on_pc": self.speaker.enabled, "output_status": self.speaker.output_status(),
        })

    def _provider_changed(self, _: Event) -> None:
        self._publish()

    async def _heard(self, audio: Utterance) -> None:
        if not self._closed and (self._speech is None or self._speech.done()):
            self._speech = asyncio.create_task(
                self.bridge.transcribe(audio, self.bridge.session, "pc", audio.end_ns),
            )
