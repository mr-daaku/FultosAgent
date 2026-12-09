"""Cached faster-whisper CPU adapter. Runtime opens a local model snapshot."""

from __future__ import annotations

import io
import wave
from os import cpu_count
from threading import Lock
from typing import Any

from fultos.core.logger import get_logger
from fultos.integrations.whisper_commands import decode_command

MODEL = "small"
log = get_logger("voice")


class LocalWhisper:
    def __init__(self) -> None:
        self._model: Any = None
        self._lock = Lock()

    def available(self) -> bool:
        try:
            from faster_whisper.utils import download_model

            download_model(MODEL, local_files_only=True)
            return True
        except Exception:  # noqa: BLE001 — optional wheel or cached weights may be missing
            return False

    def transcribe(self, wav: bytes, lang: str, prompt: str) -> tuple[str, str]:
        import numpy as np

        with wave.open(io.BytesIO(wav), "rb") as reader:
            pcm = reader.readframes(reader.getnframes())
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        with self._lock:
            model = self._load()
            try:
                if (result := decode_command(model, audio, lang, prompt)) is not None:
                    return result
            except Exception as exc:  # noqa: BLE001 — use the standard adapter on backend drift
                log.debug(f"Short command decoder fallback: {type(exc).__name__}")
            segments, info = model.transcribe(
                audio, language=None if lang == "auto" else lang,
                initial_prompt=prompt, vad_filter=True, beam_size=1,
                without_timestamps=True, condition_on_previous_text=False,
            )
            return " ".join(segment.text.strip() for segment in segments), info.language

    def preload(self) -> None:
        with self._lock:
            self._load()

    def _load(self) -> Any:
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(MODEL, device="cpu", compute_type="int8",
                                       local_files_only=True, cpu_threads=min(4, cpu_count() or 1))
        return self._model
