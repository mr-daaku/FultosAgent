"""Recognize standalone Hinglish, Hindi and English YouTube commands."""

from __future__ import annotations

import re

from fultos.drivers.windows.youtube import video_id
from fultos.integrations.openai_compat import ToolCall

YOUTUBE = r"you ?tube(?:\.com)?"
ON = r"(?:on|pe|par|per|me|mei|mein)"
_ITEM = r"(?:song|music|video|gaana|gana|track)"
_PLAY = r"(?:chalao|chao|chala do|chala de|chalado|bajao|baja do|play(?: karo| kro| kar do)?)"
_ADD = re.compile(r"\b(?:then|phir|download|subscribe)\b|\band (?:open|close|click|set)\b"
                  r"|\b(?:mat|nahi|nahin)$", re.I)
_NEXT = re.compile(
    rf"(?:{YOUTUBE} {ON} )?(?:dusra|doosra|dusara|doosara|agla|next|another)"
    rf"(?: {_ITEM})?(?: {_PLAY}| batao)?"
    rf"(?:[, ]+ye (?:hatao|band ho jayega))?(?:[, ]+{YOUTUBE} open hi hai)?", re.I,
)
_PAUSE = re.compile(
    rf"(?:(?:stop|pause) (?:the )?(?:{_ITEM}|{YOUTUBE})|"
    rf"(?:{YOUTUBE} {ON} )?(?:ye )?{_ITEM} (?:band|stop|pause)(?: kar(?:o| do))?)", re.I,
)
_SEARCH = re.compile(
    rf"(?:(?:edge {ON} )?{YOUTUBE} {ON} (.+?) search (?:karo|kar do)|"
    rf"search (?:for )?(.+?) (?:on|in) {YOUTUBE})", re.I,
)
_NAMED = tuple(re.compile(pattern, re.I) for pattern in (
    rf"(?:edge {ON} )?{YOUTUBE} {ON} (.+?) {_PLAY}",
    rf"(.+?) {YOUTUBE} {ON} {_PLAY}",
    rf"play (.+?) on {YOUTUBE}(?: in (?:microsoft )?edge)?",
))
_HINDI = {
    "यूट्यूब": "youtube", "पर": "par", "पे": "pe", "में": "me",
    "गाना": "gaana", "गाने": "gaana", "सॉन्ग": "song", "वीडियो": "video",
    "म्यूजिक": "music", "चलाओ": "chalao", "बजाओ": "bajao", "अगला": "agla",
    "दूसरा": "dusra", "बंद": "band", "करो": "karo", "सर्च": "search",
    "नीचे": "neeche", "ऊपर": "upar", "स्क्रॉल": "scroll", "और": "aur", "मत": "mat",
}
_SCRIPT = re.compile("|".join(map(re.escape, _HINDI)))


def normalize_text(text: str) -> str:
    return " ".join(_SCRIPT.sub(lambda match: _HINDI[match[0]], text)
                    .strip().rstrip(".!?।").split())


def youtube_call(text: str) -> tuple[ToolCall, str] | None:
    text = re.sub(r"^please ", "", text, flags=re.I)
    next_match = _NEXT.fullmatch(text)
    if next_match and re.search(rf"\b(?:{_ITEM}|{_PLAY})\b", text, re.I):
        return ToolCall("youtube-next", "browser.youtube_control", {"action": "next"}), (
            "Played another recommended video in the same YouTube tab."
        )
    if _PAUSE.fullmatch(text):
        return ToolCall("youtube-pause", "browser.youtube_control", {"action": "pause"}), (
            "Paused YouTube playback."
        )
    if match := _SEARCH.fullmatch(text):
        query = match[1] or match[2]
        if not _ADD.search(query) and not re.search(r"\b(?:aur|and)\b", query, re.I):
            args = {"query": query, "site": "youtube"}
            call = ToolCall("youtube-search", "browser.web_search", args)
            return call, f"Opened YouTube results for {query}."
    if query := _play_query(text):
        if query.casefold() in {"gana", "gaana"}:
            query = "song"
        query = re.sub(r"\s+(?:song|gaana|gana)$", "", query, flags=re.I).strip("\"'")
        return ToolCall("youtube-play", "browser.play_youtube", {"query": query}), (
            "YouTube video playback verified in Microsoft Edge."
        )
    return None


def _play_query(text: str) -> str | None:
    for rule in _NAMED:
        if (match := rule.fullmatch(text)) and not _ADD.search(match[1]):
            return match[1]
    match = re.fullmatch(r"play (.+)", text, re.I) or re.fullmatch(rf"(.+?) {_PLAY}", text, re.I)
    if match and not _ADD.search(match[1]):
        if video_id(match[1]) or re.search(rf"\b{_ITEM}\b", match[1], re.I):
            return match[1]
    return None
