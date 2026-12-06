"""core/event_bus.py — in-process pub/sub (03 §9).

Events: task.created|progress|finished|failed, tool.started|finished,
confirm.requested|resolved, cursor.cmd, screen.changed, agent.paused|resumed|killed, log.
A handler crash is logged and isolated — it never breaks other subscribers or the publisher.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel, Field

from fultos.core.logger import get_logger
from fultos.utils.time import utcnow_iso

log = get_logger("core")

Handler = Callable[["Event"], "Awaitable[None] | None"]
WILDCARD = "*"


class Event(BaseModel):
    """One bus message. `data` carries type-specific payload (05 §3)."""

    type: str
    ts: str = Field(default_factory=utcnow_iso)
    task_id: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class EventBus:
    """Async fan-out bus. Subscribe by exact type or WILDCARD for everything."""

    def __init__(self) -> None:
        self._subs: dict[str, list[Handler]] = defaultdict(list)

    def subscribe(self, event_type: str, handler: Handler) -> None:
        """Register `handler` for `event_type` (or '*' for all). Idempotent per pair."""
        if handler not in self._subs[event_type]:
            self._subs[event_type].append(handler)

    def unsubscribe(self, event_type: str, handler: Handler) -> None:
        if handler in self._subs.get(event_type, []):
            self._subs[event_type].remove(handler)

    def subscriber_count(self, event_type: str | None = None) -> int:
        if event_type is not None:
            return len(self._subs.get(event_type, []))
        return sum(len(handlers) for handlers in self._subs.values())

    async def publish(self, event: Event) -> None:
        """Deliver to exact-type then wildcard subscribers; isolate failures."""
        handlers = [*self._subs.get(event.type, []), *self._subs.get(WILDCARD, [])]
        for handler in handlers:
            try:
                result = handler(event)
                if asyncio.iscoroutine(result) or isinstance(result, Awaitable):
                    await result
            except Exception as exc:  # noqa: BLE001 — one bad subscriber must not kill the bus
                log.error(f"event handler {getattr(handler, '__name__', handler)} failed"
                          f" for {event.type}: {type(exc).__name__}: {exc}")

    async def emit(
        self, event_type: str, *, task_id: str | None = None, **data: Any
    ) -> Event:
        """Convenience: build + publish, returns the event (for logging/tests)."""
        event = Event(type=event_type, task_id=task_id, data=data)
        await self.publish(event)
        return event
