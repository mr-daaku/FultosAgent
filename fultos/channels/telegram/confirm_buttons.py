"""Display a grouped approval and accept only the configured owner's decision."""

from __future__ import annotations

import re
from collections.abc import Callable

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, ContextTypes

from fultos.core.event_bus import Event
from fultos.security.auth import is_owner, owner_id

_ACTION = re.compile(r"^fultos:approval:([a-f0-9]{32}):([01])$")


class ConfirmButtons:
    def __init__(self, resolve: Callable[[str, bool], bool] | None) -> None:
        self._resolve = resolve
        self._app: Application | None = None

    def install(self, app: Application) -> None:
        self._app = app
        app.add_handler(CallbackQueryHandler(self.answer, pattern=_ACTION))

    async def show(self, event: Event) -> None:
        if not self._app or not self._resolve:
            return
        token = event.data["id"]
        keyboard = [[
            InlineKeyboardButton("Allow once", callback_data=f"fultos:approval:{token}:1"),
            InlineKeyboardButton("Deny", callback_data=f"fultos:approval:{token}:0"),
        ]]
        await self._app.bot.send_message(
            chat_id=int(owner_id()), text=f"Allow these actions once?\n\n{event.data['text']}",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

    async def answer(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if not query or not query.message or not self._resolve:
            return
        match = _ACTION.fullmatch(query.data or "")
        if not match or not is_owner(query.from_user.id, query.message.chat.type):
            return
        accepted = self._resolve(match[1], match[2] == "1")
        await query.answer("Decision saved." if accepted else "This request has ended.")
        if accepted:
            await query.edit_message_reply_markup(reply_markup=None)
