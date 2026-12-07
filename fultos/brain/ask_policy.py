"""Decide when the executor may interrupt the owner."""

from __future__ import annotations

import re
from typing import Any

from fultos.tools.base import ToolContext

PERMISSION = re.compile(
    r"\b(?:may i|shall i|should i|can i|do you want me to|allow me|permission|"
    r"khol d(?:un|u|oon)|kar d(?:un|u|oon)|chala d(?:un|u|oon))\b", re.IGNORECASE,
)
IRREVERSIBLE = re.compile(
    r"\b(?:overwrit\w*|delet\w*|format\w*|install\w*|publish\w*|pay\w*|purchase\w*|"
    r"discard\w*|permanent\w*|sensitive|password|credential\w*)\b", re.IGNORECASE,
)


def rejection(ctx: ToolContext, args: dict[str, Any]) -> str | None:
    if not getattr(getattr(ctx.settings, "agent", None), "recover", None):
        return None
    question = str(args.get("question", ""))
    reason = args.get("reason")
    evidence = ctx.extra.get("planner_question") or ""
    if not reason and evidence and question.strip() == evidence.strip():
        reason = "essential"
    if reason == "stuck" and ctx.extra.get("recovery_stuck"):
        pass
    elif reason == "irreversible" and IRREVERSIBLE.search(question):
        pass
    elif reason != "essential" or PERMISSION.search(question):
        return "Normal actions need no permission. Ask only for essential details or when stuck."
    options = args.get("options")
    if not isinstance(options, list) or not 2 <= len(options) <= 3:
        return "Give the owner two or three concrete options."
    if ctx.extra.get("offline") or ctx.bus is None:
        return "No live owner reply channel. Report the missing detail or the blocked step."
    asked = ctx.extra.setdefault("owner_questions", set())
    key = " ".join(question.casefold().split())
    if key in asked:
        return "Already asked the owner this question."
    asked.add(key)
    return None
