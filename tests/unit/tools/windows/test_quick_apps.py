import pytest

from fultos.drivers.windows import notepad_editor
from fultos.tools.base import ToolContext
from fultos.tools.windows import notepad_write, open_settings


async def test_native_write_reports_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notepad_editor, "write", lambda text, mode, pause: (42, "Notepad"))
    args = notepad_write.NotepadWriteParams(text="hello")
    report = await notepad_write.TOOL.run(args, ToolContext())
    assert report.ok and report.data["text_verified"]


def test_notepad_uses_value_pattern_and_verifies_editor(monkeypatch: pytest.MonkeyPatch) -> None:
    value = ""

    def editor(_hwnd: int, *, set_text: str | None = None, focus: bool = False) -> str:
        nonlocal value
        assert not focus
        if set_text is not None:
            assert not value
            value = set_text
        return value

    def no_keys(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("The writable editor should not need physical keys")

    monkeypatch.setattr(notepad_editor, "_editor", editor)
    monkeypatch.setattr(notepad_editor.start_menu, "open_windows", lambda _: [(42, "Notepad")])
    monkeypatch.setattr(notepad_editor.win_api, "foreground_window", lambda: 42)
    monkeypatch.setattr(notepad_editor.selector, "perform", no_keys)
    assert notepad_editor.write("hello", "auto", False) == (42, "Notepad")
    assert value == "hello"


async def test_settings_fails_if_heading_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(open_settings, "_open", lambda: None)
    report = await open_settings.TOOL.run(open_settings.SettingsParams(), ToolContext())
    assert not report.ok and "Installed apps" in report.error
