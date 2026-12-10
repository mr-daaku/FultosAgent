"""Translate explicitly named buttons and Calculator requests into local steps."""

from __future__ import annotations

import re

from fultos.brain.program import Step

_OP = {"guna": "*", "multiply": "*", "times": "*", "x": "*", "×": "*",
       "plus": "+", "jod": "+", "minus": "-", "divide": "/", "bhaag": "/"}
_LABEL = r"([\w][\w &.+-]{1,95}?)"
_PRESS = r"(?:dabao|daba do|click(?: karo)?|press(?: karo)?|chuno|select(?: karo)?)"
_CALC = re.compile(
    r"(?:calculator (?:me|mein|in) |(?:in )?calculator[, ]+|calculate )"
    r"(\d{1,6})\s*([+*×x/-]|guna|multiply|times|plus|jod|minus|divide|bhaag)\s*(\d{1,6})"
    r"(?: karo| kar do| calculate)?", re.I,
)


def _press(label: str, app: str | None = None) -> Step:
    label = label.strip(" \"'")
    args = {"name": label}
    if app:
        args["app"] = app
    return Step(id="step", do="windows.press_control", args=args)


def match(text: str) -> list[Step]:
    if calc := _CALC.fullmatch(text):
        return [Step(id="step", do="windows.calculate", args={
            "left": int(calc[1]), "operation": _OP.get(calc[2].casefold(), calc[2]),
            "right": int(calc[3]),
        })]
    if re.fullmatch(r"edge (?:ke|ka) (?:teen|3) dots? (?:wala )?menu (?:kholo|khol do)", text,
                    re.I):
        return [_press("Settings and more", "Microsoft Edge")]
    if re.fullmatch(r"file menu (?:kholo|khol do|open karo)", text, re.I):
        return [_press("File")]
    if re.search(r"\b(?:aur|phir|then|and)\b\s+(?:save as|(?:\w+ ){0,3}kholo)", text, re.I):
        return []
    requested = re.fullmatch(
        rf"(?:wo|ye|woh) button {_PRESS} (?:jispe|jis par|jisme) [\"']?{_LABEL}[\"']? likha hai",
        text, re.I,
    ) or re.fullmatch(
        rf"(?:{_PRESS} (?:the )?[\"']?{_LABEL}[\"']?(?: button| menu)?|"
        rf"[\"']?{_LABEL}[\"']?(?: button| menu)? {_PRESS})",
        text, re.I,
    )
    if requested:
        label = next(item for item in requested.groups() if item)
        if label.casefold() in {"it", "this", "that", "wo", "ye", "usko", "isko", "button"}:
            return []
        if label.casefold() == "start":
            return [_press("Start", "Taskbar")]
        return [_press(label)]
    return []
