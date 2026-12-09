"""Capture and stream the newest changed desktop frame."""

from __future__ import annotations

import asyncio
import io
from dataclasses import dataclass
from hashlib import blake2b
from time import monotonic, process_time

from PIL import Image
from websockets.exceptions import ConnectionClosed

from fultos.core.link_settings import LinkScreenCfg
from fultos.core.logger import get_logger
from fultos.drivers.screen import capture, monitors
from fultos.link.protocol import Json, ProtocolError, pack_screen
from fultos.link.session import Session

log = get_logger("link")
BUFFER_LIMIT = 512 * 1024


def monitor_info() -> list[Json]:
    try:
        return [{"id": m.index, "w": m.width, "h": m.height,
                 "primary": m.left == 0 and m.top == 0} for m in monitors.list_monitors()]
    except (OSError, RuntimeError):
        return []


@dataclass(frozen=True)
class Frame:
    signature: bytes
    width: int
    height: int
    jpeg: bytes


def build_frame(cfg: LinkScreenCfg, quality: int, previous: bytes | None) -> Frame | None:
    region = None
    if cfg.monitor:
        target = next((m for m in monitors.list_monitors() if m.index == cfg.monitor), None)
        if target is None:
            raise ProtocolError("BAD_MONITOR", "The selected display is no longer available.")
        region = target.left, target.top, target.width, target.height
    image = capture.grab(region)
    if image.width > cfg.max_w:
        image = image.resize((cfg.max_w, max(1, round(image.height * cfg.max_w / image.width))),
                             Image.Resampling.BILINEAR)
    sample = image.resize((160, 90), Image.Resampling.BILINEAR)
    signature = blake2b(sample.tobytes(), digest_size=8).digest()
    if signature == previous:
        return None
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return Frame(signature, image.width, image.height, out.getvalue())


class ScreenStream:
    def __init__(self, session: Session, cfg: LinkScreenCfg) -> None:
        self.session, self.cfg = session, cfg
        self.fps, self.quality = float(cfg.fps), cfg.quality
        self.previous: bytes | None = None
        self.sent = self.dropped = self.size = self.captures = self.stable = 0
        self.capture_ms = 0.0

    def congested(self) -> bool:
        return self.session.socket.transport.get_write_buffer_size() >= BUFFER_LIMIT

    def slow_down(self) -> None:
        self.dropped += 1
        self.fps = max(1.0, self.fps * 0.75)
        self.quality = max(20, self.quality - 6)
        self.stable = 0

    async def tick(self) -> None:
        if self.congested():
            self.slow_down()
            return
        started = monotonic()
        frame = await asyncio.to_thread(build_frame, self.cfg, self.quality, self.previous)
        self.captures += 1
        self.capture_ms += (monotonic() - started) * 1000
        if frame is None:
            return
        if self.congested():
            self.slow_down()
            return
        try:
            await asyncio.wait_for(self.session.send(pack_screen(
                self.sent, frame.width, frame.height, frame.jpeg,
            )), timeout=0.4)
        except TimeoutError:
            self.slow_down()
            return
        self.previous = frame.signature
        self.sent += 1
        self.size += len(frame.jpeg)
        self.stable += 1
        if self.stable >= 15:
            self.fps = min(self.cfg.fps, self.fps + 1)
            self.quality = min(self.cfg.quality, self.quality + 2)
            self.stable = 0

    async def run(self) -> None:
        started, cpu = monotonic(), process_time()
        layouts = await asyncio.to_thread(monitor_info)
        next_probe = started + 1
        try:
            while True:
                tick = monotonic()
                if tick >= next_probe:
                    current = await asyncio.to_thread(monitor_info)
                    if current != layouts:
                        await self.session.send({"t": "monitors", "items": current})
                        layouts, self.previous = current, None
                    next_probe = tick + 1
                await self.tick()
                await asyncio.sleep(max(0, tick + 1 / self.fps - monotonic()))
        except ConnectionClosed:
            pass
        finally:
            elapsed = max(0.001, monotonic() - started)
            log.info(f"screen frames={self.sent} fps={self.sent/elapsed:.2f} "
                     f"mean_bytes={self.size/max(1, self.sent):.0f} dropped={self.dropped} "
                     f"capture_ms={self.capture_ms/max(1, self.captures):.1f} "
                     f"cpu_pct={(process_time()-cpu)*100/elapsed:.1f}")
