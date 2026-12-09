"""Send an address to Edge only while the intended tab and omnibox own focus."""

from __future__ import annotations

from collections.abc import Callable
from time import sleep

from fultos.drivers.input import selector
from fultos.drivers.windows import uia_walk


def enter_url(url: str, mode: str, require_target: Callable[[], None]) -> None:
    require_target()
    selector.perform("hotkey", mode=mode, args=("ctrl", "l"))
    for _ in range(8):
        if _omnibox_focused():
            break
        sleep(0.05)
    else:
        raise OSError("Edge did not focus its address bar.")
    require_target()
    selector.perform("type_text", mode=mode, args=(url,))
    require_target()
    if not _omnibox_focused():
        raise OSError("Edge lost address-bar focus during navigation.")
    selector.perform("press_key", mode=mode, args=("enter",))


def _omnibox_focused() -> bool:
    from pywinauto.uia_defines import IUIA

    with uia_walk.automation_thread():
        element = IUIA().iuia.GetFocusedElement()
        return bool(element and element.CurrentClassName == "OmniboxViewViews")
