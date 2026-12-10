"""Deterministic skills for explicit Hinglish and English desktop requests."""

from __future__ import annotations

import re
from collections.abc import Callable
from difflib import SequenceMatcher
from functools import partial

from fultos.brain import button_skills, command_skills, quick_workflows
from fultos.brain.program import Program, Step
from fultos.drivers.windows import known_folders, win_api

Rule = Callable[[str], list[Step]]
_ALIASES = {
    "notpaid": "Notepad", "noteped": "Notepad", "note pad": "Notepad", "notepad": "Notepad",
    "calculator": "Calculator", "calc": "Calculator", "calcullator": "Calculator",
    "microsoft edge": "Microsoft Edge", "edge": "Microsoft Edge", "settings": "Settings",
    "file explorer": "File Explorer", "explorer": "File Explorer",
}
_OPEN = r"(?:kholo|khol do|open(?: karo| kar do)?|launch|colo|kolo|kolow)"
_CLAUSE = re.compile(r"\b(?:aur|and then|and|phir|then|uske baad|saath (?:me|mein))\b", re.I)
_QUOTE = re.compile(r'("[^"\n]*"|“[^”\n]*”|\'[^\'\n]*\')')
_WORDS = {"खोलो": "kholo", "बंद करो": "band karo", "और": "aur", "फिर": "phir",
          "चलाओ": "chalao", "दबाओ": "dabao", "गाना": "gaana", "नोटपैड": "notepad"}
_AMBIGUOUS = re.compile(
    rf"(?:(?:usko|isko|wo|that|it) {_OPEN}|{_OPEN} (?:it|this|that)|"
    r"(?:click|dabao) (?:it|itself|that|that button)|(?:wo|ye) button dabao)", re.I,
)


def normalize(text: str) -> str:
    parts = _QUOTE.split(text.strip().rstrip(".!?।"))
    for index in range(0, len(parts), 2):
        for word, replacement in _WORDS.items():
            parts[index] = parts[index].replace(word, replacement)
        parts[index] = re.sub(r"\s+", " ", parts[index])
    return "".join(parts)


def _step(tool: str, **args: object) -> Step:
    return Step(id="step", do=tool, args=args, risk="MEDIUM")


def _app(name: str) -> str | None:
    if name in _ALIASES:
        return _ALIASES[name]
    if not re.fullmatch(r"[a-z ]{5,24}", name):
        return None
    scores: dict[str, float] = {}
    for alias, app in _ALIASES.items():
        scores[app] = max(scores.get(app, 0), SequenceMatcher(None, alias, name).ratio())
    candidates = sorted(scores, key=scores.__getitem__, reverse=True)
    first, second = candidates[:2]
    return first if scores[first] >= .86 and scores[first] - scores[second] >= .13 else None


def _open_apps(text: str, lookup: Callable[[str], str | None] | None = None) -> list[Step]:
    match = re.fullmatch(rf"{_OPEN} (.+)|(.+?)(?:,)? {_OPEN}", text, flags=re.I)
    if match is None:
        return []
    target = (match[1] or match[2]).strip(" ,").casefold()
    target = re.sub(r"\s+(?:(?:teeno|dono|sab)\s+)?(?:ek )?saath$", "", target)
    names = [name.strip(" ,") for name in re.split(r",|\baur\b|\band\b", target)
             if name.strip(" ,")]
    apps = [_app(name) or (lookup(name) if lookup else None) for name in names]
    if apps and all(apps):
        return [_step("windows.open_app", app_path=app) for app in apps]
    folder = re.sub(r"^(?:file explorer (?:me|mein|in) )|(?: folder)$", "", target)
    if folder in {"downloads", "documents"}:
        path = known_folders.downloads() if folder == "downloads" else known_folders.documents()
        return [_step("windows.open_app", app_path=str(path))]
    return []


def _media(text: str) -> list[Step]:
    if re.fullmatch(r"(?:pause|stop) (?:karo|kar do)|(?:gaana|song) rok do", text, re.I):
        return [_step("browser.youtube_control", action="pause")]
    scroll = re.fullmatch(
        r"(?:page (?:ko )?)?scroll (down|up|neeche|niche|upar)(?: (\d{1,2}) (?:baar|times))?"
        r"(?: karo| kar do)?", text, re.I,
    )
    if scroll:
        direction = -1 if scroll[1].casefold() in {"up", "upar"} else 1
        return [_step("browser.scroll_page", amount=direction * min(10, int(scroll[2] or 1)),
                      site="edge")]
    return []


def _desktop(text: str) -> list[Step]:
    shots = r"(?:please )?(?:screenshot(?: bhejo| lo| le lo)?|take a screenshot)"
    if re.fullmatch(shots, text, re.I):
        return [_step("screen.screenshot")]
    if re.fullmatch(r"(?:is|iss|ye|current) window (?:ko )?minimize(?: karo| kar do)?", text, re.I):
        if hwnd := win_api.foreground_window():
            return [_step("windows.minimize", hwnd=hwnd)]
    if level := re.fullmatch(r"(?:set )?volume (?:to )?(\d{1,3})%?(?: kar do| karo)?", text, re.I):
        return [_step("system.volume", level=int(level[1]))] if int(level[1]) <= 100 else []
    return []


def _legacy(text: str) -> list[Step]:
    actions = quick_workflows.match(text)
    return [Step(id="step", do=call.name, args=call.arguments) for call, _ in actions]


SKILLS: tuple[Rule, ...] = (_media, _desktop, _legacy)


def _steps(text: str, grounding: bool, lookup: Callable[[str], str | None] | None) -> list[Step]:
    rules = (command_skills.match, partial(_open_apps, lookup=lookup), *SKILLS)
    for skill in (button_skills.match, *rules) if grounding else rules:
        try:
            if steps := skill(text):
                return steps
        except OSError:
            continue
    return []


def _split(text: str) -> list[str]:
    blocks = _QUOTE.split(text)
    output = [""]
    for index, block in enumerate(blocks):
        if index % 2:
            output[-1] += block
        else:
            previous, *more = _CLAUSE.split(block)
            output[-1] += previous
            output.extend(more)
    return [item.strip(" ,;") for item in output if item.strip(" ,;")]


def match(text: str, *, grounding: bool = True,
          lookup: Callable[[str], str | None] | None = None) -> Program | None:
    clean = normalize(text)
    if _AMBIGUOUS.fullmatch(clean):
        detail = ("Which button should I press? Give its exact label or describe where it is."
                  if re.search(r"\b(?:click|dabao)\b", clean, re.I) else
                  "Which app should I open? Reply with ‘open Notepad’, ‘open Calculator’, "
                  "or the app name.")
        return Program(confidence=0, missing=[detail])
    if re.fullmatch(r"(?:notepad|notpaid) band karo bina save kiye", clean, re.I):
        return Program(say="Close Notepad", confidence=1, steps=[
            Step(id="close", do="windows.close_app", args={"name": "notepad.exe"}, risk="HIGH"),
        ])
    steps = _steps(clean, grounding, lookup)
    independent_clauses = False
    if not steps:
        clauses = _split(clean)
        parsed = ([_steps(clause, grounding, lookup) for clause in clauses]
                  if len(clauses) > 1 else [])
        steps = [step for group in parsed for step in group] if parsed and all(parsed) else []
        independent_clauses = bool(re.search(r"\b(?:saath me(?:in)?|at the same time)\b", clean))
    if not steps or len(steps) > 8:
        return None
    independent = all(step.do == "windows.open_app" for step in steps)
    if independent_clauses and [step.do for step in steps] == [
        "windows.open_app", "browser.play_youtube",
    ] and steps[0].args.get("app_path") == "Calculator":
        steps[0].args["focus"] = False
        independent = True
    for index, step in enumerate(steps):
        step.id = f"s{index + 1}"
        step.after = [] if independent or index == 0 else [f"s{index}"]
    return Program(say=clean[:300], steps=steps, confidence=1)
