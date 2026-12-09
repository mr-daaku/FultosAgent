"""Bind the Link listener and route controls from the local status window."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from fultos.core.link_controls import NETWORK_ACTIONS, LinkControls
from fultos.core.link_settings import LinkCfg
from fultos.core.logger import get_logger
from fultos.link import auth, netinfo
from fultos.link.bridge import LinkBridge
from fultos.link.protocol import AudioChunk, Json
from fultos.link.screen_stream import monitor_info
from fultos.link.server import LinkServer
from fultos.link.session import Session
from fultos.link.view import LinkView
from fultos.security import audit
from fultos.security.secrets import redact
from fultos.storage.db import Database
from fultos.storage.repositories import settings_repo

log = get_logger("link")
PREFERENCES = "link.preferences"


class LinkRuntime:
    def __init__(self, config: LinkCfg, db: Database, publish: Callable[[Json], None]) -> None:
        self.config, self.db, self.publish = config, db, publish
        self.server = LinkServer()
        self.server.monitors = monitor_info
        self.server.on_event = self._audit
        self.server.on_session = self._connected
        self.server.on_message = self._receive
        self.server.on_bad_media = self._bad_media
        self.server.features = self._features
        self.view = LinkView(self.refresh)
        self.controls = LinkControls(self)
        self.bridge: LinkBridge | None = None
        self._key = ""
        self._message = ""
        self._lock = asyncio.Lock()
        self._closing = False
        self._applying = False
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(self) -> None:
        saved = await settings_repo.get(self.db, PREFERENCES)
        if isinstance(saved, dict):
            try:
                self.config = LinkCfg.model_validate({**self.config.model_dump(), **saved})
            except ValueError:
                log.warning("Ignored invalid saved Link preferences")
        async with self._lock:
            await self.controls.scan()
            if self.config.enabled:
                await self.enable()
            self.refresh()

    async def stop(self) -> None:
        self._closing = True
        await self.view.stop()
        async with self._lock:
            await self.server.stop()
            self._key = ""
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    def local_event(self, event: Json) -> None:
        action = event.get("action")
        if action == "link.protected":
            self.view.acknowledge(event.get("ticket"))
            return
        if isinstance(action, str) and action in NETWORK_ACTIONS | {
            "link.enable", "link.disable", "link.regen", "link.disconnect",
        } and not self._closing:
            task = asyncio.create_task(self.action(action, event))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def action(self, action: str, event: Json | None = None) -> None:
        async with self._lock:
            if self._closing:
                return
            self._message = ""
            try:
                if action == "link.enable" and self.server.port is None:
                    await self.controls.scan()
                    if await self.enable():
                        await self._save_enabled(True)
                elif action == "link.disable":
                    await self.server.stop()
                    self._key = ""
                    await self._save_enabled(False)
                    log.info("Link listener disabled")
                elif action == "link.regen" and self.server.port:
                    key = await asyncio.to_thread(auth.load_key, self.config.key_mode,
                                                  regenerate=True)
                    await self.server.regenerate(key)
                    self._key = key
                elif action == "link.disconnect":
                    await self.server.disconnect()
                elif action in NETWORK_ACTIONS:
                    self._applying = action == "link.apply"
                    self._message = await self.controls.run(action, event or {})
            except Exception as exc:  # noqa: BLE001 — keep the local UI alive on keyring/DB errors
                log.warning(f"Link control failed: {type(exc).__name__}")
                self._message = "Link control failed. See the Link log."
            finally:
                self._applying = False
            self.refresh()

    async def enable(self) -> bool:
        try:
            adapter = await asyncio.to_thread(netinfo.select, self.config.bind)
            key = await asyncio.to_thread(auth.load_key, self.config.key_mode)
            await self.server.start(adapter, self.config.port, key)
        except Exception as exc:  # noqa: BLE001 — port conflicts and keyring errors are non-fatal
            log.warning(f"Link unavailable: {type(exc).__name__}")
            self._message = "Cannot start Link. Check the LAN address, port or keyring."
            return False
        self._key = key
        log.info(f"Link listening on {adapter.address}:{self.server.port}")
        return True

    async def _save_enabled(self, enabled: bool) -> None:
        self.config = self.config.model_copy(update={"enabled": enabled})
        await self.save()

    async def save(self) -> None:
        await settings_repo.set(self.db, PREFERENCES, self.config.model_dump())

    def refresh(self) -> None:
        port, adapter = self.server.port, self.server.adapter
        if self._applying and port is None:
            return  # An address apply can briefly restart the listener.
        session = self.server.controller.active
        self.publish({
            **self.controls.panel(),
            "enabled": port is not None, "key": auth.format_key(self._key) if port else "",
            "address": f"{adapter.address}:{port}" if port and adapter else "",
            "device": redact(session.device) if session else "",
            "viewing": bool(session and session.viewing), "message": self._message,
            "ticket": self.view.ticket,
        })

    async def _connected(self, session: Session | None) -> None:
        if self.view.session and self.view.session is not session:
            await self.view.stop()
        if self.bridge:
            await self.bridge.connected(session)
        self.refresh()

    def _features(self) -> Json:
        bridge = self.bridge
        return {"view": True, "audio": bridge is not None,
                "stt": bridge.stt.available if bridge else "none",
                "pc_mic": bool(bridge and bridge.pc_mic), "confirm": False}

    async def _receive(self, session: Session, message: Json | AudioChunk) -> None:
        if isinstance(message, dict) and message["t"] == "view.set":
            await self.view.set(session, message, self.config.screen)
        elif self.bridge:
            await self.bridge.receive(session, message)
        else:
            await session.send({"t": "error", "code": "UNAVAILABLE",
                                "msg": "This Link feature is unavailable."})

    async def _bad_media(self, session: Session) -> None:
        if self.bridge:
            await self.bridge.bad_media(session)

    async def _audit(self, action: str, detail: str) -> None:
        log.info(f"{action} {detail}")
        try:
            await audit.record(self.db, actor="link", action=action, detail={"result": detail})
        except Exception as exc:  # noqa: BLE001 — a closed database must not strand a connection
            log.warning(f"Could not save Link audit event: {type(exc).__name__}")
