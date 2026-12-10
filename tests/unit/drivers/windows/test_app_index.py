import asyncio
from unittest.mock import Mock

from fultos.brain import skills
from fultos.drivers.windows import app_index
from fultos.drivers.windows import start_menu as menu


def test_exact_catalog_name_resolves_from_a_compound_command() -> None:
    catalog = app_index.InstalledApps()
    catalog.entries = (app_index.App("Paint", "Microsoft.Paint!App"),)
    program = skills.match("Paint kholo aur notepad kholo", lookup=catalog.name)
    assert program and [step.args["app_path"] for step in program.steps] == ["Paint", "Notepad"]


def test_catalog_refuses_duplicate_names_and_weak_guesses() -> None:
    first, second = app_index.App("Paint", "Paint!App"), app_index.App("Paint", "Other!App")
    assert app_index.resolve("paint", (first, second)) is None
    assert app_index.resolve("pain", (first,)) is None


async def test_catalog_is_warm_and_only_refreshes_once(monkeypatch) -> None:
    read = Mock(return_value=(app_index.App("Paint", "Paint!App"),))
    monkeypatch.setattr(app_index, "read_catalog", read)
    catalog = app_index.InstalledApps()
    catalog.warm()
    await asyncio.wait_for(catalog._job, 2)
    catalog.warm()
    assert catalog.name("paint") == "Paint"
    read.assert_called_once()


def test_calculator_reuses_host_frame_with_matching_child_process(monkeypatch) -> None:
    monkeypatch.setattr(menu.win_api, "list_windows", lambda: [(100, "Calculator")])
    monkeypatch.setattr(menu.win_api, "foreground_window", lambda: 100)
    monkeypatch.setattr(menu.win_api, "window_title", lambda _: "Calculator")
    processes = {100: "applicationframehost.exe", 101: "calculatorapp.exe"}
    monkeypatch.setattr(menu, "_process_name", processes.__getitem__)
    monkeypatch.setattr(menu.win_state, "top_level", lambda hwnd: hwnd)
    monkeypatch.setattr(menu.win32gui, "EnumChildWindows", lambda _, fn, data: fn(101, data))
    assert menu.open_windows("Calculator") == [(100, "Calculator")]
