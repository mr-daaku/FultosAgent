"""Index local desktop procedures and retrieve a bounded set of hints."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from fultos.core.logger import get_logger

DIRECTORY = Path(__file__).with_name("playbooks")
MAX_HINT_BYTES = 1500
log = get_logger("brain")


@dataclass(frozen=True)
class Playbook:
    name: str
    triggers: tuple[str, ...]
    apps: tuple[str, ...]
    verified: bool
    instructions: str

    def label(self) -> str:
        state = "verified" if self.verified else "UNVERIFIED hint"
        return f"{self.name} ({state})"


@lru_cache(maxsize=4)
def load(directory: Path = DIRECTORY) -> tuple[Playbook, ...]:
    books = []
    for path in sorted(directory.glob("*.md")):
        try:
            start, header, body = path.read_text(encoding="utf-8").split("---", 2)
            data = yaml.safe_load(header)
            if start.strip() or not isinstance(data, dict) or not body.strip():
                raise ValueError("expected front matter and instructions")
            for key in ("triggers", "apps"):
                values = data[key]
                if not isinstance(values, list) or not all(isinstance(s, str) for s in values):
                    raise ValueError(f"expected a list of strings in {key}")
            books.append(Playbook(
                name=str(data["name"]), triggers=tuple(data["triggers"]),
                apps=tuple(app.casefold() for app in data["apps"]),
                verified=data.get("verified") is True, instructions=body.strip(),
            ))
        except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
            log.warning(f"skipped playbook {path.name}: {type(exc).__name__}")
    return tuple(books)


def retrieve(text: str, apps_open: Iterable[str] = ()) -> tuple[Playbook, ...]:
    tokens = [word.rstrip(".") for word in re.findall(r"[\w.]+", text.casefold())]
    words = set(tokens)
    phrase = " " + " ".join(tokens) + " "
    apps = {app.casefold() for app in apps_open}
    scores = []
    for book in load():
        matches = sum(_trigger_score(trigger, phrase, words) for trigger in book.triggers)
        if matches:
            scores.append((matches + int(bool(apps.intersection(book.apps))), book))
    scores.sort(key=lambda item: (-item[0], item[1].name))
    return tuple(book for _, book in scores[:2])


def _trigger_score(trigger: str, phrase: str, words: set[str]) -> int:
    needle = trigger.casefold()
    if f" {needle} " in phrase:
        return 3
    if needle.startswith("."):
        return 2 * any(word.endswith(needle) for word in words)
    return 2 * any(word.startswith(needle + ".") for word in words)


def render(books: tuple[Playbook, ...]) -> str:
    if not books:
        return ""
    head, tail = "<playbooks>\n", "\n</playbooks>"
    per_book = (MAX_HINT_BYTES - len(head + tail) - 2) // len(books)
    rows = [f"{book.label()}\n{book.instructions}".encode()[:per_book].decode(errors="ignore")
            for book in books]
    return head + "\n\n".join(rows) + tail
