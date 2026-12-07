"""Map standalone desktop requests to a single gated native tool."""

from __future__ import annotations

import re

from fultos.core.logger import get_logger
from fultos.drivers.windows import known_folders, start_menu, win_api
from fultos.drivers.windows.edge import requested_url
from fultos.drivers.windows.start_menu import requested_app
from fultos.drivers.windows.youtube import video_id
from fultos.integrations.openai_compat import ToolCall

log = get_logger("agent")
DOWNLOADS = re.compile(
    r"(?:open (?:the )?)?downloads(?: folder)?(?: (?:kholo|khol do|open karo))?"
    r"(?:[.!]? verify file explorer ka title downloads hai)?"
)
YOUTUBE_SEARCH = re.compile(
    r"(?:edge mei?n? )?youtube(?:\.com)? pe (.+?) search karo"
    r"(?:[.!]? search results(?: ka title)? verify karo)?"
)
_YOUTUBE = r"you ?tube(?:\.com)?"
_ON = r"(?:on|pe|par|per|me|mei|mein)"
_PLAY = r"(?:chalao|chala do|chala de|chalado|bajao|baja do|play (?:karo|kro|kar do))"
_PLAY_REQUESTS = tuple(re.compile(pattern, re.I) for pattern in (
    rf"(?:please )?(?:edge mei?n? )?{_YOUTUBE} {_ON} (.+?) {_PLAY}",
    rf"(.+?) {_YOUTUBE} {_ON} {_PLAY}",
    rf"(?:please )?play (.+?) on {_YOUTUBE}(?: in (?:microsoft )?edge)?",
))
_EXTRA_ACTION = re.compile(
    r"\b(?:aur|then|phir|search|scroll|download|subscribe)\b"
    r"|\band (?:open|close|click|tell|turn|set|pause)\b|\b(?:mat|nahi|nahin)$", re.I,
)
_SCROLL_REQUESTS = tuple(re.compile(pattern, re.I) for pattern in (
    rf"(edge|{_YOUTUBE}) {_ON} (up|down|niche|neeche|upar|upper) scroll (?:karo|kro|kar do)",
    rf"(edge|{_YOUTUBE}) (?:{_ON} )?scroll (up|down|niche|neeche|upar|upper)(?: karo)?",
))
_SCROLL_EN = re.compile(rf"scroll (up|down) (?:on|in) (edge|{_YOUTUBE})", re.I)
_SCROLL_ACTIVE = re.compile(
    r"(?:(up|down|niche|neeche|upar) )?scroll"
    r"(?: (up|down|niche|neeche|upar))?(?: (?:karo|kro|kar do))?", re.I,
)


def _play_query(text: str) -> str | None:
    for rule in _PLAY_REQUESTS:
        if (match := rule.fullmatch(text)) and not _EXTRA_ACTION.search(match[1]):
            return match[1]
    prefix = re.fullmatch(r"(?:please )?play (.+)", text, re.I)
    suffix = re.fullmatch(rf"(.+?) {_PLAY}", text, re.I)
    match = prefix or suffix
    if match and not _EXTRA_ACTION.search(match[1]):
        if video_id(match[1]) or re.search(r"\b(?:song|music|gaana|gana)\b", match[1], re.I):
            return match[1]
    return None


def direct_call(text: str) -> tuple[ToolCall, str] | None:
    if url := requested_url(text):
        return ToolCall("open-page", "browser.open_url", {"url": url}), (
            f"Opened {url} in Microsoft Edge."
        )
    if app := requested_app(text):
        return ToolCall("open-app", "windows.open_app", {"app_path": app}), f"Opened {app}."
    cleaned = " ".join(text.strip().rstrip(".!?").split())
    if query := _play_query(cleaned):
        return ToolCall("youtube-play", "browser.play_youtube", {"query": query}), (
            "YouTube video playback verified in Microsoft Edge."
        )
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
    if match := YOUTUBE_SEARCH.fullmatch(normalized):
        query = match[1]
        if not re.search(r"\b(?:aur|then)\b", query):
            args = {"query": query, "site": "youtube"}
            return ToolCall("youtube-search", "browser.web_search", args), (
                f"YouTube results for {query} opened in Microsoft Edge."
            )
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
