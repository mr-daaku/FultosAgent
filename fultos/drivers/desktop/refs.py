"""Keep a task's current snapshot refs and bound stale-ref recovery."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from fultos.drivers.desktop.envelope import Envelope

REF = re.compile(r"@([A-Za-z0-9._-]{1,96}):e[0-9]{1,10}\Z")


@dataclass(slots=True)
class Refs:
    snapshot_id: str = ""
    snapshot_args: tuple[str, ...] = ()
    refs: set[str] = field(default_factory=set)
    details: dict[str, dict[str, object]] = field(default_factory=dict)

    def remember(self, snapshot_id: str, refs: set[str], args: tuple[str, ...]) -> None:
        if snapshot_id != self.snapshot_id:
            self.details.clear()
        self.snapshot_id, self.snapshot_args = snapshot_id, args
        self.refs = {ref for ref in refs if (match := REF.fullmatch(ref)) and
                     match[1] == snapshot_id}
        self.details = {ref: row for ref, row in self.details.items() if ref in self.refs}

    def valid(self, ref: str) -> bool:
        return ref in self.refs

    async def refresh_stale(
        self, response: Envelope, refresh: Callable[[tuple[str, ...]], Awaitable[Envelope]],
    ) -> Envelope | None:
        error = response.error
        if error and error.code == "STALE_REF" and error.safe_retry and self.snapshot_args:
            args = self.snapshot_args
            self.remember("", set(), ())
            return await refresh(args)
        return None
