"""Route PCM transcription to local Whisper or a configured ASR provider."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import httpx
from keyring.errors import KeyringError

from fultos.channels.voice.audio_in import to_wav
from fultos.core.config import ConfigError, ModelEntry, load_models, require_model_key
from fultos.core.link_settings import SttCfg
from fultos.core.logger import get_logger
from fultos.integrations.whisper_local import LocalWhisper

log = get_logger("voice")
PROMPT = ("Hinglish Hindi-English desktop commands. Common names: Notepad, YouTube, "
          "Edge, Chrome, Telegram. Example: Notepad kholo.")


class SttError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str
    backend: str


class SpeechToText:
    def __init__(self, config: SttCfg, local: LocalWhisper | None = None) -> None:
        self.config = config
        self.local = local or LocalWhisper()
        self.available = "none"
        self.local_ready = False

    async def probe(self) -> str:
        self.local_ready = self.config.provider != "cloud" and await asyncio.to_thread(
            self.local.available,
        )
        self.available = ("local" if self.local_ready else "cloud"
                          if self.config.provider != "local" and self._routes() else "none")
        return self.available

    def _routes(self) -> list[tuple[ModelEntry, str]]:
        try:
            entries = load_models()
        except ConfigError:
            return []
        routes = []
        for entry in entries:
            if entry.task == "asr" and not entry.is_placeholder:
                try:
                    routes.append((entry, require_model_key(entry)))
                except (ConfigError, KeyringError, OSError):
                    continue
        return routes

    async def transcribe(self, pcm: bytes, language: str = "auto") -> Transcript:
        language = self.config.language if language == "auto" else language
        wav = to_wav(pcm)
        failed = False
        if self.local_ready and self.config.provider != "cloud":
            try:
                text, lang = await asyncio.to_thread(self.local.transcribe, wav, language, PROMPT)
                return Transcript(text.strip(), lang, "local")
            except Exception as exc:  # noqa: BLE001 — local runtime may have DLL/model errors
                log.warning(f"Local transcription failed: {type(exc).__name__}")
                failed = True
        if self.config.provider != "local":
            for model, key in self._routes():
                try:
                    return await cloud_transcribe(model, key, wav, language)
                except (httpx.HTTPError, ValueError) as exc:
                    log.warning(f"Cloud transcription failed: {type(exc).__name__}")
                    failed = True
        if failed:
            raise SttError("STT_FAILED", "Transcription failed. Check Voice settings.")
        raise SttError("NO_PROVIDER", "No speech-to-text provider is available.")


async def cloud_transcribe(model: ModelEntry, key: str, wav: bytes, language: str) -> Transcript:
    data = {"model": model.model_id, "prompt": PROMPT, "response_format": "json"}
    if language != "auto":
        data["language"] = language
    async with httpx.AsyncClient(timeout=min(model.timeout_s, 60), follow_redirects=False) as http:
        response = await http.post(
            model.base_url.rstrip("/") + "/audio/transcriptions",
            headers={"Authorization": f"Bearer {key}"}, data=data,
            files={"file": ("speech.wav", wav, "audio/wav")},
        )
        response.raise_for_status()
        result = response.json()
    if not isinstance(result, dict) or not isinstance(result.get("text"), str):
        raise ValueError("Audio provider returned an invalid response.")
    lang = result.get("language") or language
    return Transcript(result["text"].strip(), lang if isinstance(lang, str) else language, "cloud")
