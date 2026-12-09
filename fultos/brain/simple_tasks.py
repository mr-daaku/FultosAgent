"""Map standalone desktop requests to a single gated native tool."""

from __future__ import annotations

import re

from fultos.brain import media_intent
from fultos.core.logger import get_logger
from fultos.drivers.windows import known_folders, start_menu, win_api
from fultos.drivers.windows.edge import requested_url
from fultos.drivers.windows.start_menu import requested_app
from fultos.integrations.openai_compat import ToolCall

log = get_logger("agent")
DOWNLOADS = re.compile(
    r"(?:open (?:the )?)?downloads(?: folder)?(?: (?:kholo|khol do|open karo))?"
    r"(?:[.!]? verify file explorer ka title downloads hai)?"
)
_YOUTUBE, _ON = media_intent.YOUTUBE, media_intent.ON
_SCROLL_REQUESTS = tuple(re.compile(pattern, re.I) for pattern in (
    rf"(edge|{_YOUTUBE}) {_ON} (up|down|niche|neeche|upar|upper) scroll (?:karo|kro|kar do)",
    rf"(edge|{_YOUTUBE}) (?:{_ON} )?scroll (up|down|niche|neeche|upar|upper)(?: karo)?",
))
_SCROLL_EN = re.compile(rf"scroll (up|down) (?:on|in) (edge|{_YOUTUBE})", re.I)
_SCROLL_ACTIVE = re.compile(
    r"(?:page (?:ko )?)?(?:(up|down|niche|neeche|upar) )?scroll"
    r"(?: (up|down|niche|neeche|upar))?(?: (?:karo|kro|kar do))?", re.I,
)


def direct_call(text: str) -> tuple[ToolCall, str] | None:
    if url := requested_url(text):
        return ToolCall("open-page", "browser.open_url", {"url": url}), (
            f"Opened {url} in Microsoft Edge."
        )
    if app := requested_app(text):
        return ToolCall("open-app", "windows.open_app", {"app_path": app}), f"Opened {app}."
    cleaned = media_intent.normalize_text(text)
    if media := media_intent.youtube_call(cleaned):
        return media
    cleaned = re.sub(r"\b(?:scrool|skrol)\b", "scroll", cleaned, flags=re.I)
    for rule in _SCROLL_REQUESTS:
        if match := rule.fullmatch(cleaned):
            return _scroll_call(*match.groups())
    if match := _SCROLL_EN.fullmatch(cleaned):
        return _scroll_call(match[2], match[1])
    if match := _SCROLL_ACTIVE.fullmatch(cleaned):
        foreground = win_api.foreground_window()
        if any(hwnd == foreground for hwnd, _ in start_menu.open_windows("Microsoft Edge")):
            return _scroll_call("edge", match[1] or match[2] or "down")
    normalized = cleaned.casefold()
    if DOWNLOADS.fullmatch(normalized):
        try:
            folder = known_folders.downloads()
        except OSError as exc:
            log.warning(str(exc))
            return None
        return ToolCall("open-downloads", "windows.open_app", {"app_path": str(folder)}), (
            "Downloads folder opened in File Explorer."
        )
    return None


def _scroll_call(site: str, direction: str) -> tuple[ToolCall, str]:
    site = "edge" if site.casefold() == "edge" else "youtube"
    direction = "up" if direction.casefold() in {"up", "upar", "upper"} else "down"
    amount = -1 if direction == "up" else 1
    return ToolCall("scroll-page", "browser.scroll_page", {"site": site, "amount": amount}), (
        f"Scrolled {direction} in Microsoft Edge and verified page movement."
    )
