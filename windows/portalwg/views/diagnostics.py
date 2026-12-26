"""Экран диагностики (порт DiagnosticsView.swift)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import constants
from .. import theme as T
from ..logging_utils import PortalLog
from ..widgets import (
    ActionButton,
    AlertDialog,
    Card,
    Divider,
    IconLabel,
    ScreenHeader,
    StatusPill,
)


class DiagnosticsView(QWidget):
    """Состояние туннеля, движок, каталог данных и журнал событий."""

    def __init__(self, model, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._model = model
        self._log_text = ""
        self._copied = False

        self._log_timer = QTimer(self)
        self._log_timer.setInterval(1500)
        self._log_timer.timeout.connect(self._refresh_log)

        self._copy_timer = QTimer(self)
        self._copy_timer.setSingleShot(True)
        self._copy_timer.setInterval(2000)
        self._copy_timer.timeout.connect(self._reset_copy_state)

        self._build_ui()

        self._model.vpn_status_changed.connect(self._on_vpn_status_changed)
        self._model.stats_changed.connect(self._refresh_state)
        self._model.engine_version_changed.connect(self._refresh_state)
        self._model.profiles_changed.connect(self._refresh_state)
        self._model.selected_changed.connect(self._refresh_state)
        self._model.busy_changed.connect(self._refresh_state)

        self._refresh_log()
        self._refresh_state()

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
            T.ICON_DIAGNOSTICS,
            "Диагностика",
            "Состояние туннеля, сеть и журнал",
            T.GRADIENT_ACCENT,
            self,
        )
        header.close_clicked.connect(self._model.close_route)
        header_layout.addWidget(header)
        root.addWidget(header_wrap)

        # Прокручиваемая область.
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
        layout.addWidget(self._build_state_card())
        layout.addWidget(self._build_actions_card())
        layout.addWidget(self._build_log_card())
        layout.addStretch(1)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

    def _build_state_card(self) -> Card:
        card = Card(corner_radius=20, padding=14)
        card.body.setSpacing(12)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        self._status_pill = StatusPill(self._model.vpn_status, card)
        top.addWidget(self._status_pill)
        top.addStretch(1)
        version = QLabel(constants.app_version_line())
        version.setFont(T.make_font(11, 600))
        version.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent;")
        top.addWidget(version)
        card.body.addLayout(top)

        card.body.addWidget(Divider(card))

        rows = QVBoxLayout()
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(9)
        self._tunnel_value = self._add_info_row(rows, "Профиль в туннеле", "не подключён")
        self._selected_value = self._add_info_row(rows, "Выбранный профиль", "не выбран")
        self._engine_value = self._add_info_row(rows, "Сетевой движок", "доступен при подключённом туннеле", color=T.TEXT_TERTIARY)
        self._data_dir_value = self._add_info_row(rows, "Каталог данных", str(constants.data_dir()), small=True)
        self._active_conf_value = self._add_info_row(rows, "active.conf", "не найден", color=T.TEXT_TERTIARY)
        self._profiles_value = self._add_info_row(rows, "Профилей сохранено", "0")
        self._implementation_value = self._add_info_row(
            rows,
            "Реализация",
            f"amneziawg-go {constants.ENGINE_VERSION} (тег {constants.ENGINE_TAG}) · Wintun {constants.WINTUN_VERSION}",
            small=True,
        )
        card.body.addLayout(rows)
        return card

    @staticmethod
    def _add_info_row(
        rows: QVBoxLayout,
        label: str,
        value: str,
        color: str = T.TEXT_PRIMARY,
        small: bool = False,
    ) -> QLabel:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        name = QLabel(label)
        name.setFont(T.make_font(12, 500))
        name.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent;")
        name.setFixedWidth(118)
        name.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        name.setWordWrap(False)
        layout.addWidget(name, 0, Qt.AlignmentFlag.AlignTop)

        value_label = QLabel(value)
        value_label.setFont(T.make_font(10.5 if small else 12, 600, mono=small))
        value_label.setStyleSheet(f"color: {color}; background: transparent;")
        value_label.setWordWrap(True)
        value_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        value_label.setMinimumWidth(0)
        value_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(value_label, 1)
        rows.addWidget(row)
        return value_label

    @staticmethod
    def _diag_button(title: str, icon: str, tint: str, slot) -> ActionButton:
        button = ActionButton(
            title,
            icon=icon,
            kind="secondary",
            tint=tint,
            height=42,
            radius=12,
            font_size=12,
            icon_size=12,
            tinted=True,
            bg_alpha=0.10,
            border_alpha=0.28,
        )
        button.clicked.connect(slot)
        return button

    def _build_actions_card(self) -> Card:
        card = Card(corner_radius=20, padding=14)
        card.body.setSpacing(12)

        title = QLabel("Операции")
        title.setFont(T.make_font(14, 700))
        title.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        card.body.addWidget(title)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        self._refresh_button = self._diag_button("Обновить", T.ICON_REFRESH, T.CYAN, self._refresh_all)
        self._ping_button = self._diag_button("Проверить движок", T.ICON_DIAGNOSTICS, T.SUCCESS, self._ping_engine)
        self._apply_button = self._diag_button(
            "Применить профиль", T.ICON_REFRESH, T.ACCENT, self._apply_profile
        )
        self._copy_button = self._diag_button(
            "Копировать журнал", T.ICON_COPY, T.TEXT_SECONDARY, self._copy_log
        )
        grid.addWidget(self._refresh_button, 0, 0)
        grid.addWidget(self._ping_button, 0, 1)
        grid.addWidget(self._apply_button, 1, 0)
        grid.addWidget(self._copy_button, 1, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        card.body.addLayout(grid)

        self._save_button = ActionButton(
            "Сохранить лог в файл",
            icon=T.ICON_SAVE,
            kind="secondary",
            tint=T.CYAN,
            height=42,
            radius=12,
            font_size=13,
            icon_size=12,
            tinted=True,
            bg_alpha=0.10,
            border_alpha=0.28,
        )
        self._save_button.clicked.connect(self._save_log)
        card.body.addWidget(self._save_button)

        self._clear_button = ActionButton(
            "Очистить журнал",
            icon=T.ICON_DELETE,
            kind="secondary",
            tint=T.DANGER,
            height=42,
            radius=12,
            font_size=13,
            icon_size=12,
            tinted=True,
            bg_alpha=0.10,
            border_alpha=0.25,
        )
        self._clear_button.clicked.connect(self._clear_log)
        card.body.addWidget(self._clear_button)

        hint = QLabel(
            "«Применить профиль» переподключает туннель к выбранному профилю: движок amneziawg-go "
            "перезапускается с новой конфигурацией, маршруты обновляются."
        )
        hint.setFont(T.make_font(10.5, 500))
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent;")
        card.body.addWidget(hint)
        return card

    def _build_log_card(self) -> Card:
        card = Card(corner_radius=20, padding=14)
        card.body.setSpacing(10)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(IconLabel(T.ICON_DOCUMENT, 13, T.WARNING))
        title = QLabel("Журнал")
        title.setFont(T.make_font(14, 700))
        title.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        header.addWidget(title)
        header.addStretch(1)
        self._log_count_label = QLabel("0 строк")
        self._log_count_label.setFont(T.make_font(11, 600))
        self._log_count_label.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent;")
        header.addWidget(self._log_count_label)
        card.body.addLayout(header)

        self._log_edit = QPlainTextEdit(card)
        self._log_edit.setReadOnly(True)
        self._log_edit.setFixedHeight(330)
        self._log_edit.setFont(T.make_font(10, 500, mono=True))
        self._log_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self._log_edit.setPlaceholderText(
            "Журнал пока пуст. Подключите VPN или сгенерируйте WARP — события появятся здесь."
        )
        self._log_edit.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {T.FIELD}; color: {T.LOG_TEXT}; "
            "border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 14px; padding: 10px; "
            "selection-background-color: #3D7BFF; selection-color: #FFFFFF; }"
        )
        self._log_edit.setAccessibleName("Журнал событий Portal WG")
        card.body.addWidget(self._log_edit)
        return card

    # ------------------------------------------------------------- Жизненный цикл

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._refresh_log()
        self._refresh_state()
        if self._model.is_connected:
            self._model.refresh_engine_version()
        self._log_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._log_timer.stop()
        super().hideEvent(event)

    def _on_vpn_status_changed(self, _status: str) -> None:
        self._refresh_state()
        if self._model.is_connected:
            self._model.refresh_engine_version()

    # ----------------------------------------------------------------- Состояние

    def _refresh_state(self) -> None:
        model = self._model
        status = model.vpn_status
        self._status_pill.set_status(status)

        if model.connected_profile is not None and model.is_tunnel_active:
            connected = model.connected_profile
            tunnel_text = f"{connected.name} ({connected.endpoint_summary})"
        elif model.is_tunnel_active:
            tunnel_text = "подключение…"
        else:
            tunnel_text = "не подключён"
        self._set_value(self._tunnel_value, tunnel_text, T.TEXT_PRIMARY)

        selected = model.selected_profile
        self._set_value(self._selected_value, selected.name if selected is not None else "не выбран", T.TEXT_PRIMARY)

        if model.is_tunnel_active:
            version = model.engine_version
            if version:
                engine_text = version
            else:
                engine_text = "запрашиваем…" if model.is_connected else "ожидает подключения"
        else:
            engine_text = "доступен при подключённом туннеле"
        self._set_value(
            self._engine_value,
            engine_text,
            T.TEXT_TERTIARY if model.engine_version is None else T.SUCCESS,
        )

        self._set_value(self._data_dir_value, str(constants.data_dir()), T.TEXT_PRIMARY)

        active_path = constants.active_config_file()
        try:
            size = active_path.stat().st_size
            active_text = f"{active_path.name}, {size} байт"
            active_color = T.TEXT_PRIMARY
        except OSError:
            active_text = "не найден"
            active_color = T.TEXT_TERTIARY
        self._set_value(self._active_conf_value, active_text, active_color)

        self._set_value(self._profiles_value, str(len(model.profiles)), T.TEXT_PRIMARY)

        self._ping_button.setEnabled(model.is_connected)
        self._apply_button.setEnabled(model.is_connected)
        self._update_log_buttons()

    @staticmethod
    def _set_value(label: QLabel, text: str, color: str) -> None:
        if label.text() != text:
            label.setText(text)
        label.setStyleSheet(f"color: {color}; background: transparent;")

    # ----------------------------------------------------------------- Журнал

    def _refresh_log(self) -> None:
        text = PortalLog.recent_text(500)
        if text != self._log_text:
            self._log_text = text
            self._log_edit.setPlainText(text)
            if text:
                self._log_edit.moveCursor(QTextCursor.MoveOperation.End)
                self._log_edit.ensureCursorVisible()
            count = len([line for line in text.splitlines() if line.strip()])
            self._log_count_label.setText(f"{count} строк" if count else "0 строк")
            if not text and self._copied:
                self._copy_timer.stop()
                self._reset_copy_state()
            self._update_log_buttons()

    def _update_log_buttons(self) -> None:
        has_log = bool(self._log_text)
        self._copy_button.setEnabled(has_log)
        self._save_button.setEnabled(has_log)
        self._clear_button.setEnabled(has_log)

    def _copy_log(self) -> None:
        if not self._log_text:
            return
        self._model.copy_to_clipboard(self._log_text, "Журнал скопирован")
        self._copied = True
        self._copy_button.set_text("Журнал скопирован")
        self._copy_button.set_icon(T.ICON_CHECK_CIRCLE)
        self._copy_button.set_tint(T.SUCCESS)
        self._copy_timer.start()

    def _reset_copy_state(self) -> None:
        self._copied = False
        self._copy_button.set_text("Копировать журнал")
        self._copy_button.set_icon(T.ICON_COPY)
        self._copy_button.set_tint(T.TEXT_SECONDARY)

    def _save_log(self) -> None:
        if not self._log_text:
            return
        base_dir = Path.home() / "Documents"
        if not base_dir.is_dir():
            base_dir = Path.home()
        default_name = f"portalwg-log-{datetime.now():%Y%m%d-%H%M%S}.txt"
        path, _selected = QFileDialog.getSaveFileName(
            self.window(),
            "Сохранить журнал",
            str(base_dir / default_name),
            "Текстовые файлы (*.txt);;Все файлы (*)",
        )
        if not path:
            return
        try:
            Path(path).write_text(self._log_text, encoding="utf-8", newline="\n")
        except OSError as exc:
            AlertDialog.show_message(self.window(), "Не удалось сохранить журнал", str(exc))
            return
        self._model.show_toast("Журнал сохранён")

    def _clear_log(self) -> None:
        PortalLog.clear()
        self._refresh_log()

    # ---------------------------------------------------------------- Операции

    def _refresh_all(self) -> None:
        self._refresh_log()
        self._refresh_state()
        self._model.refresh_status()

    def _ping_engine(self) -> None:
        self._model.ping_extension()

    def _apply_profile(self) -> None:
        self._model.reload_selected_profile_in_tunnel()
