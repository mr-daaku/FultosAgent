from unittest.mock import AsyncMock

from fultos.core.settings_types import DesktopCfg
from fultos.security.risk_classifier import classify
from fultos.tools.base import Risk, ToolContext, ToolResult
from fultos.tools.desktop import _actions, click, set_value
from fultos.tools.desktop._common import refs_for


async def test_set_value_only_sends_private_text_via_stdin(monkeypatch) -> None:
    invoke = AsyncMock(return_value=ToolResult(ok=True))
    monkeypatch.setattr(_actions, "invoke", invoke)
    ctx = ToolContext()
    refs = refs_for(ctx)
    refs.remember("demo", {"@demo:e1"}, ())
    refs.details["@demo:e1"] = {"name": "Editor", "role": "Edit"}
    result = await set_value.TOOL.run(set_value.SetValueParams(ref="@demo:e1", text="hello"), ctx)
    assert result.ok
    invoke.assert_awaited_once_with(ctx, ("set-value", "@demo:e1", "--stdin"),
                                   ref="@demo:e1", stdin="hello")


async def test_headed_and_sensitive_actions_require_policy(monkeypatch) -> None:
    ctx = ToolContext(drivers=type("Backend", (), {"config": DesktopCfg()})())
    refs = refs_for(ctx)
    refs.remember("demo", {"@demo:e1"}, ())
    refs.details["@demo:e1"] = {"name": "Password", "role": "Edit"}
    run = AsyncMock()
    monkeypatch.setattr(_actions, "invoke", run)
    assert not (await click.TOOL.run(click.ClickParams(ref="@demo:e1", headed=True), ctx)).ok
    result = await set_value.TOOL.run(set_value.SetValueParams(ref="@demo:e1", text="hi"), ctx)
    assert not result.ok and "approval" in result.error
    assert classify("desktop.click", {"headed": True}, Risk.MEDIUM) == Risk.HIGH
    assert classify("desktop.set_value", {"confirmed_sensitive": True}, Risk.MEDIUM) == Risk.HIGH
    run.assert_not_called()
