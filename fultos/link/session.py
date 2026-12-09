"""A single authenticated controller and its replacement policy."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import uuid4

from websockets.asyncio.server import ServerConnection

from fultos.link.protocol import Json, encode_json


@dataclass(eq=False)
class Session:
    socket: ServerConnection
    device_id: str
    device: str
    peer: str
    id: str = field(default_factory=lambda: str(uuid4()))
    viewing: bool = False

    async def send(self, message: Json | bytes) -> None:
        await self.socket.send(message if isinstance(message, bytes) else encode_json(message))

    async def close(self, code: int = 1000) -> None:
        await self.socket.close(code)


class Controller:
    active: Session | None = None

    def claim(self, session: Session) -> tuple[bool, Session | None]:
        previous = self.active
        if previous and previous.device_id != session.device_id:
            return False, None
        self.active = session
        return True, previous

    def release(self, session: Session) -> bool:
        if self.active is not session:
            return False
        self.active = None
        return True
