"""Tema aplicației: luminoasă / întunecată / după Windows.

Toate culorile din interfață se iau de aici (theme.c("warn_bg") etc.),
ca să aibă contrast bun în ambele moduri. Nu pune culori fixe în tab-uri.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette

LIGHT = {
    "window": "#F4F5F7", "base": "#FFFFFF", "alt": "#F6F8FA", "card": "#FFFFFF",
    "text": "#1F2328", "muted": "#656D76", "border": "#D8DEE4", "header": "#EEF1F4",
    "accent": "#2F6FEB", "accent_text": "#FFFFFF",
    "warn_bg": "#FFEBE9", "warn_fg": "#A40E26", "ok_fg": "#1A7F37",
    "manual_bg": "#FFF4CC", "selected_row": "#DDF4FF", "diff_bg": "#FFE7C2", "night_bg": "#D9E0F2",
    "produced": "#E8A400", "consumed": "#CF222E", "injected": "#2DA44E",
}
DARK = {
    "window": "#1B1D21", "base": "#23262B", "alt": "#292D33", "card": "#262A30",
    "text": "#E6E8EB", "muted": "#9BA3AE", "border": "#3A3F47", "header": "#2E3238",
    "accent": "#4C8DFF", "accent_text": "#FFFFFF",
    "warn_bg": "#43262A", "warn_fg": "#FFB3B8", "ok_fg": "#6FDD8B",
    "manual_bg": "#4A4020", "selected_row": "#1F3A5F", "diff_bg": "#5A3D12", "night_bg": "#2C3557",
    "produced": "#F5B400", "consumed": "#FF7B72", "injected": "#4CC06C",
}

_current = dict(LIGHT)
_mode = "auto"


def c(name: str) -> str:
    return _current[name]


def qc(name: str) -> QColor:
    return QColor(_current[name])


def is_dark() -> bool:
    return _current is DARK or _current == DARK


def system_is_dark() -> bool:
    try:
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:  # Qt < 6.5
        return False


def mode() -> str:
    return _mode


def apply(app, mode_: str = "auto") -> None:
    """mode_: 'auto' | 'light' | 'dark'"""
    global _current, _mode
    _mode = mode_
    dark = system_is_dark() if mode_ == "auto" else mode_ == "dark"
    _current = DARK if dark else LIGHT
    t = _current

    p = QPalette()
    roles = {
        QPalette.Window: t["window"], QPalette.WindowText: t["text"],
        QPalette.Base: t["base"], QPalette.AlternateBase: t["alt"],
        QPalette.Text: t["text"], QPalette.Button: t["card"], QPalette.ButtonText: t["text"],
        QPalette.ToolTipBase: t["card"], QPalette.ToolTipText: t["text"],
        QPalette.Highlight: t["accent"], QPalette.HighlightedText: t["accent_text"],
        QPalette.PlaceholderText: t["muted"], QPalette.Link: t["accent"],
        QPalette.BrightText: t["warn_fg"], QPalette.Mid: t["border"], QPalette.Dark: t["border"],
    }
    for role, color in roles.items():
        p.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, QColor(t["muted"]))
    app.setPalette(p)
    app.setStyleSheet(_stylesheet(t))


def _stylesheet(t: dict) -> str:
    return f"""
    QGroupBox {{
        border: 1px solid {t['border']}; border-radius: 8px; margin-top: 0px;
        padding: 30px 10px 10px 10px; background: {t['card']};
    }}
    QGroupBox::title {{
        subcontrol-origin: padding; subcontrol-position: top left;
        left: 14px; top: 9px; padding: 0; color: {t['muted']}; font-weight: 600;
    }}
    QTableWidget, QListWidget {{
        border: 1px solid {t['border']}; border-radius: 6px; gridline-color: {t['border']};
        selection-background-color: {t['selected_row']}; selection-color: {t['text']};
    }}
    QHeaderView::section {{
        background: {t['header']}; color: {t['text']}; border: none;
        border-right: 1px solid {t['border']}; border-bottom: 1px solid {t['border']};
        padding: 6px 6px; font-weight: 600;
    }}
    QListWidget::item {{ padding: 5px 6px; }}
    QListWidget::item:selected {{ background: {t['accent']}; color: {t['accent_text']}; border-radius: 4px; }}
    QLineEdit, QComboBox, QDateEdit, QSpinBox {{
        border: 1px solid {t['border']}; border-radius: 5px; padding: 4px 6px;
        background: {t['base']}; color: {t['text']};
    }}
    QLineEdit:focus, QComboBox:focus, QDateEdit:focus {{ border: 1px solid {t['accent']}; }}
    QLineEdit[invalid="true"] {{ border: 1px solid {t['warn_fg']}; background: {t['warn_bg']}; }}
    QPushButton {{
        border: 1px solid {t['border']}; border-radius: 6px; padding: 6px 14px;
        background: {t['card']}; color: {t['text']};
    }}
    QPushButton:hover {{ border-color: {t['accent']}; }}
    QPushButton[primary="true"] {{
        background: {t['accent']}; color: {t['accent_text']}; border: 1px solid {t['accent']};
        font-weight: 600;
    }}
    QTabWidget::pane {{ border: none; }}
    QTabBar::tab {{
        padding: 8px 16px; margin-right: 2px; border: none; color: {t['muted']};
        border-bottom: 2px solid transparent;
    }}
    QTabBar::tab:selected {{ color: {t['text']}; border-bottom: 2px solid {t['accent']}; font-weight: 600; }}
    QFrame#Card {{
        background: {t['card']}; border: 1px solid {t['border']}; border-radius: 8px;
    }}
    QLabel#CardTitle {{ color: {t['muted']}; font-size: 12px; }}
    QLabel#CardValue {{ color: {t['text']}; font-size: 19px; font-weight: 700; }}
    QLabel#CardSub {{ color: {t['muted']}; font-size: 11px; }}
    QLabel#Muted {{ color: {t['muted']}; }}
    QLabel#Total {{ font-size: 15px; font-weight: 600; }}
    QToolTip {{ background: {t['card']}; color: {t['text']}; border: 1px solid {t['border']}; padding: 6px; }}
    """
