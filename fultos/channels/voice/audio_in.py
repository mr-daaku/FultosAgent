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
    end_ns: int | None = field(default=None, init=False)
    chunks: int = field(default=0, init=False)
    received_bytes: int = field(default=0, init=False)
    first_sizes: list[int] = field(default_factory=list, init=False)
    last_size: int | None = field(default=None, init=False)
    last_flag: bool = field(default=False, init=False)
    _carry: bytes = field(default=b"", init=False, repr=False)

    def append(self, pcm: bytes, *, last: bool = False) -> bool:
        size = len(pcm)
        if self.received_bytes + size > MAX_UTTERANCE:
            raise ProtocolError("TOO_LARGE", "Audio exceeds 60 seconds.", close=1009)
        self.chunks += 1
        self.received_bytes += size
        if len(self.first_sizes) < 3:
            self.first_sizes.append(size)
        self.last_size, self.last_flag = size, last
        if not pcm:
            return False
        aligned = self._carry + pcm
        offset = len(aligned) - len(aligned) % 2
        aligned, self._carry = aligned[:offset], aligned[offset:]
        self.pcm.extend(aligned)
        return bool(aligned and self.mode == "auto" and self.vad.feed(aligned))

    def finish(self) -> None:
        self._carry = b""

    def accepted(self) -> bool:
        return bool(self.pcm and (self.mode != "auto" or self.vad.speech))


def to_wav(pcm: bytes) -> bytes:
    stream = io.BytesIO()
    with wave.open(stream, "wb") as writer:
        writer.setparams((1, 2, 16000, 0, "NONE", ""))
        writer.writeframes(pcm)
    return stream.getvalue()
