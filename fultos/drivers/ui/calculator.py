"""Operate the Standard Windows Calculator using stable UI Automation IDs."""

from __future__ import annotations

import operator
import re
from decimal import Decimal
from threading import Event

from fultos.drivers.ui import action, index

_OPERATIONS = {
    "+": ("plusButton", operator.add), "-": ("minusButton", operator.sub),
    "*": ("multiplyButton", operator.mul), "/": ("divideButton", operator.truediv),
}
_NUMBER = re.compile(r"-?[0-9][0-9,]*(?:\.[0-9]+)?")


def expected(left: int, symbol: str, right: int) -> Decimal:
    return _OPERATIONS[symbol][1](Decimal(left), Decimal(right))


def buttons(left: int, symbol: str, right: int) -> tuple[str, ...]:
    return (
        "clearButton", *(f"num{digit}Button" for digit in str(left)), _OPERATIONS[symbol][0],
        *(f"num{digit}Button" for digit in str(right)), "equalButton",
    )


def controls(hwnd: int) -> tuple[index.Snapshot, dict[str, index.Element]]:
    snapshot = index.snapshot(hwnd, fresh=True)
    return snapshot, {row.automation_id: row for row in snapshot.elements if row.actionable}


def operate(
    snapshot: index.Snapshot, buttons: dict[str, index.Element], sequence: tuple[str, ...],
    interrupt: Event | None = None,
) -> None:
    if any(key not in buttons for key in sequence):
        raise RuntimeError("Open the Calculator in Standard mode.")
    for key in sequence:
        if interrupt and interrupt.is_set():
            raise RuntimeError("Calculator task stopped.")
        try:
            delivered = action.invoke(snapshot.hwnd, snapshot.pid, buttons[key])
        except action.ControlChanged:
            updated, buttons = controls(snapshot.hwnd)
            if updated.pid != snapshot.pid or key not in buttons:
                raise
            if interrupt and interrupt.is_set():
                raise RuntimeError("Calculator task stopped.") from None
            delivered = action.invoke(updated.hwnd, updated.pid, buttons[key])
        if not delivered:
            raise RuntimeError("Calculator did not expose a required input control.")


def displayed(hwnd: int, value: Decimal) -> str | None:
    for row in index.snapshot(hwnd, fresh=True).elements:
        if row.automation_id == "CalculatorResults" and (number := _NUMBER.search(row.name)):
            shown = number[0].replace(",", "")
            if abs(Decimal(shown) - value) <= Decimal("0.00000000001"):
                return shown
    return None
