"""Select the first valid response from a primary and a delayed backup."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")


async def first_valid(
    primary: Callable[[], Awaitable[T | None]],
    backup: Callable[[], Awaitable[T | None]] | None,
    delay: float,
) -> T | None:
    if backup is None:
        return await primary()

    async def attempt(call: Callable[[], Awaitable[T | None]]) -> T | None:
        return await call()

    pending = {asyncio.create_task(attempt(primary))}
    try:
        complete, pending = await asyncio.wait(pending, timeout=delay)
        if complete and (answer := complete.pop().result()) is not None:
            return answer
        pending.add(asyncio.create_task(attempt(backup)))
        while pending:
            complete, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in complete:
                if (answer := task.result()) is not None:
                    return answer
        return None
    finally:
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
