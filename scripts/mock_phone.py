"""Connect to Fultos Link, save PNG frames, and send WAV audio or text."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import io
import os
import sys
import wave
from pathlib import Path
from time import monotonic
from uuid import uuid4

from PIL import Image
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fultos.link import auth, protocol  # noqa: E402
from fultos.link.protocol import Json  # noqa: E402


async def pair(socket: ClientConnection, key: str, device_id: str) -> Json:
    await socket.send(protocol.encode_json({
        "t": "hello", "v": 1, "device": "Mock phone", "dev_id": device_id, "app": "0.1.0",
    }))
    reply = protocol.read_json(await socket.recv())
    if reply["t"] != "challenge":
        return reply
    await socket.send(protocol.encode_json({
        "t": "auth", "mac": auth.proof(auth.normalize_key(key), reply["nonce"], device_id),
    }))
    return protocol.read_json(await socket.recv())


async def keepalive(socket: ClientConnection) -> None:
    while True:
        await socket.send(protocol.encode_json({"t": "ping", "ts": int(monotonic() * 1000)}))
        await asyncio.sleep(5)


async def send_wav(
    socket: ClientConnection, filename: Path, language: str, case: str = "aligned",
) -> None:
    with wave.open(str(filename), "rb") as reader:
        if (reader.getframerate(), reader.getnchannels(), reader.getsampwidth()) != (16000, 1, 2):
            raise ValueError("WAV must be PCM16 mono at 16 kHz.")
        pcm = reader.readframes(reader.getnframes())
    if len(pcm) > protocol.MAX_UTTERANCE:
        raise ValueError("WAV exceeds 60 seconds.")
    utterance = uuid4().hex
    await socket.send(protocol.encode_json({
        "t": "audio.start", "utt": utterance, "rate": 16000, "ch": 1,
        "fmt": "s16le", "mode": "hold", "lang": language,
    }))
    seq = offset = 0
    while offset < len(pcm):
        size = 3199 if case == "odd-split" and offset == 0 else 3200
        chunk = pcm[offset:offset + size]
        offset += len(chunk)
        await socket.send(protocol.pack_audio(seq, chunk, last=offset == len(pcm)
                                              and case != "empty-last"))
        seq += 1
        await asyncio.sleep(len(chunk) / 32000)
    if case == "empty-last":
        await socket.send(protocol.pack_audio(seq, b"", last=True))
    reason = "cancel" if case == "cancel" else "released"
    await socket.send(protocol.encode_json({"t": "audio.stop", "utt": utterance, "reason": reason}))


class Frames:
    def __init__(self, directory: Path | None) -> None:
        self.directory = directory
        self.count = self.bytes = 0
        self.latest: protocol.ScreenFrame | None = None
        self.writer: asyncio.Task[None] | None = None

    def add(self, data: bytes) -> None:
        frame = protocol.read_screen(data)
        self.count += 1
        self.bytes += len(frame.jpeg)
        if self.directory is not None:
            self.latest = frame
            if self.writer is None or self.writer.done():
                self.writer = asyncio.create_task(self._drain())

    async def _drain(self) -> None:
        while self.latest:
            frame, self.latest = self.latest, None
            await asyncio.to_thread(self._save, frame)

    def _save(self, frame: protocol.ScreenFrame) -> None:
        assert self.directory is not None
        self.directory.mkdir(parents=True, exist_ok=True)
        with Image.open(io.BytesIO(frame.jpeg)) as image:
            image.save(self.directory / f"frame-{frame.seq:06d}.png")


async def run_phone(args: argparse.Namespace, key: str, device_id: str) -> int:
    frames = Frames(args.output)
    async with connect(f"ws://{args.host}:{args.port}/link", max_size=4 * 1024 * 1024,
                       proxy=None, ping_interval=None) as socket:
        reply = await pair(socket, key, device_id)
        print(protocol.encode_json(reply), flush=True)
        if reply["t"] != "ready":
            return 1
        tasks = [asyncio.create_task(keepalive(socket))]
        if args.view:
            await socket.send(protocol.encode_json({
                "t": "view.set", "on": True, "fps": args.fps, "quality": args.quality,
                "max_w": args.max_w, "monitor": args.monitor,
            }))
        if args.text:
            await socket.send(protocol.encode_json({"t": "text", "text": args.text, "lang": "en"}))
        if args.wav:
            tasks.append(asyncio.create_task(send_wav(socket, args.wav, args.lang, args.wav_case)))
        started = monotonic()
        elapsed = False
        try:
            async with asyncio.timeout(args.seconds):
                async for message in socket:
                    if isinstance(message, bytes):
                        frames.add(message)
                    else:
                        item = protocol.read_json(message)
                        if item["t"] == "pong":
                            item["rtt_ms"] = int(monotonic() * 1000) - item["ts"]
                        print(protocol.encode_json(item), flush=True)
        except TimeoutError:
            elapsed = True
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            outcomes = await asyncio.gather(*tasks, return_exceptions=True)
            for outcome in outcomes:
                if isinstance(outcome, Exception) and not isinstance(outcome, ConnectionClosed):
                    raise outcome
            if frames.writer:
                await frames.writer
        if args.view:
            mean = frames.bytes / max(1, frames.count)
            print(f"frames={frames.count} fps={frames.count / (monotonic()-started):.2f} "
                  f"mean_jpeg_bytes={mean:.0f}")
    return int(args.reconnect and not elapsed)


async def run(args: argparse.Namespace, key: str) -> int:
    device = args.device_id or str(uuid4())
    code = 0
    delays = (0, 1, 2, 4, 8, 15) if args.reconnect else (0,) * args.attempts
    for delay in delays:
        await asyncio.sleep(delay)
        try:
            code = await run_phone(args, key, device)
        except (OSError, ConnectionClosed, TimeoutError) as exc:
            print(f"Connection closed ({type(exc).__name__})", flush=True)
            code = 1
        if args.reconnect and code == 0:
            break
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--seconds", type=float, default=8)
    parser.add_argument("--device-id")
    parser.add_argument("--attempts", type=int, default=1)
    parser.add_argument("--reconnect", action="store_true")
    parser.add_argument("--view", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--monitor", type=int, default=0)
    parser.add_argument("--fps", type=int, default=8)
    parser.add_argument("--quality", type=int, default=55)
    parser.add_argument("--max-w", type=int, default=1280)
    parser.add_argument("--wav", type=Path)
    parser.add_argument("--wav-case", choices=["aligned", "odd-split", "empty-last", "cancel"],
                        default="aligned")
    parser.add_argument("--text")
    parser.add_argument("--lang", default="auto", choices=["auto", "hi", "en"])
    args = parser.parse_args()
    try:
        key = auth.normalize_key(os.environ.get("FULTOS_LINK_KEY") or getpass.getpass("Link key: "))
        return asyncio.run(run(args, key))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
