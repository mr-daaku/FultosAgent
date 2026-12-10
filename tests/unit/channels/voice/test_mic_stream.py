import asyncio
from unittest.mock import AsyncMock, Mock

from fultos.channels.voice import mic_stream


async def test_push_to_talk_reads_pcm_and_closes_device(monkeypatch) -> None:
    level_seen = asyncio.Event()
    stream = Mock()

    def open_audio(device, receive):
        receive(b"\x00\x20" * 1600)
        return stream

    async def meter(state: str, level: int) -> None:
        if level:
            level_seen.set()

    monkeypatch.setattr(mic_stream.mic_pc, "open_input", open_audio)
    finish = AsyncMock()
    ptt = mic_stream.MicStream(meter, finish)
    ptt.start("", "hi")
    try:
        await asyncio.wait_for(level_seen.wait(), timeout=3)
    finally:
        await ptt.stop()
    finish.assert_awaited_once()
    assert len(finish.await_args.args[0].pcm) == 3200
    stream.close.assert_called_once()


async def test_missing_input_is_nonfatal(monkeypatch) -> None:
    monkeypatch.setattr(mic_stream.mic_pc, "open_input", Mock(side_effect=OSError("No mic")))
    meter, finish = AsyncMock(), AsyncMock()
    ptt = mic_stream.MicStream(meter, finish)
    ptt.start("", "auto")
    await asyncio.wait_for(ptt.task, 3)
    assert [call.args[0] for call in meter.await_args_list] == ["mic unavailable", "idle"]
    finish.assert_not_called()


async def test_pc_endpoint_after_500ms_of_silence(monkeypatch) -> None:
    def input_stream(_, receive):
        receive(b"\x00\x20" * 1600)
        for _ in range(5):
            receive(bytes(3200))
        return Mock()

    monkeypatch.setattr(mic_stream.mic_pc, "open_input", input_stream)
    finish = AsyncMock()
    ptt = mic_stream.MicStream(AsyncMock(), finish)
    ptt.start("", "auto")
    await asyncio.wait_for(ptt.task, 2)
    finish.assert_awaited_once()
    utterance = finish.await_args.args[0]
    assert utterance.end_ns and len(utterance.pcm) == 19200
