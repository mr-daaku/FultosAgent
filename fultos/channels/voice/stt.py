"""Route PCM transcription to local Whisper or a configured ASR provider."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from time import monotonic

import httpx
from keyring.errors import KeyringError

from fultos.channels.voice.audio_in import to_wav
from fultos.core.config import ConfigError, ModelEntry, load_models, require_model_key
from fultos.core.link_settings import SttCfg
from fultos.core.logger import get_logger
from fultos.integrations.whisper_local import MODEL, LocalWhisper

log = get_logger("voice")
PROMPT = ("Hinglish Hindi-English desktop commands. Common names: Notepad, YouTube, "
          "Edge, Chrome, Telegram. Example: Notepad kholo.")
_LOCAL_MISSING = "Whisper Small or its cached model files are unavailable."
_CLOUD_MISSING = "No cloud ASR model with an API key is configured."
_SETUP_HELP = ("In Settings > Voice, choose Automatic with Whisper Small installed, "
               "or add an ASR model and API key in Settings > Models.")


class SttError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str
    backend: str
    model: str = ""


class SpeechToText:
    def __init__(self, config: SttCfg, local: LocalWhisper | None = None) -> None:
        self.config = config
        self.local = local or LocalWhisper()
        self.available = "none"
        self.issue = ""
        self.local_ready = False
        self._local_job: asyncio.Task[tuple[str, str]] | None = None

    async def probe(self) -> str:
        self.local_ready = self.config.provider != "cloud" and await asyncio.to_thread(
            self.local.available,
        )
        if self.local_ready:
            self.available, self.issue = "local", ""
        elif self.config.provider != "local" and await asyncio.to_thread(self._routes):
            self.available, self.issue = "cloud", ""
        else:
            self._no_provider(
                [_LOCAL_MISSING] if self.config.provider == "local" else
                [_CLOUD_MISSING] if self.config.provider == "cloud" else
                [_LOCAL_MISSING, _CLOUD_MISSING],
            )
        return self.available

    async def warm_up(self) -> None:
        if not self.local_ready:
            return
        started = monotonic()
        try:
            await asyncio.to_thread(self.local.preload)
        except Exception as exc:  # noqa: BLE001 — recognition still has its normal fallback
            log.warning(f"Local STT warm-up failed: {type(exc).__name__}")
        else:
            log.info(f"Local STT model={MODEL} ready in {(monotonic()-started)*1000:.0f} ms")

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
        reasons: list[str] = []
        if self.config.provider != "cloud":
            if not self.local_ready:
                reasons.append(_LOCAL_MISSING)
            elif self._local_job and not self._local_job.done():
                reasons.append("Local Whisper is finishing the previous recording.")
            else:
                try:
                    text, lang = await self._transcribe_local(wav, language)
                except Exception as exc:  # noqa: BLE001 — local runtime may have DLL/model errors
                    detail = f"Local Whisper failed ({type(exc).__name__})."
                    reasons.append(detail)
                    log.warning(detail)
                else:
                    self.available, self.issue = "local", ""
                    return Transcript(text.strip(), lang, "local", MODEL)
        if self.config.provider != "local":
            routes = await asyncio.to_thread(self._routes)
            if not routes:
                reasons.append(_CLOUD_MISSING)
            for model, key in routes:
                try:
                    result = await cloud_transcribe(model, key, wav, language)
                except (httpx.HTTPError, ValueError) as exc:
                    failure = (f"HTTP {exc.response.status_code}" if isinstance(
                        exc, httpx.HTTPStatusError,
                    ) else type(exc).__name__)
                    detail = f"Cloud transcription failed ({failure})."
                    reasons.append(detail)
                    log.warning(detail)
                else:
                    self.available, self.issue = "cloud", ""
                    return result
        raise self._no_provider(reasons)

    def _no_provider(self, reasons: list[str]) -> SttError:
        self.available = "none"
        self.issue = " ".join(["No working speech-to-text provider.", *reasons, _SETUP_HELP])
        return SttError("NO_PROVIDER", self.issue)

    async def _transcribe_local(self, wav: bytes, language: str) -> tuple[str, str]:
        job = asyncio.create_task(asyncio.to_thread(self.local.transcribe, wav, language, PROMPT))
        self._local_job = job
        job.add_done_callback(_collect_local_error)
        # Cancelling the await can't interrupt a native Whisper call.
        return await asyncio.shield(job)


def _collect_local_error(job: asyncio.Task[tuple[str, str]]) -> None:
    if not job.cancelled():
        job.exception()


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
    return Transcript(result["text"].strip(), lang if isinstance(lang, str) else language,
                      "cloud", model.model_id)
