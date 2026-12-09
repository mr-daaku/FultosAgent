"""Cached faster-whisper CPU adapter. Runtime opens a local model snapshot."""

from __future__ import annotations

import io
import wave
from os import cpu_count
from threading import Lock
from typing import Any

MODEL = "small"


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
        from faster_whisper import WhisperModel

        with wave.open(io.BytesIO(wav), "rb") as reader:
            pcm = reader.readframes(reader.getnframes())
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        with self._lock:
            if self._model is None:
                self._model = WhisperModel(MODEL, device="cpu", compute_type="int8",
                                           local_files_only=True,
                                           cpu_threads=min(4, cpu_count() or 1))
            segments, info = self._model.transcribe(
                audio, language=None if lang == "auto" else lang,
                initial_prompt=prompt, vad_filter=True, beam_size=1,
            )
            return " ".join(segment.text.strip() for segment in segments), info.language
