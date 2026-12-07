"""tests/fakes/fake_overlay.py — stand-in for cursor/overlay_process (14 §2).

Speaks the same JSON-lines protocol (05 §4) without Qt: emits `{"evt":"ready"}`
on start, echoes every command as `{"evt":"cmd", …}` so tests can assert what
the client sent, and exits on `quit` or stdin EOF exactly like the real one.
Run as a script: `python tests/fakes/fake_overlay.py --config '{...}'`.
"""

from __future__ import annotations

import json
import sys


def emit(obj: dict) -> None:
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def main() -> int:
    emit({"evt": "ready"})
    for line in sys.stdin:
        try:
            cmd = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(cmd, dict):
            continue
        if cmd.get("cmd") == "quit":
            return 0
        emit({"evt": "cmd", **cmd})
    return 0  # stdin EOF: client died → exit, no orphan (03 §4)


if __name__ == "__main__":
    sys.exit(main())
