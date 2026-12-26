"""Виджеты интерфейса Portal WG в стиле iOS-компонентов (Components.swift)."""

from __future__ import annotations

import math
from typing import Callable, Optional, Tuple

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QEvent,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme as T
from .theme import qcolor, white


def rgba(hex_color: str, alpha: float) -> str:
    color = QColor(hex_color)
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alpha:.3f})"


def _draw_text(
    painter: QPainter,
    rect: QRectF,
    flags: int,
    text: str,
) -> None:
    painter.drawText(rect, flags, text)


class IconLabel(QLabel):
    """QLabel с глифом иконочного шрифта."""

    def __init__(self, icon: str = "", size: int = 16, color: str = T.TEXT_SECONDARY, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFont(T.icon_font(size))
        self.setStyleSheet(f"color: {color}; background: transparent; border: none;")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setText(icon)

    def set_icon(self, icon: str, size: Optional[int] = None, color: Optional[str] = None) -> None:
        if size is not None:
            self.setFont(T.icon_font(size))
        if color is not None:
            self.setStyleSheet(f"color: {color}; background: transparent; border: none;")
        self.setText(icon)

    def set_color(self, color: str) -> None:
        self.setStyleSheet(f"color: {color}; background: transparent; border: none;")


class Card(QFrame):
    """Карточка «стекло»: градиент card → backgroundElevated, тонкая обводка, радиус."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        corner_radius: int = 22,
        padding: int = 16,
        highlighted: bool = False,
    ):
        super().__init__(parent)
        self._corner_radius = corner_radius
        self._highlighted = highlighted
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding, padding, padding)
        self.body.setSpacing(10)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def set_highlighted(self, highlighted: bool) -> None:
        if self._highlighted != highlighted:
            self._highlighted = highlighted
            self.update()

    def set_background(self, color: QColor) -> None:
        self._background_override = color
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
        radius = float(self._corner_radius)
        gradient = T.linear_gradient(rect, (T.CARD, T.BACKGROUND_ELEVATED), alpha=0.96)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(gradient))
        painter.drawRoundedRect(rect, radius, radius)
        if self._highlighted:
            pen = QPen(QBrush(T.linear_gradient(rect, T.GRADIENT_ACCENT)), 1.6)
        else:
            pen = QPen(T.STROKE, 1.0)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, radius, radius)
        painter.end()


class Divider(QFrame):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFixedHeight(1)
        self.setStyleSheet("background: rgba(255, 255, 255, 0.06); border: none;")


class StatusPill(QWidget):
    """Пилюля статуса VPN: точка-индикатор + название."""

    def __init__(self, status: str = "disconnected", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._status = status
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_status(self, status: str) -> None:
        if status != self._status:
            self._status = status
            self.updateGeometry()
            self.update()

    def _font(self) -> QFont:
        return T.make_font(12, 600)

    def sizeHint(self) -> QSize:  # noqa: N802
        metrics = QFontMetricsF(self._font())
        width = 11 + 14 + 7 + metrics.horizontalAdvance(T.status_title(self._status)) + 11
        return QSize(int(math.ceil(width)), 30)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = T.status_color(self._status)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = rect.height() / 2.0
        bg = QColor(color)
        bg.setAlphaF(0.12)
        painter.setPen(QPen(qcolor(color.name(), 0.35), 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, radius, radius)
        center = QPointF(11 + 7, rect.center().y())
        outer = QColor(color)
        outer.setAlphaF(0.25)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(outer)
        painter.drawEllipse(center, 7.0, 7.0)
        painter.setBrush(color)
        painter.drawEllipse(center, 3.5, 3.5)
        painter.setPen(color)
        painter.setFont(self._font())
        text_rect = QRectF(11 + 14 + 7, 0, rect.width() - (11 + 14 + 7) - 6, rect.height())
        painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), T.status_title(self._status))
        painter.end()


class PillBadge(QWidget):
    """Маленький бейдж (WARP, AmneziaWG, Активен, QR)."""

    def __init__(self, text: str, color: str = T.ACCENT, icon: Optional[str] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._text = text
        self._color = color
        self._icon = icon
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _font(self) -> QFont:
        font = T.make_font(10, 700)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.3)
        return font

    def sizeHint(self) -> QSize:  # noqa: N802
        metrics = QFontMetricsF(self._font())
        width = 8 + (11 if self._icon else 0) + metrics.horizontalAdvance(self._text) + 8
        return QSize(int(math.ceil(width)), 22)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = qcolor(self._color)
        rect = QRectF(self.rect()).adjusted(0.4, 0.4, -0.4, -0.4)
        radius = rect.height() / 2.0
        bg = QColor(color)
        bg.setAlphaF(0.14)
        painter.setPen(QPen(qcolor(self._color, 0.30), 0.8))
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, radius, radius)
        x = rect.left() + 8.0
        if self._icon:
            painter.setFont(T.icon_font(9))
            painter.setPen(color)
            icon_rect = QRectF(x, rect.top(), 11, rect.height())
            painter.drawText(icon_rect, int(Qt.AlignmentFlag.AlignCenter), self._icon)
            x += 11.0
        painter.setFont(self._font())
        painter.setPen(color)
        text_rect = QRectF(x, rect.top() - 0.5, rect.width() - (x - rect.left()) - 6, rect.height())
        painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self._text)
        painter.end()


class PowerButton(QWidget):
    """Большая кнопка питания с пульсацией (connected) и вращающейся дугой (переход)."""

    clicked = Signal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFixedSize(190, 190)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._status = "disconnected"
        self._is_busy = False
        self._pulse_active = False
        self._spin_active = False
        self._pulse_phase = 0.0
        self._spin_angle = 0.0
        self._fast_angle = 0.0
        self._pressed = False
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._sync_animation()

    # ------------------------------------------------------------------ Состояние

    def set_state(self, status: str, is_busy: bool) -> None:
        self._status = status
        self._is_busy = bool(is_busy)
        self.setEnabled(not self._is_busy and status != "disconnecting")
        self._sync_animation()
        self.update()

    def _is_on(self) -> bool:
        return self._status == "connected"

    def _is_transitioning(self) -> bool:
        return self._status in ("connecting", "reasserting", "disconnecting")

    def _show_spinner(self) -> bool:
        return self._is_busy and not self._is_transitioning()

    def _sync_animation(self) -> None:
        want_pulse = self._is_on()
        want_spin = self._is_transitioning()
        if not want_pulse:
            self._pulse_phase = 0.0
        if not want_spin:
            self._spin_angle = 0.0
        self._pulse_active = want_pulse
        self._spin_active = want_spin
        need_timer = want_pulse or want_spin or self._show_spinner()
        if need_timer and not self._timer.isActive():
            self._timer.start()
        elif not need_timer and self._timer.isActive():
            self._timer.stop()

    def _tick(self) -> None:
        dt = 0.016
        if self._pulse_active:
            self._pulse_phase = (self._pulse_phase + dt / 1.9) % 1.0
        if self._spin_active:
            self._spin_angle = (self._spin_angle + dt * 360.0) % 360.0
        if self._show_spinner():
            self._fast_angle = (self._fast_angle + dt * 300.0) % 360.0
        self.update()

    # -------------------------------------------------------------------- Мышь

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._pressed = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        was_pressed = self._pressed
        self._pressed = False
        self.update()
        if was_pressed and event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            if self.isEnabled():
                self.clicked.emit()
        super().mouseReleaseEvent(event)

    # ------------------------------------------------------------------ Отрисовка

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        is_on = self._is_on()
        transitioning = self._is_transitioning()
        glow_color = T.qcolor(T.SUCCESS) if is_on else (T.qcolor(T.WARNING) if transitioning else T.qcolor(T.ACCENT))

        # Пульсирующее кольцо при активном соединении.
        if is_on:
            t = self._pulse_phase
            scale = 0.94 + 0.20 * t
            radius = 92.0 * scale
            ring = QColor(glow_color)
            ring.setAlphaF(0.36 * (1.0 - t))
            pen = QPen(ring, 2.0)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(center, radius, radius)

        # Свечение вокруг кнопки.
        glow = QRadialGradient(center, 85.0)
        glow.setColorAt(0.0, qcolor(glow_color.name(), 0.30))
        glow.setColorAt(1.0, qcolor(glow_color.name(), 0.0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(glow))
        painter.drawEllipse(center, 85.0, 85.0)

        # Внешний круг 154 px.
        outer_rect = QRectF(center.x() - 77.0, center.y() - 77.0, 154.0, 154.0)
        painter.setPen(QPen(T.STROKE_STRONG, 1.0))
        painter.setBrush(T.qcolor(T.BACKGROUND_ELEVATED))
        painter.drawEllipse(outer_rect)

        # Вращающаяся дуга (30% окружности) во время переходов.
        if transitioning:
            rect = outer_rect.adjusted(2.5, 2.5, -2.5, -2.5)
            gradient = T.linear_gradient(rect, T.status_gradient(self._status))
            pen = QPen(QBrush(gradient), 5.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            start = int((90.0 + self._spin_angle) * 16.0)
            painter.drawArc(rect, start, int(-108.0 * 16.0))

        # Тень/свечение под внутренним кругом.
        halo = QRadialGradient(center, 100.0)
        halo.setColorAt(0.55, qcolor(glow_color.name(), 0.34))
        halo.setColorAt(1.0, qcolor(glow_color.name(), 0.0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo))
        painter.drawEllipse(center, 100.0, 100.0)

        # Внутренний круг 128 px с градиентом статуса.
        inner_rect = QRectF(center.x() - 64.0, center.y() - 64.0, 128.0, 128.0)
        gradient = T.linear_gradient(inner_rect, T.status_gradient(self._status))
        painter.setPen(QPen(white(0.18), 1.0))
        painter.setBrush(QBrush(gradient))
        painter.drawEllipse(inner_rect)

        if self._show_spinner():
            pen = QPen(QColor(255, 255, 255, 235), 2.6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            spin_rect = QRectF(center.x() - 15.0, center.y() - 15.0, 30.0, 30.0)
            painter.drawArc(spin_rect, int((90.0 - self._fast_angle) * 16.0), int(-100.0 * 16.0))
        else:
            painter.setFont(T.icon_font(46))
            painter.setPen(QColor("#FFFFFF") if is_on else T.qcolor(T.TEXT_PRIMARY))
            painter.drawText(QRectF(0, 0, self.width(), self.height()), int(Qt.AlignmentFlag.AlignCenter), T.ICON_POWER)
        painter.end()


class MetricTile(QWidget):
    """Плитка статистики: иконка в цветном квадрате, заголовок и значение."""

    def __init__(self, icon: str, title: str, value: str, tint: str = T.ACCENT, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setMinimumHeight(62)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(11, 11, 11, 11)
        layout.setSpacing(11)

        icon_box = QLabel(icon)
        icon_box.setFixedSize(38, 38)
        icon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_box.setFont(T.icon_font(15))
        icon_box.setStyleSheet(
            f"background: {rgba(tint, 0.14)}; border-radius: 11px; color: {tint}; border: none;"
        )
        layout.addWidget(icon_box, 0, Qt.AlignmentFlag.AlignVCenter)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(1)
        title_font = T.make_font(9, 700)
        title_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.8)
        self._title = QLabel(title.upper())
        self._title.setFont(title_font)
        self._title.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent; border: none;")
        self._value = QLabel(value)
        self._value.setFont(T.make_font(15, 600))
        self._value.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent; border: none;")
        text_layout.addWidget(self._title)
        text_layout.addWidget(self._value)
        layout.addLayout(text_layout, 1)

    def set_value(self, value: str) -> None:
        if self._value.text() != value:
            self._value.setText(value)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(T.STROKE, 1.0))
        painter.setBrush(qcolor(T.CARD, 0.74))
        painter.drawRoundedRect(rect, 16.0, 16.0)
        painter.end()


class QuickActionButton(QAbstractButton):
    """Крупная кнопка быстрого действия на главном экране."""

    def __init__(
        self,
        icon: str,
        title: str,
        subtitle: str,
        gradient: Tuple[str, str] = T.GRADIENT_ACCENT,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._icon = icon
        self._title = title
        self._subtitle = subtitle
        self._gradient = gradient
        self._hover = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(104)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(title)
        self.setToolTip(subtitle)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(140, 104)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(T.STROKE_STRONG if self._hover else T.STROKE, 1.0))
        painter.setBrush(qcolor(T.CARD, 0.94 if self._hover else 0.84))
        painter.drawRoundedRect(rect, 17.0, 17.0)

        # Плитка иконки 36×36 с градиентом.
        icon_rect = QRectF(12.0, 12.0, 36.0, 36.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(T.linear_gradient(icon_rect, self._gradient)))
        painter.drawRoundedRect(icon_rect, 11.0, 11.0)
        painter.setFont(T.icon_font(15))
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(icon_rect, int(Qt.AlignmentFlag.AlignCenter), self._icon)

        text_left = 12.0
        text_width = max(10.0, rect.width() - 24.0)
        title_font = T.make_font(14, 600)
        title_metrics = QFontMetricsF(title_font)
        title_text = title_metrics.elidedText(self._title, Qt.TextElideMode.ElideRight, text_width)
        painter.setFont(title_font)
        painter.setPen(T.qcolor(T.TEXT_PRIMARY))
        title_y = 12.0 + 36.0 + 10.0
        painter.drawText(
            QRectF(text_left, title_y, text_width, 20.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            title_text,
        )

        subtitle_font = T.make_font(10, 500)
        subtitle_metrics = QFontMetricsF(subtitle_font)
        subtitle_text = subtitle_metrics.elidedText(self._subtitle, Qt.TextElideMode.ElideRight, text_width)
        painter.setFont(subtitle_font)
        painter.setPen(T.qcolor(T.TEXT_TERTIARY))
        painter.drawText(
            QRectF(text_left, title_y + 19.0, text_width, 14.0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            subtitle_text,
        )
        painter.end()


class ProfileActionButton(QAbstractButton):
    """Квадратная кнопка действия 34×34 в карточке профиля."""

    def __init__(self, icon: str, title: str, tint: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._icon = icon
        self._tint = tint
        self._hover = False
        self.setFixedSize(34, 34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(title)
        self.setAccessibleName(title)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(qcolor(self._tint, 0.42 if self._hover else 0.24), 1.0))
        painter.setBrush(qcolor(self._tint, 0.22 if self._hover else 0.12))
        painter.drawRoundedRect(rect, 10.0, 10.0)
        painter.setFont(T.icon_font(13))
        painter.setPen(qcolor(self._tint))
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), self._icon)
        painter.end()


class ActionButton(QAbstractButton):
    """Кнопка с иконочным шрифтом + подписью.

    Виды: primary (градиент, белый текст), secondary (полупрозрачный фон,
    тонкая обводка), ghost (без фона, цветной текст).
    """

    def __init__(
        self,
        text: str,
        icon: Optional[str] = None,
        gradient: Optional[Tuple[str, str]] = None,
        tint: str = T.TEXT_PRIMARY,
        height: int = 44,
        radius: int = 13,
        font_size: int = 14,
        weight: int = 600,
        icon_size: int = 13,
        kind: str = "secondary",
        parent: Optional[QWidget] = None,
        bg_alpha: Optional[float] = None,
        border_alpha: Optional[float] = None,
        tinted: bool = False,
    ):
        super().__init__(parent)
        self._text = text
        self._icon = icon
        self._gradient = gradient
        self._tint = tint
        self._radius = float(radius)
        self._font_size = font_size
        self._weight = weight
        self._icon_size = icon_size
        self._kind = kind
        self._bg_alpha = bg_alpha
        self._border_alpha = border_alpha
        self._tinted = bool(tinted)
        self._hover = False
        self.setFixedHeight(height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(text)
        if kind in ("primary", "primary_danger"):
            self._gradient = gradient or (T.GRADIENT_DANGER if kind == "primary_danger" else T.GRADIENT_ACCENT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_text(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.setAccessibleName(text)
            self.updateGeometry()
            self.update()

    def set_tint(self, tint: str) -> None:
        self._tint = tint
        self.update()

    def set_icon(self, icon: Optional[str]) -> None:
        if icon != self._icon:
            self._icon = icon
            self.updateGeometry()
            self.update()

    def set_kind(self, kind: str) -> None:
        if kind != self._kind:
            self._kind = kind
            if kind == "primary":
                self._gradient = T.GRADIENT_ACCENT
            elif kind == "primary_danger":
                self._gradient = T.GRADIENT_DANGER
            self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        metrics = QFontMetricsF(T.make_font(self._font_size, self._weight))
        width = metrics.horizontalAdvance(self._text) + 28
        if self._icon:
            width += self._icon_size + 7
        return QSize(int(math.ceil(width)), self.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        metrics = QFontMetricsF(T.make_font(self._font_size, self._weight))
        width = metrics.horizontalAdvance(self._text) + 24
        if self._icon:
            width += self._icon_size + 7
        return QSize(int(math.ceil(width)), self.height())

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        enabled = self.isEnabled()
        if not enabled:
            painter.setOpacity(0.5)
        pressed = self.isDown()
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = self._radius

        if self._kind in ("primary", "primary_danger"):
            gradient = T.linear_gradient(rect, self._gradient or T.GRADIENT_ACCENT)
            painter.setPen(QPen(white(0.18), 1.0))
            painter.setBrush(QBrush(gradient))
            painter.drawRoundedRect(rect, radius, radius)
            if pressed:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(T.black(0.14))
                painter.drawRoundedRect(rect, radius, radius)
            elif self._hover:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(T.white(0.08))
                painter.drawRoundedRect(rect, radius, radius)
            text_color = QColor("#FFFFFF")
        elif self._kind == "ghost":
            if self._hover or pressed:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(T.white(0.06))
                painter.drawRoundedRect(rect, radius, radius)
            text_color = qcolor(self._tint)
        elif self._tinted:
            bg_alpha = self._bg_alpha if self._bg_alpha is not None else 0.10
            border_alpha = self._border_alpha if self._border_alpha is not None else 0.28
            fill_alpha = bg_alpha + (0.06 if pressed else (0.05 if self._hover else 0.0))
            painter.setPen(QPen(qcolor(self._tint, border_alpha), 1.0))
            painter.setBrush(qcolor(self._tint, fill_alpha))
            painter.drawRoundedRect(rect, radius, radius)
            text_color = qcolor(self._tint)
        else:
            bg_alpha = self._bg_alpha
            border_alpha = self._border_alpha
            fill_alpha = 0.14 if pressed else (0.12 if self._hover else (bg_alpha if bg_alpha is not None else 0.07))
            painter.setPen(QPen(white(border_alpha if border_alpha is not None else 0.16), 1.0))
            painter.setBrush(white(fill_alpha))
            painter.drawRoundedRect(rect, radius, radius)
            text_color = qcolor(self._tint)

        font = T.make_font(self._font_size, self._weight)
        metrics = QFontMetricsF(font)
        text_width = metrics.horizontalAdvance(self._text)
        icon_part = (self._icon_size + 7.0) if self._icon else 0.0
        total = icon_part + text_width
        content_left = rect.center().x() - total / 2.0
        if self._icon:
            painter.setFont(T.icon_font(self._icon_size))
            painter.setPen(text_color)
            icon_rect = QRectF(content_left, rect.top(), self._icon_size + 2.0, rect.height())
            painter.drawText(icon_rect, int(Qt.AlignmentFlag.AlignCenter), self._icon)
        painter.setFont(font)
        painter.setPen(text_color)
        text_rect = QRectF(content_left + icon_part, rect.top(), text_width + 2.0, rect.height())
        painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self._text)
        painter.end()


class CircleIconButton(QAbstractButton):
    """Круглая иконка-кнопка (закрыть лист, диагностика в шапке)."""

    def __init__(
        self,
        icon: str,
        diameter: int = 36,
        icon_size: int = 13,
        tint: str = T.TEXT_SECONDARY,
        bg_color: str = T.CARD,
        bg_alpha: float = 0.9,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._icon = icon
        self._icon_size = icon_size
        self._tint = tint
        self._bg_color = bg_color
        self._bg_alpha = bg_alpha
        self._hover = False
        self.setFixedSize(diameter, diameter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def set_icon(self, icon: str) -> None:
        self._icon = icon
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = rect.width() / 2.0
        painter.setPen(QPen(T.white(0.24) if self._hover else T.STROKE, 1.0))
        painter.setBrush(qcolor(self._bg_color, self._bg_alpha))
        painter.drawEllipse(rect)
        painter.setFont(T.icon_font(self._icon_size))
        painter.setPen(qcolor(self._tint))
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), self._icon)
        painter.end()


class CheckIndicator(QWidget):
    """Индикатор выбора профиля (радиокнопка-галочка)."""

    def __init__(self, selected: bool = False, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._selected = selected
        self.setFixedSize(20, 20)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(2.0, 2.0, 16.0, 16.0)
        if self._selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(T.qcolor(T.ACCENT))
            painter.drawEllipse(rect)
            painter.setFont(T.icon_font(10))
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(QRectF(0, 0, 20, 20), int(Qt.AlignmentFlag.AlignCenter), T.ICON_CHECK)
        else:
            painter.setPen(QPen(T.qcolor(T.TEXT_TERTIARY, 0.55), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(rect.adjusted(0.5, 0.5, -0.5, -0.5))
        painter.end()


class ToggleSwitch(QAbstractButton):
    """Переключатель в стиле iOS (46×28) с плавной анимацией."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(46, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._offset = 0.0
        self._animation = QPropertyAnimation(self, b"knobOffset", self)
        self._animation.setDuration(160)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.toggled.connect(self._animate)

    def get_knob_offset(self) -> float:
        return self._offset

    def set_knob_offset(self, value: float) -> None:
        self._offset = float(value)
        self.update()

    knobOffset = Property(float, get_knob_offset, set_knob_offset)

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        super().setChecked(checked)
        self._offset = 1.0 if checked else 0.0
        self.update()

    def _animate(self, checked: bool) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._offset)
        self._animation.setEndValue(1.0 if checked else 0.0)
        self._animation.start()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = rect.height() / 2.0
        if self.isEnabled():
            painter.setOpacity(1.0)
        else:
            painter.setOpacity(0.45)
        off_color = white(0.16)
        on_color = T.qcolor(T.ACCENT)
        t = max(0.0, min(1.0, self._offset))
        track = QColor(
            int(off_color.red() + (on_color.red() - off_color.red()) * t),
            int(off_color.green() + (on_color.green() - off_color.green()) * t),
            int(off_color.blue() + (on_color.blue() - off_color.blue()) * t),
            int(off_color.alpha() + (on_color.alpha() - off_color.alpha()) * t),
        )
        painter.setPen(QPen(white(0.08), 1.0))
        painter.setBrush(track)
        painter.drawRoundedRect(rect, radius, radius)
        knob_x = 2.0 + (rect.width() - 24.0 - 4.0) * t
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(T.black(0.25))
        painter.drawEllipse(QRectF(knob_x, 3.0 + 1.0, 24.0, 24.0))
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(knob_x, 2.0, 24.0, 24.0))
        painter.end()


# ------------------------------------------------------------------- Поля формы


class FormField(QWidget):
    """Поле ввода с подписью и подсказкой (PortalField)."""

    def __init__(
        self,
        title: str,
        placeholder: str = "",
        text: str = "",
        hint: Optional[str] = None,
        mono: bool = True,
        font_size: int = 13,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.title_label = QLabel(title)
        title_font = T.make_font(11, 700)
        title_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.4)
        self.title_label.setFont(title_font)
        self.title_label.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent; border: none;")
        layout.addWidget(self.title_label)

        self.edit = QLineEdit(text)
        self.edit.setPlaceholderText(placeholder)
        self.edit.setFont(T.make_font(font_size, 500, mono=mono))
        self.edit.setMinimumHeight(42)
        self.edit.setStyleSheet(
            f"QLineEdit {{ background-color: {T.FIELD}; color: {T.TEXT_PRIMARY}; border: 1px solid rgba(255,255,255,0.08); "
            f"border-radius: 12px; padding: 6px 12px; selection-background-color: #3D7BFF; }}"
            f"QLineEdit:focus {{ border: 1px solid rgba(79, 140, 255, 0.75); }}"
            f"QLineEdit:disabled {{ color: {T.TEXT_TERTIARY}; }}"
        )
        layout.addWidget(self.edit)

        self.hint_label: Optional[QLabel] = None
        if hint:
            self.hint_label = QLabel(hint)
            self.hint_label.setFont(T.make_font(10, 500))
            self.hint_label.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent; border: none;")
            self.hint_label.setWordWrap(True)
            layout.addWidget(self.hint_label)

    def text(self) -> str:
        return self.edit.text()

    def set_text(self, value: str) -> None:
        if self.edit.text() != value:
            self.edit.setText(value)

    def setReadOnly(self, value: bool) -> None:  # noqa: N802
        self.edit.setReadOnly(value)


class FormTextArea(QWidget):
    """Многострочное поле ввода (PortalTextArea)."""

    def __init__(
        self,
        title: str,
        placeholder: str = "",
        text: str = "",
        height: int = 80,
        hint: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.title_label = QLabel(title)
        title_font = T.make_font(11, 700)
        title_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.4)
        self.title_label.setFont(title_font)
        self.title_label.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent; border: none;")
        layout.addWidget(self.title_label)

        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setPlainText(text)
        self.edit.setFont(T.make_font(13, 500, mono=True))
        self.edit.setFixedHeight(height)
        self.edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.edit.setTabChangesFocus(True)
        self.edit.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {T.FIELD}; color: {T.TEXT_PRIMARY}; border: 1px solid rgba(255,255,255,0.08); "
            f"border-radius: 12px; padding: 7px 9px; selection-background-color: #3D7BFF; selection-color: #FFFFFF; }}"
            f"QPlainTextEdit:focus {{ border: 1px solid rgba(79, 140, 255, 0.75); }}"
        )
        layout.addWidget(self.edit)

        self.hint_label: Optional[QLabel] = None
        if hint:
            self.hint_label = QLabel(hint)
            self.hint_label.setFont(T.make_font(10, 500))
            self.hint_label.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent; border: none;")
            self.hint_label.setWordWrap(True)
            layout.addWidget(self.hint_label)

    def text(self) -> str:
        return self.edit.toPlainText()

    def set_text(self, value: str) -> None:
        if self.edit.toPlainText() != value:
            self.edit.setPlainText(value)


# ------------------------------------------------------------------- Заголовки


class CircleCloseButton(CircleIconButton):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(T.ICON_CLOSE, diameter=36, icon_size=13, tint=T.TEXT_SECONDARY, bg_color=T.CARD, bg_alpha=0.9, parent=parent)


class SectionHeader(QWidget):
    """Заголовок секции: название, подзаголовок и необязательный виджет справа."""

    def __init__(
        self,
        title: str,
        subtitle: Optional[str] = None,
        trailing: Optional[QWidget] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)
        self.title_label = QLabel(title)
        self.title_label.setFont(T.make_font(18, 700))
        self.title_label.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent; border: none;")
        text_layout.addWidget(self.title_label)
        self.subtitle_label: Optional[QLabel] = None
        if subtitle:
            self.subtitle_label = QLabel(subtitle)
            self.subtitle_label.setFont(T.make_font(12, 500))
            self.subtitle_label.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent; border: none;")
            self.subtitle_label.setWordWrap(True)
            text_layout.addWidget(self.subtitle_label)
        layout.addLayout(text_layout, 1)
        if trailing is not None:
            layout.addWidget(trailing, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_subtitle(self, subtitle: str) -> None:
        if self.subtitle_label is not None:
            self.subtitle_label.setText(subtitle)


class ScreenHeader(QWidget):
    """Шапка листа: цветная иконка, заголовок, подпись и кнопка закрытия."""

    close_clicked = Signal()

    def __init__(
        self,
        icon: str,
        title: str,
        subtitle: str = "",
        gradient: Tuple[str, str] = T.GRADIENT_ACCENT,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._gradient = gradient
        self._icon = icon
        self.setFixedHeight(74)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self._icon_tile = _GradientIconTile(icon, 40, 12, gradient, 17)
        layout.addWidget(self._icon_tile, 0, Qt.AlignmentFlag.AlignVCenter)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)
        self.title_label = QLabel(title)
        self.title_label.setFont(T.make_font(19, 700))
        self.title_label.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent; border: none;")
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setFont(T.make_font(12, 500))
        self.subtitle_label.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent; border: none;")
        self.subtitle_label.setWordWrap(False)
        text_layout.addWidget(self.title_label)
        text_layout.addWidget(self.subtitle_label)
        layout.addLayout(text_layout, 1)

        self.close_button = CircleCloseButton(self)
        self.close_button.clicked.connect(self.close_clicked.emit)
        layout.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignVCenter)


class _GradientIconTile(QWidget):
    """Квадратная градиентная плитка с иконкой (44×44, 40×40, 36×36)."""

    def __init__(
        self,
        icon: str,
        size: int,
        radius: int,
        gradient: Tuple[str, str] = T.GRADIENT_ACCENT,
        icon_size: int = 17,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._icon = icon
        self._radius = float(radius)
        self._gradient = gradient
        self._icon_size = icon_size
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(T.linear_gradient(rect, self._gradient)))
        painter.drawRoundedRect(rect, self._radius, self._radius)
        painter.setFont(T.icon_font(self._icon_size))
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), self._icon)
        painter.end()


def gradient_tile(icon: str, size: int, radius: int, gradient: Tuple[str, str], icon_size: int) -> QWidget:
    return _GradientIconTile(icon, size, radius, gradient, icon_size)


# ---------------------------------------------------------------------- Тост


class Toast(QLabel):
    """Всплывающее уведомление внизу окна."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.hide()
        self.setFont(T.make_font(13, 600))
        self.setStyleSheet(
            f"background-color: {T.CARD_ELEVATED}; color: {T.TEXT_PRIMARY}; "
            f"border: 1px solid rgba(255, 255, 255, 0.16); border-radius: 19px; padding: 10px 16px;"
        )
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._maybe_hide)

    def show_message(self, text: str, duration_ms: int = 2400) -> None:
        self.setText(text)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._hide_timer.start(duration_ms)

    def _maybe_hide(self) -> None:
        self.hide()

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        max_width = max(120, parent.width() - 48)
        if self.width() > max_width:
            self.setFixedWidth(max_width)
            self.setWordWrap(True)
            self.adjustSize()
            self.setFixedWidth(min(max_width, self.sizeHint().width()))
        x = (parent.width() - self.width()) // 2
        y = parent.height() - self.height() - 22
        self.move(max(0, x), max(0, y))


# --------------------------------------------------------------------- Алерты


class AlertDialog(QDialog):
    """Тёмный модальный диалог в стиле приложения (замена UIAlertController)."""

    def __init__(
        self,
        parent: Optional[QWidget],
        title: str,
        message: str,
        confirm_text: str = "Понятно",
        cancel_text: Optional[str] = None,
        destructive: bool = False,
    ):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.accepted_confirm = False
        self._width = 390

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.setSpacing(0)

        container = QWidget(self)
        container.setObjectName("alertContainer")
        outer.addWidget(container)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(22, 22, 22, 20)
        layout.setSpacing(10)

        title_label = QLabel(title)
        title_label.setFont(T.make_font(17, 700))
        title_label.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        title_label.setWordWrap(True)
        layout.addWidget(title_label)

        message_label = QLabel(message)
        message_label.setFont(T.make_font(13, 500))
        message_label.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent;")
        message_label.setWordWrap(True)
        message_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(message_label)
        layout.addSpacing(6)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(10)
        buttons.addStretch(1)
        if cancel_text:
            cancel = ActionButton(cancel_text, kind="secondary", tint=T.TEXT_SECONDARY, height=42, radius=13, font_size=13)
            cancel.setFixedWidth(118)
            cancel.clicked.connect(self.reject)
            buttons.addWidget(cancel)
        confirm = ActionButton(
            confirm_text,
            kind="primary_danger" if destructive else "primary",
            height=42,
            radius=13,
            font_size=13,
        )
        confirm.setMinimumWidth(132)
        confirm.setFixedWidth(170 if len(confirm_text) > 8 else 132)
        confirm.clicked.connect(self._confirm)
        confirm.setDefault(True)
        buttons.addWidget(confirm)
        layout.addLayout(buttons)

        container.setFixedWidth(self._width)
        self.adjustSize()

    def _confirm(self) -> None:
        self.accepted_confirm = True
        self.accept()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        child = self.findChild(QWidget, "alertContainer")
        if child is not None:
            rect = QRectF(child.geometry()).adjusted(0.5, 0.5, -0.5, -0.5)
            gradient = T.linear_gradient(rect, (T.CARD, T.CARD_ELEVATED))
            painter.setPen(QPen(T.STROKE_STRONG, 1.0))
            painter.setBrush(QBrush(gradient))
            painter.drawRoundedRect(rect, 22.0, 22.0)
        painter.end()

    @staticmethod
    def _center_on_parent(dialog: "AlertDialog", parent: Optional[QWidget]) -> None:
        dialog.adjustSize()
        if parent is not None:
            top_left = parent.mapToGlobal(parent.rect().topLeft())
            x = top_left.x() + (parent.width() - dialog.width()) // 2
            y = top_left.y() + (parent.height() - dialog.height()) // 2
            dialog.move(x, y)

    @staticmethod
    def show_message(parent: Optional[QWidget], title: str, message: str, button_text: str = "Понятно") -> None:
        dialog = AlertDialog(parent, title, message, confirm_text=button_text)
        AlertDialog._center_on_parent(dialog, parent)
        dialog.exec()

    @staticmethod
    def confirm(
        parent: Optional[QWidget],
        title: str,
        message: str,
        confirm_text: str = "Удалить",
        cancel_text: str = "Отмена",
        destructive: bool = True,
    ) -> bool:
        dialog = AlertDialog(parent, title, message, confirm_text=confirm_text, cancel_text=cancel_text, destructive=destructive)
        AlertDialog._center_on_parent(dialog, parent)
        dialog.exec()
        return bool(dialog.accepted_confirm)


# ------------------------------------------------------------------ Всплывающее меню


class ModernMenu(QWidget):
    """Простое всплывающее меню выбора из списка (Endpoint WARP и т.п.)."""

    chosen = Signal(int)

    def __init__(self, parent: QWidget, items: list, current_index: int, caption: str = ""):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._items = list(items)
        self._current = current_index
        self._item_rects = []
        self._hover = -1

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(0)
        self._inner = QWidget(self)
        self._inner.setObjectName("menuInner")
        self._inner.setStyleSheet(
            f"#menuInner {{ background-color: #141E33; border: 1px solid rgba(255,255,255,0.14); border-radius: 14px; }}"
        )
        layout.addWidget(self._inner)

        inner_layout = QVBoxLayout(self._inner)
        inner_layout.setContentsMargins(6, 6, 6, 6)
        inner_layout.setSpacing(0)
        self._inner_layout = inner_layout
        self._caption = caption
        self._build_items()

        self.setMouseTracking(True)
        self._inner.setMouseTracking(True)

    def _build_items(self) -> None:
        self._rows: list = []
        self._inner_layout.addWidget(_MenuRow(self._inner, "", separator=True, height=5))
        index = 0
        for item in self._items:
            if item == "-":
                self._inner_layout.addWidget(_MenuRow(self._inner, "", separator=True))
                continue
            row = _MenuRow(self._inner, item, selected=(index == self._current), on_click=lambda idx=index: self._choose(idx))
            self._inner_layout.addWidget(row)
            index += 1

    def _choose(self, index: int) -> None:
        self.chosen.emit(index)
        self.close()

    def popup_above(self, anchor: QWidget) -> None:
        self.adjustSize()
        global_pos = anchor.mapToGlobal(anchor.rect().topLeft())
        x = global_pos.x()
        y = global_pos.y() - self.height() - 6
        screen = anchor.screen()
        if screen is not None:
            geometry = screen.availableGeometry()
            x = max(geometry.left() + 8, min(x, geometry.right() - self.width() - 8))
            if y < geometry.top() + 8:
                y = anchor.mapToGlobal(anchor.rect().bottomLeft()).y() + 6
        self.move(x, y)
        self.show()
        self.setFocus()


class _MenuRow(QWidget):
    def __init__(
        self,
        parent: QWidget,
        text: str,
        selected: bool = False,
        separator: bool = False,
        height: int = 36,
        on_click: Optional[Callable[[], None]] = None,
    ):
        super().__init__(parent)
        self._text = text
        self._selected = selected
        self._separator = separator
        self._on_click = on_click
        self._hover = False
        if separator:
            self.setFixedHeight(height)
        else:
            self.setFixedHeight(height)
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._on_click is not None and self.rect().contains(event.position().toPoint()):
            self._on_click()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        if self._separator:
            painter.setPen(QPen(T.white(0.08), 1.0))
            y = rect.center().y()
            painter.drawLine(QPointF(rect.left() + 8, y), QPointF(rect.right() - 8, y))
            painter.end()
            return
        if self._hover or self._selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(qcolor(T.ACCENT, 0.22) if self._selected else T.white(0.06))
            painter.drawRoundedRect(rect.adjusted(0, 1, 0, -1), 8.0, 8.0)
        text_left = rect.left() + 12.0
        if self._selected:
            painter.setFont(T.icon_font(11))
            painter.setPen(T.qcolor(T.ACCENT))
            painter.drawText(QRectF(text_left, 0, 16, rect.height()), int(Qt.AlignmentFlag.AlignCenter), T.ICON_CHECK)
        text_left += 22.0 if self._selected else 0.0
        painter.setFont(T.make_font(13, 500, mono=True))
        painter.setPen(T.qcolor(T.TEXT_PRIMARY))
        painter.drawText(
            QRectF(text_left, 0, rect.width() - (text_left - rect.left()) - 12, rect.height()),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            self._text,
        )
        painter.end()
