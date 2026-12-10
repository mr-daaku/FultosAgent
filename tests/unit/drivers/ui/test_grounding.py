from pathlib import Path

import pytest

from fultos.brain import skills
from fultos.drivers.browser.edge_cdp import endpoint
from fultos.drivers.ui import action, calculator, matching
from fultos.drivers.ui.index import Element, Snapshot


def control(name: str, identifier: str = "") -> Element:
    return Element(name, "Button", identifier, (10, 10, 20, 20), True, False, False,
                   ("Invoke",), (1,))


def test_exact_and_ui_aliases_win() -> None:
    save, copy = control("Save"), control("Save As")
    assert matching.choose("sahej lo", (copy, save)).target is save
    edge = control("Settings and more (Alt+F)")
    assert matching.choose("teen dots", (edge,), "msedge.exe").target is edge


def test_tied_exact_matches_ask_even_with_a_saved_selector() -> None:
    one, two = control("Settings", "first"), control("Settings", "second")
    picked = matching.choose("Settings", (one, two), saved_id="first")
    assert picked.target is None and picked.alternatives == (one, two)


def test_sensitive_labels_are_not_fuzzy_targets() -> None:
    assert matching.choose("Uninstal", (control("Uninstall"),)).target is None


@pytest.mark.parametrize(("text", "labels"), [
    ("Save button dabao", ["Save"]),
    ("File menu kholo aur Save As chuno", ["File", "Save As"]),
    ("Start button dabao", ["Start"]),
    ("wo button dabao jispe Settings likha hai", ["Settings"]),
])
def test_grounded_button_program(text: str, labels: list[str]) -> None:
    program = skills.match(text)
    assert program and [step.args["name"] for step in program.steps] == labels
    assert all(step.do == "windows.press_control" for step in program.steps)


def test_calculator_builds_known_control_sequence() -> None:
    assert calculator.expected(12, "*", 7) == 84
    assert calculator.buttons(12, "*", 7) == (
        "clearButton", "num1Button", "num2Button", "multiplyButton", "num7Button", "equalButton",
    )


def test_calculator_reacquires_same_id_after_ui_layout_changes(monkeypatch) -> None:
    old, new = control("Equals", "equalButton"), control("Equals", "equalButton")
    initial = Snapshot(9, 10, "Calculator", (old,))
    updated = Snapshot(9, 10, "Calculator", (new,))
    delivered: list[Element] = []

    def invoke(hwnd: int, pid: int, target: Element) -> str:
        assert (hwnd, pid) == (9, 10)
        if target is old:
            raise action.ControlChanged()
        delivered.append(target)
        return "uia:Invoke"

    monkeypatch.setattr(action, "invoke", invoke)
    monkeypatch.setattr(calculator, "controls", lambda _: (updated, {"equalButton": new}))
    calculator.operate(initial, {"equalButton": old}, ("equalButton",))
    assert delivered and delivered[0] is new


def test_cdp_endpoint_uses_recent_loopback_marker(tmp_path: Path) -> None:
    marker = tmp_path / "DevToolsActivePort"
    marker.write_text("12345\n/devtools/browser/" + "a" * 32, encoding="ascii")
    assert endpoint(marker, 0) == "ws://127.0.0.1:12345/devtools/browser/" + "a" * 32
    assert endpoint(marker, marker.stat().st_mtime_ns + 1) is None
    marker.write_text("12345\nws://outside.invalid", encoding="ascii")
    assert endpoint(marker, 0) is None
