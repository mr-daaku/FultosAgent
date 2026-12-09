"""Phone recording setup and privacy-safe end-of-utterance metrics."""

from __future__ import annotations

from fultos.channels.voice.audio_in import Utterance
from fultos.core.logger import get_logger
from fultos.link.protocol import Json, ProtocolError

log = get_logger("link")


def start_utterance(message: Json) -> Utterance:
    uid, mode, lang = message.get("utt"), message.get("mode"), message.get("lang")
    fmt = message.get("rate"), message.get("ch"), message.get("fmt")
    if (not isinstance(uid, str) or not 1 <= len(uid) <= 128
            or mode not in ("hold", "toggle", "auto") or lang not in ("hi", "en", "auto")
            or fmt != (16000, 1, "s16le")):
        raise ProtocolError("BAD_MESSAGE", "Use PCM16 mono at 16 kHz.")
    return Utterance(uid, mode, lang)


def finish_utterance(audio: Utterance, reason: str) -> None:
    audio.finish()
    log.info(f"audio ended reason={reason} chunks={audio.chunks} bytes={audio.received_bytes} "
             f"first_sizes={audio.first_sizes} last_flag={audio.last_flag} "
             f"last_empty={audio.last_size == 0} last_odd={bool((audio.last_size or 0) % 2)} "
             f"duration_ms={len(audio.pcm) / 32:.1f}")
