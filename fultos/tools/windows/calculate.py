"""Perform a small arithmetic request and verify its output in Calculator."""

from __future__ import annotations

import asyncio
from functools import partial
from typing import Literal

from pydantic import BaseModel, Field

from fultos.core import latency
from fultos.drivers.ui import calculator, events
from fultos.drivers.windows import builtin_apps, start_menu, win_api, win_state
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult, show_intent


class CalculateParams(BaseModel):
    left: int = Field(ge=0, le=999_999)
    operation: Literal["+", "-", "*", "/"]
    right: int = Field(ge=0, le=999_999)


def _window() -> int | None:
    return next((hwnd for hwnd, _ in start_menu.open_windows("Calculator")), None)


class Calculate(Tool[CalculateParams]):
    name = "windows.calculate"
    description = "Calculate two positive whole numbers using the Windows Calculator UI."
    risk = Risk.MEDIUM
    Params = CalculateParams
    timeout_s = 8

    async def run(self, args: CalculateParams, ctx: ToolContext) -> ToolResult:
        try:
            expect = calculator.expected(args.left, args.operation, args.right)
            hwnd = await asyncio.to_thread(_window)
            use_events = events.enabled.get() and await asyncio.to_thread(events.source.start)
            if not hwnd:
                if not await asyncio.to_thread(builtin_apps.launch, "Calculator"):
                    return ToolResult(ok=False, error="Calculator is unavailable.")
                with latency.measure("app_load", "Calculator"):
                    hwnd = await events.until(_window, 3) if use_events else (
                        await asyncio.to_thread(_window)
                    )
            if not hwnd:
                return ToolResult(ok=False, error="Calculator window could not be verified.")
            root = win_state.top_level(hwnd)
            if win_api.foreground_window() != root and not await asyncio.to_thread(
                win_api.activate_window, root,
            ):
                return ToolResult(ok=False, error="Windows did not focus the target Calculator.")
            snapshot, controls = await asyncio.to_thread(calculator.controls, hwnd)
            if bounds := win_api.rect(hwnd):
                show_intent(ctx, (bounds[0] + bounds[2]) // 2, (bounds[1] + bounds[3]) // 2)
            keys = calculator.buttons(args.left, args.operation, args.right)
            await asyncio.to_thread(
                calculator.operate, snapshot, controls, keys, ctx.extra.get("interrupt"),
            )
            probe = partial(calculator.displayed, hwnd, expect)
            result = await events.until(probe, .7) if use_events else await asyncio.to_thread(probe)
            root = win_state.top_level(hwnd)
            if result is not None and win_api.foreground_window() == root:
                return ToolResult(ok=True, data={"verified": f"Calculator displays {result}.",
                                                "value": result, "hwnd": root})
        except ArithmeticError:
            return ToolResult(ok=False, error="Calculator requires a nonzero divisor.")
        except Exception as exc:  # noqa: BLE001 — Calculator UI changes between Windows builds
            return ToolResult(ok=False, error=f"Calculator could not verify the result: {exc}")
        return ToolResult(ok=False, error="Calculator display did not match the requested result.")


TOOL = Calculate()
