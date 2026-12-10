"""Report Telegram connection changes from the actual polling requests."""

from collections.abc import Awaitable, Callable
from typing import Any

from telegram import BotCommand, Update
from telegram.error import TelegramError
from telegram.ext import ExtBot

COMMANDS = [
    BotCommand("start", "help"),
    BotCommand("status", "current task + state"),
    BotCommand("plan", "show the active plan"),
    BotCommand("perf", "timings for the last ten tasks"),
    BotCommand("bad", "report a wrong action by replying to a result"),
    BotCommand("stop", "cancel the running task"),
    BotCommand("screenshot", "save a screenshot on the PC"),
    BotCommand("voice", "turn PC speech on or off"),
    BotCommand("cursor", "show or hide the virtual cursor"),
    BotCommand("link", "Link status, regenerate key, or disable"),
]


class PollingBot(ExtBot):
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
