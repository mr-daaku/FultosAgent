"""T1.8 — cursor/overlay_process.py imports cleanly (Qt present, API intact).

The window itself is exercised live via `python scripts/dev_tool.py cursor …`
(09 T1.8 check); unit tests stay Qt-free through the fake overlay. This guard
catches broken PySide6/QSvgRenderer imports and the click-through constants
from 02 §2 without creating a QApplication.
"""

from __future__ import annotations

from fultos.cursor import overlay_process as op


def test_module_imports_and_declares_the_click_through_style() -> None:
    assert op.WS_EX & 0x80000  # WS_EX_LAYERED
    assert op.WS_EX & 0x20  # WS_EX_TRANSPARENT (click-through)
    assert op.WS_EX & 0x800000  # WS_EX_NOACTIVATE
    assert op.WS_EX & 0x80  # WS_EX_TOOLWINDOW (no taskbar entry)
    assert op.GWL_EXSTYLE == -20


def test_main_reports_bad_config_without_starting_qt(capsys) -> None:
    rc = op.main(["--config", "{not json"])
    out = capsys.readouterr().out
    assert rc == 2 and '"evt": "error"' in out
