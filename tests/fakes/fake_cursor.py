"""tests/fakes/fake_cursor.py — recording stand-in for overlay_client (T1.9).

Tools call `show_intent(ctx, x, y)` → cursor.show()/cursor.move(); the fake
records every call into a shared `events` list so tests can assert the overlay
moved BEFORE the real input driver ran (09 T1.9: "each moves the overlay first").
"""

from __future__ import annotations


class FakeCursor:
    """Implements the OverlayClient surface the tools touch."""

    def __init__(self, events: list | None = None) -> None:
        self.events: list = events if events is not None else []
        self.enabled = True

    def show(self) -> bool:
        self.events.append(("show",))
        return True

    def hide(self) -> bool:
        self.events.append(("hide",))
        return True

    def move(self, x: int, y: int, *, ms: int | None = None) -> bool:
        self.events.append(("move", int(x), int(y)))
        return True

    def click(self, x: int, y: int, button: str = "left") -> bool:
        self.events.append(("click", int(x), int(y), button))
        return True

    def state(self, value: str) -> bool:
        self.events.append(("state", value))
        return True

    def label(self, text: str) -> bool:
        self.events.append(("label", str(text)))
        return True
