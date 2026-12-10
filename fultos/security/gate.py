"""security/gate.py — EVERY tool call passes through here (11 §4).

Steps: 1 disabled? → 2 classify risk (args can raise it) → 3 deny-list paths +
blocked commands → 4 compare vs mode threshold → 5 confirm → 6 audit (always)
→ 7 Decision. The brain cannot bypass: only a Decision with `allowed=True`
carries a GateToken for `registry.execute` (enforcement lands with the caller,
09 T1.5 — DECISIONS.md).

Confirm flow is STUBBED per 09 T1.2: a would-be `confirm` is auto-denied with a
clear reason until T1.10 replaces the stub with the real owner round-trip.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from fultos.core.logger import get_logger
from fultos.security import audit, permissions, risk_classifier
from fultos.security.confirmation import Permit
from fultos.security.permissions import Permissions
from fultos.storage.db import Database
from fultos.tools.base import Risk

log = get_logger("security")

#: mode → minimum risk requiring confirmation (11 §3).
MODE_THRESHOLD: dict[str, Risk] = {
    "strict": Risk.MEDIUM, "normal": Risk.HIGH, "trusted": Risk.CRITICAL,
}
LOW_TRUST_ACTORS = frozenset({"link", "voice", "pc_voice"})

#: absolute / env-var / UNC paths hiding inside any string arg (e.g. a command).
_PATH_CANDIDATE = re.compile(r"[A-Za-z]:\\[^\s\"']+|%[A-Za-z_]\w*%[^\s\"']*|\\\\[^\s\"']+")

#: Args that carry a REAL path or command (files.*, shell cwd, …). Deny-list
#: scanning applies only to these — free text (question/summary/title) may
#: legitimately *mention* a path without being one (live bug, DECISIONS).
PATH_PARAMS = frozenset({
    "path", "file", "dir", "directory", "folder", "cwd", "workdir",
    "src", "dst", "source", "destination", "command", "cmd", "script", "powershell",
})


def _is_path_param(key: str) -> bool:
    """True for path-bearing arg names (`path`, `cwd`, `svg_path`, …)."""
    return key in PATH_PARAMS or key.endswith(("_path", "_dir", "_folder"))


@dataclass
class Decision:
    """Gate verdict. `token` is set only for allows (GateToken, 11 §4 step 7)."""

    action: Literal["allow", "confirm", "deny"]
    reason: str
    risk: Risk
    tool: str
    token: str | None = None

    @property
    def allowed(self) -> bool:
        return self.action == "allow"


async def check(
    tool_name: str,
    args: dict[str, Any],
    *,
    db: Database,
    task_id: str | None = None,
    actor: str = "agent",
    base_risk: Risk | None = None,
    registry: Any = None,          # tools.registry.ToolRegistry (security → tools, 03 §3)
    mode: str = "normal",
    perms: Permissions | None = None,
    preview: bool = False,
    permit: Permit | None = None,
) -> Decision:
    """Run the 7 gate steps and audit the outcome (11 §4). Never raises past step 6."""
    active = perms if perms is not None else permissions.load()

    # 1. disabled in permissions.yaml → deny
    if tool_name in active.disabled:
        return await _decide("deny", "tool disabled in permissions.yaml",
                             Risk.SAFE, tool_name, db, actor, task_id, args)

    # 2. base risk from the Tool itself; unknown tool = conservative HIGH (11 §5)
    base = base_risk if base_risk is not None else _base_risk(registry, tool_name)

    # 3a. always-blocked commands (11 §5) → deny
    blocked = risk_classifier.blocked_reason(tool_name, args, active)
    if blocked:
        return await _decide("deny", blocked, Risk.CRITICAL,
                             tool_name, db, actor, task_id, args)

    # 3b. deny-list paths, read AND write (11 §4) → deny
    hit = _denied_path(args, active)
    if hit:
        return await _decide("deny", f"path on deny-list: {hit}", Risk.HIGH,
                             tool_name, db, actor, task_id, args)

    # 2b. args can RAISE the base risk (11 §4 step 2)
    risk = risk_classifier.classify(tool_name, args, base, active)
    needs_approval = tool_name in active.require_confirm or risk >= MODE_THRESHOLD.get(
        mode, Risk.HIGH,
    )
    needs_approval = needs_approval or (permit is not None and risk >= Risk.HIGH)
    low_trust = actor in LOW_TRUST_ACTORS and risk >= Risk.HIGH
    if (low_trust or needs_approval) and permit and permit.take(
        task_id, tool_name, args, int(risk),
    ):
        return await _decide("allow", "owner approved this action", risk, tool_name, db, actor,
                             task_id, args, token=uuid.uuid4().hex)
    if preview and (low_trust or needs_approval or risk >= Risk.HIGH):
        return await _decide("confirm", "owner approval required", risk, tool_name, db, actor,
                             task_id, args)
    if low_trust:
        return await _decide("deny", "HIGH or CRITICAL requires Telegram or desktop approval",
                             risk, tool_name, db, actor, task_id, args)

    # 4. compare risk vs security.mode (11 §3)
    if needs_approval:
        # 5. STUB (09 T1.2): no confirmation flow yet → auto-deny, say why
        return await _decide(
            "deny", f"confirm required (stub auto-deny until T1.10) — risk={int(risk)}",
            risk, tool_name, db, actor, task_id, args,
        )

    # allow: issue a GateToken so registry.execute can prove it saw the gate
    return await _decide("allow", "auto-allowed", risk, tool_name,
                         db, actor, task_id, args, token=uuid.uuid4().hex)


def _base_risk(registry: Any, tool_name: str) -> Risk:
    if registry is not None:
        tool = registry.get(tool_name)
        if tool is not None:
            return Risk(tool.risk)
    return Risk.HIGH  # unknown tool → conservative (matches "unknown = HIGH")


def _denied_path(args: dict[str, Any], perms: Permissions) -> str | None:
    """Deny-listed path inside any PATH-BEARING string arg (never free text)."""
    for key, value in args.items():
        if not isinstance(value, str) or not _is_path_param(key):
            continue  # question/summary/title are prose, not paths (11 §4)
        candidates = [value, *_PATH_CANDIDATE.findall(value)]
        for candidate in candidates:
            matched = permissions.path_denied(candidate, perms)
            if matched:
                return matched
    return None


async def _decide(
    action: Literal["allow", "confirm", "deny"], reason: str, risk: Risk, tool: str,
    db: Database, actor: str, task_id: str | None, args: dict[str, Any],
    token: str | None = None,
) -> Decision:
    """Step 6: every decision lands in audit_log (allowed SAFE calls compact)."""
    if tool == "desktop.set_value" and "text" in args:
        args = {**args, "text": "[private]"}
    detail = None if action == "allow" else {"reason": reason, "args": args}
    await audit.record(
        db, actor=actor, action=f"gate.{action}", target=tool,
        detail=detail, risk=int(risk), task_id=task_id,
    )
    line = f"gate {action}: {tool} risk={int(risk)} — {reason}"
    log.info(line) if action == "allow" else log.warning(line)
    return Decision(action=action, reason=reason, risk=risk, tool=tool, token=token)
