"""Publish the transcript, provider status and voice latency to the task path."""

from __future__ import annotations

import asyncio
from string import hexdigits
from time import perf_counter_ns
from typing import TYPE_CHECKING

from fultos.channels.voice.audio_in import Utterance
from fultos.channels.voice.stt import SttError
from fultos.core.latency import NS_PER_MS
from fultos.core.logger import get_logger
from fultos.link.session import Session
from fultos.security.secrets import redact

if TYPE_CHECKING:
    from fultos.link.bridge import LinkBridge

log = get_logger("voice")


async def transcribe(
    bridge: LinkBridge, audio: Utterance, session: Session | None,
    source: str, origin: int, timeout: float,
) -> None:
    text = detail = backend = ""
    stt_end = None
    stt = bridge.stt
    previous_provider = stt.available, stt.issue
    try:
        if not audio.accepted():
            raise SttError("NO_SPEECH", "No speech was recorded.")
        bridge.status.update("transcribing")
        await bridge.bus.emit("voice.state", state="transcribing")
        async with asyncio.timeout(timeout):
            result = await stt.transcribe(bytes(audio.pcm), audio.lang)
        heard = redact(result.text).strip().rstrip(".?!।").strip()
        if not heard:
            raise SttError("NO_SPEECH", "No speech was heard.")
        stt_end = perf_counter_ns()
        log.info(f"transcript source={source} backend={result.backend} model={result.model} "
                 f"latency_ms={(stt_end-origin)/NS_PER_MS:.0f}")
        uuid_hex = len(audio.id) == 32 and all(c in hexdigits for c in audio.id)
        uid = audio.id if uuid_hex else redact(audio.id)
        await bridge.bus.emit("voice.transcript", text=heard)
        text, backend = heard, result.backend
    except TimeoutError:
        detail = "Transcription timed out. Try a shorter recording."
        await _error(bridge, session, source, "TIMEOUT", detail)
    except SttError as exc:
        detail = str(exc)
        await _error(bridge, session, source, exc.code, detail)
    except Exception as exc:  # noqa: BLE001 — keep the session on provider failures
        detail = "Transcription failed. See Settings > Voice."
        log.warning(f"Unexpected STT error: {type(exc).__name__}")
        await _error(bridge, session, source, "STT_FAILED", detail)
    finally:
        if text:
            bridge.status.update("idle")
        else:
            await bridge.status.idle(session, detail)
        await bridge.bus.emit("voice.state", state="idle")
    try:
        if text:
            await asyncio.gather(
                bridge._send(session, {"t": "transcript", "utt": uid, "text": text, "final": True,
                                       "lang": result.language, "source": source}),
                bridge._submit(session, text, True, source, origin, stt_end, backend),
            )
    finally:
        if previous_provider != (stt.available, stt.issue):
            await bridge.bus.emit("voice.provider")


async def _error(
    bridge: LinkBridge, session: Session | None, source: str, code: str, text: str,
) -> None:
    log.warning(f"transcription {code} source={source}")
    await bridge._error(session, code, text)
