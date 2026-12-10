"""core/checks.py — the `--check` self-diagnosis items (08 §7).

Split out of core/app.py when the Telegram channel landed (T1.6) so both files
stay under the ~200-line cap (09 rule 4). `core/app.py` re-exports `Check` and
`run_check`, so main.py and tests keep importing from there.
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from dotenv import dotenv_values

from fultos.core.config import ConfigError, load_models, load_settings
from fultos.core.logger import get_logger
from fultos.cursor.overlay_client import ROOT as CURSOR_ROOT
from fultos.drivers.desktop.agent_desktop import AgentDesktop
from fultos.storage.db import Database
from fultos.tools.registry import ToolRegistry
from fultos.utils import paths

log = get_logger("core")

_ENV_KEYS = ("TELEGRAM_BOT_TOKEN", "OWNER_TELEGRAM_ID")
_STATUS = {"ok": "OK", "warn": "WARN", "fail": "FAIL", "skip": "SKIP"}


class Check:
    """One `--check` line: name + status(ok|warn|fail|skip) + human detail."""

    def __init__(self, name: str, status: str, detail: str) -> None:
        self.name = name
        self.status = status
        self.detail = detail

    def line(self) -> str:
        return f"[{ _STATUS[self.status]:<4}] {self.name} — {self.detail}"


def _env_values() -> dict[str, str | None]:
    values: dict[str, str | None] = dict(os.environ)
    if paths.ENV_FILE.is_file():
        values.update({k: v for k, v in dotenv_values(paths.ENV_FILE).items() if v})
    return values


def _check_settings() -> Check:
    try:
        s = load_settings()
        return Check("settings", "ok", f"security.mode={s.security.mode}, "
                                      f"agent.max_steps={s.agent.max_steps}")
    except ConfigError as exc:
        return Check("settings", "fail", str(exc))


def _check_permissions() -> Check:
    try:
        data = yaml.safe_load(paths.PERMISSIONS_FILE.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            raise ValueError("top level must be a mapping")
        return Check("permissions", "ok", f"{len(data)} sections")
    except Exception as exc:  # noqa: BLE001
        return Check("permissions", "fail", f"{type(exc).__name__}: {exc}")


def _check_models() -> Check:
    try:
        models = load_models()
        placeholders = [model.name for model in models if model.is_placeholder]
        if placeholders:
            return Check("models.json", "warn",
                         f"placeholder model ids: {', '.join(placeholders)} (owner fills)")
        return Check("models.json", "ok", f"{len(models)} models")
    except Exception as exc:  # noqa: BLE001
        return Check("models.json", "fail", f"{type(exc).__name__}: {exc}")


def _check_env() -> Check:
    if not paths.ENV_FILE.is_file():
        return Check("env", "warn", ".env missing — copy .env.example and fill keys")
    missing = [k for k in _ENV_KEYS if not _env_values().get(k)]
    if missing:
        return Check("env", "warn", f"missing: {', '.join(missing)}")
    return Check("env", "ok", "required keys present")


async def _check_db() -> Check:
    db = Database()
    try:
        await db.connect()
        row = await db.fetchone("SELECT MAX(version) AS v FROM schema_version")
        return Check("db", "ok", f"{db.path.name} schema v{row['v'] if row else '?'}")
    except Exception as exc:  # noqa: BLE001
        return Check("db", "fail", f"{type(exc).__name__}: {exc}")
    finally:
        await db.close()


def _check_tools() -> Check:
    registry = ToolRegistry()
    failures = registry.discover()
    detail = f"{len(registry)} registered, {len(failures)} skipped"
    if failures:
        detail += f" ({', '.join(failures)})"
    return Check("tools", "ok" if not failures else "warn", detail)


async def _check_desktop() -> Check:
    try:
        settings = load_settings()
    except ConfigError as exc:
        return Check("desktop", "warn", str(exc))
    probe = await AgentDesktop(settings.desktop).probe()
    return Check("desktop", probe.status, probe.detail)


def _check_telegram() -> Check:
    """Config-level only (no network): enabled? token present? (13 §2 rules)."""
    try:
        settings = load_settings()
    except ConfigError as exc:
        return Check("telegram", "fail", str(exc))
    if not settings.channels.telegram.enabled:
        return Check("telegram", "skip", "disabled in settings.yaml")
    if not _env_values().get("TELEGRAM_BOT_TOKEN"):
        return Check("telegram", "warn", "TELEGRAM_BOT_TOKEN missing in .env")
    return Check(
        "telegram", "ok",
        "enabled — commands /start /status /plan /perf /bad /stop /screenshot /link",
    )


def _check_overlay() -> Check:
    """T1.8 overlay: modules import + owner's cursor asset present (02 §2)."""
    try:
        from fultos.cursor import overlay_client, overlay_process  # noqa: F401
        settings = load_settings()
    except Exception as exc:  # noqa: BLE001
        return Check("overlay", "fail", f"{type(exc).__name__}: {exc}")
    if not settings.cursor.enabled:
        return Check("overlay", "skip", "disabled in settings.yaml")
    svg = Path(settings.cursor.svg_path)
    if not svg.is_absolute():
        svg = CURSOR_ROOT / svg
    if not svg.is_file():
        return Check("overlay", "warn",
                     f"cursor.svg missing at {svg} — built-in arrow fallback")
    return Check("overlay", "ok",
                 f"client+process import, svg present "
                 f"(size={settings.cursor.size_px}px, speed={settings.cursor.speed})")


def _check_link() -> Check:
    try:
        from fultos.link import netinfo
        from fultos.link.server import LinkServer  # noqa: F401

        config = load_settings().link
        if config.enabled:
            adapter = netinfo.select(config.bind)
            return Check("link", "ok", f"configured on {adapter.address}:{config.port}")
        return Check("link", "ok", "disabled by default")
    except (ImportError, ConfigError, ValueError, OSError) as exc:
        return Check("link", "warn", f"Link unavailable ({type(exc).__name__})")


async def run_check() -> int:
    """Print one line per check; exit code 0 = no FAIL (08 §7)."""
    checks = [
        _check_settings(),
        _check_permissions(),
        _check_models(),
        _check_env(),
        await _check_db(),
        _check_tools(),
        _check_overlay(),
        await _check_desktop(),
        _check_telegram(),
        _check_link(),
    ]
    for check in checks:
        print(check.line())
    failed = [c for c in checks if c.status == "fail"]
    if failed:
        print(f"CHECK FAILED: {', '.join(c.name for c in failed)}")
    else:
        print("CHECK OK — no failures")
    log.info(f"check complete: {len(checks)} items, {len(failed)} failed")
    return 1 if failed else 0
