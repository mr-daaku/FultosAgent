"""Request one owner decision for a program's approval-required actions."""

from __future__ import annotations

from typing import Any

from fultos.brain.program import Program
from fultos.security import gate
from fultos.security.confirmation import Action
from fultos.tools.base import ToolContext


async def authorize(program: Program, ctx: ToolContext, registry: Any) -> str | None:
    approvals = ctx.extra.get("approvals")
    if approvals is None or not ctx.task_id:
        return None
    settings = ctx.settings.security
    actions: list[Action] = []
    for step in program.steps:
        decision = await gate.check(
            step.do, step.args, db=ctx.db, task_id=ctx.task_id, actor=ctx.actor,
            registry=registry, mode=settings.mode, preview=True,
        )
        if decision.action == "deny":
            return decision.reason
        if decision.action == "confirm":
            actions.append((step.do, step.args, int(decision.risk)))
    if not actions:
        return None
    permit = await approvals.request(ctx.task_id, actions, settings.confirm_timeout_s)
    if permit:
        ctx.extra["approval_permit"] = permit
        return None
    return "Owner approval was declined or expired."
