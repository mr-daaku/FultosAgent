from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from PIL import Image

from fultos.core.link_settings import LinkScreenCfg
from fultos.link import screen_stream
from fultos.link.protocol import read_screen


def test_resize_and_skip_identical_pixels(monkeypatch) -> None:
    monkeypatch.setattr(screen_stream.capture, "grab", lambda _: Image.new("RGB", (1920, 1080)))
    cfg = LinkScreenCfg()
    frame = screen_stream.build_frame(cfg, cfg.quality, None)
    assert frame is not None and (frame.width, frame.height) == (1280, 720)
    assert frame.jpeg.startswith(b"\xff\xd8")
    assert screen_stream.build_frame(cfg, cfg.quality, frame.signature) is None


async def test_backpressure_skips_capture_then_sends_latest(monkeypatch) -> None:
    transport = Mock()
    transport.get_write_buffer_size.return_value = screen_stream.BUFFER_LIMIT
    session = SimpleNamespace(socket=SimpleNamespace(transport=transport), send=AsyncMock())
    stream = screen_stream.ScreenStream(session, LinkScreenCfg())
    frame = screen_stream.Frame(b"sample", 640, 360, b"jpeg")
    build = Mock(return_value=frame)
    monkeypatch.setattr(screen_stream, "build_frame", build)
    await stream.tick()
    assert (stream.dropped, stream.fps, stream.quality) == (1, 6, 49)
    build.assert_not_called()
    transport.get_write_buffer_size.return_value = 0
    await stream.tick()
    assert read_screen(session.send.call_args.args[0]).jpeg == b"jpeg"
    assert stream.sent == 1 and stream.previous == b"sample"
