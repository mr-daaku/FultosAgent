"""security/risk_classifier.py — tool+args → Risk; shell command rules (11 §5).

- `blocked_reason()` → always-deny patterns (format, diskpart, reg delete HKLM, …).
- `classify_command()` → segments split on `;`, `&&`, `||`, `|`, `$( )`; highest
  segment wins; allowlisted read-only = SAFE; unknown = HIGH; obfuscation chars
  (`^`) stripped before matching. 40+-variant hardening tests land in T2.1.
"""

from __future__ import annotations

import os
import re
from typing import Any

from fultos.security.permissions import Permissions, load
from fultos.tools.base import Risk

_SEGMENT_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\||`|\$\()\s*")
_CARET = re.compile(r"\^")
_WS = re.compile(r"\s+")
_DRIVE_PATH = re.compile(r"[A-Za-z]:\\|\\windows\\|program files|users\\", re.I)
_EXECUTABLE = re.compile(r"\.(exe|bat|cmd|ps1)\b", re.I)

#: First-word deny (11 §5 "Always blocked", incl. curl|iex pipe targets).
BLOCKED_TOKENS = frozenset({"format", "diskpart", "bcdedit", "iex"})

#: Substring deny on the normalized command (11 §5 always-blocked list).
BLOCKED_SUBSTRINGS = (
    "vssadmin delete", "reg delete hklm", "-encodedcommand", "powershell -enc",
    "set-mppreference -disable", "netsh advfirewall set allprofiles off",
    "netsh firewall set", "cipher /w", "net user ", "schtasks /create",
    "invoke-expression", "rm -rf /", "del /s /q", "rd /s /q",
)

#: CRITICAL (11 §5): system-level / irreversible.
CRITICAL_SUBSTRINGS = (
    "shutdown", "restart-computer", "stop-computer", "reg add", "reg delete",
    "stop-service", "disable-service", "set-service", "new-service",
    "sc stop", "sc config", "format-c", "clear-disk", "diskpart",
)

#: HIGH (11 §5): installs, downloads+execute, taskkill, file writes/deletes.
HIGH_SUBSTRINGS = (
    "winget install", "choco install", "scoop install", "pip install",
    "npm install", "taskkill", "curl ", "wget ", "irm ", "invoke-webrequest",
    "remove-item", "del ", "rd ", "rmdir", "move ", "copy ", "set-content",
    "add-content", "out-file", "start-process", "iex",
)

SHELL_TOOLS = frozenset({"shell.run_command", "shell.run_script", "shell.start_background"})


def normalize(command: str) -> str:
    """Lowercase, strip PowerShell caret-obfuscation, collapse whitespace (11 §5)."""
    return _WS.sub(" ", _CARET.sub("", command).lower()).strip()


def segments(command: str) -> list[str]:
    """Split a command into pipeline/chain segments — highest-risk segment wins."""
    return [s.strip() for s in _SEGMENT_SPLIT.split(command) if s and s.strip()]


def extract_command(args: dict[str, Any]) -> str | None:
    """The command-ish string from tool args, if any."""
    for key in ("command", "cmd", "script", "powershell", "path"):
        value = args.get(key)
        if isinstance(value, str) and key != "path":
            return value
    return None


def blocked_reason(
    tool_name: str, args: dict[str, Any], perms: Permissions | None = None
) -> str | None:
    """Always-deny match for this call (11 §4 step 3) → gate denies with this text."""
    active = perms if perms is not None else load()
    command = extract_command(args)
    if command is None and tool_name not in SHELL_TOOLS:
        return None
    command = command or ""
    norm = normalize(command)
    for extra in active.blocked_commands:
        if normalize(extra) and normalize(extra) in norm:
            return f"blocked pattern: {extra}"
    for token in BLOCKED_TOKENS:
        if any(seg.split(" ")[0] == token for seg in segments(norm)):
            return f"blocked command: {token}"
    for pattern in BLOCKED_SUBSTRINGS:
        if pattern in norm:
            return f"blocked pattern: {pattern}"
    if "-recurse" in norm and _DRIVE_PATH.search(norm):
        return "blocked: Remove-Item -Recurse on system/user root"
    return None


def classify_command(command: str, safe_readonly: tuple[str, ...] = ()) -> Risk:
    """Classify one shell command: SAFE allowlist, else CRITICAL > HIGH > unknown."""
    safe = {s.lower() for s in safe_readonly}
    worst = Risk.HIGH  # unknown = HIGH (11 §5)
    for seg in segments(normalize(command)):
        first = seg.split(" ")[0] if seg else ""
        if first in BLOCKED_TOKENS or (_DRIVE_PATH.search(seg) and "-recurse" in seg):
            return Risk.CRITICAL
        if _EXECUTABLE.search(seg) and "downloads" in seg:
            return Risk.CRITICAL  # running scripts/exes from Downloads (11 §5)
        if any(p in seg for p in CRITICAL_SUBSTRINGS):
            worst = max(worst, Risk.CRITICAL)
        elif any(p in seg for p in HIGH_SUBSTRINGS):
            worst = max(worst, Risk.HIGH)
        elif first in safe:
            worst = min(worst, Risk.SAFE)
        else:
            worst = max(worst, Risk.HIGH)
    return worst


def classify(
    tool_name: str, args: dict[str, Any], base: Risk, perms: Permissions | None = None
) -> Risk:
    """Raise the tool's base risk based on args (11 §4 step 2). Never lowers it."""
    active = perms if perms is not None else load()
    if tool_name in {"desktop.click", "desktop.act", "desktop.set_value"} and (
        args.get("headed") is True or args.get("confirmed_sensitive") is True
    ):
        return max(base, Risk.HIGH)
    if tool_name == "windows.press_control":
        from fultos.drivers.ui.matching import sensitive

        if sensitive(str(args.get("name", ""))):
            return max(base, Risk.HIGH)
    if tool_name in SHELL_TOOLS:
        command = extract_command(args)
        if command:
            return max(base, classify_command(command, active.safe_readonly))
    if tool_name == "files.delete_file":
        return Risk.CRITICAL if args.get("permanent") else max(base, Risk.HIGH)
    if tool_name in {"system.power", "system.lock_screen"}:
        return Risk.CRITICAL
    if tool_name in {"files.write_file", "files.move_file", "files.copy_file",
                     "files.zip_files"} and any(
        isinstance(v, str) and os.path.isabs(v) for v in args.values()
    ):
        return max(base, Risk.HIGH)  # writes outside work dirs (11 §5) — reads stay base
    return base
