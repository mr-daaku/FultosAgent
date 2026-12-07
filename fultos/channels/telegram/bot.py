"""telegram/bot.py — python-telegram-bot wiring for the Telegram channel (13 §2, 05 §5).

Manual lifecycle shares the main asyncio loop: initialize → start →
updater.start_polling. `start(polling=False)` wires only the event bus (used by
tests / headless runs — no network). `_out_*` methods are the transport layer;
tests subclass and collect instead of hitting Telegram (FakeTelegram, 14 §2).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from telegram import BotCommand, Update
from telegram.constants import ChatAction
from telegram.error import TelegramError
from telegram.ext import Application, ContextTypes, ExtBot, MessageHandler, filters

from fultos.channels.base import Channel, OutboundEvent
from fultos.channels.telegram import handlers as h
from fultos.channels.telegram.formatter import outgoing
from fultos.core.config import ConfigError, require_env
from fultos.core.event_bus import EventBus
from fultos.core.logger import get_logger
from fultos.security import auth as sec_auth

log = get_logger("telegram")

BUS_EVENTS = (
    "task.created",
    "task.progress",
    "task.finished",
    "task.failed",
    "ask_user.requested",
)
COMMANDS = [
    BotCommand("start", "help"),
    BotCommand("status", "current task + state"),
    BotCommand("stop", "cancel the running task"),
    BotCommand("screenshot", "save a screenshot on the PC"),
    BotCommand("voice", "turn PC speech on or off"),
    BotCommand("cursor", "show or hide the virtual cursor"),
]


class _PollingBot(ExtBot):
    """Report the connection using the real update requests."""

    __slots__ = ("_report",)

    def __init__(self, token: str, report: Callable[[str], Awaitable[None]]) -> None:
        super().__init__(token)
        object.__setattr__(self, "_report", report)

    async def get_updates(self, *args: Any, **kwargs: Any) -> tuple[Update, ...]:
        try:
            updates = await super().get_updates(*args, **kwargs)
        except TelegramError:
            await self._report("offline")
            raise
        await self._report("connected")
        return updates


class TelegramChannel(Channel):
    """Owner-only Telegram transport (11 §2). Inbound: dispatch → handlers.route."""

    name = "telegram"

    def __init__(self, *, bus: EventBus | None = None, deps: h.Deps) -> None:
        super().__init__(bus=bus)
        self.deps = deps
        self._app: Application | None = None
        self._started = False
        self._connection = "offline"
        self._notifier = h.Notifier(send_text=self._out_text, edit_text=self._out_edit)

    # --- lifecycle ----------------------------------------------------------

    async def start(self, *, polling: bool = True) -> None:
        if self._started:
            return
        if polling:
            await self._report_connection("connecting")
            try:
                await self._start_polling(require_env("TELEGRAM_BOT_TOKEN"))
            except (ConfigError, TelegramError) as exc:
                log.error(f"telegram not started: {exc}")
                await self._stop_transport()
                await self._report_connection("offline")
                return
        if self.bus is not None:
            for event_type in BUS_EVENTS:
                self.bus.subscribe(event_type, self._notifier.handle)
        self._started = True
        log.info("telegram channel started" + (" (polling)" if polling else " (no polling)"))

    async def _start_polling(self, token: str) -> None:
        bot = _PollingBot(token, self._report_connection)
        self._app = Application.builder().bot(bot).build()
        self._app.add_handler(MessageHandler(filters.COMMAND, self._dispatch))
        self._app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self._dispatch))
        self._app.add_error_handler(self._on_error)
        await self._app.initialize()
        await self._app.start()
        await self._app.bot.set_my_commands(COMMANDS)
        if self._app.updater is not None:
            await self._app.updater.start_polling(drop_pending_updates=True)

    async def stop(self) -> None:
        if not self._started:
            return
        self._started = False
        if self.bus is not None:
            for event_type in BUS_EVENTS:
                self.bus.unsubscribe(event_type, self._notifier.handle)
        await self._stop_transport()
        await self._report_connection("offline")
        log.info("telegram channel stopped")

    async def _stop_transport(self) -> None:
        if self._app is not None:
            try:
                if self._app.updater is not None and self._app.updater.running:
                    await self._app.updater.stop()
                if self._app.running:
                    await self._app.stop()
                await self._app.shutdown()
            except Exception as exc:  # noqa: BLE001 — shutdown must never raise
                log.warning(f"telegram shutdown: {type(exc).__name__}: {exc}")
            self._app = None

    async def _report_connection(self, state: str) -> None:
        if state != self._connection:
            self._connection = state
            log.info(f"telegram connection: {state}")
            if self.bus is not None:
                await self.bus.emit("channel.status", channel=self.name, state=state)

    # --- inbound ------------------------------------------------------------

    async def _dispatch(self, update: Update, _ctx: ContextTypes.DEFAULT_TYPE) -> None:
        message, user, chat = update.effective_message, update.effective_user, update.effective_chat
        if message is None or not message.text or user is None or chat is None:
            return
        # remember the owner's chat before routing (route may return no events)
        if sec_auth.is_owner(user.id, chat.type):
            self._notifier.chat_id = chat.id
        events = await h.route(
            channel=self.name,
            user_ref=str(chat.id),
            user_id=user.id,
            chat_type=chat.type,
            text=message.text,
            deps=self.deps,
        )
        for event in events:
            await self.send(event)

    async def _on_error(self, _update: object, context: Any) -> None:
        err = context.error if context else None
        log.error(f"telegram update failed: {type(err).__name__}: {err}")

    # --- outbound (Channel contract) ---------------------------------------

    async def send(self, event: OutboundEvent) -> None:
        chat = self._notifier.chat_id
        if chat is None:
            log.debug(f"no chat yet — dropping {event.kind}")
            return
        if event.kind in ("text", "progress", "done", "error"):
            text = event.text or ""
            if event.kind == "error" and text and not text.startswith(("❌", "⚠")):
                text = f"❌ {text}"
            await self._out_text(chat, text)
        elif event.kind == "typing":
            await self._out_typing(chat)
        elif event.kind == "image" and event.image_path:
            await self._out_image(chat, event.image_path)
        elif event.kind == "confirm":
            log.warning("confirm cards land in T1.10 — dropping for now")

    # --- transport (overridden by tests) -----------------------------------

    async def _out_text(self, chat_id: int, text: str) -> int | None:
        """Send `text` as MarkdownV2 chunks; returns the first message id."""
        if self._app is None or not text:
            return None
        first: int | None = None
        for piece in outgoing(text):
            sent = await self._app.bot.send_message(chat_id, piece, parse_mode="MarkdownV2")
            first = first or sent.message_id
        return first

    async def _out_edit(self, chat_id: int, message_id: int, text: str) -> bool:
        if self._app is None:
            return False
        try:
            pieces = outgoing(text)
            await self._app.bot.edit_message_text(
                pieces[0] if pieces else text,
                chat_id=chat_id, message_id=message_id, parse_mode="MarkdownV2",
            )
            return True
        except Exception as exc:  # noqa: BLE001 — "not modified" etc. is benign
            log.debug(f"progress edit failed: {type(exc).__name__}: {exc}")
            return False

    async def _out_image(self, chat_id: int, path: str) -> None:
        if self._app is None:
            return
        import io

        try:
            payload = await asyncio.to_thread(Path(path).read_bytes)
            await self._app.bot.send_photo(chat_id, photo=io.BytesIO(payload))
        except (OSError, TelegramError) as exc:
            log.warning(f"screenshot delivery failed: {type(exc).__name__}")
            await self._out_text(chat_id, "❌ I couldn't send the screenshot.")

    async def _out_typing(self, chat_id: int) -> None:
        if self._app is None:
            return
        await self._app.bot.send_chat_action(chat_id, ChatAction.TYPING)
