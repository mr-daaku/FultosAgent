"""The opt-in, independent Link WebSocket listener."""

from __future__ import annotations

import asyncio
import logging
import secrets
from collections.abc import Awaitable, Callable
from contextlib import suppress

from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from fultos import __version__
from fultos.link import auth, protocol
from fultos.link.netinfo import Adapter
from fultos.link.protocol import AudioChunk, Json, ProtocolError
from fultos.link.session import Controller, Session

HANDSHAKE_TIMEOUT = 10.0
SILENT_TIMEOUT = 20.0
MAX_PAIRING_SOCKETS = 24
_INBOUND = {"view.set", "audio.start", "audio.stop", "text", "control"}
_FEATURES = {"view": False, "audio": False, "stt": "none", "pc_mic": False, "confirm": False}
_LOGGER = logging.getLogger("websockets.fultos_link")
_LOGGER.setLevel(logging.WARNING)  # Debug logging would include wire payloads.


class LinkServer:
    def __init__(self) -> None:
        self.controller = Controller()
        self.lockout = auth.Lockout()
        self.listener: Server | None = None
        self.adapter: Adapter | None = None
        self.features: Callable[[], Json] = lambda: dict(_FEATURES)
        self.monitors: Callable[[], list[Json]] = list
        self.on_event: Callable[[str, str], Awaitable[None]] | None = None
        self.on_session: Callable[[Session | None], Awaitable[None]] | None = None
        self.on_message: Callable[[Session, Json | AudioChunk], Awaitable[None]] | None = None
        self.on_bad_media: Callable[[Session], Awaitable[None]] | None = None
        self._key = ""
        self._pending = 0

    @property
    def port(self) -> int | None:
        return int(self.listener.sockets[0].getsockname()[1]) if self.listener else None

    async def start(self, adapter: Adapter, port: int, key: str) -> None:
        if self.listener is not None:
            return
        self._key = auth.normalize_key(key)
        self.adapter = adapter
        self.listener = await serve(
            self._handle, adapter.address, port, origins=[None], compression=None,
            open_timeout=HANDSHAKE_TIMEOUT, ping_interval=None, close_timeout=1,
            max_size=2 * protocol.MAX_JSON, max_queue=4, write_limit=512 * 1024,
            logger=_LOGGER,
        )

    async def stop(self) -> None:
        listener, self.listener = self.listener, None
        if listener:
            listener.close()
            await listener.wait_closed()
        self._key = ""

    async def regenerate(self, key: str) -> None:
        self._key = auth.normalize_key(key)
        await self.disconnect()
        await self._audit("link.key_regen", "local")

    async def disconnect(self) -> None:
        if session := self.controller.active:
            await session.close()

    async def _audit(self, action: str, detail: str) -> None:
        if self.on_event:
            await self.on_event(action, detail)

    async def _change(self, session: Session | None) -> None:
        if self.on_session:
            await self.on_session(session)

    async def _handle(self, socket: ServerConnection) -> None:
        peer = str(socket.remote_address[0]) if socket.remote_address else ""
        session = None
        try:
            if self.listener is None:
                raise ProtocolError("DISABLED", "Link is off.")
            if not socket.request or socket.request.path != "/link":
                raise ProtocolError("BAD_PATH", "Connect to /link.")
            if not self.adapter or not self.adapter.allows(peer):
                raise ProtocolError("DISABLED", "Link accepts peers on its LAN.")
            if self._pending >= MAX_PAIRING_SOCKETS:
                raise ProtocolError("RATE_LIMITED", "Try pairing again later.")
            self._pending += 1
            try:
                async with asyncio.timeout(HANDSHAKE_TIMEOUT):
                    candidate = await self._pair(socket, peer)
            finally:
                self._pending -= 1
            if self.listener is None:
                raise ProtocolError("DISABLED", "Link is off.")
            accepted, previous = self.controller.claim(candidate)
            if not accepted:
                raise ProtocolError("BUSY", "Another device is connected.")
            session = candidate
            if previous:
                await previous.close()
            if self.controller.active is not session:
                return
            await self._audit("link.connect", "paired")
            await session.send({"t": "ready", "session": session.id, "features": self.features(),
                                "monitors": self.monitors()})
            await self._change(session)
            await self._messages(session)
        except ProtocolError as exc:
            if exc.code == "RATE_LIMITED":
                await self._audit("link.auth_fail", "RATE_LIMITED")
            with suppress(ConnectionClosed):
                await socket.send(protocol.encode_json(exc.as_message()))
                await socket.close(exc.close)
        except TimeoutError:
            with suppress(ConnectionClosed):
                await socket.close(1008)
        except ConnectionClosed:
            pass
        finally:
            if session:
                if self.controller.release(session):
                    await self._change(None)
                await self._audit("link.disconnect", "closed")

    async def _pair(self, socket: ServerConnection, peer: str) -> Session:
        hello = protocol.expect(await socket.recv(), "hello")
        if self.lockout.blocked(peer):
            raise ProtocolError("RATE_LIMITED", "Try pairing again later.")
        if type(hello.get("v")) is not int or hello["v"] != protocol.VERSION:
            raise ProtocolError("BAD_VERSION", "Use Link protocol v1.")
        device_id, device = hello.get("dev_id"), hello.get("device")
        if (not isinstance(device_id, str) or not 1 <= len(device_id) <= 128
                or not isinstance(device, str) or not 1 <= len(device) <= 80):
            raise ProtocolError("BAD_MESSAGE", "Provide a device name and ID.")
        name = "".join(char for char in device if char.isprintable()).strip() or "Phone"
        nonce = secrets.token_hex(16)
        await socket.send(protocol.encode_json({
            "t": "challenge", "v": protocol.VERSION, "nonce": nonce,
            "server": "FultosAgent", "ver": __version__,
        }))
        message = protocol.expect(await socket.recv(), "auth")
        if self.lockout.blocked(peer):
            raise ProtocolError("RATE_LIMITED", "Try pairing again later.")
        if not auth.verify(self._key, nonce, device_id, message.get("mac")):
            self.lockout.failure(peer)
            await self._audit("link.auth_fail", "BAD_KEY")
            raise ProtocolError("BAD_KEY", "Pairing key did not match.")
        return Session(socket, device_id, name, peer)

    async def _messages(self, session: Session) -> None:
        while self.controller.active is session:
            raw = await asyncio.wait_for(session.socket.recv(), SILENT_TIMEOUT)
            if self.controller.active is not session:
                return
            if isinstance(raw, bytes):
                try:
                    message = protocol.read_audio(raw)
                except ProtocolError as exc:
                    if exc.code != "BAD_MEDIA":
                        raise
                    if self.on_bad_media:
                        await self.on_bad_media(session)
                    await session.send(exc.as_message())
                    continue
            else:
                message = protocol.read_json(raw)
                if message["t"] == "ping" and type(message.get("ts")) is int:
                    await session.send({"t": "pong", "ts": message["ts"]})
                    continue
                if message["t"] not in _INBOUND:
                    raise ProtocolError("BAD_MESSAGE", "Unsupported Link command.")
            if self.on_message:
                await self.on_message(session, message)
            else:
                await session.send({"t": "error", "code": "UNAVAILABLE",
                                    "msg": "This Link feature is unavailable."})
