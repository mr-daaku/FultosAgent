from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, Mock

import pytest
from websockets.asyncio.client import ClientConnection, connect

from fultos.channels.voice.stt import SpeechToText, SttError, Transcript
from fultos.core.event_bus import EventBus
from fultos.core.link_settings import SttCfg
from fultos.core.task_manager import TaskManager
from fultos.link import auth, protocol
from fultos.link import bridge as bridge_module
from fultos.link.bridge import LinkBridge
from fultos.link.netinfo import LOOPBACK
from fultos.link.server import LinkServer
from scripts.mock_phone import pair


@pytest.fixture
async def phone() -> AsyncIterator[tuple[ClientConnection, LinkBridge]]:
    bridge = LinkBridge(Mock(spec=TaskManager), EventBus(), SpeechToText(SttCfg()))
    bridge.stt.transcribe = AsyncMock()
    link, key = LinkServer(), auth.new_key()
    link.on_session = bridge.connected
    link.on_message = bridge.receive
    link.on_bad_media = bridge.bad_media
    await link.start(LOOPBACK, 0, key)
    try:
        async with connect(f"ws://127.0.0.1:{link.port}/link") as client:
            assert (await pair(client, key, "test-phone"))["t"] == "ready"
            yield client, bridge
    finally:
        await link.stop()


async def send(client: ClientConnection, **message: object) -> None:
    await client.send(protocol.encode_json(message))


async def receive(client: ClientConnection, kind: str) -> protocol.Json:
    async with asyncio.timeout(3):
        while True:
            message = protocol.read_json(await client.recv())
            if message["t"] == kind:
                return message


async def start(client: ClientConnection, uid: str) -> None:
    await send(client, t="audio.start", utt=uid, rate=16000, ch=1, fmt="s16le",
               mode="hold", lang="auto")


async def test_bad_frame_discards_only_current_utterance(phone) -> None:
    client, bridge = phone
    await start(client, "one")
    await client.send(protocol.pack_audio(0, b"\x01\x00"))
    await client.send(b"\x02")
    assert (await receive(client, "error"))["code"] == "BAD_MEDIA"
    assert bridge.utterance is None
    await send(client, t="audio.stop", utt="one", reason="released")
    await start(client, "two")
    await client.send(protocol.pack_audio(1, b"\x02\x00"))
    await send(client, t="ping", ts=23)
    assert (await receive(client, "pong"))["ts"] == 23
    assert bridge.utterance is not None
    assert bridge.utterance.pcm == b"\x02\x00"
    bridge.stt.transcribe.assert_not_awaited()


@pytest.mark.parametrize("code", ["NO_SPEECH", "NO_PROVIDER", "STT_FAILED", "TIMEOUT"])
async def test_audio_stop_has_terminal_result_and_idle(phone, monkeypatch, code: str) -> None:
    client, bridge = phone

    async def hang(*_: object) -> None:
        await asyncio.Event().wait()

    if code == "TIMEOUT":
        monkeypatch.setattr(bridge_module, "STT_TIMEOUT", 0.35)
        bridge.stt.transcribe.side_effect = hang
    elif code == "NO_PROVIDER":
        bridge.stt.transcribe.side_effect = SttError(code, "Set up STT in Settings > Voice.")
    elif code == "STT_FAILED":
        bridge.stt.transcribe.side_effect = RuntimeError("adapter failure")
    await start(client, "one")
    if code != "NO_SPEECH":
        await client.send(protocol.pack_audio(0, b"\x00\x20" * 1600, last=True))
    await send(client, t="audio.stop", utt="one", reason="released")
    error = await receive(client, "error")
    assert error["code"] == code
    assert await receive(client, "status") == {
        "t": "status", "state": "idle", "task": "", "step": "", "detail": error["msg"],
    }
    if code == "NO_SPEECH":
        bridge.stt.transcribe.assert_not_awaited()
    bridge.manager.submit.assert_not_awaited()


async def test_cancel_sends_idle_without_transcribing(phone) -> None:
    client, bridge = phone
    await start(client, "one")
    await client.send(protocol.pack_audio(1, b"\x00\x20", last=True))
    await send(client, t="audio.stop", utt="one", reason="cancel")
    async with asyncio.timeout(3):
        while (status := await receive(client, "status"))["detail"] != "Recording cancelled.":
            pass
    assert status["state"] == "idle"
    bridge.stt.transcribe.assert_not_awaited()


async def test_vad_runs_transcription_without_audio_stop(phone) -> None:
    client, bridge = phone
    bridge.stt.transcribe.return_value = Transcript("", "hi", "local", "small")
    await send(client, t="audio.start", utt="one", rate=16000, ch=1, fmt="s16le",
               mode="auto", lang="auto")
    await client.send(protocol.pack_audio(0, b"\x00\x20" * 1600))
    for seq in range(1, 13):
        await client.send(protocol.pack_audio(seq, bytes(3200)))
    error = await receive(client, "error")
    assert error["code"] == "NO_SPEECH"
    assert (await receive(client, "status"))["state"] == "idle"
    bridge.stt.transcribe.assert_awaited_once()
