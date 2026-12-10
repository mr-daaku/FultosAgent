"""Read a bounded, bulk-cached UI Automation index for a Windows window."""

from __future__ import annotations

from collections import OrderedDict, deque
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Any, Literal

from fultos.core.logger import get_logger
from fultos.drivers.ui import events
from fultos.drivers.windows import uia_walk, win_api, win_state

log = get_logger("winapi")
Rect = tuple[int, int, int, int]
Pattern = Literal["Invoke", "Toggle", "SelectionItem", "Value", "ExpandCollapse", "Scroll"]
_PATTERNS: tuple[Pattern, ...] = (
    "Invoke", "Toggle", "SelectionItem", "Value", "ExpandCollapse", "Scroll",
)
_PROPS = (
    "Name", "ControlType", "AutomationId", "BoundingRectangle", "IsEnabled",
    "IsOffscreen", "IsPassword", "ToggleToggleState", "SelectionItemIsSelected",
    "ExpandCollapseExpandCollapseState",
)


@dataclass(frozen=True, slots=True)
class Element:
    name: str
    role: str
    automation_id: str
    rect: Rect
    enabled: bool
    offscreen: bool
    password: bool
    patterns: tuple[Pattern, ...]
    path: tuple[int, ...]
    state: tuple[int | bool | None, ...] = ()

    @property
    def center(self) -> tuple[int, int]:
        left, top, right, bottom = self.rect
        return (left + right) // 2, (top + bottom) // 2

    @property
    def actionable(self) -> bool:
        return self.enabled and not self.offscreen and bool(self.patterns or self.role in {
            "Button", "MenuItem", "CheckBox", "RadioButton", "Hyperlink", "TabItem",
        })


@dataclass(frozen=True, slots=True)
class Snapshot:
    hwnd: int
    pid: int
    title: str
    elements: tuple[Element, ...]


_CACHE: OrderedDict[int, tuple[int, float, Snapshot]] = OrderedDict()
_LOCK = Lock()


def _root(hwnd: int, *, subtree: bool) -> tuple[Any, Any, Any]:
    from pywinauto.uia_defines import IUIA

    uia = IUIA()
    ids, api = uia.ui_automation_client, uia.iuia
    req = api.CreateCacheRequest()
    req.TreeScope = ids.TreeScope_Subtree if subtree else ids.TreeScope_Element
    req.TreeFilter = api.ControlViewCondition
    for name in (*_PROPS, *(f"Is{item}PatternAvailable" for item in _PATTERNS)):
        req.AddProperty(getattr(ids, f"UIA_{name}PropertyId"))
    return uia, ids, api.ElementFromHandleBuildCache(hwnd, req)


def _read(node: Any, path: tuple[int, ...], uia: Any, ids: Any) -> Element:
    def prop(name: str) -> Any:
        return node.GetCachedPropertyValueEx(getattr(ids, f"UIA_{name}PropertyId"), False)

    rect = node.CachedBoundingRectangle
    states = tuple(prop(name) for name in _PROPS[-3:])
    return Element(
        str(node.CachedName or "")[:220], uia.known_control_types.get(node.CachedControlType, ""),
        str(node.CachedAutomationId or "")[:220],
        (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)),
        bool(node.CachedIsEnabled), bool(node.CachedIsOffscreen), bool(node.CachedIsPassword),
        tuple(item for item in _PATTERNS if prop(f"Is{item}PatternAvailable") is True), path,
        tuple(value if isinstance(value, (int, bool)) else None for value in states),
    )


def _walk(root: Any, uia: Any, ids: Any, limit: int = 500) -> list[Element]:
    frontier: deque[tuple[Any, tuple[int, ...]]] = deque([(root, ())])
    items = []
    while frontier and len(items) < limit:
        node, path = frontier.popleft()
        items.append(_read(node, path, uia, ids))
        if len(path) < 15 and (children := node.GetCachedChildren()):
            remaining = max(0, limit - len(items) - len(frontier))
            frontier.extend((children.GetElement(i), (*path, i))
                            for i in range(min(children.Length, remaining)))
    return items


def snapshot(hwnd: int, *, fresh: bool = False) -> Snapshot:
    pid = win_state.window_pid(hwnd)
    if not pid or not win_api.is_visible(hwnd):
        raise OSError("The specified window is no longer visible.")
    generation = events.source.generation
    now = monotonic()
    with _LOCK:
        stored = _CACHE.get(hwnd)
        if (not fresh and stored and stored[0] == generation and now - stored[1] < .7
                and stored[2].pid == pid):
            return stored[2]
    with uia_walk.automation_thread():
        uia, ids, root = _root(hwnd, subtree=True)
        found = Snapshot(hwnd, pid, win_api.window_title(hwnd), tuple(_walk(root, uia, ids)))
    with _LOCK:
        _CACHE[hwnd] = (generation, monotonic(), found)
        _CACHE.move_to_end(hwnd)
        if len(_CACHE) > 16:
            _CACHE.popitem(last=False)
    log.debug(f"UIA bulk index hwnd={hwnd} rows={len(found.elements)} "
              f"elapsed_ms={(monotonic()-now)*1000:.1f}")
    return found


def reacquire(hwnd: int, target: Element) -> Any | None:
    """Resolve the actual COM node from a fresh control-view path on this thread."""
    uia, _, node = _root(hwnd, subtree=True)
    for offset in target.path:
        children = node.GetCachedChildren()
        if not children or offset >= children.Length:
            return None
        node = children.GetElement(offset)
    role = uia.known_control_types.get(node.CurrentControlType, "")
    if (node.CurrentName or "", node.CurrentAutomationId or "", role) != (
        target.name, target.automation_id, target.role,
    ) or node.CurrentIsPassword or not node.CurrentIsEnabled or node.CurrentIsOffscreen:
        return None
    return node
