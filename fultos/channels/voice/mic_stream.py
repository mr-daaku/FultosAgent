"""Bounded push-to-talk and microphone-level sampling."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from time import perf_counter_ns
from uuid import uuid4

from fultos.channels.voice import mic_pc
from fultos.channels.voice.audio_in import Utterance
from fultos.channels.voice.vad import EnergyVAD, rms


class MicStream:
    def __init__(self, meter: Callable[[str, int], Awaitable[None]],
                 finished: Callable[[Utterance], Awaitable[None]]) -> None:
        self.meter, self.finished = meter, finished
        self.task: asyncio.Task[None] | None = None
        self.done = asyncio.Event()
        self.discard = False
        self.released_ns: int | None = None

    def start(self, device: str, lang: str, *, test: bool = False,
              endpoint_ms: int = 500) -> None:
        if self.task and not self.task.done():
            return
        self.done.clear()
        self.discard = test
        self.released_ns = None
        self.task = asyncio.create_task(
            self._record(device, lang, 4 if test else 60, 0 if test else endpoint_ms),
        )

    async def stop(self, *, discard: bool = False) -> None:
        self.discard |= discard
        self.released_ns = perf_counter_ns()
        self.done.set()
        if self.task:
            await asyncio.gather(self.task, return_exceptions=True)

    async def _record(self, device: str, lang: str, seconds: int, endpoint_ms: int) -> None:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[bytes, int]] = asyncio.Queue(maxsize=8)
        stream = None
        audio = Utterance(uuid4().hex, "auto" if endpoint_ms else "hold", lang,
                          vad=EnergyVAD(hangover=endpoint_ms / 1000))
        last_speech = None

        def offer(data: bytes, when: int) -> None:
            if not self.done.is_set():
                with suppress(asyncio.QueueFull):
                    queue.put_nowait((data, when))

        def receive(data: bytes) -> None:
            with suppress(RuntimeError):
                loop.call_soon_threadsafe(offer, data, perf_counter_ns())

        try:
            stream = await asyncio.to_thread(mic_pc.open_input, device, receive)
            await self.meter("listening", 0)
            async with asyncio.timeout(seconds):
                while not self.done.is_set():
                    try:
                        pcm, when = await asyncio.wait_for(queue.get(), 0.12)
                    except TimeoutError:
                        continue
                    energy = rms(pcm)
                    if energy >= audio.vad.threshold:
                        last_speech = when
                    if audio.append(pcm):
                        audio.end_ns = last_speech
                        break
                    await self.meter("listening", min(100, round(energy / 35)))
        except TimeoutError:
            pass
        except Exception:  # noqa: BLE001 — input changes are non-fatal
            self.discard = True
            await self.meter("mic unavailable", 0)
        finally:
            audio.end_ns = audio.end_ns or self.released_ns or perf_counter_ns()
            audio.finish()
            self.done.set()
            try:
                await self.meter("idle", 0)
                if not self.discard and audio.accepted():
                    await self.finished(audio)
            finally:
                if stream:
                    with suppress(Exception):
                        await asyncio.to_thread(stream.close)
