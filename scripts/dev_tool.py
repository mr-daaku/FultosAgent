"""scripts/dev_tool.py - developer CLI (07 file tree).

    python scripts/dev_tool.py --llm-smoke             # 1-token ping per models.json entry
    python scripts/dev_tool.py --llm-smoke reasoning   # ping one role only
    python scripts/dev_tool.py <tool.name> --args '{}' # run one tool from the CLI (T1.7+)
    python scripts/dev_tool.py cursor move 500 500     # drive the overlay (T1.8 check)
    python scripts/dev_tool.py task "<text>"          # real local task, without Telegram

Exit code 0 only when every pinged model answers - used as T1.1's live smoke test.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # allow `python scripts/...`

from fultos.core.config import ModelEntry, load_models  # noqa: E402
from fultos.core.logger import get_logger, setup_logging  # noqa: E402

log = get_logger("core")


async def ping(entry: ModelEntry) -> tuple[bool, str]:
    """One minimal completion against `entry`. Returns (ok, detail)."""
    if entry.is_placeholder:
        return False, "SKIP — model_id still a placeholder in models.json"
    from fultos.integrations.openai_compat import CompatClient

    try:
        reply = await CompatClient(entry).chat([{"role": "user", "content": "ping"}])
    except Exception as exc:  # noqa: BLE001 — smoke test reports, never crashes
        return False, f"FAIL — {type(exc).__name__}: {exc}"
    return True, (
        f"OK — model={reply.model} ms={reply.latency_ms:.0f} "
        f"in={reply.usage.tokens_in} out={reply.usage.tokens_out}"
    )


async def smoke(role: str | None) -> int:
    """Ping configured models (13 §1 health check). 0 = all answered."""
    entries = [m for m in load_models() if role in (None, m.task)]
    if not entries:
        print(f"no models.json entries for role={role!r}")
        return 1
    failures = 0
    for entry in entries:
        ok, detail = await ping(entry)
        print(f"[{'OK  ' if ok else 'FAIL'}] {entry.name} ({entry.task}) — {detail}")
        failures += 0 if ok else 1
    print("SMOKE OK" if not failures else f"SMOKE FAILED: {failures} model(s)")
    return 1 if failures else 0


async def run_tool(name: str, args_json: str) -> int:
    """Run one discovered tool from the CLI (registry + ToolContext, no gate yet)."""
    from fultos.tools.base import ToolContext
    from fultos.tools.registry import ToolRegistry

    registry = ToolRegistry()
    registry.discover()
    if registry.get(name) is None:
        print(f"tool not found: {name} (known: {', '.join(registry.names()) or 'none'})")
        return 1
    try:
        args = json.loads(args_json)
    except json.JSONDecodeError as exc:
        print(f"--args must be JSON: {exc}")
        return 1
    result = await registry.execute(name, args, ToolContext(actor="owner"))
    print(("OK   " if result.ok else "ERROR") + f" {name} — {result.data or result.error}")
    return 0 if result.ok else 1


async def run_cursor(rest: list[str]) -> int:
    """`dev_tool cursor move 500 500` — drive a live overlay (T1.8 check)."""
    from fultos.cursor.overlay_client import OverlayClient

    if not rest:
        print("usage: dev_tool cursor <show|hide|move X Y [ms]|click X Y [btn]|"
              "state S|label TEXT>")
        return 2
    op, *tail = rest
    client = OverlayClient()
    if not await client.start():
        print("overlay did not start - see logs/cursor.log (agent keeps working)")
        return 1
    try:
        if op == "show":
            client.show()
        elif op == "hide":
            client.hide()
        elif op == "move":
            client.move(int(tail[0]), int(tail[1]),
                        ms=int(tail[2]) if len(tail) > 2 else None)
        elif op == "click":
            client.click(int(tail[0]), int(tail[1]),
                         tail[2] if len(tail) > 2 else "left")
        elif op == "state":
            client.state(tail[0])
        elif op == "label":
            client.label(" ".join(tail))
        else:
            print(f"unknown cursor op {op!r}")
            await client.stop()
            return 2
    except (ValueError, IndexError) as exc:
        print(f"bad cursor args: {exc}")
        await client.stop()
        return 2
    await asyncio.sleep(1.5)  # watch the glide / ripple / fade
    await client.stop()
    print(f"OK cursor {rest}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dev_tool", description=__doc__)
    parser.add_argument("--llm-smoke", nargs="?", const="", metavar="ROLE",
                        help="ping models: all roles, or one role (fast/reasoning/...)")
    parser.add_argument("--args", default="{}", help="JSON arguments for the tool mode")
    parser.add_argument("tool", nargs="?", help="tool name to run, e.g. mouse.click")
    parser.add_argument("rest", nargs="*",
                        help="extra words: cursor move 500 500")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    setup_logging()
    if args.llm_smoke is not None:
        return asyncio.run(smoke(args.llm_smoke or None))
    if args.tool == "cursor":
        return asyncio.run(run_cursor(args.rest))
    if args.tool == "task":
        from scripts.dev_task import run

        text = " ".join(args.rest).strip()
        if not text:
            print('usage: dev_tool task "<text>"')
            return 2
        return asyncio.run(run(text))
    if args.tool:
        return asyncio.run(run_tool(args.tool, args.args))
    build_parser().print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
