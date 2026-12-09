"""Coalesce status updates and send a terminal idle state at the protocol rate."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from time import monotonic

from fultos.link.protocol import Json
from fultos.link.session import Session
from fultos.security.secrets import redact


class PhoneStatus:
    def __init__(self, send: Callable[[Session, Json], Awaitable[None]]) -> None:
        self.send = send
        self.session: Session | None = None
        self._pending: Json | None = None
        self._job: asyncio.Task[None] | None = None
        self._last: Json | None = None
        self._sent_at = 0.0
        self._lock = asyncio.Lock()

    def attach(self, session: Session | None) -> None:
        self.session = session
        self._pending = self._last = None
        self._sent_at = 0.0

    def update(self, state: str, task: str = "", step: str = "") -> None:
        if self.session:
            self._pending = _status(state, task, step)
            if self._job is None or self._job.done():
                self._job = asyncio.create_task(self._flush())

    async def idle(self, session: Session | None, detail: str = "") -> None:
        if session is not None and session is self.session:
            self._pending = None
            async with self._lock:
                await self._pace()
                await self._write(session, _status("idle", detail=detail))

    async def _flush(self) -> None:
        while self._pending is not None and (session := self.session) is not None:
            async with self._lock:
                await self._pace()
                if self.session is session:
                    message, self._pending = self._pending, None
                    if message is not None and message != self._last:
                        await self._write(session, message)

    async def _pace(self) -> None:
        await asyncio.sleep(max(0, self._sent_at + 0.2 - monotonic()))

    async def _write(self, session: Session, message: Json) -> None:
        if self.session is session:
            await self.send(session, message)
            if self.session is session:
                self._last, self._sent_at = message, monotonic()


def _status(state: str, task: str = "", step: str = "", detail: str = "") -> Json:
    return {"t": "status", "state": state, "task": redact(task)[:180],
            "step": step.removeprefix("step "), "detail": detail}
