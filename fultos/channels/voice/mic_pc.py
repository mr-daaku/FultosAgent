"""PortAudio device discovery and 16 kHz PC input."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Device:
    id: str
    name: str


def devices() -> list[Device]:
    try:
        import sounddevice as sd

        return [Device(str(i), str(item["name"]))
                for i, item in enumerate(sd.query_devices()) if item["max_input_channels"] > 0]
    except Exception:  # noqa: BLE001 — missing package, DLL or audio service
        return []


def open_input(device: str, receive: Callable[[bytes], None]) -> Any:
    import sounddevice as sd

    choices = devices()
    if not choices:
        raise OSError("No microphone found.")
    selected = next((item.id for item in choices if item.id == device), None)
    if selected is None:
        default = str(sd.default.device[0])
        selected = next((item.id for item in choices if item.id == default), choices[0].id)

    def callback(data: Any, frames: int, timestamp: Any, status: Any) -> None:
        if data:
            receive(bytes(data))

    stream = sd.RawInputStream(device=int(selected), samplerate=16000, channels=1,
                               dtype="int16", blocksize=1600, callback=callback)
    try:
        stream.start()
    except Exception:
        stream.close()
        raise
    return stream
