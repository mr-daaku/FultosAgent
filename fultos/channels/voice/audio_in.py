"""Bounded PCM utterances shared by Link and the PC mic."""

from __future__ import annotations

import io
import wave
from dataclasses import dataclass, field

from fultos.channels.voice.vad import EnergyVAD
from fultos.link.protocol import MAX_UTTERANCE, ProtocolError


@dataclass
class Utterance:
    id: str
    mode: str
    lang: str
    pcm: bytearray = field(default_factory=bytearray, repr=False)
    vad: EnergyVAD = field(default_factory=EnergyVAD)

    def append(self, pcm: bytes) -> bool:
        if len(self.pcm) + len(pcm) > MAX_UTTERANCE:
            raise ProtocolError("TOO_LARGE", "Audio exceeds 60 seconds.", close=1009)
        self.pcm.extend(pcm)
        return self.mode == "auto" and self.vad.feed(pcm)

    def accepted(self) -> bool:
        return bool(self.pcm and (self.mode != "auto" or self.vad.speech))


def to_wav(pcm: bytes) -> bytes:
    stream = io.BytesIO()
    with wave.open(stream, "wb") as writer:
        writer.setparams((1, 2, 16000, 0, "NONE", ""))
        writer.writeframes(pcm)
    return stream.getvalue()
