"""Objective evidence returned by native tools."""

from fultos.brain.verification_checks import Verdict
from fultos.tools.base import ToolResult


def verified(name: str, result: ToolResult) -> Verdict | None:
    data = result.data if isinstance(result.data, dict) else {}
    if name in {"windows.press_control", "windows.calculate"} and data.get("verified"):
        return Verdict("ok", data["verified"])
    if name in {"browser.open_url", "browser.web_search"} and data.get("verified_url") is True:
        return Verdict("ok", "Verified the request in the active Edge tab.")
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
