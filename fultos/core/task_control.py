"""Keep priority and stop generation consistent across asynchronous intake."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from itertools import count
from threading import Event

from fultos.brain.loop_guard import LoopGuard
from fultos.tools.base import ToolContext

_PRIORITY = re.compile(r"^(?:pehle ye karo|do this first)\s*(?:[:,]\s*)?(.+)$", re.I)


@dataclass
class Active:
    guard: LoopGuard
    ctx: ToolContext
    interrupt: Event

    def cancel(self) -> None:
        self.interrupt.set()
        self.guard.cancel()


class TaskQueue:
    def __init__(self) -> None:
        self.generation = 0
        self._order = count()
        self._items: asyncio.PriorityQueue[tuple[int, int, str]] = asyncio.PriorityQueue()

    def parse(self, text: str, parallel: bool) -> tuple[str, int]:
        if parallel and (match := _PRIORITY.fullmatch(text)) and match[1].strip(" :,"):
            return match[1].strip(), 0
        return text, 10

    def put(self, task_id: str, priority: int) -> None:
        self._items.put_nowait((priority, next(self._order), task_id))

    async def get(self) -> str:
        return (await self._items.get())[2]

    def stop(self) -> list[str]:
        self.generation += 1
        selected = []
        while not self._items.empty():
            selected.append(self._items.get_nowait()[2])
        return selected
