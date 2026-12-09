"""meta.ask_user — ask the owner a question and wait for their reply (06 §2).

Flow: publish `ask_user.requested` on the bus (Telegram handler subscribes in
T1.6) and park a Future in `ctx.extra["ask_user_pending"][id]`. The channel
resolves it with the owner's answer; on timeout the tool returns
`answer: None` so the LLM can proceed on its own judgment.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from fultos.tools.base import Risk, Tool, ToolContext, ToolResult

DEFAULT_TIMEOUT_S = 120
MAX_TIMEOUT_S = 600


class AskUserParams(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000, description="What to ask the owner")
    timeout_s: int = Field(DEFAULT_TIMEOUT_S, gt=0, le=MAX_TIMEOUT_S, description="Max wait")
    reason: Literal["essential", "irreversible", "stuck"] | None = None
    options: list[str] = Field(default_factory=list, max_length=3)


class AskUser(Tool[AskUserParams]):
    name = "meta.ask_user"
    description = (
        "Ask the owner a question and wait for their Telegram answer. "
        "Only for essential missing details, irreversible decisions, or after recovery stalls. "
        "Give two or three concrete options, with what you already tried."
    )
    risk = Risk.LOW
    Params = AskUserParams
    timeout_s = MAX_TIMEOUT_S + 5

    async def run(self, args: AskUserParams, ctx: ToolContext) -> ToolResult:
        qid = uuid.uuid4().hex[:8]
        loop = asyncio.get_running_loop()
        future: asyncio.Future[str] = loop.create_future()
        pending: dict[str, asyncio.Future[str]] = ctx.extra.setdefault(
            "ask_user_pending", {}
        )
        pending[qid] = future
        try:
            if ctx.bus is not None:
                choices = "".join(f"\n{i}. {option}" for i, option in enumerate(args.options, 1))
                await ctx.bus.emit(
                    "ask_user.requested", task_id=ctx.task_id,
                    id=qid, question=args.question + choices, channel=ctx.actor,
                )
            try:
                answer = await asyncio.wait_for(future, timeout=args.timeout_s)
            except TimeoutError:
                answer = None
        finally:
            pending.pop(qid, None)
        timed_out = answer is None
        if ctx.log:
            ctx.log.info(f"ask_user {qid} answered={not timed_out}")
        return ToolResult(
            ok=True,
            data={
                "id": qid,
                "question": args.question,
                "answer": answer,
                "timed_out": timed_out,
            },
        )


def resolve(pending: dict[str, Any], qid: str, answer: str) -> bool:
    """Channel-side helper (T1.6): deliver the owner's answer to a waiting tool."""
    future = pending.get(qid)
    if future is None or future.done():
        return False
    future.set_result(answer)
    return True


TOOL = AskUser()
