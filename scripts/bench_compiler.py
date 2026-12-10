"""Measure real configured Fast providers without executing their programs."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fultos.brain import compiler, fast_path  # noqa: E402
from fultos.brain.llm_client import LLMClient  # noqa: E402
from fultos.tools.registry import ToolRegistry  # noqa: E402

REQUESTS = ("Bring Notepad onto the screen", "Bring Calculator onto the screen",
            "Bring Microsoft Edge onto the screen")


async def run(args: argparse.Namespace) -> None:
    llm = LLMClient()
    registry = ToolRegistry()
    registry.discover()
    rows = []
    try:
        for _ in range(args.repeats):
            for text in REQUESTS:
                options = {"hedge_ms": args.hedge_ms} if args.hedge_ms is not None else {}
                started = perf_counter()
                plan = await compiler.compile_goal(text, llm, registry.schemas(), 2.3, **options)
                valid = bool(plan and plan.steps and plan.confidence >= .7 and not plan.missing
                             and fast_path._grounded(text, plan))
                rows.append({"text": text, "ms": round((perf_counter()-started)*1000, 2),
                             "valid": valid})
    finally:
        await llm.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    timings = [row["ms"] for row in rows]
    print(f"programs={sum(row['valid'] for row in rows)}/{len(rows)} "
          f"p50={median(timings):.0f}ms max={max(timings):.0f}ms")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, choices=range(1, 6), default=3)
    parser.add_argument("--hedge-ms", type=int)
    asyncio.run(run(parser.parse_args()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
