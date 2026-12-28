"""Tema aplicației: luminoasă / întunecată / după Windows.

Toate culorile din interfață se iau de aici (theme.c("warn_bg") etc.),
ca să aibă contrast bun în ambele moduri. Nu pune culori fixe în pagini.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPalette, QPen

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


def _draw(name: str, color: str, points: list[tuple[float, float]]) -> str:
    """Un semn mic (săgeată / bifă) ca imagine: stilurile Qt nu-l pot desena singure."""
    path = Path(tempfile.gettempdir()) / f"solarevidenta_{name}_{color.lstrip('#')}.png"
    if not path.exists():
        img = QImage(24, 24, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(color), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(x, y) for x, y in points])
        p.end()
        img.save(str(path))
    return path.as_posix()


def _stylesheet(t: dict) -> str:
    arrow = _draw("jos", t["muted"], [(6, 9), (12, 15), (18, 9)])
    tick = _draw("bifa", t["accent_text"], [(5, 12.5), (10, 17), (19, 7)])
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
    QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled {{ color: {t['muted']}; background: {t['window']}; }}
    QComboBox::drop-down, QDateEdit::drop-down {{
        subcontrol-origin: padding; subcontrol-position: center right; width: 22px; border: none;
    }}
    QComboBox::down-arrow, QDateEdit::down-arrow {{ image: url("{arrow}"); width: 12px; height: 12px; }}
    QComboBox QAbstractItemView {{
        border: 1px solid {t['border']}; background: {t['card']}; color: {t['text']}; outline: none;
        selection-background-color: {t['selected_row']}; selection-color: {t['text']};
    }}
    QCheckBox::indicator {{
        width: 15px; height: 15px; border: 1px solid {t['muted']}; border-radius: 4px; background: {t['base']};
    }}
    QCheckBox::indicator:hover {{ border-color: {t['accent']}; }}
    QCheckBox::indicator:checked {{
        background: {t['accent']}; border-color: {t['accent']}; image: url("{tick}");
    }}
    QProgressBar {{
        border: 1px solid {t['border']}; border-radius: 6px; background: {t['card']}; color: {t['text']};
        text-align: center;
    }}
    QProgressBar::chunk {{ background: {t['selected_row']}; border-radius: 5px; }}
    QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 0; }}
    QScrollBar::handle {{ background: {t['border']}; border-radius: 4px; margin: 2px; }}
    QScrollBar::handle:vertical {{ min-height: 30px; }}
    QScrollBar::handle:horizontal {{ min-width: 30px; }}
    QScrollBar::handle:hover {{ background: {t['muted']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QSplitter::handle {{ background: transparent; }}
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
    QPushButton:focus {{ border-color: {t['accent']}; }}
    QPushButton[small="true"] {{ padding: 4px 6px; }}
    QPushButton[link="true"] {{
        border: none; background: transparent; padding: 3px 0; text-align: left; color: {t['accent']};
    }}
    QPushButton[link="true"]:hover, QPushButton[link="true"]:focus {{ text-decoration: underline; }}
    QFrame#Nav {{ background: {t['card']}; border: none; border-right: 1px solid {t['border']}; }}
    QLabel#NavGroup {{ color: {t['muted']}; font-size: 11px; font-weight: 600; padding: 12px 12px 4px 12px; }}
    QPushButton#NavItem {{
        border: none; border-radius: 6px; background: transparent; text-align: left; padding: 8px 10px;
        color: {t['text']};
    }}
    QPushButton#NavItem:hover {{ background: {t['header']}; }}
    QPushButton#NavItem:focus {{ background: {t['header']}; }}
    QPushButton#NavItem:checked {{ background: {t['selected_row']}; font-weight: 600; }}
    QPushButton[segment="true"]:checked {{ background: {t['selected_row']}; border-color: {t['accent']}; font-weight: 600; }}
    QPushButton[compact="true"] {{ padding: 4px 4px; }}
    QPushButton[segment="true"]:disabled {{ color: {t['muted']}; background: transparent; }}
    QLabel#PageTitle {{ font-size: 20px; font-weight: 700; }}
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
