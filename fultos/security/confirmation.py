"""One-use approvals for the exact actions displayed to the owner."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from time import monotonic
from typing import Any
from uuid import uuid4

from fultos.core.event_bus import EventBus
from fultos.core.logger import get_logger
from fultos.security.secrets import redact_obj
from fultos.storage.db import Database
from fultos.storage.repositories import confirmations_repo

log = get_logger("security")
Action = tuple[str, dict[str, Any], int]


def _key(name: str, args: dict[str, Any], risk: int) -> str:
    return json.dumps([name, args, risk], sort_keys=True, ensure_ascii=False)


@dataclass
class Permit:
    task_id: str
    remaining: list[str]
    expires: float

    def take(self, task: str | None, name: str, args: dict[str, Any], risk: int) -> bool:
        key = _key(name, args, risk)
        if task != self.task_id or monotonic() >= self.expires or key not in self.remaining:
            return False
        self.remaining.remove(key)
        return True


class Confirmations:
    def __init__(self, db: Database, bus: EventBus | None) -> None:
        self.db, self.bus = db, bus
        self.pending: dict[str, tuple[str, asyncio.Future[bool]]] = {}
        self._serial = asyncio.Lock()

    async def request(self, task_id: str, actions: list[Action], timeout: int) -> Permit | None:
        if not self.bus or not actions:
            return None
        preview = [(name, redact_obj(args), risk) for name, args, risk in actions]
        lines = [f"{name} · risk {level} · {json.dumps(args, ensure_ascii=False)}"
                 for name, args, level in preview]
        text = "\n".join(lines)
        if len(text) > 2200:
            return None
        async with self._serial:
            token = uuid4().hex
            risk = max(row[2] for row in actions)
            await confirmations_repo.create(
                self.db, id=token, task_id=task_id, tool_name="program",
                args_json=json.dumps(preview, ensure_ascii=False), risk=risk,
            )
            answer = asyncio.get_running_loop().create_future()
            self.pending[token] = task_id, answer
            status = "expired"
            try:
                await self.bus.emit("approval.requested", task_id=task_id, id=token,
                                    text=text)
                if await asyncio.wait_for(answer, timeout):
                    status = "allowed_once"
                    return Permit(task_id, [_key(*action) for action in actions], monotonic() + 60)
                status = "denied"
            except TimeoutError:
                pass
            finally:
                self.pending.pop(token, None)
                await confirmations_repo.resolve(self.db, token, status)
                await self.bus.emit("approval.resolved", task_id=task_id, id=token)
                log.info(f"program approval task={task_id} status={status} steps={len(actions)}")
        return None

    def resolve(self, token: str, allow: bool) -> bool:
        request = self.pending.get(token)
        if request is None or request[1].done():
            return False
        request[1].set_result(allow)
        return True

    def cancel(self, task_id: str) -> None:
        for token, (task, _) in self.pending.items():
            if task == task_id:
                self.resolve(token, False)
