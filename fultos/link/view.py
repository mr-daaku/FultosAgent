"""Own screen sharing for the current controller and wait for desktop masking."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import suppress
from uuid import uuid4

from websockets.exceptions import ConnectionClosed

from fultos.core.link_settings import LinkScreenCfg
from fultos.core.logger import get_logger
from fultos.link.protocol import Json, ProtocolError
from fultos.link.screen_stream import ScreenStream
from fultos.link.session import Session

log = get_logger("link")


class LinkView:
    def __init__(self, redraw: Callable[[], None]) -> None:
        self.redraw = redraw
        self.session: Session | None = None
        self.task: asyncio.Task[None] | None = None
        self.ticket = ""
        self.protected: asyncio.Event | None = None

    def acknowledge(self, ticket: object) -> None:
        if self.protected and ticket == self.ticket:
            self.protected.set()

    async def set(self, session: Session, data: Json, defaults: LinkScreenCfg) -> None:
        enabled = data.get("on")
        if type(enabled) is not bool:
            raise ProtocolError("BAD_MESSAGE", "Provide a view on/off value.")
        if not enabled:
            await self.stop()
            return
        try:
            fields = ("fps", "quality", "max_w", "monitor")
            values = {key: data[key] for key in fields if key in data}
            cfg = LinkScreenCfg.model_validate({**defaults.model_dump(), **values}, strict=True)
        except ValueError as exc:
            raise ProtocolError("BAD_MESSAGE", "Invalid screen options.") from exc
        await self.stop()
        self.session, session.viewing = session, True
        self.ticket, self.protected = uuid4().hex, asyncio.Event()
        self.redraw()
        self.task = asyncio.create_task(self._run(session, cfg, self.protected))

    async def stop(self) -> None:
        task, self.task = self.task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._clear()

    def _clear(self) -> None:
        if self.session is not None:
            self.session.viewing = False
            self.session, self.ticket, self.protected = None, "", None
            self.redraw()

    async def _run(
        self, session: Session, cfg: LinkScreenCfg, protected: asyncio.Event,
    ) -> None:
        try:
            await asyncio.wait_for(protected.wait(), timeout=2)
            await ScreenStream(session, cfg).run()
        except TimeoutError:
            await self._error(session, "VIEW_UNAVAILABLE", "Desktop sharing is unavailable.")
        except ProtocolError as exc:
            await self._error(session, exc.code, str(exc))
        except Exception as exc:  # noqa: BLE001 — capture or disconnect can fail independently
            log.warning(f"Screen stream error: {type(exc).__name__}")
            await self._error(session, "VIEW_UNAVAILABLE", "Could not capture the desktop.")
        finally:
            self._clear()

    @staticmethod
    async def _error(session: Session, code: str, text: str) -> None:
        with suppress(ConnectionClosed, TimeoutError):
            await asyncio.wait_for(session.send({"t": "error", "code": code, "msg": text}), 1)
