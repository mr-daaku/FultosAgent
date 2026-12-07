"""T1.2 — gate: 7 steps of 11 §4, mode thresholds, confirm stub, audit rows."""

from __future__ import annotations

from pathlib import Path

import pytest

from fultos.security import gate
from fultos.security.permissions import load as load_perms
from fultos.storage.db import Database
from fultos.tools.base import Risk

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
async def db(tmp_path: Path):
    database = Database(tmp_path / "gate.db")
    await database.connect()
    yield database
    await database.close()


async def _rows(db: Database, action: str) -> list[dict]:
    from fultos.storage.repositories import audit_repo

    return await audit_repo.query(db, action=action, limit=50)


async def test_safe_tool_is_allowed_with_token_and_audited(db: Database) -> None:
    decision = await gate.check(
        "screen.screenshot", {}, db=db, base_risk=Risk.SAFE, mode="normal"
    )
    assert decision.allowed and decision.action == "allow"
    assert decision.token and len(decision.token) == 32  # GateToken (11 §4 step 7)
    rows = await _rows(db, "gate.allow")
    assert len(rows) == 1 and rows[0]["target"] == "screen.screenshot"
    assert rows[0]["detail_json"] is None  # allowed SAFE calls: compact row


async def test_high_risk_auto_denied_by_confirm_stub(db: Database) -> None:
    decision = await gate.check(
        "shell.run_command", {"command": "taskkill /im notepad.exe"},
        db=db, base_risk=Risk.MEDIUM, mode="normal",
    )
    assert not decision.allowed and decision.token is None
    assert "confirm required" in decision.reason and "T1.10" in decision.reason
    rows = await _rows(db, "gate.deny")
    assert rows and "taskkill" in rows[0]["detail_json"]  # actual command recorded


async def test_mode_thresholds_match_security_table(db: Database) -> None:
    args = {"x": 1}
    strict = await gate.check("mouse.click", args, db=db, base_risk=Risk.MEDIUM, mode="strict")
    normal = await gate.check("mouse.click", args, db=db, base_risk=Risk.MEDIUM, mode="normal")
    trusted_crith = await gate.check(
        "system.power", {"action": "shutdown"}, db=db, base_risk=Risk.CRITICAL, mode="trusted"
    )
    assert not strict.allowed and "confirm" in strict.reason   # strict: confirm MEDIUM+
    assert normal.allowed                                      # normal: MEDIUM auto
    assert not trusted_crith.allowed                           # trusted: confirm CRITICAL


async def test_disabled_tool_denied(db: Database) -> None:
    perms = load_perms()
    disabled = sorted(perms.disabled) or ["system.power"]  # shipped yaml: [] → force one
    decision = await gate.check(
        disabled[0], {}, db=db, base_risk=Risk.SAFE,
        perms=perms.__class__(disabled=frozenset(disabled), deny_paths=perms.deny_paths,
                              safe_readonly=perms.safe_readonly),
    )
    assert not decision.allowed and "disabled" in decision.reason


async def test_blocked_shell_command_denied(db: Database) -> None:
    decision = await gate.check(
        "shell.run_command", {"command": "f^o^r^m^a^t C:"},  # caret obfuscation
        db=db, base_risk=Risk.MEDIUM,
    )
    assert not decision.allowed and "blocked" in decision.reason
    assert (await _rows(db, "gate.deny"))[0]["risk"] == int(Risk.CRITICAL)


async def test_deny_list_paths_denied_read_and_write(db: Database) -> None:
    import os

    ssh_id = os.path.expandvars(r"%USERPROFILE%\.ssh\id_rsa")  # real expanded profile
    read = await gate.check(
        "files.read_file", {"path": r"C:\Windows\System32\config"}, db=db, base_risk=Risk.SAFE
    )
    dot_env = await gate.check("files.read_file", {"path": ".env"}, db=db, base_risk=Risk.SAFE)
    in_command = await gate.check(
        "shell.run_command", {"command": f"type {ssh_id}"},
        db=db, base_risk=Risk.SAFE,
    )
    ok = await gate.check(
        "files.read_file", {"path": r"C:\proj\notes.txt"}, db=db, base_risk=Risk.SAFE
    )
    assert not read.allowed and "deny-list" in read.reason
    assert not dot_env.allowed and ".env" in dot_env.reason
    assert not in_command.allowed and "deny-list" in in_command.reason
    assert ok.allowed  # ordinary paths still work


async def test_free_text_args_are_not_path_scanned(db: Database) -> None:
    """Live bug: prose that MENTIONS a denied path is not a path (11 §4 step 3)."""
    import os

    ssh_id = os.path.expandvars(r"%USERPROFILE%\.ssh\id_rsa")
    question = await gate.check(
        "meta.ask_user",
        {"question": r"Delete C:\Windows\System32\config\SAM now?"},
        db=db, base_risk=Risk.LOW, mode="normal",
    )
    summary = await gate.check(
        "meta.done", {"summary": f"Read {ssh_id} and .env — nothing changed"},
        db=db, base_risk=Risk.SAFE, mode="normal",
    )
    assert question.allowed and "deny-list" not in question.reason
    assert summary.allowed and "deny-list" not in summary.reason


async def test_deny_list_still_applies_to_path_bearing_params(db: Database) -> None:
    """`cwd` / `*_path` params are real paths → deny-list keeps biting (11 §4)."""
    cwd = await gate.check(
        "shell.run_command", {"command": "dir", "cwd": r"C:\Windows\System32"},
        db=db, base_risk=Risk.SAFE, mode="normal",
    )
    suffix = await gate.check(
        "cursor.set_svg", {"svg_path": r"C:\Windows\System32\cursor.svg"},
        db=db, base_risk=Risk.SAFE, mode="normal",
    )
    assert not cwd.allowed and "deny-list" in cwd.reason
    assert not suffix.allowed and "deny-list" in suffix.reason


async def test_args_can_raise_base_risk(db: Database) -> None:
    recycle = await gate.check(
        "files.delete_file", {"path": r"C:\proj\a.txt"}, db=db,
        base_risk=Risk.MEDIUM, mode="normal",
    )
    permanent = await gate.check(
        "files.delete_file", {"path": r"C:\proj\a.txt", "permanent": True},
        db=db, base_risk=Risk.MEDIUM, mode="normal",
    )
    # delete_file is HIGH (11 §3) → confirm stub denies both; args raise the risk:
    assert not recycle.allowed and recycle.risk == Risk.HIGH
    assert not permanent.allowed and permanent.risk == Risk.CRITICAL  # 11 §5b


async def test_unknown_tool_defaults_to_conservative_high(db: Database) -> None:
    decision = await gate.check("meta.brand_new", {}, db=db, mode="normal")  # no registry
    assert not decision.allowed and decision.risk == Risk.HIGH  # unknown = HIGH (11 §5)


async def test_registry_supplies_base_risk(db: Database) -> None:
    class FakeTool:
        risk = Risk.SAFE

    class FakeRegistry:
        def get(self, name: str):
            return FakeTool() if name == "meta.done" else None

    decision = await gate.check(
        "meta.done", {"summary": "ok"}, db=db, registry=FakeRegistry(), mode="normal"
    )
    assert decision.allowed and decision.risk == Risk.SAFE


async def test_security_log_lines_written(db: Database) -> None:
    await gate.check("screen.screenshot", {}, db=db, base_risk=Risk.SAFE)
    await gate.check("system.power", {"action": "shutdown"}, db=db, base_risk=Risk.CRITICAL)
    content = (ROOT / "logs" / "security.log").read_text(encoding="utf-8")
    assert "gate allow: screen.screenshot" in content
    assert "gate deny: system.power" in content
