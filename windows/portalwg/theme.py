"""Тёмная тема Portal WG для Windows (порт Theme.swift): палитра, градиенты, шрифты, QSS."""

from __future__ import annotations

from typing import Dict, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QLinearGradient,
    QPainter,
    QPalette,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QWidget

# --------------------------------------------------------------------- Палитра

BACKGROUND = "#060913"
BACKGROUND_ELEVATED = "#0B1120"
CARD = "#111A2E"
CARD_ELEVATED = "#18233C"
FIELD = "#0A101D"

ACCENT = "#4F8CFF"
ACCENT_SECONDARY = "#9B6BFF"
CYAN = "#38D6F5"
SUCCESS = "#2EE6A8"
WARNING = "#FFB224"
DANGER = "#FF5D73"

TEXT_PRIMARY = "#F5F8FF"
TEXT_SECONDARY = "#A4B1CE"
TEXT_TERTIARY = "#6C7997"

# Цвета текста ошибок (как в SwiftUI-карточках).
ERROR_TITLE = "#FFD0D7"
ERROR_BODY = "#FFC2CC"
LOG_TEXT = "#C9D4EC"

# Градиенты (start → end, сверху-слева → снизу-справа).
GRADIENT_ACCENT: Tuple[str, str] = ("#3D7BFF", "#8E5BFF")
GRADIENT_DANGER: Tuple[str, str] = ("#FF6B7F", "#E0335A")
GRADIENT_SUCCESS: Tuple[str, str] = ("#1FCB96", "#2E9BFF")
GRADIENT_WARNING: Tuple[str, str] = ("#FFB224", "#FF7A45")
GRADIENT_IDLE: Tuple[str, str] = ("#27324F", "#1A2238")

# Иконки Segoe MDL2 Assets.
ICON_POWER = "\uE7E8"
ICON_DOWNLOAD = "\uE896"
ICON_UPLOAD = "\uE898"
ICON_REFRESH = "\uE72C"
ICON_CLOCK = "\uE823"
ICON_ADD = "\uE710"
ICON_CLOSE = "\uE711"
ICON_DELETE = "\uE74D"
ICON_EDIT = "\uE70F"
ICON_SHARE = "\uE72D"
ICON_COPY = "\uE8C8"
ICON_PASTE = "\uE77F"
ICON_CHECK = "\uE73E"
ICON_CHECK_CIRCLE = "\uE930"
ICON_WARNING = "\uE7BA"
ICON_ERROR = "\uE783"
ICON_INFO = "\uE946"
ICON_GLOBE = "\uE774"
ICON_NETWORK = "\uE968"
ICON_LINK = "\uE71B"
ICON_SHIELD = "\uEA18"
ICON_LOCK = "\uE72E"
ICON_BOLT = "\uE945"
ICON_QR = "\uED14"
ICON_DIAGNOSTICS = "\uE9D9"
ICON_PERSON = "\uE77B"
ICON_SAVE = "\uE74E"
ICON_FOLDER = "\uE8B7"
ICON_TAG = "\uE8EC"
ICON_SETTINGS = "\uE713"
ICON_PLAY = "\uE768"
ICON_STOP = "\uE71A"
ICON_CHEVRON_DOWN = "\uE70D"
ICON_CHEVRON_UP = "\uE70E"
ICON_CIRCLE_RING = "\uE739"
ICON_SERVER = "\uE964"
ICON_SHIELD_LOCK = "\uE72E"
ICON_CAMERA = "\uE722"
ICON_IMAGE = "\uEB9F"
ICON_CLIPBOARD = "\uE77F"
ICON_DOCUMENT = "\uE7C3"

ICON_FONT_FAMILY = "Segoe MDL2 Assets"


def _icon_font_family() -> str:
    families = set(QFontDatabase.families())
    if ICON_FONT_FAMILY in families:
        return ICON_FONT_FAMILY
    for fallback in ("Segoe Fluent Icons", "Segoe UI Symbol"):
        if fallback in families:
            return fallback
    return ICON_FONT_FAMILY


def qcolor(hex_color: str, alpha: float = 1.0) -> QColor:
    color = QColor(hex_color)
    color.setAlphaF(max(0.0, min(1.0, alpha)))
    return color


def white(alpha: float) -> QColor:
    return QColor(255, 255, 255, int(round(max(0.0, min(1.0, alpha)) * 255)))


def black(alpha: float) -> QColor:
    return QColor(0, 0, 0, int(round(max(0.0, min(1.0, alpha)) * 255)))


STROKE = white(0.08)
STROKE_STRONG = white(0.16)
DIVIDER = white(0.06)


def linear_gradient(
    rect: QRectF, colors: Tuple[str, str], start: Tuple[float, float] = (0.0, 0.0), end: Tuple[float, float] = (1.0, 1.0), alpha: float = 1.0
) -> QLinearGradient:
    gradient = QLinearGradient(
        QPointF(rect.left() + rect.width() * start[0], rect.top() + rect.height() * start[1]),
        QPointF(rect.left() + rect.width() * end[0], rect.top() + rect.height() * end[1]),
    )
    gradient.setColorAt(0.0, qcolor(colors[0], alpha))
    gradient.setColorAt(1.0, qcolor(colors[1], alpha))
    return gradient


def make_font(size: float, weight: int = 400, mono: bool = False) -> QFont:
    if mono:
        font = QFont("Cascadia Mono")
        font.setStyleHint(QFont.StyleHint.Monospace)
        if not QFontDatabase.families() or "Cascadia Mono" not in QFontDatabase.families():
            font = QFont("Consolas")
            font.setStyleHint(QFont.StyleHint.Monospace)
    else:
        font = QFont("Segoe UI")
    font.setPixelSize(max(1, int(round(size))))
    font.setWeight(QFont.Weight(weight))
    return font


def icon_font(size: float) -> QFont:
    font = QFont(_icon_font_family())
    font.setPixelSize(max(1, int(round(size))))
    font.setWeight(QFont.Weight.Normal)
    return font


# ------------------------------------------------------------------ Статусы VPN

_STATUS_INFO: Dict[str, Dict[str, object]] = {
    "connected": {
        "title": "Подключено",
        "color": SUCCESS,
        "gradient": GRADIENT_SUCCESS,
        "icon": ICON_SHIELD,
    },
    "connecting": {
        "title": "Подключение…",
        "color": WARNING,
        "gradient": GRADIENT_WARNING,
        "icon": ICON_REFRESH,
    },
    "reasserting": {
        "title": "Переподключение…",
        "color": WARNING,
        "gradient": GRADIENT_WARNING,
        "icon": ICON_REFRESH,
    },
    "disconnecting": {
        "title": "Отключение…",
        "color": CYAN,
        "gradient": GRADIENT_ACCENT,
        "icon": ICON_CLOSE,
    },
    "disconnected": {
        "title": "Отключено",
        "color": TEXT_TERTIARY,
        "gradient": GRADIENT_IDLE,
        "icon": ICON_SHIELD,
    },
    "invalid": {
        "title": "Отключено",
        "color": TEXT_TERTIARY,
        "gradient": GRADIENT_IDLE,
        "icon": ICON_SHIELD,
    },
}


def status_info(status: str) -> Dict[str, object]:
    return _STATUS_INFO.get(status, _STATUS_INFO["disconnected"])


def status_title(status: str) -> str:
    return str(status_info(status)["title"])


def status_color(status: str) -> QColor:
    return qcolor(str(status_info(status)["color"]))


def status_gradient(status: str) -> Tuple[str, str]:
    return status_info(status)["gradient"]  # type: ignore[return-value]


# ------------------------------------------------------------------------ Фон


class RootWidget(QWidget):
    """Корневой виджет с фоном PortalBackground: тёмная база и два цветных пятна."""

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect()
        painter.fillRect(rect, qcolor(BACKGROUND))

        width = float(rect.width())
        height = float(rect.height())

        # Пятно 1: акцент, центр смещён влево-вверх (600×600, смещение -150, -360).
        self._radial_spot(
            painter,
            QPointF(width / 2.0 - 150.0, height / 2.0 - 360.0),
            300.0,
            qcolor(ACCENT, 0.34),
        )
        # Пятно 2: вторичный акцент, центр смещён вправо-вниз (560×560, +180, +300).
        self._radial_spot(
            painter,
            QPointF(width / 2.0 + 180.0, height / 2.0 + 300.0),
            290.0,
            qcolor(ACCENT_SECONDARY, 0.26),
        )

        # Затемнение к низу: transparent → background 0.55.
        fade = QLinearGradient(QPointF(0.0, 0.0), QPointF(0.0, height))
        fade.setColorAt(0.0, QColor(6, 9, 19, 0))
        fade.setColorAt(1.0, qcolor(BACKGROUND, 0.55))
        painter.fillRect(rect, fade)
        painter.end()

    @staticmethod
    def _radial_spot(painter: QPainter, center: QPointF, radius: float, color: QColor) -> None:
        gradient = QRadialGradient(center, radius)
        gradient.setColorAt(0.0, color)
        end_color = QColor(color)
        end_color.setAlpha(0)
        gradient.setColorAt(1.0, end_color)
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        # Круг радиуса radius, залитый радиальным градиентом до radius (как Circle().fill(RadialGradient(...))).
        painter.drawEllipse(center, radius, radius)
        painter.restore()


# ------------------------------------------------------------------ QSS/палитра

GLOBAL_QSS = f"""
QToolTip {{
    background-color: {CARD_ELEVATED};
    color: {TEXT_PRIMARY};
    border: 1px solid rgba(255, 255, 255, 0.16);
    padding: 6px 9px;
    border-radius: 6px;
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px 0 2px 0;
}}
QScrollBar::handle:vertical {{
    background: rgba(255, 255, 255, 0.14);
    border-radius: 4px;
    min-height: 32px;
}}
QScrollBar::handle:vertical:hover {{
    background: rgba(255, 255, 255, 0.26);
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
    background: transparent;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
}}
QScrollBar::handle:horizontal {{
    background: rgba(255, 255, 255, 0.14);
    border-radius: 4px;
    min-width: 32px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
    background: transparent;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
}}
QLineEdit, QPlainTextEdit, QTextEdit {{
    background-color: {FIELD};
    color: {TEXT_PRIMARY};
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 12px;
    padding: 8px 10px;
    selection-background-color: #3D7BFF;
    selection-color: #FFFFFF;
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border: 1px solid rgba(79, 140, 255, 0.75);
}}
QLineEdit:disabled, QPlainTextEdit:disabled, QTextEdit:disabled {{
    color: {TEXT_TERTIARY};
}}
QMenu {{
    background-color: #141E33;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 10px;
    padding: 6px;
}}
QMenu::item {{
    padding: 8px 16px 8px 12px;
    border-radius: 8px;
    color: {TEXT_PRIMARY};
}}
QMenu::item:selected {{
    background: rgba(79, 140, 255, 0.22);
}}
QMenu::item:disabled {{
    color: {TEXT_TERTIARY};
}}
QMenu::separator {{
    height: 1px;
    background: rgba(255, 255, 255, 0.08);
    margin: 5px 8px;
}}
QMessageBox {{
    background-color: {CARD};
}}
QMessageBox QLabel {{
    color: {TEXT_PRIMARY};
}}
"""


def build_palette() -> QPalette:
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, qcolor(BACKGROUND))
    palette.setColor(QPalette.ColorRole.WindowText, qcolor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Base, qcolor(FIELD))
    palette.setColor(QPalette.ColorRole.AlternateBase, qcolor(CARD))
    palette.setColor(QPalette.ColorRole.Text, qcolor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Button, qcolor(CARD))
    palette.setColor(QPalette.ColorRole.ButtonText, qcolor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Highlight, qcolor(ACCENT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, qcolor(CARD_ELEVATED))
    palette.setColor(QPalette.ColorRole.ToolTipText, qcolor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.PlaceholderText, qcolor(TEXT_TERTIARY))
    palette.setColor(QPalette.ColorRole.Link, qcolor(ACCENT))
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    return palette


def apply_app_theme(app: QApplication) -> None:
    """Fusion + тёмная палитра + базовый шрифт + глобальный QSS."""
    app.setStyle("Fusion")
    app.setPalette(build_palette())
    base_font = QFont("Segoe UI")
    base_font.setPixelSize(13)
    app.setFont(base_font)
    app.setStyleSheet(GLOBAL_QSS)


def format_medium_date(timestamp: float) -> str:
    """Дата в формате iOS: «26 дек. 2026 г., 14:05» (ru_RU medium)."""
    from datetime import datetime

    months = (
        "янв.", "февр.", "мар.", "апр.", "мая", "июн.",
        "июл.", "авг.", "сент.", "окт.", "нояб.", "дек.",
    )
    try:
        dt = datetime.fromtimestamp(timestamp)
    except (OverflowError, OSError, ValueError):
        return "—"
    return f"{dt.day} {months[dt.month - 1]} {dt.year} г., {dt.hour:02d}:{dt.minute:02d}"
