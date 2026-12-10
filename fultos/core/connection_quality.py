"""Measure the active Fast provider's HTTP response latency in the background."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from time import perf_counter

import httpx

from fultos.core.config import ConfigError, load_models
from fultos.core.logger import get_logger
from fultos.core.providers import Profile

log = get_logger("core")
INTERVAL_S = 30


def grade(ms: float) -> str:
    for limit, name in ((100, "Ultrafast"), (250, "Fast"), (500, "Good"), (1000, "Medium")):
        if ms <= limit:
            return name
    return "Poor"


def active_endpoint() -> str:
    try:
        model = next((m for m in load_models() if m.task == "fast" and not m.is_placeholder), None)
        return Profile(base_url=model.base_url).base_url if model else ""
    except (ConfigError, ValueError):
        return ""


async def measure(client: httpx.AsyncClient, endpoint: str) -> tuple[str, int | None]:
    if not endpoint:
        return "—", None
    started = perf_counter()
    try:
        response = await client.head(f"{endpoint}/models")
    except (httpx.RequestError, httpx.InvalidURL):
        return "Poor", None
    ms = (perf_counter() - started) * 1000
    return (grade(ms) if response.status_code < 500 else "Poor"), round(ms)


class ConnectionQuality:
    def __init__(self, publish: Callable[..., None]) -> None:
        self.publish = publish
        self.task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self.task = asyncio.create_task(self._poll())

    async def stop(self) -> None:
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    async def _poll(self) -> None:
        last = ""
        async with httpx.AsyncClient(timeout=3, follow_redirects=False) as client:
            while True:
                endpoint = await asyncio.to_thread(active_endpoint)
                quality, ms = await measure(client, endpoint)
                self.publish(network={"quality": quality, "latency_ms": ms})
                if quality != last:
                    log.info(f"Model API connection={quality} latency_ms={ms}")
                    last = quality
                await asyncio.sleep(INTERVAL_S)
