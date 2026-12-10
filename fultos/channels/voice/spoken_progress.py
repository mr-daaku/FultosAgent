"""Local language cues for tool progress and task results."""

from __future__ import annotations

import re
from typing import Literal

Language = Literal["en", "hi", "hinglish"]
_HINDI = re.compile(r"[\u0900-\u097f]")
_HINGLISH = re.compile(
    r"\b(?:aur|kholo|karo|chalao|chao|dikhao|bajao|likho|bhejo|jao|band)\b", re.I,
)

_TOOL_CUES = {
    "browser.play_youtube": ("Playing YouTube.", "यूट्यूब चला रहा हूँ।", "YouTube chala raha hoon."),
    "browser.youtube_control": ("Controlling playback.", "वीडियो नियंत्रित कर रहा हूँ।",
                                "Video control kar raha hoon."),
    "browser.web_search": ("Searching in Edge.", "एज में खोज रहा हूँ।", "Edge mein dhoondh raha hoon."),
    "browser.scroll_page": ("Scrolling the page.", "पेज स्क्रॉल कर रहा हूँ।",
                            "Page scroll kar raha hoon."),
    "browser.open_url": ("Opening the page.", "पेज खोल रहा हूँ।", "Page khol raha hoon."),
    "windows.open_app": ("Opening the app.", "ऐप खोल रहा हूँ।", "App khol raha hoon."),
    "windows.open_settings": ("Opening Installed apps.", "इंस्टॉल किए गए ऐप खोल रहा हूँ।",
                              "Installed apps khol raha hoon."),
    "windows.notepad_write": ("Writing in Notepad.", "नोटपैड में लिख रहा हूँ।",
                              "Notepad mein likh raha hoon."),
    "keyboard": ("Entering input.", "इनपुट दे रहा हूँ।", "Input de raha hoon."),
    "screen.screenshot": ("Taking a screenshot.", "स्क्रीनशॉट ले रहा हूँ।",
                          "Screenshot le raha hoon."),
    "windows.ui_click": ("Choosing an option.", "एक विकल्प चुन रहा हूँ।",
                         "Option select kar raha hoon."),
    "files": ("Working with files.", "फ़ाइलों पर काम कर रहा हूँ।", "Files par kaam kar raha hoon."),
}

_STATUS_CUES = {
    "done": ("Task complete.", "काम पूरा हो गया।", "Kaam poora ho gaya."),
    "failed": ("Task could not be completed.", "काम पूरा नहीं हो सका।",
               "Kaam poora nahi ho saka."),
    "cancelled": ("Task stopped.", "काम रोक दिया है।", "Kaam rok diya hai."),
    "paused": ("Task paused.", "काम ठहर गया है।", "Kaam pause ho gaya."),
}
_START = ("Starting the task.", "काम शुरू कर रहा हूँ।", "Kaam shuru kar raha hoon.")


def detect(text: str) -> Language:
    if _HINDI.search(text):
        return "hi"
    return "hinglish" if _HINGLISH.search(text) else "en"


def starting(language: Language) -> str:
    return _cue(_START, language)


def tool_progress(tool: str, language: Language) -> str:
    cue = _TOOL_CUES.get(tool) or _TOOL_CUES.get(tool.split(".")[0])
    return _cue(cue, language) if cue else ""


def task_result(status: str, summary: str, language: Language) -> str:
    if not (cue := _STATUS_CUES.get(status)):
        return ""
    if summary and (language == "en" or detect(summary) == language):
        return summary
    prefix = _cue(cue, language)
    return f"{prefix} {summary}".strip()


def _cue(cue: tuple[str, str, str], language: Language) -> str:
    return cue[{"en": 0, "hi": 1, "hinglish": 2}[language]]
