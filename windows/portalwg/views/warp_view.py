"""Генератор профиля Cloudflare WARP (порт WARPGeneratorView.swift)."""

from __future__ import annotations

import queue
import threading
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme as T
from ..config import PortalEndpoint
from ..runtime_stats import PortalFormat
from ..warp import (
    WARPGenerationOptions,
    WARPGenerationResult,
    WARPGenerator,
    WARPGeneratorError,
    WARPPreset,
)
from ..widgets import (
    ActionButton,
    Card,
    FormField,
    IconLabel,
    ModernMenu,
    PillBadge,
    ScreenHeader,
    ToggleSwitch,
)


class _EndpointSelector(QFrame):
    """Клик-поле выбора эндпоинта WARP (открывает ModernMenu)."""

    clicked = Signal()

    def __init__(self, text: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("warpEndpointSelector")
        self.setFixedHeight(44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._full_text = text
        self._placeholder = False
        self._build_style(enabled=True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(8)
        self._icon = IconLabel(T.ICON_GLOBE, 13, T.ACCENT)
        layout.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self._label = QLabel(text)
        self._label.setFont(T.make_font(13, 600, mono=True))
        self._label.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent; border: none;")
        self._label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._label.setMinimumWidth(0)
        layout.addWidget(self._label, 1)
        self._chevron = IconLabel(T.ICON_CHEVRON_DOWN, 11, T.TEXT_TERTIARY)
        layout.addWidget(self._chevron, 0, Qt.AlignmentFlag.AlignVCenter)

    def _build_style(self, enabled: bool) -> None:
        if enabled:
            self.setStyleSheet(
                "#warpEndpointSelector { background-color: "
                f"{T.FIELD}; border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 12px; }}"
            )
        else:
            self.setStyleSheet(
                "#warpEndpointSelector { background-color: "
                f"{T.FIELD}; border: 1px solid rgba(255, 255, 255, 0.05); border-radius: 12px; }}"
            )

    def setEnabled(self, enabled: bool) -> None:  # noqa: N802
        super().setEnabled(enabled)
        self.setCursor(Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not enabled)
        self._build_style(enabled)

    def set_endpoint(self, text: str, placeholder: bool = False) -> None:
        self._full_text = text
        self._placeholder = placeholder
        self._refresh_text()

    def _refresh_text(self) -> None:
        metrics = QFontMetrics(self._label.font())
        available = max(40, self.width() - 12 - 13 - 8 - 11 - 8 - 12 - 6)
        self._label.setText(metrics.elidedText(self._full_text, Qt.TextElideMode.ElideMiddle, available))
        color = T.TEXT_TERTIARY if self._placeholder else (T.TEXT_PRIMARY if self.isEnabled() else T.TEXT_TERTIARY)
        self._label.setStyleSheet(f"color: {color}; background: transparent; border: none;")
        self.setToolTip(self._full_text)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._refresh_text()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if (
            self.isEnabled()
            and event.button() == Qt.MouseButton.LeftButton
            and self.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class WARPGeneratorView(QWidget):
    """Лист генерации профиля Cloudflare WARP (AmneziaWG-совместимый)."""

    _CUSTOM_INDEX = len(WARPPreset.endpoints)

    def __init__(self, model, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._model = model
        self._endpoint_choice = 0  # 0..8 — пресеты, 9 — «Свой адрес…»
        self._is_generating = False
        self._result: Optional[WARPGenerationResult] = None
        self._error_message: Optional[str] = None
        self._error_card: Optional[QWidget] = None
        self._result_card: Optional[QWidget] = None
        self._worker_queue: "queue.Queue[tuple]" = queue.Queue()

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(100)
        self._poll_timer.timeout.connect(self._poll_worker)

        self._build_ui()
        self._update_endpoint_display()
        self._update_generation_state()
        self._model.busy_changed.connect(self._on_busy_changed)

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Шапка.
        header_wrap = QWidget(self)
        header_layout = QVBoxLayout(header_wrap)
        header_layout.setContentsMargins(18, 10, 18, 4)
        header_layout.setSpacing(0)
        header = ScreenHeader(
            T.ICON_BOLT,
            "Cloudflare WARP",
            "Бесплатный профиль AmneziaWG за пару секунд",
            T.GRADIENT_WARNING,
            self,
        )
        header.close_clicked.connect(self._model.close_route)
        header_layout.addWidget(header)
        root.addWidget(header_wrap)

        # Прокручиваемая область.
        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self._scroll.viewport().setAutoFillBackground(False)
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(18, 4, 18, 24)
        self._content_layout.setSpacing(14)
        self._content_layout.addWidget(self._build_intro_card())
        self._content_layout.addWidget(self._build_options_card())
        self._content_layout.addStretch(1)
        self._scroll.setWidget(content)
        root.addWidget(self._scroll, 1)

        # Нижняя панель.
        bottom = QFrame(self)
        bottom.setObjectName("warpBottomBar")
        bottom.setStyleSheet(
            "#warpBottomBar { background-color: rgba(6, 9, 19, 0.96); border: none; "
            "border-top: 1px solid rgba(255, 255, 255, 0.08); }"
        )
        bottom_layout = QVBoxLayout(bottom)
        bottom_layout.setContentsMargins(18, 12, 18, 10)
        bottom_layout.setSpacing(6)

        # Панель «Сгенерировать».
        self._gen_bar = QWidget(bottom)
        self._gen_bar.setStyleSheet("background: transparent;")
        gen_layout = QVBoxLayout(self._gen_bar)
        gen_layout.setContentsMargins(0, 0, 0, 0)
        gen_layout.setSpacing(0)
        self._generate_button = ActionButton(
            "Сгенерировать профиль WARP",
            icon=T.ICON_BOLT,
            gradient=T.GRADIENT_WARNING,
            kind="primary",
            height=50,
            radius=14,
            font_size=15,
            icon_size=14,
        )
        self._generate_button.clicked.connect(self._generate)
        gen_layout.addWidget(self._generate_button)
        bottom_layout.addWidget(self._gen_bar)

        # Панель результата.
        self._result_bar = QWidget(bottom)
        self._result_bar.setStyleSheet("background: transparent;")
        result_layout = QVBoxLayout(self._result_bar)
        result_layout.setContentsMargins(0, 0, 0, 0)
        result_layout.setSpacing(6)
        buttons_row = QHBoxLayout()
        buttons_row.setContentsMargins(0, 0, 0, 0)
        buttons_row.setSpacing(10)
        self._save_button = ActionButton(
            "Сохранить",
            icon=T.ICON_SAVE,
            kind="secondary",
            tint=T.TEXT_PRIMARY,
            height=48,
            radius=13,
            font_size=14,
            icon_size=13,
        )
        self._save_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._save_button.setMinimumWidth(124)
        self._save_button.clicked.connect(lambda: self._save(False))
        buttons_row.addWidget(self._save_button)
        self._save_connect_button = ActionButton(
            "Сохранить и подключить",
            icon=T.ICON_POWER,
            kind="primary",
            height=48,
            radius=13,
            font_size=14,
            icon_size=13,
        )
        self._save_connect_button.clicked.connect(lambda: self._save(True))
        buttons_row.addWidget(self._save_connect_button, 1)
        result_layout.addLayout(buttons_row)
        self._regen_button = ActionButton(
            "Сгенерировать другой профиль",
            icon=T.ICON_REFRESH,
            kind="ghost",
            tint=T.CYAN,
            height=30,
            radius=10,
            font_size=12,
            icon_size=10,
        )
        self._regen_button.clicked.connect(self._generate)
        result_layout.addWidget(self._regen_button)
        self._result_bar.hide()
        bottom_layout.addWidget(self._result_bar)
        root.addWidget(bottom)

    def _build_intro_card(self) -> Card:
        card = Card(corner_radius=20, padding=14)
        card.body.setSpacing(8)
        title = QLabel("Как это работает")
        title.setFont(T.make_font(14, 700))
        title.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        card.body.addWidget(title)
        text = QLabel(
            "Приложение создаёт ключевую пару Curve25519, регистрирует публичный ключ в Cloudflare WARP API, "
            "включает warp_enabled и собирает готовый .conf с параметрами обфускации AmneziaWG (Jc/Jmin/Jmax и H1–H4). "
            "Аккаунт Cloudflare WARP бесплатный; ключи генерируются только на этом устройстве."
        )
        text.setWordWrap(True)
        text.setFont(T.make_font(12, 500))
        text.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent;")
        card.body.addWidget(text)
        return card

    def _build_options_card(self) -> Card:
        card = Card(corner_radius=20, padding=14)
        card.body.setSpacing(14)

        title = QLabel("Параметры")
        title.setFont(T.make_font(14, 700))
        title.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        card.body.addWidget(title)

        # Эндпоинт.
        endpoint_block = QWidget(card)
        endpoint_block.setStyleSheet("background: transparent;")
        endpoint_layout = QVBoxLayout(endpoint_block)
        endpoint_layout.setContentsMargins(0, 0, 0, 0)
        endpoint_layout.setSpacing(6)
        endpoint_label = QLabel("Эндпоинт WARP")
        label_font = T.make_font(11, 700)
        label_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.4)
        endpoint_label.setFont(label_font)
        endpoint_label.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent; border: none;")
        endpoint_layout.addWidget(endpoint_label)
        self._selector = _EndpointSelector(WARPPreset.default_endpoint.address, endpoint_block)
        self._selector.clicked.connect(self._open_endpoint_menu)
        endpoint_layout.addWidget(self._selector)
        card.body.addWidget(endpoint_block)

        # Свой эндпоинт.
        self._custom_endpoint = FormField(
            "Свой эндпоинт",
            "162.159.192.1:2408",
            "",
            hint="Формат host:port. Порт обязателен, диапазон 1…65535.",
        )
        self._custom_endpoint.hide()
        card.body.addWidget(self._custom_endpoint)

        # Сигнатура I1.
        toggle_row = QWidget(card)
        toggle_row.setStyleSheet("background: transparent;")
        toggle_layout = QHBoxLayout(toggle_row)
        toggle_layout.setContentsMargins(0, 0, 0, 0)
        toggle_layout.setSpacing(12)
        toggle_text = QVBoxLayout()
        toggle_text.setContentsMargins(0, 0, 0, 0)
        toggle_text.setSpacing(3)
        i1_title = QLabel("Сигнатура I1 (QUIC-совместимая)")
        i1_title.setFont(T.make_font(13, 600))
        i1_title.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        toggle_text.addWidget(i1_title)
        i1_desc = QLabel(
            "Добавляет I1 из 2510 символов (~2.5 КБ). Сервер WARP её игнорирует, но конфигурацию с ней нельзя "
            "показать в QR-коде — придётся делиться файлом .conf. Без I1 конфиг занимает около 0.6 КБ и легко "
            "помещается в QR."
        )
        i1_desc.setFont(T.make_font(11, 500))
        i1_desc.setWordWrap(True)
        i1_desc.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent;")
        toggle_text.addWidget(i1_desc)
        toggle_layout.addLayout(toggle_text, 1)
        self._include_switch = ToggleSwitch(toggle_row)
        self._include_switch.setChecked(True)
        self._include_switch.setToolTip("Сигнатура I1 (QUIC-совместимая)")
        toggle_layout.addWidget(self._include_switch, 0, Qt.AlignmentFlag.AlignTop)
        card.body.addWidget(toggle_row)

        # Что попадёт в профиль.
        info_box = QFrame(card)
        info_box.setStyleSheet(
            "QFrame { background-color: rgba(255, 255, 255, 0.04); border: none; border-radius: 12px; }"
        )
        info_layout = QVBoxLayout(info_box)
        info_layout.setContentsMargins(11, 11, 11, 11)
        info_layout.setSpacing(4)
        info_title = QLabel("Что попадёт в профиль")
        info_title_font = T.make_font(11, 700)
        info_title_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.4)
        info_title.setFont(info_title_font)
        info_title.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent; border: none;")
        info_layout.addWidget(info_title)
        info_text = QLabel(
            "Jc=120 · Jmin=23 · Jmax=911 · S1=S2=0 · H1=1, H2=2, H3=3, H4=4 · MTU=1280 · "
            "DNS 1.1.1.1 / 1.0.0.1 + IPv6 · AllowedIPs 0.0.0.0/0, ::/0 · Keepalive 25 с."
        )
        info_text.setFont(T.make_font(11, 500))
        info_text.setWordWrap(True)
        info_text.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent; border: none;")
        info_layout.addWidget(info_text)
        card.body.addWidget(info_box)
        return card

    # ------------------------------------------------------------- Эндпоинт

    def _open_endpoint_menu(self) -> None:
        if self._is_generating:
            return
        items = [endpoint.address for endpoint in WARPPreset.endpoints] + ["-", "Свой адрес…"]
        menu = ModernMenu(self.window(), items, self._endpoint_choice, caption="Эндпоинт WARP")
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        menu.chosen.connect(self._on_endpoint_chosen)
        menu.popup_above(self._selector)

    def _on_endpoint_chosen(self, index: int) -> None:
        if index < 0 or index > self._CUSTOM_INDEX:
            return
        self._endpoint_choice = index
        self._update_endpoint_display()

    def _endpoint_display(self) -> str:
        if self._endpoint_choice == self._CUSTOM_INDEX:
            trimmed = self._custom_endpoint.text().strip()
            return trimmed if trimmed else "host:port"
        if 0 <= self._endpoint_choice < len(WARPPreset.endpoints):
            return WARPPreset.endpoints[self._endpoint_choice].address
        return WARPPreset.default_endpoint.address

    def _update_endpoint_display(self) -> None:
        custom = self._endpoint_choice == self._CUSTOM_INDEX
        self._custom_endpoint.setVisible(custom)
        self._selector.set_endpoint(self._endpoint_display(), placeholder=custom and not self._custom_endpoint.text().strip())

    def _selected_endpoint(self) -> str:
        if self._endpoint_choice == self._CUSTOM_INDEX:
            trimmed = self._custom_endpoint.text().strip()
            canonical = PortalEndpoint.canonical(trimmed)
            if canonical is None:
                raise ValueError(
                    f"Некорректный эндпоинт «{trimmed}». Укажите host:port, например 162.159.192.1:2408."
                )
            return canonical
        if 0 <= self._endpoint_choice < len(WARPPreset.endpoints):
            return WARPPreset.endpoints[self._endpoint_choice].address
        return WARPPreset.default_endpoint.address

    # -------------------------------------------------------------- Генерация

    def _generate(self) -> None:
        if self._is_generating:
            return
        try:
            endpoint = self._selected_endpoint()
        except ValueError as exc:
            self._set_result(None)
            self._set_error(str(exc))
            return
        self._set_error("")
        self._set_result(None)
        self._is_generating = True
        self._update_generation_state()
        options = WARPGenerationOptions(endpoint=endpoint, include_quic_signature=self._include_switch.isChecked())

        def worker() -> None:
            try:
                result = WARPGenerator(timeout=20.0, log=True).generate(options)
                self._worker_queue.put(("ok", result))
            except WARPGeneratorError as exc:
                self._worker_queue.put(("err", str(exc) or "Не удалось сгенерировать профиль WARP."))
            except Exception as exc:  # noqa: BLE001
                self._worker_queue.put(("err", str(exc) or "Не удалось сгенерировать профиль WARP."))

        threading.Thread(target=worker, name="PortalWG-WARP", daemon=True).start()
        self._poll_timer.start()

    def _poll_worker(self) -> None:
        try:
            kind, payload = self._worker_queue.get_nowait()
        except queue.Empty:
            return
        self._poll_timer.stop()
        self._is_generating = False
        if kind == "ok" and isinstance(payload, WARPGenerationResult):
            self._set_error("")
            self._set_result(payload)
        else:
            self._set_result(None)
            self._set_error(str(payload))
        self._update_generation_state()

    def _update_generation_state(self) -> None:
        generating = self._is_generating
        self._selector.setEnabled(not generating)
        self._custom_endpoint.setEnabled(not generating)
        self._include_switch.setEnabled(not generating)
        self._generate_button.setEnabled(not generating)
        if generating:
            self._generate_button.set_icon(None)
            self._generate_button.set_text("Регистрация в Cloudflare…")
        else:
            self._generate_button.set_icon(T.ICON_BOLT)
            self._generate_button.set_text(
                "Сгенерировать профиль WARP" if self._result is None else "Сгенерировать заново"
            )
        self._gen_bar.setVisible(self._result is None)
        self._result_bar.setVisible(self._result is not None)
        self._save_connect_button.setEnabled(not self._model.is_busy)

    def _on_busy_changed(self) -> None:
        self._save_connect_button.setEnabled(not self._model.is_busy)

    # ---------------------------------------------------------------- Карточки

    def _remove_card(self, widget: Optional[QWidget]) -> None:
        if widget is None:
            return
        self._content_layout.removeWidget(widget)
        widget.hide()
        widget.setParent(None)
        widget.deleteLater()

    def _set_error(self, message: str) -> None:
        text = (message or "").strip()
        self._error_message = text or None
        self._remove_card(self._error_card)
        self._error_card = None
        if not text:
            return
        card = QFrame(self)
        card.setObjectName("warpErrorCard")
        card.setStyleSheet(
            "#warpErrorCard { background-color: rgba(255, 93, 115, 0.14); "
            "border: 1px solid rgba(255, 93, 115, 0.40); border-radius: 16px; }"
        )
        layout = QHBoxLayout(card)
        layout.setContentsMargins(13, 13, 13, 13)
        layout.setSpacing(9)
        icon = IconLabel(T.ICON_WARNING, 13, T.DANGER)
        layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(3)
        title = QLabel("Не удалось сгенерировать профиль")
        title.setFont(T.make_font(13, 700))
        title.setStyleSheet(f"color: {T.ERROR_TITLE}; background: transparent; border: none;")
        text_layout.addWidget(title)
        body = QLabel(text)
        body.setFont(T.make_font(12, 500))
        body.setWordWrap(True)
        body.setStyleSheet(f"color: {T.ERROR_BODY}; background: transparent; border: none;")
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text_layout.addWidget(body)
        layout.addLayout(text_layout, 1)
        self._error_card = card
        self._content_layout.insertWidget(self._content_layout.count() - 1, card)

    def _set_result(self, result: Optional[WARPGenerationResult]) -> None:
        self._result = result
        self._remove_card(self._result_card)
        self._result_card = None
        if result is not None:
            card = self._build_result_card(result)
            self._result_card = card
            self._content_layout.insertWidget(self._content_layout.count() - 1, card)
            QTimer.singleShot(0, self, lambda: self._scroll.ensureWidgetVisible(card, 0, 20))
        self._update_generation_state()

    def _build_result_card(self, result: WARPGenerationResult) -> Card:
        card = Card(corner_radius=20, padding=14, highlighted=True)
        card.body.setSpacing(12)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(IconLabel(T.ICON_CHECK_CIRCLE, 15, T.SUCCESS))
        title = QLabel("Профиль готов")
        title.setFont(T.make_font(15, 700))
        title.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        header.addWidget(title)
        header.addStretch(1)
        if result.warp_enabled:
            header.addWidget(PillBadge("warp_enabled", T.SUCCESS, T.ICON_CHECK_CIRCLE))
        else:
            header.addWidget(PillBadge("без warp_enabled", T.WARNING, T.ICON_WARNING))
        card.body.addLayout(header)

        rows = QVBoxLayout()
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(8)
        rows.addWidget(self._info_row("Имя", result.profile_name))
        rows.addWidget(self._info_row("Эндпоинт", result.endpoint))
        rows.addWidget(self._info_row("IPv4", result.assigned_ipv4))
        rows.addWidget(self._info_row("IPv6", result.assigned_ipv6 or "не выдан"))
        rows.addWidget(self._info_row("Пир", PortalFormat.short_key(result.peer_public_key)))
        rows.addWidget(self._info_row("Сигнатура I1", "включена" if result.include_i1 else "отключена"))
        rows.addWidget(self._info_row("Размер .conf", f"{len(result.config_text.encode('utf-8'))} байт"))
        card.body.addLayout(rows)

        if result.notes:
            notes_box = QFrame(card)
            notes_box.setStyleSheet(
                "QFrame { background-color: rgba(255, 178, 36, 0.10); border: none; border-radius: 12px; }"
            )
            notes_layout = QVBoxLayout(notes_box)
            notes_layout.setContentsMargins(10, 10, 10, 10)
            notes_layout.setSpacing(4)
            for note in result.notes:
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(6)
                icon = IconLabel(T.ICON_INFO, 10, T.WARNING)
                row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
                note_label = QLabel(note)
                note_label.setFont(T.make_font(11, 500))
                note_label.setWordWrap(True)
                note_label.setStyleSheet(f"color: {T.WARNING}; background: transparent; border: none;")
                row.addWidget(note_label, 1)
                notes_layout.addLayout(row)
            card.body.addWidget(notes_box)

        config_block = QVBoxLayout()
        config_block.setContentsMargins(0, 0, 0, 0)
        config_block.setSpacing(6)
        config_header = QHBoxLayout()
        config_header.setContentsMargins(0, 0, 0, 0)
        config_header.setSpacing(6)
        config_title = QLabel("Конфигурация .conf")
        config_title_font = T.make_font(11, 700)
        config_title_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.4)
        config_title.setFont(config_title_font)
        config_title.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent;")
        config_header.addWidget(config_title)
        config_header.addStretch(1)
        copy_btn = ActionButton(
            "Копировать",
            icon=T.ICON_COPY,
            kind="ghost",
            tint=T.CYAN,
            height=26,
            radius=8,
            font_size=11,
            icon_size=10,
        )
        copy_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        copy_btn.clicked.connect(
            lambda: self._model.copy_to_clipboard(result.config_text, "Конфигурация скопирована")
        )
        config_header.addWidget(copy_btn)
        config_block.addLayout(config_header)

        viewer = QPlainTextEdit(card)
        viewer.setReadOnly(True)
        viewer.setPlainText(result.config_text)
        viewer.setFont(T.make_font(10, 500, mono=True))
        viewer.setFixedHeight(150)
        viewer.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        viewer.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {T.FIELD}; color: {T.TEXT_SECONDARY}; "
            "border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 12px; padding: 8px 10px; "
            "selection-background-color: #3D7BFF; selection-color: #FFFFFF; }"
        )
        viewer.setAccessibleName("Конфигурация .conf")
        config_block.addWidget(viewer)
        card.body.addLayout(config_block)
        return card

    @staticmethod
    def _info_row(label: str, value: str) -> QWidget:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        name = QLabel(label)
        name.setFont(T.make_font(11, 600))
        name.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent;")
        name.setFixedWidth(88)
        name.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        layout.addWidget(name, 0, Qt.AlignmentFlag.AlignTop)
        val = QLabel(value)
        val.setFont(T.make_font(12, 600, mono=True))
        val.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        val.setWordWrap(True)
        val.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        val.setMinimumWidth(0)
        val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(val, 1)
        return row

    # ---------------------------------------------------------------- Действия

    def _save(self, connect: bool) -> None:
        result = self._result
        if result is None:
            return
        self._model.save_warp_result(result, connect)
