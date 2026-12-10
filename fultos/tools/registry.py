"""tools/registry.py — auto-discovery + safe execute() (03 §8, 09 T0.6).

- Discovers every `TOOL` object under a package (pkgutil.walk_packages).
- A broken/misnamed tool file is skipped and logged — never crashes the app.
- execute(): typed args, per-tool timeout, exceptions isolated into ToolResult.
- `audit_hook` is a stub — security.audit installs the real writer in T1.2.
"""

from __future__ import annotations

import asyncio
import importlib
import pkgutil
import time
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ValidationError

from fultos.core import latency
from fultos.core.logger import get_logger
from fultos.tools.base import Tool, ToolContext, ToolResult

log = get_logger("core")  # registry/skip messages live in logs/core.log (07 quick map)

#: name, args, ok, duration_ms, error — replaced by security/audit.py in T1.2.
AuditHook = Callable[[str, dict[str, Any], bool, float, str | None], None]
audit_hook: AuditHook | None = None


class ToolRegistry:
    """Holds all discovered tools; the ONLY way tools get executed."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    # --- discovery ---------------------------------------------------------

    def register(self, tool: Tool, module_name: str | None = None) -> None:
        """Register one tool; enforces name == folder.file when module is known."""
        if module_name:
            parts = module_name.split(".")
            expected = f"{parts[-2]}.{parts[-1]}"
            if tool.name != expected:
                raise ValueError(
                    f"tool name mismatch in {module_name}: TOOL.name={tool.name!r}"
                    f" != expected {expected!r}"
                )
        if tool.name in self._tools:
            log.warning(f"duplicate tool '{tool.name}' from {module_name} — keeping first")
            return
        self._tools[tool.name] = tool
        log.debug(f"registered tool: {tool.name} (risk={int(tool.risk)})")

    def discover(self, package_name: str = "fultos.tools") -> list[str]:
        """Import every module in `package_name`; skip broken ones. Returns failed names."""
        failures: list[str] = []
        package = importlib.import_module(package_name)
        for info in pkgutil.walk_packages(package.__path__, prefix=package_name + "."):
            module_name = info.name
            if module_name.rsplit(".", 1)[-1].startswith("_"):
                continue
            try:
                module = importlib.import_module(module_name)
            except Exception as exc:  # noqa: BLE001 — a broken file must never crash startup
                failures.append(module_name)
                log.error(f"skipped tool {module_name}: {type(exc).__name__}: {exc}")
                continue
            tool = getattr(module, "TOOL", None)
            if tool is None:
                continue  # category __init__ or helper module
            if not isinstance(tool, Tool):
                failures.append(module_name)
                log.error(f"skipped tool {module_name}: TOOL is not a Tool instance")
                continue
            try:
                self.register(tool, module_name)
            except ValueError as exc:
                failures.append(module_name)
                log.error(f"skipped tool {module_name}: {exc}")
        log.info(f"discovery done: {len(self._tools)} tools, {len(failures)} skipped")
        return failures

    # --- access ------------------------------------------------------------

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    def __len__(self) -> int:
        return len(self._tools)

    def schemas(self, exclude: set[str] | None = None) -> list[dict[str, Any]]:
        """OpenAI-style function specs for the LLM (06 §5).

        `exclude` drops disabled tools — the LLM never sees them (10 §5).
        """
        hidden = exclude or set()
        return [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": tool.description,
                    "parameters": tool.params_schema(),
                },
            }
            for name, tool in sorted(self._tools.items())
            if name not in hidden
        ]

    # --- execution ---------------------------------------------------------

    async def execute(
        self,
        name: str,
        args: dict[str, Any] | BaseModel,
        ctx: ToolContext,
        timeout_s: float | None = None,
    ) -> ToolResult:
        """Validate → run with timeout → isolate errors → audit-hook. Never raises."""
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(ok=False, error=f"tool not found: {name}")

        if isinstance(args, tool.Params):
            params: BaseModel = args
        else:
            try:
                params = tool.Params(**(args if isinstance(args, dict) else dict(args)))
            except ValidationError as exc:
                error = f"invalid args for {name}: {exc.errors()[0]['msg']}"
                self._audit(name, _dump(args), False, 0.0, error)
                return ToolResult(ok=False, error=error)

        started = time.perf_counter()
        try:
            with latency.measure("tool", name):
                if latency.is_action(name):
                    latency.mark("first_action")
                result = await asyncio.wait_for(
                    tool.run(params, ctx), timeout=timeout_s or tool.timeout_s
                )
        except TimeoutError:
            error = f"timeout after {timeout_s or tool.timeout_s}s"
            self._audit(name, _dump(params), False, _ms(started), error)
            log.error(f"{name}: {error}")
            return ToolResult(ok=False, error=error)
        except Exception as exc:  # noqa: BLE001 — error isolation: one tool never kills the app
            error = f"{type(exc).__name__}: {exc}"
            self._audit(name, _dump(params), False, _ms(started), error)
            log.exception(f"{name} crashed")
            return ToolResult(ok=False, error=error)

        self._audit(name, _dump(params), result.ok, _ms(started), result.error)
        return result

    def _audit(
        self, name: str, args: dict[str, Any], ok: bool, ms: float, error: str | None
    ) -> None:
        if audit_hook is None:
            return
        try:
            audit_hook(name, args, ok, ms, error)
        except Exception as exc:  # noqa: BLE001 — audit must never break execution
            log.error(f"audit_hook failed for {name}: {type(exc).__name__}: {exc}")


def _dump(args: dict[str, Any] | BaseModel) -> dict[str, Any]:
    return args if isinstance(args, dict) else args.model_dump()


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)
