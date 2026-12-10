"""Verify desktop effects and advance checked plan steps."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from fultos.brain import orientation
from fultos.brain.task_state import TaskState
from fultos.brain.verification_checks import Check, Evidence, Verdict, check_once, match
from fultos.core.logger import get_logger
from fultos.integrations.openai_compat import ToolCall
from fultos.tools.base import ToolResult

log = get_logger("brain")
UI_CHANGING = (
    "mouse.", "keyboard.", "ui.", "windows.ui_click", "windows.focus", "windows.minimize",
    "windows.maximize", "windows.close", "windows.open_app", "browser.",
    "windows.notepad_write", "windows.open_settings",
    "desktop.click", "desktop.set_value", "desktop.act", "desktop.open_surface",
)


def changes_ui(name: str) -> bool:
    return name.startswith(UI_CHANGING)


async def run_check(
    spec: dict[str, Any], env: Evidence, first: orientation.Observation | None = None,
) -> Verdict:
    """Poll an objective outcome so a late app or dialog can still pass."""
    try:
        check = Check.model_validate(spec)
    except ValueError:
        return Verdict("uncertain", "Invalid plan check.")

    async def evaluate(observed: orientation.Observation) -> Verdict:
        return await check_once(check, env, observed)

    return await _poll(evaluate, env, first, once=check.type == "llm_judge")


async def _poll(
    evaluate: Callable[[orientation.Observation], Awaitable[Verdict]], env: Evidence,
    first: orientation.Observation | None = None, *, once: bool = False,
) -> Verdict:
    config = env.ctx.settings.agent.verify
    verdict = Verdict("uncertain", "No observation.")
    for index in range(1 if once else config.poll_tries):
        if index:
            await asyncio.sleep(config.poll_ms / 1000)
        try:
            observed = first if index == 0 and first is not None else await orientation.sample()
            verdict = await evaluate(observed)
        except Exception as exc:  # noqa: BLE001 — a missing sensor is inconclusive
            return Verdict("uncertain", f"Verification unavailable ({type(exc).__name__}).")
        if verdict.status != "failed":
            break
    return verdict


async def verify_action(
    state: TaskState, call: ToolCall, result: ToolResult, env: Evidence,
) -> Verdict | None:
    config = getattr(env.ctx.settings.agent, "verify", None)
    if config is None or not config.enabled or (call.name.startswith("meta.") and
                                                  call.name != "meta.wait"):
        return None
    step = state.current()
    ui = changes_ui(call.name)
    if not ui and not (step and step.check) and result.ok:
        return None
    native = _verified_tool_action(call.name, result)
    after = await orientation.sample() if ui and (native is None or (step and step.check)) else None
    if not result.ok:
        verdict = Verdict("failed", "Tool did not complete the action.")
    elif step and step.check:
        target = replace(env, window_hint=int(state.facts.get("target_hwnd", "0")),
                         window_process=state.facts.get("target_process", ""))
        spec = step.check
        if call.name.startswith("browser.") and spec.get("type") == "window_title_contains":
            spec = {**spec, "process": "msedge.exe"}
        verdict = await run_check(spec, target, after)
        if verdict.status == "failed" and _saving_in_progress(step.check, after):
            verdict = Verdict("uncertain", "Save dialog is open. Finish saving and re-check.")
        elif verdict.status == "failed" and _intermediate_text_action(step.check, call):
            verdict = Verdict("uncertain", "Continue the step, then check its final text.")
    else:
        verdict = native or await _native_evidence(call.name, result, env, after)
    if step and verdict.status == "failed":
        state.verify_failures += 1
        step.attempts += 1
        step.status = "failed"
        step.note = verdict.reason
    if step and step.check and verdict.status == "ok":
        step.note = step.result = verdict.reason
        state.advance()
        log.info(f"plan step {step.id} verified and advanced")
    window = verdict.window or (after if verdict.status == "ok" and call.name == "windows.open_app"
                               else None)
    if window and window.hwnd and window.process:
        state.facts["target_hwnd"] = str(window.hwnd)
        state.facts["target_process"] = window.process.casefold()
        state.facts[f"{Path(window.process).stem.casefold()}_hwnd"] = str(window.hwnd)
    log.info(f"{call.name} {verdict.render()}")
    return verdict


def _saving_in_progress(spec: dict[str, Any], after: orientation.Observation | None) -> bool:
    return bool(after and "save as" in after.title.casefold()
                and spec.get("type") in {"file_exists", "file_contains"})


def _intermediate_text_action(spec: dict[str, Any], call: ToolCall) -> bool:
    if spec.get("type") != "text_visible":
        return False
    if call.name == "keyboard.press_key":
        return str(call.arguments.get("key", "")).casefold() not in {"enter", "return"}
    return call.name in {"keyboard.hotkey", "windows.focus_window", "windows.list_windows"}


async def _native_evidence(
    name: str, result: ToolResult, env: Evidence, after: orientation.Observation | None,
) -> Verdict:
    data = result.data if isinstance(result.data, dict) else {}
    if name == "windows.open_app" and data.get("window"):
        # The Start tool waits for a visible window belonging to the requested app.
        return Verdict("ok", f"App window found: {data['window']}")
    if name == "windows.open_app" and isinstance(data.get("folder"), str):
        folder = data["folder"]

        async def check_folder(observed: orientation.Observation) -> Verdict:
            for hwnd, title, process in observed.visible():
                matching = title.casefold().removesuffix(" - file explorer") == folder.casefold()
                if process.casefold() == "explorer.exe" and matching:
                    window = orientation.Observation(hwnd=hwnd, title=title, process=process)
                    return Verdict("ok", f'Explorer title is "{folder}".', window=window)
            return Verdict("failed", "Explorer folder title could not be confirmed.")

        return await _poll(check_folder, env, after)
    if name == "windows.focus_window" and data.get("hwnd") and after:
        return match(after.hwnd == data["hwnd"], "Requested window is foreground.",
                     "Requested window is not foreground.")
    if name.startswith("browser.") and isinstance(data.get("url"), str):
        url = data["url"].removeprefix("https://").removeprefix("http://").rstrip("/")
        parts = urlsplit(data["url"])
        query = parse_qs(parts.query).get("search_query", [""])[0].casefold()
        youtube = name == "browser.web_search" and (parts.hostname or "").endswith("youtube.com")

        async def check_address(observed: orientation.Observation) -> Verdict:
            from fultos.drivers.windows import edge_tabs, uia_walk

            for hwnd, title, process in observed.visible():
                if process.casefold() != "msedge.exe":
                    continue
                folded = title.casefold()
                if youtube and query and query in folded and "youtube" in folded:
                    return Verdict("ok", "YouTube results title is visible in Microsoft Edge.")
                visible = await asyncio.to_thread(edge_tabs.address, hwnd)
                if visible and edge_tabs.same_url(visible, data["url"]):
                    return Verdict("ok", "Requested address is visible in Microsoft Edge.")
                if await asyncio.to_thread(
                    uia_walk.contains_text, hwnd, url, address_bar=True,
                ):
                    return Verdict("ok", "Requested address is visible in Microsoft Edge.")
            return Verdict("failed", "Requested Edge address could not be confirmed.")

        return await _poll(check_address, env, after)
    if after and after.screen_hash and env.before.screen_hash:
        changes = after.screen_hash != env.before.screen_hash
        return Verdict("uncertain", "Screen changed. Check the intended outcome." if changes
                       else "Screen unchanged. Check the intended outcome.")
    return Verdict("uncertain", "No independent check for this outcome.")


def _verified_tool_action(name: str, result: ToolResult) -> Verdict | None:
    data = result.data if isinstance(result.data, dict) else {}
    if name == "windows.notepad_write" and data.get("text_verified") is True:
        return Verdict("ok", "Read the exact text back from Notepad.")
    if name == "windows.open_settings" and data.get("page_verified") == "installed_apps":
        return Verdict("ok", "Installed apps is visible in Windows Settings.")
    if name in {"browser.play_youtube", "browser.youtube_control"}:
        if data.get("paused") is True:
            return Verdict("ok", "YouTube player reported paused playback.")
        first, last = data.get("position_from_s"), data.get("position_to_s")
        if isinstance(first, (int, float)) and isinstance(last, (int, float)) and last > first:
            return Verdict("ok", f"YouTube playhead advanced from {first:.1f} to {last:.1f} s.")
        return Verdict("failed", "YouTube playback could not be verified.")
    if name == "browser.scroll_page":
        first, last = data.get("from_percent"), data.get("to_percent")
        if isinstance(first, (int, float)) and isinstance(last, (int, float)) and first != last:
            return Verdict("ok", f"Edge page position moved from {first:.1f}% to {last:.1f}%.")
        if isinstance(distance := data.get("delta_pixels"), (int, float)) and distance:
            return Verdict("ok", f"Edge accessibility landmarks moved {abs(distance):.0f} pixels.")
        return Verdict("failed", "Edge page movement could not be verified.")
    return None
