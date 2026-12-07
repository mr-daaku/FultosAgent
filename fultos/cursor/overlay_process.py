"""cursor/overlay_process.py — PySide6 visual cursor (02 §2, 03 §4).

Frameless, transparent, always-on-top, click-through window over the whole
virtual desktop (WS_EX_LAYERED|TRANSPARENT|NOACTIVATE|TOOLWINDOW — 02 §2): it
never takes focus and never swallows a click. JSON-line commands arrive on
stdin via a reader thread (05 §4); states are painted by `cursor/painter.py`
per 02 §2. `{"evt":"ready"}` goes out once the window is shown, and stdin EOF
(client died) quits — no orphan overlays (03 §4).
"""

from __future__ import annotations

import ctypes
import json
import os
import queue
import sys
import threading
import time
from ctypes import wintypes

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QApplication, QWidget

from fultos.cursor import animator
from fultos.cursor.cursor_state import STATE_VALUES, decode
from fultos.cursor.painter import load_cursor_pixmap, paint_overlay
from fultos.cursor.status_pill import StatusPill
from fultos.drivers.windows import win_api

Anim = tuple[float, int, QPointF, QPointF, float]

WS_EX = 0x80000 | 0x20 | 0x800000 | 0x80  # layered|transparent|noactivate|toolwindow
GWL_EXSTYLE = -20
user32 = ctypes.windll.user32
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long


def emit(obj: dict) -> None:
    print(json.dumps(obj, ensure_ascii=False), flush=True)


class Overlay(QWidget):
    def __init__(self, cfg: dict, pill: StatusPill | None = None) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setWindowTitle("Fultos cursor")
        self.n = int(cfg.get("size_px", 48))
        self.hs = tuple(cfg.get("hotspot", [24, 14]))
        self.speed = str(cfg.get("speed", "normal"))
        self.pill = pill
        self.label_on = bool(cfg.get("show_label", True))
        self.keep_visible = bool(cfg.get("keep_visible", True))
        self.padding = int(2.3 * self.n) + 8
        self.setFixedSize(self.padding * 2 + 390, self.padding * 2)
        self.at = QPointF(self.padding, self.padding)
        primary = QApplication.primaryScreen()
        home = primary.availableGeometry() if primary else self.geometry()
        self._position_at(QPointF(home.center().x(), home.top() + min(110, home.height() // 3)))
        self.state, self.text = "hidden", "Fultos"
        self.t0 = time.monotonic()
        self.anim: Anim | None = None
        self._click_on_arrival = False
        self.phase = 0
        self.pm = load_cursor_pixmap(str(cfg.get("svg_path", "")), self.n)
        self.q: queue.Queue = queue.Queue()
        self.tick = QTimer(self)
        self.tick.setInterval(16)
        self.tick.timeout.connect(self._frame)
        self.tick.start()
        threading.Thread(target=self._stdin, daemon=True).start()

    def _stdin(self) -> None:
        for line in sys.stdin:
            self.q.put(line)
        self.q.put(None)  # client gone → quit, never leave an orphan overlay

    def _position_at(self, position: QPointF) -> None:
        self.position = position
        self.move(round(position.x()) - self.padding, round(position.y()) - self.padding)

    def _glide(self, target: QPointF, duration: int, *, click: bool = False) -> None:
        self._show()
        now = time.monotonic()
        bow = 0.18 if self.speed == "human" else 0.0
        self.anim = (now, max(animator.FAST_MS, duration), QPointF(self.position), target, bow)
        self.state, self.t0 = "moving", now
        self._click_on_arrival = click

    def _show(self) -> None:
        """Surface the cursor: from hidden it enters the idle fade (02 §2)."""
        if self.state == "hidden":
            self.state, self.t0 = "idle", time.monotonic()
            self.show()
            self.raise_()
            self._click_through()

    def apply(self, cmd: dict) -> None:
        """Apply one protocol command (05 §4) — Qt thread only."""
        name, now = cmd.get("cmd"), time.monotonic()
        if name == "show":
            self._show()
            self.t0 = now  # (re)showing restarts the idle fade
        elif name == "hide":
            self.state, self.anim = "hidden", None
            self.hide()
        elif name == "move":
            target = QPointF(float(cmd.get("x", 0)), float(cmd.get("y", 0)))
            self._glide(target, int(cmd.get("ms", animator.MIN_MS)))
        elif name == "click":
            target = QPointF(float(cmd.get("x", 0)), float(cmd.get("y", 0)))
            if self.anim is not None and target == self.anim[3]:
                self._click_on_arrival = True
            elif target != self.position:
                self._glide(target, animator.MIN_MS, click=True)
            else:
                self._show()
                self.state, self.t0 = "clicking", now
        elif name == "state" and cmd.get("value") in STATE_VALUES:
            self.state, self.t0 = str(cmd["value"]), now
        elif name == "label":
            self.text = str(cmd.get("text", ""))[:64]
        elif name == "status":
            if self.pill is not None:
                self.pill.set_status(cmd)
            return
        elif name == "quit":
            QApplication.quit()
            return
        else:
            emit({"evt": "error", "msg": f"unknown cmd: {name!r}"})
            return
        self.update()

    def _frame(self) -> None:
        """16 ms tick: drain commands, advance the glide, retire the ripple."""
        while True:  # commands first (05 §4)
            try:
                line = self.q.get_nowait()
            except queue.Empty:
                break
            if line is None:
                QApplication.quit()
                return
            cmd = decode(line)
            if cmd is not None:
                self.apply(cmd)
        now, moved = time.monotonic(), False
        if self.anim is not None:
            t0, ms, p0, p1, bow = self.anim
            t = (now - t0) * 1000.0 / ms
            if t >= 1.0:
                self._position_at(p1)
                self.anim = None
                if self._click_on_arrival:
                    self.state, self.t0 = "clicking", now
                    self._click_on_arrival = False
                elif self.state == "moving":
                    self.state, self.t0 = "idle", now
            else:
                point = animator.curve_point(
                    p0.x(), p0.y(), p1.x(), p1.y(), animator.ease(t), bow,
                )
                self._position_at(QPointF(*point))
            moved = True
        if self.state == "clicking" and now - self.t0 >= animator.RIPPLE_MS / 1000:
            self.state, self.t0, moved = "idle", now, True
        if moved:  # glide/ripple repaint every tick; badges at ~10 fps
            self.update()
        elif self.state != "hidden" and self.phase % 6 == 0 and not (
                self.state == "idle" and now - self.t0 > 6.5):
            self.update()
        self.phase += 1

    def _click_through(self) -> None:
        """Add WS_EX_LAYERED|TRANSPARENT|NOACTIVATE|TOOLWINDOW (02 §2)."""
        hwnd = wintypes.HWND(int(self.winId()))
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX)

    def paintEvent(self, _ev) -> None:
        if self.state != "hidden":
            paint_overlay(QPainter(self), self)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        cfg = json.loads(args[args.index("--config") + 1]) if "--config" in args else {}
    except (ValueError, IndexError) as exc:
        emit({"evt": "error", "msg": f"bad --config: {exc}"})
        return 2
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"  # same physical pixels as Win32 input
    win_api.set_dpi_awareness()
    app = QApplication([sys.argv[0]])
    app.setQuitOnLastWindowClosed(False)
    pill = StatusPill() if cfg.get("status_bar") else None
    if pill is not None:
        pill.show()
    win = Overlay(cfg, pill)
    if cfg.get("visible", True):
        win._show()
    emit({"evt": "ready"})
    try:
        return app.exec()
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
