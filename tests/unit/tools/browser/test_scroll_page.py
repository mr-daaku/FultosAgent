import pytest

from fultos.drivers.windows.edge import ScrollPosition
from fultos.tools.base import ToolContext
from fultos.tools.browser import scroll_page as scroll


@pytest.mark.parametrize(("amount", "position"), [(1, 55.0), (-1, 25.0)])
async def test_edge_scroll_checks_direction(
    monkeypatch: pytest.MonkeyPatch, amount: int, position: float,
) -> None:
    calls: list[int] = []

    def document(hwnd: int, *, pages: int = 0, youtube: bool = False) -> ScrollPosition:
        assert hwnd == 42 and youtube
        calls.append(pages)
        return ScrollPosition((15, 21), 40.0 if len(calls) < 3 else position)

    monkeypatch.setattr(scroll.edge, "document_scroll", document)
    monkeypatch.setattr(scroll.start_menu, "open_windows", lambda app: [(42, "YouTube - Edge")])
    monkeypatch.setattr(scroll.win_api, "foreground_window", lambda: 42)
    result = await scroll.TOOL.run(scroll.ScrollPageParams(amount=amount, site="youtube"),
                                   ToolContext())
    assert result.ok, result.error
    assert calls == [0, amount, 0]
    assert result.data == {"from_percent": 40.0, "to_percent": position, "via": "uia"}
