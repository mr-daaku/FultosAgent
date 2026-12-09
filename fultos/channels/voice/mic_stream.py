"""Bounded push-to-talk and microphone-level sampling."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from uuid import uuid4

from fultos.channels.voice import mic_pc
from fultos.channels.voice.audio_in import Utterance
from fultos.channels.voice.vad import rms


class MicStream:
    def __init__(self, meter: Callable[[str, int], Awaitable[None]],
                 finished: Callable[[Utterance], Awaitable[None]]) -> None:
        self.meter, self.finished = meter, finished
        self.task: asyncio.Task[None] | None = None
        self.done = asyncio.Event()
        self.discard = False

    def start(self, device: str, lang: str, *, test: bool = False) -> None:
        if self.task and not self.task.done():
            return
        self.done.clear()
        self.discard = test
        self.task = asyncio.create_task(self._record(device, lang, 4 if test else 60))

    async def stop(self, *, discard: bool = False) -> None:
        self.discard |= discard
        self.done.set()
        if self.task:
            await asyncio.gather(self.task, return_exceptions=True)

    async def _record(self, device: str, lang: str, seconds: int) -> None:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=8)
        stream = None
        audio = Utterance(uuid4().hex, "hold", lang)

        def offer(data: bytes) -> None:
            if not self.done.is_set():
                with suppress(asyncio.QueueFull):
                    queue.put_nowait(data)

        def receive(data: bytes) -> None:
            with suppress(RuntimeError):
                loop.call_soon_threadsafe(offer, data)

        try:
            stream = await asyncio.to_thread(mic_pc.open_input, device, receive)
            await self.meter("listening", 0)
            async with asyncio.timeout(seconds):
                while not self.done.is_set():
                    try:
                        pcm = await asyncio.wait_for(queue.get(), 0.12)
                    except TimeoutError:
                        continue
                    audio.append(pcm)
                    await self.meter("listening", min(100, round(rms(pcm) / 35)))
        except TimeoutError:
            pass
        except Exception:  # noqa: BLE001 — input changes are non-fatal
            self.discard = True
            await self.meter("mic unavailable", 0)
        finally:
            self.done.set()
            if stream:
                with suppress(Exception):
                    await asyncio.to_thread(stream.close)
        if not self.discard and audio.accepted():
            await self.finished(audio)
        await self.meter("idle", 0)
