import asyncio
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from fultos.channels.voice import stt
from fultos.core.link_settings import SttCfg
from fultos.integrations.whisper_commands import decode_command


def _measured() -> SimpleNamespace:
    return SimpleNamespace(probe_ms=345.1, base_url="https://test.invalid/v1", model_id="tested")


async def test_auto_prioritizes_verified_cloud_and_reuses_pool(monkeypatch) -> None:
    local = Mock()
    local.available.return_value = True
    engine = stt.SpeechToText(SttCfg(), local)
    monkeypatch.setattr(engine, "_routes", lambda: [(_measured(), "test-value")])
    cloud = AsyncMock(return_value=stt.Transcript("Open Notepad", "en", "cloud"))
    monkeypatch.setattr(stt, "cloud_transcribe", cloud)
    try:
        assert await engine.probe() == "cloud"
        result = await engine.transcribe(b"\x01\x00", "en")
        assert result.backend == "cloud"
        assert cloud.await_args.args[2].startswith(b"RIFF")
        first = cloud.await_args.kwargs["client"]
        await engine.transcribe(b"\x01\x00", "en")
        assert cloud.await_args.kwargs["client"] is first
        local.transcribe.assert_not_called()
    finally:
        await engine.close()


async def test_auto_uses_local_when_cloud_unverified_or_failing(monkeypatch) -> None:
    local = Mock()
    local.available.return_value = True
    local.transcribe.return_value = ("notepad kholo", "hi")
    engine = stt.SpeechToText(SttCfg(), local)
    entry = _measured()
    entry.probe_ms = None
    monkeypatch.setattr(engine, "_routes", lambda: [(entry, "test-value")])
    cloud = AsyncMock(side_effect=TimeoutError())
    monkeypatch.setattr(stt, "cloud_transcribe", cloud)
    try:
        assert await engine.probe() == "local"
        assert (await engine.transcribe(b"\x01\x00")).backend == "local"
        cloud.assert_not_called()
        entry.probe_ms = 345.1
        assert (await engine.transcribe(b"\x01\x00")).backend == "local"
        assert (await engine.transcribe(b"\x01\x00")).backend == "local"
        cloud.assert_awaited_once()
    finally:
        await engine.close()


async def test_local_mode_never_sends_audio_to_cloud(monkeypatch) -> None:
    local = Mock()
    local.available.return_value = False
    engine = stt.SpeechToText(SttCfg(provider="local"), local)
    monkeypatch.setattr(engine, "_routes", Mock(side_effect=AssertionError("cloud route")))
    assert await engine.probe() == "none"
    with pytest.raises(stt.SttError) as caught:
        await engine.transcribe(b"\x00\x00")
    assert caught.value.code == "NO_PROVIDER"


async def test_all_providers_fail_with_safe_setup_guidance(monkeypatch) -> None:
    local = Mock()
    local.available.return_value = True
    local.transcribe.side_effect = RuntimeError("private-provider-detail")
    engine = stt.SpeechToText(SttCfg(), local)
    monkeypatch.setattr(engine, "_routes", lambda: [(_measured(), "test-value")])
    request = httpx.Request("POST", "https://api.example.com/audio/transcriptions")
    response = httpx.Response(401, request=request)
    cloud = AsyncMock(side_effect=httpx.HTTPStatusError("private", request=request,
                                                      response=response))
    monkeypatch.setattr(stt, "cloud_transcribe", cloud)
    assert await engine.probe() == "cloud"
    with pytest.raises(stt.SttError) as caught:
        await engine.transcribe(b"\x01\x00")
    assert caught.value.code == "NO_PROVIDER"
    assert engine.available == "none"
    assert "RuntimeError" in engine.issue and "HTTP 401" in engine.issue
    assert "Settings > Models" in engine.issue
    assert "private" not in engine.issue
    await engine.close()


async def test_cancelled_wait_keeps_only_one_native_inference() -> None:
    started, release = Event(), Event()

    def infer(*_: object) -> tuple[str, str]:
        started.set()
        assert release.wait(5)
        return "Open Notepad", "en"

    local = Mock()
    local.available.return_value = True
    local.transcribe.side_effect = infer
    engine = stt.SpeechToText(SttCfg(provider="local"), local)
    assert await engine.probe() == "local"
    waiting = asyncio.create_task(engine.transcribe(b"\x01\x00"))
    try:
        assert await asyncio.to_thread(started.wait, 2)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        with pytest.raises(stt.SttError, match="finishing the previous recording"):
            await engine.transcribe(b"\x01\x00")
        local.transcribe.assert_called_once()
    finally:
        release.set()
        if engine._local_job:
            await asyncio.wait_for(engine._local_job, 2)


async def test_warm_up_only_loads_a_ready_local_model() -> None:
    local = Mock()
    engine = stt.SpeechToText(SttCfg(provider="local"), local)
    await engine.warm_up()
    local.preload.assert_not_called()
    local.available.return_value = True
    assert await engine.probe() == "local"
    await engine.warm_up()
    local.preload.assert_called_once_with()
    local.transcribe.assert_not_called()


@pytest.mark.parametrize(("frames", "padded"), [(102, 512), (750, 800)])
def test_short_auto_command_uses_one_encoder_pass(
    monkeypatch: pytest.MonkeyPatch, frames: int, padded: int,
) -> None:
    np = pytest.importorskip("numpy")
    pytest.importorskip("faster_whisper")
    tokenizer = Mock()
    tokenizer.decode.return_value = "गाना चलाओ"
    monkeypatch.setattr("faster_whisper.tokenizer.Tokenizer", lambda *a, **kw: tokenizer)
    monkeypatch.setattr("faster_whisper.vad.get_speech_timestamps",
                        lambda samples: [{"start": 0, "end": samples.size}])
    model = Mock()
    model.model.is_multilingual = True
    model.model.detect_language.return_value = [[("<|hi|>", 0.92)]]
    model.model.generate.return_value = [SimpleNamespace(
        sequences_ids=[[1, 2]], scores=[-0.2], no_speech_prob=0.01,
    )]
    model.get_prompt.return_value = [1, 2, 3]
    model.feature_extractor.return_value = np.zeros((80, frames), dtype=np.float32)
    pcm = np.zeros(16000, dtype=np.float32)
    assert decode_command(model, pcm, "auto") == ("गाना चलाओ", "hi")
    model.encode.assert_called_once()
    assert model.encode.call_args.args[0].shape == (80, padded)
    assert "Notepad" in model.get_prompt.call_args.kwargs["hotwords"]
    model.model.detect_language.assert_called_once_with(model.encode.return_value)
    assert model.model.generate.call_args.args[0] is model.encode.return_value


def test_long_audio_keeps_standard_decoder_path() -> None:
    np = pytest.importorskip("numpy")
    model = Mock()
    assert decode_command(model, np.zeros(9 * 16000), "hi") is None
    model.encode.assert_not_called()
