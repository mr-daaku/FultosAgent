from unittest.mock import AsyncMock, Mock

import pytest

from fultos.channels.voice import stt
from fultos.core.link_settings import SttCfg


async def test_auto_falls_back_to_configured_cloud(monkeypatch) -> None:
    local = Mock()
    local.available.return_value = True
    local.transcribe.side_effect = RuntimeError()
    engine = stt.SpeechToText(SttCfg(), local)
    monkeypatch.setattr(engine, "_routes", lambda: [(Mock(), "test-value")])
    cloud = AsyncMock(return_value=stt.Transcript("Open Notepad", "en", "cloud"))
    monkeypatch.setattr(stt, "cloud_transcribe", cloud)
    assert await engine.probe() == "local"
    result = await engine.transcribe(b"\x01\x00", "en")
    assert result.backend == "cloud"
    assert cloud.await_args.args[2].startswith(b"RIFF")


async def test_local_mode_never_sends_audio_to_cloud(monkeypatch) -> None:
    local = Mock()
    local.available.return_value = False
    engine = stt.SpeechToText(SttCfg(provider="local"), local)
    monkeypatch.setattr(engine, "_routes", Mock(side_effect=AssertionError("cloud route")))
    assert await engine.probe() == "none"
    with pytest.raises(stt.SttError) as caught:
        await engine.transcribe(b"\x00\x00")
    assert caught.value.code == "NO_PROVIDER"
