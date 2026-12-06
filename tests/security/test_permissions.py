"""T1.2 — permissions: permissions.yaml loading, deny-list matching (11 §4 step 3)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml

from fultos.core.config import ConfigError
from fultos.security import permissions as perms_mod
from fultos.security.permissions import matches


def test_shipped_permissions_yaml_loads() -> None:
    perms = perms_mod.load(refresh=True)
    assert perms.disabled == frozenset()
    assert r"C:\Windows\System32" in perms.deny_paths
    assert ".env" in perms.deny_paths
    assert "dir" in perms.safe_readonly and "Get-ChildItem" in perms.safe_readonly
    assert perms.allow_write == ()  # empty = unrestricted (minus deny)


def test_load_is_cached_by_default() -> None:
    first = perms_mod.load()
    assert perms_mod.load() is first


def test_deny_list_matches_reads_and_writes() -> None:
    perms = perms_mod.load()
    denied = [
        r"C:\Windows\System32\config",
        r"c:\windows\system32",            # case-insensitive (Windows normcase)
        r"C:\proj\.env",                   # any folder's .env
        ".env",
        os.path.expandvars(r"%USERPROFILE%\.ssh\id_rsa"),
        os.path.expandvars(r"%APPDATA%\Vendor\Product\Login Data"),
        os.path.expandvars(r"%USERPROFILE%\Desktop\wallet.dat"),
    ]
    for path in denied:
        assert perms_mod.path_denied(path, perms), f"should deny: {path}"
    allowed = [r"C:\proj\main.py", r"C:\Users\a\Documents\note.txt", "notes.env.local"]
    for path in allowed:
        assert perms_mod.path_denied(path, perms) is None, f"should allow: {path}"


def test_matches_handles_globs_and_dirs() -> None:
    assert matches(r"C:\x\System32", r"C:\Windows\System32") is False  # exact dir only
    assert matches(r"C:\Windows\System32", r"C:\Windows\System32") is True
    ssh = os.path.expandvars(r"%USERPROFILE%\.ssh")  # inside denied dir matches
    assert matches(ssh + r"\id_rsa", r"%USERPROFILE%\.ssh") is True


def test_write_allowlist_empty_means_unrestricted() -> None:
    perms = perms_mod.load()
    assert perms_mod.write_allowed(r"C:\anything\file.txt", perms) is True
    restricted = perms_mod.Permissions(allow_write=(r"C:\proj\*",))
    assert perms_mod.write_allowed(r"C:\proj\a.txt", restricted) is True
    assert perms_mod.write_allowed(r"C:\other\a.txt", restricted) is False


def test_invalid_permissions_file_gives_clear_error(tmp_path: Path) -> None:
    bad = tmp_path / "permissions.yaml"
    bad.write_text(yaml.safe_dump({"tools": {"disabled": "not-a-list"}}), encoding="utf-8")
    with pytest.raises(ConfigError, match="disabled"):
        perms_mod.load(bad)


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="permissions file not found"):
        perms_mod.load(tmp_path / "nope.yaml")
