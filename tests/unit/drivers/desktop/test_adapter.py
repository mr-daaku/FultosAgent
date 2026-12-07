import json
from pathlib import Path

import pytest

from fultos.core.settings_types import DesktopCfg
from fultos.drivers.desktop import agent_desktop
from fultos.drivers.desktop.agent_desktop import AgentDesktop
from fultos.drivers.desktop.envelope import Envelope, parse
from fultos.drivers.desktop.refs import Refs

FAKE = Path(__file__).resolve().parents[3] / "fakes" / "fake_agent_desktop.py"


@pytest.fixture
def adapter() -> AgentDesktop:
    return AgentDesktop(DesktopCfg(binary=str(FAKE), backend="agent_desktop"))


async def test_probe_echo_and_policy(adapter: AgentDesktop) -> None:
    probe = await adapter.probe()
    assert probe.status == "ok" and adapter.available and adapter.version == "1.0.2"
    response = await adapter.run(("echo", "@snap:e7", "one & two"), stdin="hello 🌍")
    assert response.ok and response.data == {"argv": ["@snap:e7", "one & two"], "stdin": "hello 🌍"}
    denied = await adapter.run(("cursor-overlay",))
    assert denied.error and denied.error.code == "POLICY_DENIED"


async def test_driver_faults_return_typed_failures(adapter: AgentDesktop) -> None:
    assert (await adapter.probe()).status == "ok"
    result = await adapter.run(("malformed",))
    assert result.error and result.error.code == "INVALID_ENVELOPE"
    result = await adapter.run(("hang",), timeout=0.2)
    assert result.error and result.error.code == "TIMEOUT"
    result = await adapter.run(("error",))
    assert result.error and result.error.code == "STALE_REF" and result.error.safe_retry


async def test_auto_requires_benchmark_and_warns_on_pin() -> None:
    cfg = DesktopCfg(binary=str(FAKE), version_pin="2.0.0")
    auto = AgentDesktop(cfg)
    probe = await auto.probe()
    assert probe.status == "warn" and "pin" in probe.detail and not auto.available
    passed = AgentDesktop(cfg, bench_passed=True)
    assert (await passed.probe()).status == "warn" and passed.available


async def test_missing_override_skips(tmp_path: Path) -> None:
    adapter = AgentDesktop(DesktopCfg(binary=str(tmp_path / "missing.exe")))
    assert (await adapter.probe()).status == "skip"
    assert not adapter.available


async def test_backend_becomes_unavailable_if_entry_point_is_removed(tmp_path: Path) -> None:
    binary = tmp_path / "fake_agent_desktop.py"
    binary.write_bytes(FAKE.read_bytes())
    adapter = AgentDesktop(DesktopCfg(backend="agent_desktop", binary=str(binary)))
    assert (await adapter.probe()).status == "ok" and adapter.available
    binary.unlink()
    assert not adapter.available


def test_npm_shim_resolution_invokes_node_directly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = tmp_path / "node_modules" / "agent-desktop"
    package.mkdir(parents=True)
    (package / "package.json").write_text(json.dumps({"bin": {"agent-desktop": "cli.js"}}))
    (package / "cli.js").touch()
    shim = tmp_path / "agent-desktop.cmd"
    shim.touch()
    node = tmp_path / "node.exe"
    monkeypatch.setattr(agent_desktop.shutil, "which", lambda name: str(node))
    assert agent_desktop._invocation(shim) == (str(node.resolve()), str(package / "cli.js"))


def test_parser_rejects_multiple_envelopes_and_nonzero_success() -> None:
    payload = b'{"version":1,"ok":true,"command":"status","data":{"ready":true}}'
    assert parse(payload, "status", 0).ok
    result = parse(payload + b"\n" + payload, "status", 0)
    assert result.error and result.error.code == "INVALID_ENVELOPE"
    result = parse(payload, "status", 2)
    assert result.error and result.error.code == "EXIT_ERROR"


async def test_refs_refresh_only_once_and_only_for_safe_stale(adapter: AgentDesktop) -> None:
    assert (await adapter.probe()).status == "ok"
    stale = await adapter.run(("error",))
    cache = Refs()
    cache.remember("snap", {"@snap:e1", "@other:e2", "bogus"}, ("snapshot", "--app", "Notepad"))
    assert cache.valid("@snap:e1") and not cache.valid("@other:e2")
    refreshed: list[tuple[str, ...]] = []

    async def refresh(args: tuple[str, ...]) -> Envelope:
        refreshed.append(args)
        return Envelope(version=1, ok=True, command="snapshot")

    assert await cache.refresh_stale(stale, refresh) is not None
    assert await cache.refresh_stale(stale, refresh) is None
    assert not cache.valid("@snap:e1") and refreshed == [("snapshot", "--app", "Notepad")]
