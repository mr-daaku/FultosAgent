"""Print a reviewed golden command case from a local feedback trace."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml


def to_case(trace: dict[str, Any], case_id: str, expected: Any) -> dict[str, Any]:
    if not isinstance(trace.get("text"), str) or not trace["text"].strip():
        raise ValueError("Feedback file is missing the task text.")
    if expected != "ask" and not (
        isinstance(expected, list) and expected
        and all(isinstance(step, dict) and len(step) == 1 for step in expected)
    ):
        raise ValueError("Provide 'ask' or a JSON list of {tool: arguments} mappings.")
    return {"id": case_id, "text": trace["text"], "expect": expected}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--id", required=True)
    parser.add_argument("--expect", required=True, help='"ask" or JSON tool steps')
    args = parser.parse_args()
    data = json.loads(args.trace.read_text(encoding="utf-8"))
    expected = "ask" if args.expect == "ask" else json.loads(args.expect)
    print(yaml.safe_dump([to_case(data, args.id, expected)], allow_unicode=True, sort_keys=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
