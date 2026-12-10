"""Route PCM transcription to local Whisper or a configured ASR provider."""

from __future__ import annotations

import asyncio
from time import monotonic

import httpx
from keyring.errors import KeyringError

from fultos.channels.voice.audio_in import to_wav
from fultos.channels.voice.cloud_asr import PROMPT, Transcript
from fultos.channels.voice.cloud_asr import transcribe as cloud_transcribe
from fultos.core.config import ConfigError, ModelEntry, load_models, require_model_key
from fultos.core.link_settings import SttCfg
from fultos.core.logger import get_logger
from fultos.integrations.whisper_local import MODEL, LocalWhisper

log = get_logger("voice")
_LOCAL_MISSING = "Whisper Small or its cached model files are unavailable."
_CLOUD_MISSING = "No eligible cloud ASR route. Run Test in Settings > Models."
_SETUP_HELP = ("In Settings > Voice, choose Automatic with Whisper Small installed, "
               "or add an ASR model and API key in Settings > Models.")


class SttError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class SpeechToText:
    def __init__(self, config: SttCfg, local: LocalWhisper | None = None) -> None:
        self.config = config
        self.local = local or LocalWhisper()
        self.available = "none"
        self.issue = ""
        self.local_ready = False
        self._local_job: asyncio.Task[tuple[str, str]] | None = None
        self._client: httpx.AsyncClient | None = None
        self._cloud_backoff: dict[tuple[str, str], float] = {}

    async def probe(self) -> str:
        self.local_ready = self.config.provider != "cloud" and await asyncio.to_thread(
            self.local.available,
        )
        if self.config.provider != "local" and await self._configured_routes():
            self.available, self.issue = "cloud", ""
        elif self.local_ready:
            self.available, self.issue = "local", ""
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

    async def _configured_routes(self) -> list[tuple[ModelEntry, str]]:
        routes = await asyncio.to_thread(self._routes)
        if self.config.provider == "auto":
            return [(model, key) for model, key in routes if model.probe_ms is not None]
        return routes

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    def _pool(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(follow_redirects=False, limits=httpx.Limits(
                max_connections=4, max_keepalive_connections=2, keepalive_expiry=45,
            ))
        return self._client

    async def transcribe(self, pcm: bytes, language: str = "auto") -> Transcript:
        language = self.config.language if language == "auto" else language
        wav = to_wav(pcm)
        reasons: list[str] = []
        if self.config.provider != "local":
            if result := await self._cloud(wav, language, reasons):
                self.available, self.issue = "cloud", ""
                return result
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
        raise self._no_provider(reasons)

    async def _cloud(self, wav: bytes, language: str, reasons: list[str]) -> Transcript | None:
        routes = await self._configured_routes()
        if not routes:
            reasons.append(_CLOUD_MISSING)
            return None
        fast_fallback = self.config.provider == "auto" and self.local_ready
        for model, key in routes:
            identity = model.base_url, model.model_id
            if fast_fallback and self._cloud_backoff.get(identity, 0) > monotonic():
                continue
            try:
                async with asyncio.timeout(1 if fast_fallback else 12):
                    return await cloud_transcribe(model, key, wav, language, client=self._pool())
            except (httpx.HTTPError, ValueError, TimeoutError) as exc:
                failure = (f"HTTP {exc.response.status_code}" if isinstance(
                    exc, httpx.HTTPStatusError,
                ) else type(exc).__name__)
                detail = f"Cloud transcription failed ({failure})."
                reasons.append(detail)
                log.warning(detail)
                if fast_fallback:
                    self._cloud_backoff[identity] = monotonic() + 30
                    return None
        return None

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
