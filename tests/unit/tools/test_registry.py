"""T0.6 — registry: auto-discovery, broken-file skip, timeout, error isolation, audit stub."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

from fultos.tools.base import ToolContext, ToolResult
from fultos.tools.registry import ToolRegistry

VALID_ECHO = """
from pydantic import BaseModel
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult

class Params(BaseModel):
    x: int = 0

class Echo(Tool):
    name = "fakepkg.echo"
    description = "echo x back"
    risk = Risk.SAFE
    Params = Params
    timeout_s = 5

    async def run(self, args: Params, ctx: ToolContext) -> ToolResult:
        return ToolResult(ok=True, data={"x": args.x})

TOOL = Echo()
"""

BOOM_TOOL = """
from pydantic import BaseModel
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult

class Params(BaseModel):
    pass

class Boom(Tool):
    name = "fakepkg.boom"
    description = "always crashes"
    risk = Risk.MEDIUM
    Params = Params
    timeout_s = 5

    async def run(self, args: Params, ctx: ToolContext) -> ToolResult:
        raise RuntimeError("kaboom")

TOOL = Boom()
"""

SLOW_TOOL = """
import asyncio
from pydantic import BaseModel
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult

class Params(BaseModel):
    pass

class Slow(Tool):
    name = "fakepkg.slow"
    description = "too slow"
    risk = Risk.SAFE
    Params = Params
    timeout_s = 0.05

    async def run(self, args: Params, ctx: ToolContext) -> ToolResult:
        await asyncio.sleep(5)
        return ToolResult(ok=True)

TOOL = Slow()
"""

MISMATCH_TOOL = """
from pydantic import BaseModel
from fultos.tools.base import Risk, Tool, ToolContext, ToolResult

class Params(BaseModel):
    pass

class Wrong(Tool):
    name = "not.the.right.name"
    description = "name does not match folder"
    risk = Risk.SAFE
    Params = Params

    async def run(self, args: Params, ctx: ToolContext) -> ToolResult:
        return ToolResult(ok=True)

TOOL = Wrong()
"""


@pytest.fixture(scope="module")
def fake_pkg(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("fakepkg_root")
    pkg = root / "fakepkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "echo.py").write_text(VALID_ECHO, encoding="utf-8")
    (pkg / "boom.py").write_text(BOOM_TOOL, encoding="utf-8")
    (pkg / "slow.py").write_text(SLOW_TOOL, encoding="utf-8")
    (pkg / "mismatch.py").write_text(MISMATCH_TOOL, encoding="utf-8")
    (pkg / "broken.py").write_text("raise ImportError('intentionally broken')\n", encoding="utf-8")
    (pkg / "helper.py").write_text("def nothing():\n    return 1\n", encoding="utf-8")
    sys.path.insert(0, str(root))
    return pkg


@pytest.fixture
def registry(fake_pkg: Path) -> ToolRegistry:
    reg = ToolRegistry()
    reg.discover("fakepkg")
    return reg


@pytest.fixture
def ctx() -> ToolContext:
    return ToolContext(task_id="t-test")


def test_discovery_registers_valid_and_skips_broken(registry: ToolRegistry) -> None:
    assert registry.names() == ["fakepkg.boom", "fakepkg.echo", "fakepkg.slow"]
    assert registry.get("fakepkg.helper") is None  # no TOOL → not a tool
    core_log = Path(__file__).resolve().parents[3] / "logs" / "core.log"
    content = core_log.read_text(encoding="utf-8")
    assert "skipped tool fakepkg.broken" in content  # 07 quick-map log marker
    assert "skipped tool fakepkg.mismatch" in content


def test_discover_returns_failures(registry: ToolRegistry, fake_pkg: Path) -> None:
    fresh = ToolRegistry()
    failures = fresh.discover("fakepkg")
    assert "fakepkg.broken" in failures and "fakepkg.mismatch" in failures
    assert len(fresh) == 3


async def test_execute_success_and_unknown(registry: ToolRegistry, ctx: ToolContext) -> None:
    result = await registry.execute("fakepkg.echo", {"x": 5}, ctx)
    assert result.ok and result.data == {"x": 5}
    missing = await registry.execute("fakepkg.nope", {}, ctx)
    assert not missing.ok and "tool not found" in missing.error


async def test_execute_invalid_args(registry: ToolRegistry, ctx: ToolContext) -> None:
    result = await registry.execute("fakepkg.echo", {"x": "not-an-int"}, ctx)
    assert not result.ok and "invalid args" in result.error


async def test_execute_error_isolation(registry: ToolRegistry, ctx: ToolContext) -> None:
    result = await registry.execute("fakepkg.boom", {}, ctx)
    assert not result.ok
    assert "RuntimeError: kaboom" in result.error  # agent survives, error is data


async def test_execute_timeout(registry: ToolRegistry, ctx: ToolContext) -> None:
    result = await registry.execute("fakepkg.slow", {}, ctx)
    assert not result.ok and "timeout after 0.05s" in result.error


async def test_audit_hook_stub_receives_calls(
    registry: ToolRegistry, ctx: ToolContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fultos.tools import registry as registry_mod

    records: list[tuple[str, bool, str | None]] = []

    def hook(name: str, args: dict[str, Any], ok: bool, ms: float, error: str | None) -> None:
        records.append((name, ok, error))

    monkeypatch.setattr(registry_mod, "audit_hook", hook)
    await registry.execute("fakepkg.echo", {"x": 1}, ctx)
    await registry.execute("fakepkg.boom", {}, ctx)
    assert records == [
        ("fakepkg.echo", True, None),
        ("fakepkg.boom", False, "RuntimeError: kaboom"),
    ]


def test_register_direct_and_duplicate() -> None:
    from pydantic import BaseModel

    from fultos.tools.base import Risk, Tool

    class DirectParams(BaseModel):
        pass

    class Direct(Tool):
        name = "meta.direct"
        description = "directly registered"
        risk = Risk.LOW
        Params = DirectParams

        async def run(self, args: BaseModel, ctx: ToolContext) -> ToolResult:
            return ToolResult(ok=True)

    reg = ToolRegistry()
    tool = Direct()
    reg.register(tool)  # direct registration skips the folder-name check
    reg.register(tool)  # duplicate → first one kept, no growth
    assert reg.names() == ["meta.direct"]
    assert reg.get("meta.direct") is tool
