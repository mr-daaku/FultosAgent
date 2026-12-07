"""drivers/windows/uia_walk.py — UIA element tree for ui_tree/ui_click (03 §6).

Thin pywinauto wrapper: BFS the automation tree under a window (depth- and
row-limited so a huge app never floods the LLM) and find one element by
automation id or name. UIA failures raise — the tool turns that into a
ToolResult error, never a crash (03 §10).
"""

from __future__ import annotations

from typing import Any

from fultos.core.logger import get_logger

log = get_logger("winapi")


def _row(info: Any, depth: int) -> dict[str, Any]:
    rect = info.rectangle
    return {
        "depth": depth,
        "name": info.name or "",
        "automation_id": info.automation_id or "",
        "control_type": info.control_type or "",
        "class_name": info.class_name or "",
        "rect": [int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)],
        "enabled": bool(info.enabled),
    }


def _root(hwnd: int) -> Any:
    from pywinauto.uia_element_info import UIAElementInfo

    return UIAElementInfo(int(hwnd))


def walk(hwnd: int, *, depth: int = 3, limit: int = 100) -> list[dict[str, Any]]:
    """BFS rows under `hwnd` (children of the window are depth 1)."""
    try:
        root = _root(hwnd)
        rows: list[dict[str, Any]] = []
        frontier: list[tuple[Any, int]] = [(root, 0)]
        while frontier and len(rows) < limit:
            info, level = frontier.pop(0)
            for child in info.children():
                if len(rows) >= limit:
                    break
                if child.element is None:
                    continue
                rows.append(_row(child, level + 1))
                if level + 1 < depth:
                    frontier.append((child, level + 1))
        return rows
    except Exception as exc:  # noqa: BLE001 — UIA flakiness must not crash a task
        raise RuntimeError(f"UIA walk failed: {type(exc).__name__}: {exc}") from exc


def find(
    hwnd: int,
    *,
    automation_id: str | None = None,
    name: str | None = None,
    depth: int = 6,
    limit: int = 2000,
) -> Any | None:
    """First element matching the automation id (preferred) or exact name."""
    try:
        root = _root(hwnd)
        frontier: list[tuple[Any, int]] = [(root, 0)]
        seen = 0
        while frontier and seen < limit:
            info, level = frontier.pop(0)
            for child in info.children():
                seen += 1
                if child.element is None:
                    continue
                if automation_id and (child.automation_id or "") == automation_id:
                    return child
                if name and (child.name or "").strip().lower() == name.strip().lower():
                    return child
                if level + 1 < depth:
                    frontier.append((child, level + 1))
        return None
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"UIA find failed: {type(exc).__name__}: {exc}") from exc


def center(info: Any) -> tuple[int, int]:
    """Center point of an element's screen rect (physical px)."""
    rect = info.rectangle
    return (int(rect.left + rect.right) // 2, int(rect.top + rect.bottom) // 2)
