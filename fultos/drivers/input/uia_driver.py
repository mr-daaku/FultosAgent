"""drivers/input/uia_driver.py — UI Automation element Invoke (03 §6 item 1).

Preferred driver: resolves the element under the point with pywinauto/UIA and
calls its Invoke pattern — no real mouse movement, works on background
windows. When the element has no Invoke pattern (plain panels, canvases) or
UIA can't resolve the point, it raises `Unsupported` and the chain falls
through to postmsg → sendinput (03 §6 auto order).
"""

from __future__ import annotations

from typing import Any

from fultos.core.logger import get_logger
from fultos.drivers.input.base import Button, InputDriver, Unsupported

log = get_logger("mouse")


def _element_at(x: int, y: int) -> Any | None:
    """UIA element under the physical point; None when UIA can't resolve it."""
    try:
        from pywinauto.uia_element_info import UIAElementInfo

        info = UIAElementInfo.from_point(int(x), int(y))
    except Exception as exc:  # noqa: BLE001 — UIA flakiness must not kill a task
        log.debug(f"UIA resolve failed at ({x},{y}): {type(exc).__name__}: {exc}")
        return None
    return info if info is not None and info.element else None


def _wrapper(info: Any) -> Any:
    from pywinauto.controls.uiawrapper import UIAWrapper

    return UIAWrapper(info)


class UIADriver(InputDriver):
    """Resolves the element at a point and invokes it — cursor never moves."""

    name = "uia"
    background = True  # Invoke works without focus (03 §6)

    def click(self, x: int, y: int, button: Button = "left", clicks: int = 1) -> None:
        if button != "left" or clicks != 1:
            raise Unsupported("uia: only a single left Invoke")
        info = _element_at(x, y)
        if info is None:
            raise Unsupported("uia: no element at point")
        try:
            _wrapper(info).invoke()  # raises NoPatternError without Invoke
        except Exception as exc:  # noqa: BLE001 — fall through the chain
            raise Unsupported(
                f"uia: {info.class_name or 'element'} cannot invoke ({exc})"
            ) from exc
        log.debug(f"invoked {info.class_name!r} at ({x},{y})")


TOOL = UIADriver()
