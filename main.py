"""FultosAgent entrypoint (08 §7).

    python main.py            # normal start (tray + Telegram from Phase 1)
    python main.py --check    # validate env, config, DB, tools; exit 0/1
    python main.py --debug    # console + DEBUG logs
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fultos", description="FultosAgent — personal Windows background AI agent"
    )
    parser.add_argument(
        "--check", action="store_true", help="validate env, models, permissions, DB, tools"
    )
    parser.add_argument(
        "--debug", action="store_true", help="console logging at DEBUG level (15 §1)"
    )
    return parser


def _initial_log_level() -> str:
    """LOG_LEVEL precedence: FULTOS_LOG_LEVEL env > LOG_LEVEL env > .env > INFO."""
    from dotenv import dotenv_values

    from fultos.utils import paths

    level = os.environ.get("FULTOS_LOG_LEVEL") or os.environ.get("LOG_LEVEL")
    if not level and paths.ENV_FILE.is_file():
        level = dotenv_values(paths.ENV_FILE).get("LOG_LEVEL")
    return level or "INFO"


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    # Order matters: install logging BEFORE modules that bind loggers at import,
    # and DPI awareness BEFORE any Qt/pyautogui import (15 §5).
    from fultos.core.logger import setup_logging

    setup_logging(level=_initial_log_level(), debug=args.debug)

    from fultos.core import lifecycle

    lifecycle.set_dpi_awareness()

    if args.check:
        from fultos.core.app import run_check

        return asyncio.run(run_check())

    from fultos.core.app import FultosApp

    return asyncio.run(FultosApp(debug=args.debug).run())


if __name__ == "__main__":
    sys.exit(main())
