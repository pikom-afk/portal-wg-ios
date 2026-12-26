"""Лист с QR-кодом профиля (порт QRCodeView.swift)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme as T
from ..qr import QRCodeError, QRCodeService
from ..widgets import ActionButton, Card, IconLabel, ScreenHeader


class QRCodeView(QWidget):
    """QR-код конфигурации профиля или объяснение, почему она не помещается."""

    def __init__(self, model, profile, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._model = model
        self._profile = profile
        self._copied = False
        self._copy_timer = QTimer(self)
        self._copy_timer.setSingleShot(True)
        self._copy_timer.setInterval(2000)
        self._copy_timer.timeout.connect(self._reset_copy_state)
        self._build_ui()
        self._generate_qr()

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header_wrap = QWidget(self)
        header_layout = QVBoxLayout(header_wrap)
        header_layout.setContentsMargins(18, 10, 18, 4)
        header_layout.setSpacing(0)
        header = ScreenHeader(T.ICON_QR, "QR-код профиля", self._profile.name, T.GRADIENT_SUCCESS, self)
        header.close_button.setToolTip("Закрыть QR-код")
        header.close_clicked.connect(self._model.close_route)
        header_layout.addWidget(header)
        root.addWidget(header_wrap)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setAutoFillBackground(False)
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(18, 4, 18, 28)
        self._content_layout.setSpacing(14)

        self._body_layout = QVBoxLayout()
        self._body_layout.setContentsMargins(0, 0, 0, 0)
        self._body_layout.setSpacing(0)
        self._content_layout.addLayout(self._body_layout)
        self._content_layout.addWidget(self._build_actions_card())
        self._content_layout.addStretch(1)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

    def _build_actions_card(self) -> Card:
        card = Card(corner_radius=20, padding=14)
        card.body.setSpacing(10)

        share_button = ActionButton(
            "Поделиться .conf",
            icon=T.ICON_SHARE,
            kind="primary",
            height=48,
            radius=13,
            font_size=14,
            icon_size=13,
        )
        share_button.clicked.connect(self._share)
        card.body.addWidget(share_button)

        self._copy_button = ActionButton(
            "Копировать конфигурацию",
            icon=T.ICON_COPY,
            kind="secondary",
            tint=T.TEXT_PRIMARY,
            height=46,
            radius=13,
            font_size=14,
            icon_size=13,
        )
        self._copy_button.clicked.connect(self._copy)
        card.body.addWidget(self._copy_button)
        return card

    # -------------------------------------------------------------- Генерация

    def _clear_body(self) -> None:
        while self._body_layout.count():
            item = self._body_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def _generate_qr(self) -> None:
        try:
            pil_image = QRCodeService.make_image(self._profile.config_text)
        except QRCodeError as exc:
            self._show_error(str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            self._show_error(str(exc) or "Не удалось сформировать изображение QR-кода.")
            return

        rgb = pil_image.convert("RGB")
        width, height = rgb.size
        raw = rgb.tobytes("raw", "RGB")
        qimage = QImage(raw, width, height, width * 3, QImage.Format.Format_RGB888).copy()
        pixmap = QPixmap.fromImage(qimage)
        if pixmap.isNull():
            self._show_error("Не удалось сформировать изображение QR-кода.")
            return
        if pixmap.width() > 270 or pixmap.height() > 270:
            pixmap = pixmap.scaled(
                270,
                270,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
        self._show_qr(pixmap)

    def _show_qr(self, pixmap: QPixmap) -> None:
        self._clear_body()
        card = Card(corner_radius=24, padding=18)
        card.body.setSpacing(14)

        white = QFrame(card)
        white.setObjectName("qrWhiteFrame")
        white.setFixedSize(290, 290)
        white.setStyleSheet("#qrWhiteFrame { background-color: #FFFFFF; border-radius: 18px; border: none; }")
        white_layout = QVBoxLayout(white)
        white_layout.setContentsMargins(10, 10, 10, 10)
        white_layout.setSpacing(0)
        image_label = QLabel(white)
        image_label.setFixedSize(270, 270)
        image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image_label.setStyleSheet("background: transparent; border: none;")
        image_label.setPixmap(pixmap)
        image_label.setAccessibleName(f"QR-код конфигурации профиля {self._profile.name}")
        white_layout.addWidget(image_label, 0, Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(white, 0, Qt.AlignmentFlag.AlignHCenter)

        endpoint = QLabel(self._profile.endpoint_summary)
        endpoint.setFont(T.make_font(13, 600, mono=True))
        endpoint.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        endpoint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        endpoint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        endpoint.setToolTip(self._profile.endpoint_summary)
        card.body.addWidget(endpoint)

        size = QLabel(
            f"Размер конфигурации: {self._byte_count()} байт из {QRCodeService.max_payload_bytes} "
            "допустимых для QR."
        )
        size.setFont(T.make_font(11, 500))
        size.setWordWrap(True)
        size.setAlignment(Qt.AlignmentFlag.AlignCenter)
        size.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent;")
        card.body.addWidget(size)

        self._body_layout.addWidget(card)

    def _show_error(self, message: str) -> None:
        self._clear_body()
        card = Card(corner_radius=24, padding=18)
        card.body.setSpacing(12)
        card.body.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        circle = QLabel(T.ICON_QR, card)
        circle.setFixedSize(64, 64)
        circle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        circle.setFont(T.icon_font(26))
        circle.setStyleSheet(
            f"background-color: rgba(255, 178, 36, 0.14); color: {T.WARNING}; border-radius: 32px; border: none;"
        )
        card.body.addWidget(circle, 0, Qt.AlignmentFlag.AlignHCenter)

        title = QLabel("Не помещается в QR-код", card)
        title.setFont(T.make_font(17, 700))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        card.body.addWidget(title)

        body = QLabel(message, card)
        body.setFont(T.make_font(13, 500))
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent;")
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        card.body.addWidget(body)

        size = QLabel(
            f"Размер конфигурации: {self._byte_count()} байт, допустимо: "
            f"{QRCodeService.max_payload_bytes} байт.",
            card,
        )
        size.setFont(T.make_font(11, 600))
        size.setAlignment(Qt.AlignmentFlag.AlignCenter)
        size.setWordWrap(True)
        size.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent;")
        card.body.addWidget(size)

        tips_box = QFrame(card)
        tips_box.setStyleSheet(
            "QFrame { background-color: rgba(255, 255, 255, 0.04); border: none; border-radius: 14px; }"
        )
        tips_layout = QVBoxLayout(tips_box)
        tips_layout.setContentsMargins(12, 12, 12, 12)
        tips_layout.setSpacing(6)
        for tip in (
            "Поделитесь файлом .conf — кнопка ниже.",
            "Для WARP перегенерируйте профиль с выключенной сигнатурой I1 — конфиг уменьшится примерно до 0.6 КБ.",
            "В редакторе можно сократить или очистить поля I1–I5.",
        ):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(7)
            bullet = IconLabel(T.ICON_CIRCLE_RING, 7, T.CYAN)
            bullet.setFixedWidth(10)
            row.addWidget(bullet, 0, Qt.AlignmentFlag.AlignTop)
            tip_label = QLabel(tip, tips_box)
            tip_label.setFont(T.make_font(12, 500))
            tip_label.setWordWrap(True)
            tip_label.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent; border: none;")
            row.addWidget(tip_label, 1)
            tips_layout.addLayout(row)
        card.body.addWidget(tips_box)

        self._body_layout.addWidget(card)

    def _byte_count(self) -> int:
        return len(self._profile.config_text.encode("utf-8"))

    # ---------------------------------------------------------------- Действия

    def _share(self) -> None:
        self._model.export_conf_file(self, self._profile)

    def _copy(self) -> None:
        self._model.copy_to_clipboard(self._profile.config_text, "Конфигурация скопирована")
        self._copied = True
        self._copy_button.set_text("Скопировано")
        self._copy_button.set_icon(T.ICON_CHECK_CIRCLE)
        self._copy_button.set_tint(T.SUCCESS)
        self._copy_timer.start()

    def _reset_copy_state(self) -> None:
        self._copied = False
        self._copy_button.set_text("Копировать конфигурацию")
        self._copy_button.set_icon(T.ICON_COPY)
        self._copy_button.set_tint(T.TEXT_PRIMARY)
