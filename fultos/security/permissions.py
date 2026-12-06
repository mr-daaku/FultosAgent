"""security/permissions.py — loads config/permissions.yaml rules (11 §4 steps 1,3).

`load()` is cached; `path_denied()` matches a path against the deny-list with
env-var expansion and globs (Windows case-insensitive). Full rule enforcement +
obfuscation hardening lands in T2.1; the deny-list is enforced from here (T1.2).
"""

from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass
from pathlib import Path

import yaml

from fultos.core.config import ConfigError
from fultos.utils import paths

_CACHE: Permissions | None = None


@dataclass(frozen=True)
class Permissions:
    """Parsed permissions.yaml (empty = permissive except deny-list defaults)."""

    disabled: frozenset[str] = frozenset()        # tools hidden from the LLM
    require_confirm: frozenset[str] = frozenset()  # always ask, whatever the risk
    deny_paths: tuple[str, ...] = ()               # always blocked, read AND write
    allow_write: tuple[str, ...] = ()              # empty = unrestricted (minus deny)
    blocked_commands: tuple[str, ...] = ()         # extra deny patterns (11 §5)
    safe_readonly: tuple[str, ...] = ()            # commands classified SAFE
    mcp_expose: tuple[str, ...] = ()               # tools visible to MCP mode


def load(path: Path | None = None, *, refresh: bool = False) -> Permissions:
    """Load + validate permissions.yaml. Raises ConfigError with a fix-it message."""
    global _CACHE
    if _CACHE is not None and not refresh and path is None:
        return _CACHE
    p = path or paths.PERMISSIONS_FILE
    if not p.is_file():
        raise ConfigError(f"permissions file not found: {p} (restore config/permissions.yaml)")
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{p}: top level must be a YAML mapping")
    try:
        perms = Permissions(
            disabled=frozenset(_str_list(raw, "tools", "disabled")),
            require_confirm=frozenset(_str_list(raw, "tools", "require_confirm")),
            deny_paths=tuple(_str_list(raw, "paths", "deny")),
            allow_write=tuple(_str_list(raw, "paths", "allow_write")),
            blocked_commands=tuple(_str_list(raw, "commands", "blocked")),
            safe_readonly=tuple(_str_list(raw, "commands", "safe_readonly")),
            mcp_expose=tuple(_str_list(raw, "mcp", "expose")),
        )
    except (TypeError, AttributeError) as exc:
        raise ConfigError(f"{p}: invalid structure — {exc}") from exc
    if path is None:
        _CACHE = perms
    return perms


def _str_list(raw: dict, *keys: str) -> list[str]:
    """Nested lookup `raw[a][b]` → list[str]; wrong type = clear ConfigError."""
    node: object = raw
    for key in keys:
        if not isinstance(node, dict):
            raise ConfigError(f"permissions.yaml: '{'.'.join(keys)}' must be a list of strings")
        node = node.get(key, [])
    if node is None:
        return []
    if not isinstance(node, list) or not all(isinstance(v, str) for v in node):
        raise ConfigError(f"permissions.yaml: '{'.'.join(keys)}' must be a list of strings")
    return list(node)


def _norm(value: str) -> str:
    """Expand %VAR%, unify separators, lowercase (Windows matching is case-insensitive)."""
    return os.path.normcase(os.path.expandvars(value).replace("/", "\\"))


def matches(path: str, pattern: str) -> bool:
    """True when `path` equals, ends with, or lives inside a denied `pattern`."""
    target, pat = _norm(path), _norm(pattern)
    return (
        fnmatch.fnmatch(target, pat)
        or fnmatch.fnmatch(os.path.basename(target), pat)          # '.env', 'wallet*'
        or fnmatch.fnmatch(target, "*\\" + pat)                    # '…\.ssh'
        or fnmatch.fnmatch(target, pat + "\\*")                    # abs dir containment
        or fnmatch.fnmatch(target, "*\\" + pat + "\\*")            # '…\.ssh\id_rsa'
    )


def path_denied(path: str, perms: Permissions | None = None) -> str | None:
    """Return the matched deny-list pattern, or None when the path is allowed."""
    active = perms if perms is not None else load()
    for pattern in active.deny_paths:
        if matches(path, pattern):
            return pattern
    return None


def write_allowed(path: str, perms: Permissions | None = None) -> bool:
    """Optional allow-write list (11 §4 step 3); empty list = unrestricted."""
    active = perms if perms is not None else load()
    if not active.allow_write:
        return True
    return any(matches(path, pattern) for pattern in active.allow_write)
