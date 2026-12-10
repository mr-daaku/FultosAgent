"""Serialize shared desktop input and group activity by target."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fultos.core import latency


class ResourceLocks:
    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}

    @asynccontextmanager
    async def hold(self, keys: set[str]) -> AsyncIterator[None]:
        acquired: list[asyncio.Lock] = []
        try:
            with latency.measure("lock"):
                for key in sorted(keys):
                    lock = self._locks.setdefault(key, asyncio.Lock())
                    await lock.acquire()
                    acquired.append(lock)
            yield
        finally:
            for lock in reversed(acquired):
                lock.release()


def for_call(name: str, args: dict[str, Any], extra: dict[str, Any]) -> set[str]:
    keys: set[str] = set()
    if name == "system.volume":
        return {"audio"}
    if name.startswith(("browser.", "windows.", "keyboard.", "mouse.", "desktop.")):
        keys.add("input")
    if isinstance(hwnd := args.get("hwnd"), int):
        keys.add(f"window:{hwnd}")
    if name == "windows.open_app" and isinstance(path := args.get("app_path"), str):
        keys.add(f"window:{path.casefold()}")
    if name.startswith("browser."):
        active = getattr(extra.get("browser_tabs"), "last", None)
        keys.add(f"browser:{active or 'active'}")
    return keys
