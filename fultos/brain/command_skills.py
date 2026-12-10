"""Ground complete browser, text and window commands in the owner's wording."""

from __future__ import annotations

import re

from fultos.brain.program import Step
from fultos.drivers.windows import edge, known_folders, win_api

_SEARCH = re.compile(
    r"(?:edge (?:me|mein) google kholo (?:aur|phir) |google (?:par|pe|me) )"
    r"(.+?) (?:search(?: karo)?|dhundo)", re.I,
)
_TAB = re.compile(
    r"(?:edge (?:me|mein) naya tab kholo (?:aur|phir) (.+?) (?:kholo|open karo)|"
    r"open (.+?) in a new (?:edge )?tab)", re.I,
)
_NOTE = re.compile(
    r"notepad (?:me|mein) likho (.+?) (?:aur|phir) documents (?:me|mein) "
    r"([A-Za-z0-9][A-Za-z0-9_. -]{0,75}\.txt) save karo", re.I,
)
_CLOSE = re.compile(
    r"(?:(?:ye|is|iss|current) window (?:ko )?band (?:karo|kar do)|"
    r"close (?:this|current|the current) window)", re.I,
)
_VOLUME = re.compile(
    r"(?:set )?volume (?:to )?(\d{1,3})%?(?: kar do| karo| cardu| cardo| kr do| car do)?",
    re.I,
)
_MINIMIZE = re.compile(
    r"(?:(?:is |iss |ye |current )?window (?:ko )?minimize(?: karo| kar do| kro| carrow)?|"
    r"minimize (?:this|current|the current) window)", re.I,
)


def _step(tool: str, **args: object) -> Step:
    return Step(id="step", do=tool, args=args)


def match(text: str) -> list[Step]:
    if search := _SEARCH.fullmatch(text):
        return [_step("browser.web_search", query=search[1].strip("'\" "), site="google")]
    if tab := _TAB.fullmatch(text):
        try:
            return [_step("browser.open_url", url=edge.normalize_url(tab[1] or tab[2]),
                          new_tab=True)]
        except ValueError:
            return []
    if note := _NOTE.fullmatch(text):
        content = note[1].strip("'\" ")
        target = known_folders.documents() / note[2]
        return [_step("windows.notepad_write", text=content),
                _step("windows.save_note", path=str(target), text=content)]
    if _CLOSE.fullmatch(text) and (hwnd := win_api.foreground_window()):
        return [_step("windows.close_window", hwnd=hwnd)]
    if _MINIMIZE.fullmatch(text) and (hwnd := win_api.foreground_window()):
        return [_step("windows.minimize", hwnd=hwnd)]
    if (volume := _VOLUME.fullmatch(text)) and int(volume[1]) <= 100:
        return [_step("system.volume", level=int(volume[1]))]
    return []
