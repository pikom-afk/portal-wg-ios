"""Сканер QR-кодов Portal WG для Windows (изображение, буфер обмена, экран)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import theme as T
from ..qr import QRCodeService
from ..widgets import ActionButton, AlertDialog, Card, IconLabel, ScreenHeader


class QRScannerView(QWidget):
    """Импорт профиля по QR-коду: картинка, буфер обмена или скриншот экрана."""

    def __init__(self, model, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._model = model
        self._capturing = False

        self._capture_timer = QTimer(self)
        self._capture_timer.setSingleShot(True)
        self._capture_timer.setInterval(280)
        self._capture_timer.timeout.connect(self._finish_screen_capture)

        self._build_ui()

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header_wrap = QWidget(self)
        header_layout = QVBoxLayout(header_wrap)
        header_layout.setContentsMargins(18, 10, 18, 4)
        header_layout.setSpacing(0)
        header = ScreenHeader(
            T.ICON_QR,
            "Сканирование QR",
            "Изображение, буфер обмена или скриншот экрана",
            T.GRADIENT_SUCCESS,
            self,
        )
        header.close_button.setToolTip("Закрыть сканер")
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
        layout = QVBoxLayout(content)
        layout.setContentsMargins(18, 4, 18, 28)
        layout.setSpacing(14)
        layout.addWidget(self._build_hint_card())
        layout.addWidget(self._build_actions_card())
        footer = QLabel(
            "Если QR-код показан на другом устройстве или в окне браузера, удобнее сделать скриншот области "
            "с кодом (Win+Shift+S) и выбрать его кнопкой «Выбрать изображение с QR-кодом».",
            content,
        )
        footer.setFont(T.make_font(10.5, 500))
        footer.setWordWrap(True)
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        footer.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent;")
        layout.addWidget(footer)
        layout.addStretch(1)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

    def _build_hint_card(self) -> Card:
        card = Card(corner_radius=20, padding=14)
        card.body.setSpacing(8)

        title_row = QWidget(card)
        title_row.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(title_row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(8)
        row_layout.addWidget(IconLabel(T.ICON_QR, 15, T.SUCCESS))
        title = QLabel("Сканирование без камеры", title_row)
        title.setFont(T.make_font(14, 700))
        title.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        row_layout.addWidget(title)
        row_layout.addStretch(1)
        card.body.addWidget(title_row)

        lead = QLabel(
            "Подойдёт сырой текст .conf, base64 или ссылка portalwg://import?data=…",
            card,
        )
        lead.setFont(T.make_font(13, 600))
        lead.setWordWrap(True)
        lead.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent;")
        card.body.addWidget(lead)

        description = QLabel(
            "На Windows роль камеры выполняют три способа: выбрать картинку с QR-кодом, вставить изображение "
            "или текст из буфера обмена либо снять QR-код с экрана — окно на мгновение скроется, а Portal WG "
            "распознает код на скриншоте. Найденный профиль сразу сохраняется и выбирается.",
            card,
        )
        description.setFont(T.make_font(11.5, 500))
        description.setWordWrap(True)
        description.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent;")
        card.body.addWidget(description)
        return card

    def _action_button(self, title: str, icon: str, tint: str, slot) -> ActionButton:
        button = ActionButton(
            title,
            icon=icon,
            kind="secondary",
            tint=tint,
            height=46,
            radius=13,
            font_size=13,
            icon_size=13,
            tinted=True,
            bg_alpha=0.10,
            border_alpha=0.28,
        )
        button.clicked.connect(slot)
        return button

    def _build_actions_card(self) -> Card:
        card = Card(corner_radius=20, padding=14)
        card.body.setSpacing(10)
        self._pick_button = self._action_button(
            "Выбрать изображение с QR-кодом", T.ICON_IMAGE, T.CYAN, self._pick_image
        )
        self._paste_button = self._action_button(
            "Вставить из буфера обмена", T.ICON_CLIPBOARD, T.ACCENT, self._paste_clipboard
        )
        self._capture_button = self._action_button(
            "Снять QR с экрана", T.ICON_CAMERA, T.SUCCESS, self._capture_screen
        )
        card.body.addWidget(self._pick_button)
        card.body.addWidget(self._paste_button)
        card.body.addWidget(self._capture_button)
        return card

    # ---------------------------------------------------------------- Сервис

    def _alert_not_recognized(self, message: str) -> None:
        AlertDialog.show_message(self.window(), "QR-код не распознан", message)

    def _handle_payload(self, raw: Optional[str]) -> None:
        """Передаёт payload в модель. Внимание: импорт закрывает лист — после вызова self не трогаем."""
        if raw is None or not str(raw).strip():
            self._alert_not_recognized(
                "В изображении не найден QR-код. Выберите более чёткую картинку или увеличьте код."
            )
            return
        self._model.import_scanned_payload(raw)

    # ---------------------------------------------------------------- Действия

    def _pick_image(self) -> None:
        pictures = Path.home() / "Pictures"
        downloads = Path.home() / "Downloads"
        start_dir = pictures if pictures.is_dir() else (downloads if downloads.is_dir() else Path.home())
        path, _selected = QFileDialog.getOpenFileName(
            self.window(),
            "Выбрать изображение с QR-кодом",
            str(start_dir),
            "Изображения (*.png *.jpg *.jpeg *.bmp *.webp *.gif *.tif *.tiff);;Все файлы (*)",
        )
        if not path:
            return
        raw = QRCodeService.decode_qr_from_file(path)
        if not raw:
            self._alert_not_recognized(
                f"На изображении «{Path(path).name}» не найден QR-код. Убедитесь, что код виден целиком "
                "и занимает большую часть картинки."
            )
            return
        self._handle_payload(raw)

    def _paste_clipboard(self) -> None:
        clipboard = QApplication.clipboard()
        mime = clipboard.mimeData() if clipboard is not None else None
        if mime is not None and mime.hasImage():
            image = clipboard.image()
            raw = QRCodeService.decode_qr_from_qimage(image) if not image.isNull() else None
            if not raw:
                self._alert_not_recognized(
                    "В изображении из буфера обмена не найден QR-код. Скопируйте картинку с чётким QR-кодом "
                    "или выберите файл."
                )
                return
            self._handle_payload(raw)
            return
        text = clipboard.text() if clipboard is not None else ""
        if not text.strip():
            self._alert_not_recognized(
                "Буфер обмена пуст. Скопируйте изображение с QR-кодом или текст конфигурации и повторите."
            )
            return
        self._handle_payload(text)

    def _set_actions_enabled(self, enabled: bool) -> None:
        for button in (self._pick_button, self._paste_button, self._capture_button):
            button.setEnabled(enabled)

    def _capture_screen(self) -> None:
        if self._capturing:
            return
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self._alert_not_recognized("Не удалось получить доступ к экрану.")
            return
        window = self.window()
        self._capturing = True
        self._set_actions_enabled(False)
        window.hide()
        self._capture_timer.start()

    def _finish_screen_capture(self) -> None:
        self._capturing = False
        window = self.window()
        screen = QGuiApplication.primaryScreen()
        raw: Optional[str] = None
        try:
            if screen is not None:
                pixmap = screen.grabWindow(0)
                if not pixmap.isNull():
                    raw = QRCodeService.decode_qr_from_qimage(pixmap.toImage())
        except Exception:  # noqa: BLE001
            raw = None
        window.showNormal()
        window.raise_()
        window.activateWindow()
        self._set_actions_enabled(True)
        if not raw:
            self._alert_not_recognized(
                "На экране не найден QR-код. Откройте изображение с кодом на весь экран и повторите, либо "
                "выберите файл кнопкой «Выбрать изображение с QR-кодом»."
            )
            return
        self._handle_payload(raw)
