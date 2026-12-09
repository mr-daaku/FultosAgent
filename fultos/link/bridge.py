"""Route authenticated text and audio through the normal task worker."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from string import hexdigits
from time import monotonic

from websockets.exceptions import ConnectionClosed

from fultos.channels.base import InboundMessage
from fultos.channels.voice.audio_in import Utterance
from fultos.channels.voice.stt import SpeechToText, SttError
from fultos.core.event_bus import Event, EventBus
from fultos.core.inbound import submit_inbound
from fultos.core.logger import get_logger
from fultos.core.task_manager import TaskManager
from fultos.link.protocol import AudioChunk, Json, ProtocolError
from fultos.link.session import Session
from fultos.security.secrets import redact

log = get_logger("voice")


class LinkBridge:
    def __init__(self, manager: TaskManager, bus: EventBus, stt: SpeechToText) -> None:
        self.manager, self.bus, self.stt = manager, bus, stt
        self.session: Session | None = None
        self.utterance: Utterance | None = None
        self.speech: asyncio.Task[None] | None = None
        self.jobs: dict[str, str] = {}
        self.pc_mic = False
        self._status: Json | None = None
        self._status_job: asyncio.Task[None] | None = None
        self._last_status: Json | None = None
        self._sent_at = 0.0
        for kind in ("task.started", "task.progress", "task.finished", "task.failed",
                     "ask_user.requested"):
            bus.subscribe(kind, self._task_event)

    async def connected(self, session: Session | None) -> None:
        self.session, self.utterance = session, None
        if self.speech is not None:
            self.speech.cancel()
            await asyncio.gather(self.speech, return_exceptions=True)
            self.speech = None
        self._last_status = None
        self.status("idle")

    async def receive(self, session: Session, message: Json | AudioChunk) -> None:
        if isinstance(message, AudioChunk):
            if self.utterance and self.utterance.append(message.pcm):
                self._end_audio(session)
            return
        kind = message["t"]
        if kind == "text":
            text = message.get("text")
            if not isinstance(text, str) or not text.strip():
                raise ProtocolError("BAD_MESSAGE", "Enter a text command.")
            task = self.manager.active_task_id()
            if task and self.jobs.get(task) == session.device_id:
                if self.manager.deliver_answer(redact(text)):
                    return
            await self._submit(session, text, False)
        elif kind == "audio.start":
            await self._start_audio(session, message)
        elif kind == "audio.stop":
            reason = message.get("reason")
            if reason not in ("released", "toggled", "vad", "cancel"):
                raise ProtocolError("BAD_MESSAGE", "Invalid audio stop reason.")
            if self.utterance and self.utterance.id == message.get("utt"):
                self._end_audio(session, discard=reason == "cancel")
        elif kind == "control":
            action = message.get("action")
            if action not in ("stop_task", "pause", "resume"):
                raise ProtocolError("BAD_MESSAGE", "Unsupported task control.")
            ok = await self.manager.control_active(action)
            if ok and action in ("pause", "resume"):
                self.status("paused" if action == "pause" else "working")
            await self._send(session, {"t": "reply", "kind": "info",
                                       "text": f"Task {action}." if ok else "No active task."})

    async def _start_audio(self, session: Session, message: Json) -> None:
        uid, mode, lang = message.get("utt"), message.get("mode"), message.get("lang")
        fmt = message.get("rate"), message.get("ch"), message.get("fmt")
        if (not isinstance(uid, str) or not 1 <= len(uid) <= 128
                or mode not in ("hold", "toggle", "auto") or lang not in ("hi", "en", "auto")
                or fmt != (16000, 1, "s16le")):
            raise ProtocolError("BAD_MESSAGE", "Use PCM16 mono at 16 kHz.")
        if self.utterance or (self.speech and not self.speech.done()):
            await self._error(session, "AUDIO_BUSY", "Finish the current recording first.")
        else:
            self.utterance = Utterance(uid, mode, lang)
            self.status("listening")
            await self.bus.emit("voice.state", state="phone")

    def _end_audio(self, session: Session, *, discard: bool = False) -> None:
        utterance, self.utterance = self.utterance, None
        if utterance and utterance.accepted() and not discard:
            self.speech = asyncio.create_task(self.transcribe(utterance, session, "phone"))
        else:
            self.status("idle")
            asyncio.create_task(self.bus.emit("voice.state", state="idle"))

    async def transcribe(self, audio: Utterance, session: Session | None, source: str) -> None:
        self.status("transcribing")
        await self.bus.emit("voice.state", state="transcribing")
        started = monotonic()
        try:
            result = await self.stt.transcribe(bytes(audio.pcm), audio.lang)
            text = redact(result.text).strip().rstrip(".?!।")
            if not text:
                raise SttError("STT_FAILED", "No speech was heard.")
            log.info(f"transcript source={source} backend={result.backend} "
                     f"latency_ms={(monotonic()-started)*1000:.0f}")
            uuid_hex = len(audio.id) == 32 and all(c in hexdigits for c in audio.id)
            uid = audio.id if uuid_hex else redact(audio.id)
            await self._send(session, {"t": "transcript", "utt": uid, "text": text,
                                       "final": True, "lang": result.language, "source": source})
            await self.bus.emit("voice.transcript", text=text)
            await self._submit(session, text, True, source)
        except SttError as exc:
            log.warning(f"transcription {exc.code} source={source}")
            await self._error(session, exc.code, str(exc))
            self.status("idle")
        finally:
            await self.bus.emit("voice.state", state="idle")

    async def _submit(
        self, session: Session | None, text: str, voice: bool, source: str = "phone",
    ) -> None:
        channel = "link" if source == "phone" else "pc_voice"
        device = session.device_id if session else "pc"
        task = await submit_inbound(self.manager, InboundMessage(
            channel=channel, user_ref=device, text=text, is_voice=voice,
        ))
        self.jobs[task] = device
        self.status("thinking", text[:180])

    async def _task_event(self, event: Event) -> None:
        session = self.session
        owner = self.jobs.get(event.task_id or "")
        if not owner:
            return
        done = event.type in ("task.finished", "task.failed")
        if done:
            self.jobs.pop(event.task_id or "", None)
        if session is None or owner != session.device_id:
            return
        data = event.data
        if done:
            kind = "done" if data.get("status") == "done" else "error"
            text = redact(str(data.get("summary", "Task finished.")))
            await self._send(session, {"t": "reply", "kind": kind, "text": text[:12000]})
            self.status("idle")
        elif event.type == "ask_user.requested":
            await self._send(session, {"t": "reply", "kind": "question",
                                       "text": redact(str(data.get("question", "")))})
        else:
            self.status("working", str(data.get("title", "")), str(data.get("position", "")))
            await self._send(session, {"t": "plan", "items": data.get("items", [])})

    def status(self, state: str, task: str = "", step: str = "") -> None:
        if self.session is None:
            return
        self._status = {"t": "status", "state": state, "task": redact(task)[:180],
                        "step": step.removeprefix("step "), "detail": ""}
        if self._status_job is None or self._status_job.done():
            self._status_job = asyncio.create_task(self._flush())

    async def _flush(self) -> None:
        while self._status and self.session:
            await asyncio.sleep(max(0, self._sent_at + 0.2 - monotonic()))
            message, self._status = self._status, None
            if message and message != self._last_status:
                await self._send(self.session, message)
                self._last_status, self._sent_at = message, monotonic()

    async def _send(self, session: Session | None, message: Json) -> None:
        if session is not None and self.session is session:
            with suppress(ConnectionClosed, TimeoutError):
                await asyncio.wait_for(session.send(message), 0.5)

    async def _error(self, session: Session | None, code: str, text: str) -> None:
        await self._send(session, {"t": "error", "code": code, "msg": text})
