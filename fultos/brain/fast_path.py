"""Dispatch a verified program or ask for one missing detail."""

from __future__ import annotations

import asyncio
import re
from dataclasses import replace
from functools import partial
from typing import Any, Protocol
from urllib.parse import urlsplit

from fultos.brain import (
    compiler,
    executor,
    loop_steps,
    parallel_plan,
    plan_approval,
    planner,
    skills,
)
from fultos.brain.control_picker import pick
from fultos.brain.loop_guard import LoopGuard
from fultos.brain.loop_outcome import LoopOutcome
from fultos.brain.orientation import observe
from fultos.brain.program import Program
from fultos.core import latency
from fultos.core.logger import get_logger
from fultos.core.settings_types import FastPathCfg
from fultos.drivers.ui import events
from fultos.storage.repositories import intent_cache_repo
from fultos.tools.base import ToolContext

log = get_logger("agent")


class Legacy(Protocol):
    async def __call__(self, goal: str, *, context: ToolContext | None = None) -> LoopOutcome: ...


_BALANCED = re.compile(
    r"\b(?:save|likho|write|guna|multiply|calculate|dabao|click|close|band)\b", re.I,
)
_NEGATIVE = re.compile(r"\b(?:don't|do not|never|mat|without doing)\b", re.I)


async def run(
    text: str, ctx: ToolContext, registry: Any, llm: Any, guard: LoopGuard,
    config: FastPathCfg, legacy: Legacy,
) -> LoopOutcome:
    with latency.measure("route"):
        catalog = ctx.extra.get("installed_apps")
        program = skills.match(text, grounding=config.grounding,
                               lookup=catalog.name if catalog else None)
        route = "skills"
        if program is None and config.cache and ctx.db:
            program = await _recall(ctx, skills.normalize(text))
            route = "cache"
    if program is None:
        if not planner.requires_tools(text) and not planner.needs_plan(text):
            return await legacy(text)
        route = "compiler"
        hidden = loop_steps.disabled_tools(ctx, registry)
        if config.compiler:
            look = asyncio.create_task(observe(ctx)) if ctx.settings else None
            try:
                program = await compiler.compile_goal(
                    text, llm, registry.schemas(exclude=hidden), config.timeout_s,
                    hedge_ms=config.hedge_ms, accept=lambda draft: _grounded(text, draft),
                )
                if look and look.done():
                    ctx.extra["observation"] = look.result()
            finally:
                if look:
                    look.cancel()
                    await asyncio.gather(look, return_exceptions=True)
    if program is None or program.confidence < config.confidence or program.missing:
        return _question(program)
    if not program.steps or (route in {"compiler", "cache"} and not _grounded(text, program)):
        return _question(None)
    log.info(f"Fast path route={route} actions={len(program.steps)}")
    try:
        program.validate_tools(registry, loop_steps.disabled_tools(ctx, registry),
                               compiled=route != "skills")
    except ValueError:
        return _question(None)
    if config.parallel:
        if denied := await plan_approval.authorize(program, ctx, registry):
            return LoopOutcome("paused", denied)

    flag = events.enabled.set(config.events)
    if config.grounding:
        ctx.extra["control_picker"] = partial(pick, llm)
    try:
        parallel = config.parallel and ctx.extra.get("locks")
        recover = partial(_recover, legacy=legacy, guard=guard)
        if parallel:
            executed = await parallel_plan.run(text, program, ctx, registry, llm, guard, recover)
        else:
            executed = await executor.execute(text, program, ctx, registry, llm, guard)
            if executed.recovery and executed.recovery is program.order()[-1]:
                executed = await recover(executed, ctx)
    finally:
        events.enabled.reset(flag)
    if executed.outcome.status == "done" and route == "compiler" and config.cache and ctx.db:
        await intent_cache_repo.save(ctx.db, skills.normalize(text), program.model_dump_json())
    return executed.outcome


async def _recover(
    result: executor.Run, ctx: ToolContext, *, legacy: Legacy, guard: LoopGuard,
) -> executor.Run:
    step = result.recovery
    if step is None or guard.check(result.outcome.steps):
        return result
    target = replace(ctx, extra={
        **ctx.extra, "subprogram": True, "recovery_call": (step.do, step.args),
    })
    before = ctx.extra.get("task_state")
    last = before.last_result if before else result.outcome.summary
    prompt = (f"Verify or recover the same {step.do} request with these arguments: {step.args!r}.\n"
              f"Last verified evidence: {last[:500]}\n"
              "Use a read-only observation first. Keep the target and arguments fixed.")
    try:
        async with asyncio.timeout(6):
            retry = await legacy(prompt, context=target)
    except TimeoutError:
        return result
    if recovered := target.extra.get("task_state"):
        if before and recovered is not before:
            before.history.extend(recovered.history)
        verified = any(entry.action == step.do and entry.ok
                       and entry.verification.startswith("VERIFY: ok")
                       for entry in recovered.history)
        if retry.status == "done" and verified:
            if before and (planned := before.current()):
                planned.note = planned.result = retry.summary
                before.advance()
                await loop_steps.save_state(ctx, before)
            retry.steps += result.outcome.steps
            retry.summary = "\n".join((*result.evidence, retry.summary))
            log.info(f"Recovered and verified program action {step.do}")
            return executor.Run(retry)
    return result


async def _recall(ctx: ToolContext, text: str) -> Program | None:
    cached = await intent_cache_repo.read(ctx.db, text)
    if cached:
        try:
            return Program.model_validate_json(cached)
        except ValueError:
            log.warning("Ignored an invalid cached command program")
    return None


def _grounded(text: str, program: Program) -> bool:
    text = skills.normalize(text).casefold()
    if _NEGATIVE.search(text):
        return False
    actions = {step.do for step in program.steps}
    if _BALANCED.search(text) and not (
        "windows.notepad_write" in actions and not re.search(
            r"\b(?:save|guna|multiply|calculate|dabao|click|close|band)\b", text,
        )
    ):
        return False
    for step in program.steps:
        if step.args.get("new_tab") and not re.search(r"\b(?:new|naya) tab\b", text):
            return False
        for key in ("app_path", "text", "query"):
            slot = step.args.get(key)
            if isinstance(slot, str) and slot.casefold() not in text:
                return False
        if isinstance(url := step.args.get("url"), str):
            try:
                host = (urlsplit(url).hostname or "").removeprefix("www.")
            except ValueError:
                return False
            if not host or host not in text:
                return False
    return True


def _question(program: Program | None) -> LoopOutcome:
    if program and program.missing:
        detail = " ".join(program.missing[0].split())[:200]
    else:
        detail = "Which app or button should I use?"
    question = f"{detail}\nReply with the exact name, or say stop."
    log.info("Fast path requested clarification before dispatch")
    return LoopOutcome("paused", question)
