"""Route authenticated text and audio through the normal task worker."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from time import perf_counter_ns

from websockets.exceptions import ConnectionClosed

from fultos.channels.base import InboundMessage
from fultos.channels.voice.audio_in import Utterance
from fultos.channels.voice.stt import SpeechToText
from fultos.core.event_bus import Event, EventBus
from fultos.core.inbound import submit_inbound
from fultos.core.task_manager import TaskManager
from fultos.link.audio_receiver import finish_utterance, start_utterance
from fultos.link.phone_status import PhoneStatus
from fultos.link.protocol import AudioChunk, Json, ProtocolError
from fultos.link.session import Session
from fultos.link.transcription import transcribe
from fultos.security.secrets import redact

STT_TIMEOUT = 28.0


class LinkBridge:
    def __init__(self, manager: TaskManager, bus: EventBus, stt: SpeechToText) -> None:
        self.manager, self.bus, self.stt = manager, bus, stt
        self.session: Session | None = None
        self.utterance: Utterance | None = None
        self.speech: asyncio.Task[None] | None = None
        self.jobs: dict[str, str] = {}
        self.pc_mic = False
        self.status = PhoneStatus(self._send)
        for kind in ("task.started", "task.progress", "task.finished", "task.failed",
                     "ask_user.requested"):
            bus.subscribe(kind, self._task_event)

    async def connected(self, session: Session | None) -> None:
        self.session = session
        self.status.attach(session)
        if self.utterance:
            await self._end_audio(None, "disconnect", discard=True)
        if self.speech is not None:
            self.speech.cancel()
            await asyncio.gather(self.speech, return_exceptions=True)
            self.speech = None
        self.status.update("idle")

    async def receive(self, session: Session, message: Json | AudioChunk) -> None:
        if isinstance(message, AudioChunk):
            if self.utterance and self.utterance.append(message.pcm, last=message.last):
                await self._end_audio(session, "vad")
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
                await self._end_audio(session, reason, discard=reason == "cancel")
        elif kind == "control":
            action = message.get("action")
            if action not in ("stop_task", "pause", "resume"):
                raise ProtocolError("BAD_MESSAGE", "Unsupported task control.")
            ok = await self.manager.control_active(action)
            if ok and action in ("pause", "resume"):
                self.status.update("paused" if action == "pause" else "working")
            await self._send(session, {"t": "reply", "kind": "info",
                                       "text": f"Task {action}." if ok else "No active task."})

    async def _start_audio(self, session: Session, message: Json) -> None:
        utterance = start_utterance(message)
        if self.utterance or (self.speech and not self.speech.done()):
            await self._error(session, "AUDIO_BUSY", "Finish the current recording first.")
        else:
            self.utterance = utterance
            self.status.update("listening")
            await self.bus.emit("voice.state", state="phone")

    async def bad_media(self, session: Session) -> None:
        if self.session is session and self.utterance:
            await self._end_audio(session, "bad_media", discard=True)

    async def _end_audio(
        self, session: Session | None, reason: str, *, discard: bool = False,
    ) -> None:
        utterance, self.utterance = self.utterance, None
        if utterance is None:
            return
        finish_utterance(utterance, reason)
        if discard:
            await self.bus.emit("voice.state", state="idle")
            await self.status.idle(session, "Recording cancelled.")
        else:
            self.speech = asyncio.create_task(
                self.transcribe(utterance, session, "phone", perf_counter_ns()),
            )

    async def transcribe(
        self, audio: Utterance, session: Session | None, source: str, origin: int | None = None,
    ) -> None:
        await transcribe(self, audio, session, source, origin or perf_counter_ns(), STT_TIMEOUT)

    async def _submit(
        self, session: Session | None, text: str, voice: bool, source: str = "phone",
        origin: int | None = None, stt_end: int | None = None, backend: str = "",
    ) -> None:
        if text.strip().casefold() in {"stop", "ruko", "रुको"}:
            stopped = await self.manager.control_active("stop_task")
            reply = "Tasks stopped." if stopped else "No active tasks."
            await self._send(session, {"t": "reply", "kind": "info", "text": reply})
            return
        channel = "link" if source == "phone" else "pc_voice"
        device = session.device_id if session else "pc"
        task = await submit_inbound(self.manager, InboundMessage(
            channel=channel, user_ref=device, text=text, is_voice=voice,
            received_ns=origin, stt_end_ns=stt_end, stt_backend=backend,
        ))
        self.jobs[task] = device
        self.status.update("thinking", text[:180])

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
            kind = {"done": "done", "paused": "question"}.get(data.get("status"), "error")
            text = redact(str(data.get("summary", "Task finished.")))
            await self._send(session, {"t": "reply", "kind": kind, "text": text[:12000]})
            self.status.update("idle")
        elif event.type == "ask_user.requested":
            await self._send(session, {"t": "reply", "kind": "question",
                                       "text": redact(str(data.get("question", "")))})
        else:
            self.status.update("working", str(data.get("title", "")), str(data.get("position", "")))
            await self._send(session, {"t": "plan", "items": data.get("items", [])})

    async def _send(self, session: Session | None, message: Json) -> None:
        if session is not None and self.session is session:
            with suppress(ConnectionClosed, TimeoutError):
                await asyncio.wait_for(session.send(message), 0.5)

    async def _error(self, session: Session | None, code: str, text: str) -> None:
        await self._send(session, {"t": "error", "code": code, "msg": text})
