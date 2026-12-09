"""Wire primitives for Fultos Link v1."""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from typing import Any

VERSION = 1
MAX_JSON = 64 * 1024
MAX_AUDIO = 64 * 1024
MAX_UTTERANCE = 60 * 16000 * 2
HEADER = struct.Struct("<BBI")
SIZE = struct.Struct("<HH")
SCREEN = 1
AUDIO = 2
FULL_FRAME = 1
LAST_CHUNK = 2
Json = dict[str, Any]


class ProtocolError(ValueError):
    def __init__(self, code: str, message: str, *, close: int = 1008) -> None:
        super().__init__(message)
        self.code = code
        self.close = close

    def as_message(self) -> Json:
        return {"t": "error", "code": self.code, "msg": str(self)}


def encode_json(message: Json) -> str:
    return json.dumps(message, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def read_json(data: str | bytes) -> Json:
    if not isinstance(data, str):
        raise ProtocolError("BAD_MESSAGE", "Expected a JSON text frame.")
    if len(data.encode("utf-8")) > MAX_JSON:
        raise ProtocolError("TOO_LARGE", "JSON exceeds 64 KB.", close=1009)
    try:
        message = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise ProtocolError("BAD_MESSAGE", "Invalid JSON.") from exc
    if not isinstance(message, dict) or not isinstance(message.get("t"), str):
        raise ProtocolError("BAD_MESSAGE", "Missing message type.")
    return message


def expect(data: str | bytes, kind: str) -> Json:
    message = read_json(data)
    if message["t"] != kind:
        raise ProtocolError("BAD_MESSAGE", f"Expected {kind} during pairing.")
    return message


@dataclass(frozen=True)
class AudioChunk:
    seq: int
    pcm: bytes
    last: bool


def pack_audio(seq: int, pcm: bytes, *, last: bool = False) -> bytes:
    _check_pcm(pcm)
    return HEADER.pack(AUDIO, LAST_CHUNK if last else 0, seq) + pcm


def read_audio(frame: bytes) -> AudioChunk:
    kind, flags, seq = _header(frame)
    if kind != AUDIO or flags & ~LAST_CHUNK:
        raise ProtocolError("BAD_MEDIA", "Expected PCM audio.")
    pcm = frame[HEADER.size:]
    _check_pcm(pcm)
    return AudioChunk(seq, pcm, bool(flags & LAST_CHUNK))


def _check_pcm(pcm: bytes) -> None:
    if len(pcm) > MAX_AUDIO:
        raise ProtocolError("TOO_LARGE", "Audio chunk exceeds 64 KB.", close=1009)
    if not pcm or len(pcm) % 2:
        raise ProtocolError("BAD_MEDIA", "Invalid PCM16 sample length.")


@dataclass(frozen=True)
class ScreenFrame:
    seq: int
    width: int
    height: int
    jpeg: bytes


def pack_screen(seq: int, width: int, height: int, jpeg: bytes) -> bytes:
    return HEADER.pack(SCREEN, FULL_FRAME, seq) + SIZE.pack(width, height) + jpeg


def read_screen(data: bytes) -> ScreenFrame:
    kind, flags, seq = _header(data)
    offset = HEADER.size
    if kind != SCREEN or flags != FULL_FRAME or len(data) <= offset + SIZE.size:
        raise ProtocolError("BAD_MEDIA", "Invalid screen frame.")
    width, height = SIZE.unpack_from(data, offset)
    return ScreenFrame(seq, width, height, data[offset + SIZE.size:])


def _header(data: bytes) -> tuple[int, int, int]:
    if len(data) < HEADER.size:
        raise ProtocolError("BAD_MEDIA", "Media frame header is incomplete.")
    return HEADER.unpack_from(data)
