"""Find a named control, dispatch to its verified target and inspect the effect."""

from __future__ import annotations

import asyncio

from pydantic import BaseModel, Field

from fultos.drivers.input import selector
from fultos.drivers.ui import action, events, marks, matching
from fultos.drivers.windows import start_menu, win_api
from fultos.security.secrets import redact
from fultos.storage.repositories import memories_repo
from fultos.tools.base import (
    Risk,
    Tool,
    ToolContext,
    ToolResult,
    click_feedback,
    pause_for_owner,
    point_before_click,
)


class PressControlParams(BaseModel):
    name: str = Field(min_length=1, max_length=160, description="Label shown on the control")
    app: str | None = Field(None, max_length=120, description="Explicit app, or current window")
    hwnd: int | None = Field(None, gt=0, description="Explicit top-level Windows window handle")


class PressControl(Tool[PressControlParams]):
    name = "windows.press_control"
    description = "Press a visible named control and verify the resulting UI state or dialog."
    risk = Risk.MEDIUM
    Params = PressControlParams
    timeout_s = 8

    async def run(self, args: PressControlParams, ctx: ToolContext) -> ToolResult:
        try:
            return await self._press(args, ctx)
        except Exception as exc:  # noqa: BLE001 — accessibility failures are observations
            return ToolResult(ok=False,
                              error=f"Could not operate that control: {type(exc).__name__}")

    async def _press(self, args: PressControlParams, ctx: ToolContext) -> ToolResult:
        hwnd = await asyncio.to_thread(action.target_window, args.app, args.hwnd)
        if not hwnd:
            return ToolResult(ok=False, data={"clarify": True},
                              error="Which window has that control?")
        if args.app == "Microsoft Edge" and win_api.foreground_window() != hwnd:
            if not await asyncio.to_thread(win_api.activate_window, hwnd):
                return ToolResult(ok=False, error="Windows did not foreground the requested Edge.")
        app = await asyncio.to_thread(action.app_name, hwnd)
        before = await asyncio.to_thread(action.View.read, hwnd)
        key = f"{app}:{redact(matching.normalize(args.name))}"
        saved = await memories_repo.ui_selector(ctx.db, key) if ctx.db else ""
        picked = matching.choose(args.name, before.snapshot.elements, app, saved_id=saved)
        target, annotated = picked.target, None
        picker = ctx.extra.get("control_picker")
        if picker and not target and picked.alternatives and not picked.tied:
            choices = tuple(item for item in picked.alternatives
                            if not matching.sensitive(item.name))
            selected = await picker(args.name, tuple(item.name for item in choices))
            if selected is not None:
                target = choices[selected]
        sharing = getattr(getattr(ctx.settings, "screen", None), "share_with_models", False)
        if picker and sharing and not target and not picked.alternatives:
            annotated = await asyncio.to_thread(marks.capture, before.snapshot, args.name)
            if annotated:
                selected = await picker(args.name, annotated.labels, annotated.image)
                if selected is None:
                    annotated = None
        if target is None and annotated is None:
            choices = [redact(item.name)[:80] for item in picked.alternatives[:3]]
            return ToolResult(ok=False, data={"clarify": True, "choices": choices},
                              error="Which app or exact control label should I use?")
        if target and matching.sensitive(target.name) and not matching.sensitive(args.name):
            return ToolResult(ok=False, error="The control requires explicit owner intent.")

        x, y = target.center if target else annotated.points[selected]
        await point_before_click(ctx, x, y, redact(target.name if target else args.name))
        if (not args.app and not args.hwnd) and win_api.foreground_window() != hwnd:
            return ToolResult(ok=False, error="The active window changed before input.")
        interrupt = ctx.extra.get("interrupt")
        if interrupt and interrupt.is_set():
            return ToolResult(ok=False, error="Task stopped before input.")
        pid = before.snapshot.pid
        via = await asyncio.to_thread(action.invoke, hwnd, pid, target) if target else ""
        if not via:
            if target:
                current = await asyncio.to_thread(action.currently_at, hwnd, pid, target)
            else:
                current = (win_api.foreground_window() == hwnd
                           and win_api.rect(hwnd) == annotated.bounds
                           and selector.window_at(x, y) == hwnd)
            if not current:
                return ToolResult(ok=False, error="The control is no longer at that position.")
            via = await asyncio.to_thread(selector.perform, "click", mode="real",
                                          pause=pause_for_owner(ctx), x=x, y=y,
                                          button="left", clicks=1)
        click_feedback(ctx, x, y)

        def check() -> str | None:
            if args.app == "Taskbar":
                return "Start menu opened." if start_menu.active_surface() else None
            return action.View.read(hwnd, fresh=True).change(target, before)

        if events.enabled.get() and await asyncio.to_thread(events.source.start):
            confirmation = await events.until(check, .75)
        else:
            confirmation = await asyncio.to_thread(check)
        if not confirmation:
            return ToolResult(ok=False, error="Control input was sent. Its effect is unverified.")
        if ctx.db and target and target.automation_id:
            await memories_repo.remember_selector(ctx.db, key, redact(target.automation_id))
        if ctx.log:
            ctx.log.info(f"windows.press_control effect verified via {via}")
        return ToolResult(ok=True, data={"verified": confirmation, "via": via, "hwnd": hwnd})


TOOL = PressControl()
