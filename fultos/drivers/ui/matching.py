"""Match a named control against visible and actionable accessibility rows."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

from fultos.drivers.ui.index import Element

_LABELS = {
    "save": ("sahej lo", "save file", "सहेजें"),
    "save as": ("save as chuno", "save with name"),
    "close": ("band karo", "बंद करें"),
    "settings": ("setting", "सेटिंग्स"),
    "file": ("file menu",),
    "new tab": ("naya tab", "नया टैब"),
    "start": ("start button",),
}
_BY_APP = {
    "msedge.exe": {"settings and more": ("three dots", "teen dots", "edge menu",
                                        "settings and more (alt+f)")},
    "notepad.exe": {"file": ("notepad file menu",), "new tab": ("new document",)},
    "explorer.exe": {"new": ("naya folder", "new folder menu"), "view": ("view menu",)},
    "calculatorapp.exe": {"standard": ("calculator menu", "open navigation")},
    "systemsettings.exe": {"apps": ("installed apps category",), "system": ("system category",)},
    "taskmgr.exe": {"run new task": ("new task",), "performance": ("performance tab",)},
}
_SENSITIVE = re.compile(
    r"\b(?:delete|remove|uninstall|discard|format|reset|power off|shutdown|end task|"
    r"kill|purchase|buy|pay|send|password|secret|allow|confirm|install)\b", re.I,
)


@dataclass(frozen=True, slots=True)
class Choice:
    target: Element | None = None
    alternatives: tuple[Element, ...] = ()
    tied: bool = False


def normalize(label: str) -> str:
    clean = unicodedata.normalize("NFKC", label).casefold()
    clean = re.sub(r"\s*\((?:ctrl|alt|shift)\+[^)]+\)", "", clean)
    return " ".join(clean.strip(" .…:&").replace("&", "").split())


def sensitive(label: str) -> bool:
    return bool(_SENSITIVE.search(normalize(label)))


def _similarity(left: str, right: str) -> float:
    try:
        from rapidfuzz.fuzz import ratio
    except ImportError:
        return SequenceMatcher(None, left, right).ratio()
    return ratio(left, right) / 100


def choose(
    phrase: str, elements: tuple[Element, ...], app: str = "", *, saved_id: str = "",
) -> Choice:
    target = normalize(phrase)
    labels = {**_LABELS, **_BY_APP.get(app, {})}
    aliases = next((key for key, variants in labels.items() if target in variants), target)
    eligible = [item for item in elements if item.actionable and item.name and not item.password]
    exact: list[Element] = []
    fuzzy: list[tuple[float, Element]] = []
    for item in eligible:
        label = normalize(item.name)
        if label in {target, aliases}:
            exact.append(item)
        elif len(target) >= 4 and not sensitive(label):
            score = _similarity(aliases, label)
            if score >= .7:
                fuzzy.append((score, item))
    if len(exact) == 1:
        return Choice(exact[0])
    if exact:
        return Choice(alternatives=tuple(exact[:5]), tied=True)
    fuzzy.sort(key=lambda row: -row[0])
    if saved_id:
        saved = [item for score, item in fuzzy if item.automation_id == saved_id and score >= .86]
        if len(saved) == 1 and all(score < .86 or item == saved[0] for score, item in fuzzy):
            return Choice(saved[0])
    if fuzzy:
        score, best = fuzzy[0]
        again = fuzzy[1][0] if len(fuzzy) > 1 else 0
        if score >= .9 and score - again >= .12:
            return Choice(best)
    return Choice(alternatives=tuple(item for _, item in fuzzy[:5]),
                  tied=len(fuzzy) > 1 and fuzzy[0][0] - fuzzy[1][0] < .05)
