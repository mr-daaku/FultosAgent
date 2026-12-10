"""Shared task intake and provenance for local owner channels."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fultos.channels.base import InboundMessage
from fultos.core.latency import Latency
from fultos.security.secrets import redact

if TYPE_CHECKING:
    from fultos.core.task_manager import TaskManager
    from fultos.tools.base import ToolContext


async def submit_inbound(manager: TaskManager, message: InboundMessage) -> str:
    channel = message.channel
    if message.is_voice and channel not in {"link", "pc_voice"}:
        channel = "voice"
    if message.received_ns is not None:
        return await manager.submit(
            redact(message.text), channel=channel, user_ref=redact(message.user_ref),
            timing=Latency(message.received_ns, message.stt_end_ns, message.stt_backend),
        )
    return await manager.submit(
        redact(message.text), channel=channel, user_ref=redact(message.user_ref),
    )


def plan_views(ctx: ToolContext | None) -> tuple[str, str]:
    state = ctx.extra.get("task_state") if ctx else None
    if not state or not state.steps:
        return "", ""
    observed = ctx.extra.get("observation") if ctx else None
    return state.render(where=observed.summary() if observed else ""), state.position()


def deliver_answer(ctx: ToolContext | None, text: str) -> bool:
    pending = (ctx.extra.get("ask_user_pending") if ctx else None) or {}
    if not pending:
        return False
    from fultos.tools.meta import ask_user

    return ask_user.resolve(pending, next(reversed(pending)), text)
