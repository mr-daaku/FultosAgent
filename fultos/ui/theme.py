"""Fultos desktop colors, gradients and local typography."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase

BG_DEEP = "#240A12"
SURFACE = "#4A1020"
PRIMARY_DEEP = "#7A1F3D"
PRIMARY = "#A83D5A"
ACCENT_LIGHT = "#D98A9B"
NEUTRAL = "#4A3A40"
TEXT = "#FBEFF3"
TEXT_MUTED = "#C9A9B3"
BORDER = "rgba(217, 138, 155, 71)"
DANGER_GLOW = "#FF6B8A"
OK = "#7BE0A8"
WARN = "#F5C774"
ERROR = DANGER_GLOW


def font() -> QFont:
    family = "Inter" if "Inter" in QFontDatabase.families() else "Segoe UI"
    result = QFont(family)
    result.setPixelSize(13)
    return result


def tint(value: str, alpha: int) -> QColor:
    result = QColor(value)
    result.setAlpha(alpha)
    return result


def gradient(top: str, bottom: str) -> str:
    return f"qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {top},stop:1 {bottom})"


def button(*, stop: bool = False) -> str:
    top, bottom = (PRIMARY, PRIMARY_DEEP) if stop else (PRIMARY_DEEP, SURFACE)
    return (
        f"QToolButton {{color: {TEXT}; background: {gradient(top, bottom)};"
        f"border: 1px solid {BORDER}; border-radius: 18px; padding: 0 9px; font-weight: 600;}}"
        f"QToolButton:hover {{ border-color: {ACCENT_LIGHT}; }}"
        f"QToolButton:pressed {{ background: {bottom}; padding-top: 2px; }}"
        f"QToolButton:disabled {{color: {TEXT_MUTED}; background: {NEUTRAL};}}"
    )


SETTINGS = f"""
QDialog#fultos-settings {{ background: {BG_DEEP}; color: {TEXT}; }}
QWidget {{ color: {TEXT}; }}
QLabel[muted="true"] {{ color: {TEXT_MUTED}; }}
QFrame#sidebar {{ background: {SURFACE}; border-radius: 14px; }}
QFrame#settings-card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 13px; }}
QPushButton {{ background: {gradient(PRIMARY_DEEP, SURFACE)}; border: 1px solid {BORDER};
              border-radius: 9px; min-height: 34px; padding: 0 11px; color: {TEXT}; }}
QPushButton:hover {{ border-color: {ACCENT_LIGHT}; }}
QPushButton:disabled {{ color: {TEXT_MUTED}; background: {NEUTRAL}; }}
QPushButton[nav="true"] {{ text-align: left; background: transparent; border-color: transparent; }}
QPushButton[nav="true"]:checked {{ background: {PRIMARY_DEEP}; border-color: {BORDER}; }}
QPushButton[pairing-action="true"] {{ min-height: 42px; }}
QPushButton[pairing-action="true"]:enabled {{ background: {gradient(PRIMARY, PRIMARY_DEEP)};
                                            font-weight: 700; }}
QLineEdit, QComboBox, QSpinBox {{ background: {BG_DEEP}; border: 1px solid {BORDER};
                                  border-radius: 8px; min-height: 34px; padding: 0 8px; }}
QLineEdit {{ placeholder-text-color: {TEXT_MUTED}; }}
QComboBox QAbstractItemView, QMenu {{ background: {BG_DEEP}; color: {TEXT};
                                     selection-background-color: {PRIMARY_DEEP}; }}
QCheckBox {{ min-height: 36px; spacing: 8px; }}
QCheckBox::indicator {{ width: 19px; height: 19px; background: {BG_DEEP};
                        border: 1px solid {ACCENT_LIGHT}; border-radius: 6px; }}
QCheckBox::indicator:checked {{ background: {PRIMARY}; border: 4px solid {ACCENT_LIGHT}; }}
QProgressBar {{ background: {BG_DEEP}; border: 1px solid {BORDER}; border-radius: 5px; }}
QProgressBar::chunk {{ background: {ACCENT_LIGHT}; border-radius: 4px; }}
QLabel#pairing-key {{ color: {TEXT}; font-size: 17px; font-weight: 700; }}
QScrollArea {{ background: transparent; border: none; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 9px; margin-top: 14px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; padding: 0 4px; }}
"""
