"""Главное окно Portal WG для Windows (порт ContentView.swift + трей)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Callable, List, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics, QFontMetricsF, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from . import constants
from . import theme as T
from .app import AppViewModel
from .runtime_stats import PortalFormat
from .widgets import (
    ActionButton,
    AlertDialog,
    Card,
    CheckIndicator,
    CircleIconButton,
    Divider,
    IconLabel,
    MetricTile,
    PillBadge,
    PowerButton,
    ProfileActionButton,
    QuickActionButton,
    SectionHeader,
    StatusPill,
    Toast,
    gradient_tile,
    rgba,
)
from .views.diagnostics import DiagnosticsView
from .views.editor import ProfileEditorView
from .views.qr_scan import QRScannerView
from .views.qr_view import QRCodeView
from .views.warp_view import WARPGeneratorView


# ------------------------------------------------------------------ Виджеты


class ElidedLabel(QLabel):
    """QLabel с однострочным обрезанием текста (многоточием) и подсказкой."""

    def __init__(
        self,
        text: str = "",
        mode: Qt.TextElideMode = Qt.TextElideMode.ElideRight,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._full_text = text or ""
        self._mode = mode
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)
        super().setText(self._full_text)
        self._refresh()

    def setText(self, text: str) -> None:  # noqa: N802
        self._full_text = text or ""
        self._refresh()

    def fullText(self) -> str:  # noqa: N802
        return self._full_text

    def sizeHint(self) -> QSize:  # noqa: N802
        metrics = QFontMetrics(self.font())
        return QSize(metrics.horizontalAdvance(self._full_text) + 2, metrics.height() + 2)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        metrics = QFontMetrics(self.font())
        return QSize(24, metrics.height() + 2)

    def _refresh(self) -> None:
        metrics = QFontMetrics(self.font())
        available = max(10, self.width() - 1)
        if self._full_text and metrics.horizontalAdvance(self._full_text) > available:
            elided = metrics.elidedText(self._full_text, self._mode, available)
            super().setText(elided)
            self.setToolTip(self._full_text)
        else:
            super().setText(self._full_text)
            self.setToolTip("")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._refresh()


class _ProfileChip(QFrame):
    """Капсула с именем текущего профиля в карточке подключения."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("profileChip")
        self.setFixedHeight(28)
        self.setStyleSheet(
            "#profileChip { background-color: rgba(255, 255, 255, 0.05); "
            "border: none; border-radius: 14px; }"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(5)
        icon = IconLabel(T.ICON_PERSON, 11, T.TEXT_SECONDARY, self)
        layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self._name_label = ElidedLabel("", Qt.TextElideMode.ElideRight, self)
        self._name_label.setFont(T.make_font(12, 600))
        self._name_label.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent; border: none;")
        layout.addWidget(self._name_label, 1, Qt.AlignmentFlag.AlignVCenter)
        self._name = ""

    def set_name(self, name: str) -> None:
        text = name or ""
        self._name = text
        self._name_label.setText(text)
        metrics = QFontMetricsF(T.make_font(12, 600))
        width = 10 + 11 + 5 + metrics.horizontalAdvance(text) + 10
        self.setFixedWidth(max(56, min(int(math.ceil(width)), 196)))


class _EndpointPill(QFrame):
    """Капсула с эндпоинтом активного подключения."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("endpointPill")
        self.setFixedHeight(30)
        self.setStyleSheet(
            "#endpointPill { background-color: rgba(255, 255, 255, 0.05); "
            "border: none; border-radius: 15px; }"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(7)
        layout.addWidget(IconLabel(T.ICON_LINK, 11, T.ACCENT, self), 0, Qt.AlignmentFlag.AlignVCenter)
        self._label = ElidedLabel("", Qt.TextElideMode.ElideMiddle, self)
        self._label.setFont(T.make_font(12, 600, mono=True))
        self._label.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent; border: none;")
        layout.addWidget(self._label, 1, Qt.AlignmentFlag.AlignVCenter)

    def set_endpoint(self, text: str) -> None:
        value = text or "—"
        self._label.setText(value)
        self._label.setToolTip(value)
        metrics = QFontMetricsF(T.make_font(12, 600, mono=True))
        width = 12 + 11 + 7 + metrics.horizontalAdvance(value) + 12
        self.setFixedWidth(max(90, min(int(math.ceil(width)), 330)))


class _ProfileCard(Card):
    """Карточка профиля в списке на главном экране (порт ProfileCard)."""

    def __init__(
        self,
        profile: Any,
        is_selected: bool,
        is_active_connection: bool,
        is_tunnel_busy: bool,
        on_select: Callable[[Any], None],
        on_toggle: Callable[[Any], None],
        on_edit: Callable[[Any], None],
        on_qr: Callable[[Any], None],
        on_share: Callable[[Any], None],
        on_delete: Callable[[Any], None],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent, corner_radius=20, padding=14, highlighted=is_selected)
        self._profile = profile
        self._on_select = on_select
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.body.setSpacing(12)

        # --- Верхняя строка: иконка, имя, эндпоинт, индикатор выбора.
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(11)

        tint = T.ACCENT_SECONDARY if profile.is_amnezia else T.CYAN
        icon_char = T.ICON_SHIELD_LOCK if profile.is_amnezia else T.ICON_GLOBE
        icon_tile = QLabel(icon_char, self)
        icon_tile.setFixedSize(40, 40)
        icon_tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_tile.setFont(T.icon_font(17))
        icon_tile.setStyleSheet(
            f"background-color: {rgba(tint, 0.14)}; color: {tint}; border: none; border-radius: 12px;"
        )
        top.addWidget(icon_tile, 0, Qt.AlignmentFlag.AlignTop)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(4)

        name_label = QLabel(profile.name, self)
        name_label.setTextFormat(Qt.TextFormat.PlainText)
        name_label.setFont(T.make_font(16, 600))
        name_label.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent; border: none;")
        name_label.setWordWrap(True)
        name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        name_label.setMinimumWidth(0)
        text_col.addWidget(name_label)

        endpoint_label = ElidedLabel(profile.endpoint_summary, Qt.TextElideMode.ElideMiddle, self)
        endpoint_label.setFont(T.make_font(12, 500, mono=True))
        endpoint_label.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent; border: none;")
        text_col.addWidget(endpoint_label)
        top.addLayout(text_col, 1)

        top.addWidget(CheckIndicator(is_selected, self), 0, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(top)

        # --- Бейджи.
        badges = QHBoxLayout()
        badges.setContentsMargins(0, 0, 0, 0)
        badges.setSpacing(6)
        if profile.source == "warp":
            badges.addWidget(PillBadge("WARP", T.WARNING, T.ICON_BOLT, self))
        if profile.is_amnezia:
            badges.addWidget(PillBadge("AmneziaWG", T.ACCENT_SECONDARY, T.ICON_LOCK, self))
        if is_active_connection:
            badges.addWidget(PillBadge("Активен", T.SUCCESS, T.ICON_SHIELD, self))
        if profile.source == "qr":
            badges.addWidget(PillBadge("QR", T.CYAN, T.ICON_QR, self))
        badges.addStretch(1)
        self.body.addLayout(badges)

        # --- Метаданные: пиры и дата изменения.
        meta = QHBoxLayout()
        meta.setContentsMargins(0, 0, 0, 0)
        meta.setSpacing(14)

        peers_row = QHBoxLayout()
        peers_row.setContentsMargins(0, 0, 0, 0)
        peers_row.setSpacing(5)
        peers_row.addWidget(IconLabel(T.ICON_NETWORK, 10, T.TEXT_TERTIARY, self))
        peers_label = QLabel(f"Пиров: {profile.peer_count}", self)
        peers_label.setFont(T.make_font(11, 500))
        peers_label.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent; border: none;")
        peers_row.addWidget(peers_label)
        meta.addLayout(peers_row)

        date_row = QHBoxLayout()
        date_row.setContentsMargins(0, 0, 0, 0)
        date_row.setSpacing(5)
        date_row.addWidget(IconLabel(T.ICON_CLOCK, 10, T.TEXT_TERTIARY, self))
        date_label = ElidedLabel(T.format_medium_date(profile.updated_at_ts), Qt.TextElideMode.ElideRight, self)
        date_label.setFont(T.make_font(11, 500))
        date_label.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent; border: none;")
        date_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        date_label.setToolTip("")
        date_row.addWidget(date_label)
        meta.addLayout(date_row)
        meta.addStretch(1)
        self.body.addLayout(meta)

        self.body.addWidget(Divider(self))

        # --- Действия.
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(7)

        connect_title = "Отключить" if is_active_connection else "Подключить"
        toggle_button = ActionButton(
            connect_title,
            icon=T.ICON_STOP if is_active_connection else T.ICON_PLAY,
            gradient=T.GRADIENT_DANGER if is_active_connection else T.GRADIENT_ACCENT,
            kind="primary_danger" if is_active_connection else "primary",
            height=34,
            radius=17,
            font_size=12,
            icon_size=10,
            weight=600,
            parent=self,
        )
        toggle_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        toggle_button.setEnabled(not is_tunnel_busy)
        toggle_button.setToolTip(f"{connect_title} профиль {profile.name}")
        toggle_button.setAccessibleName(f"{connect_title} профиль {profile.name}")
        toggle_button.clicked.connect(lambda _=False: on_toggle(profile))
        actions.addWidget(toggle_button, 0, Qt.AlignmentFlag.AlignVCenter)
        actions.addStretch(1)

        for icon, title, tint_color, handler in (
            (T.ICON_QR, "QR-код профиля", T.CYAN, on_qr),
            (T.ICON_SHARE, "Поделиться .conf", T.ACCENT, on_share),
            (T.ICON_SETTINGS, "Изменить профиль", T.TEXT_SECONDARY, on_edit),
            (T.ICON_DELETE, "Удалить профиль", T.DANGER, on_delete),
        ):
            button = ProfileActionButton(icon, title, tint_color, self)
            button.clicked.connect(lambda _=False, h=handler: h(profile))
            actions.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.body.addLayout(actions)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._on_select is not None:
            self._on_select(self._profile)
            event.accept()
            return
        super().mousePressEvent(event)


class _EmptyProfilesView(Card):
    """Пустое состояние списка профилей (порт EmptyProfilesView)."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent, corner_radius=20, padding=18)
        self.body.setSpacing(12)
        self.body.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        circle = QLabel(T.ICON_DOCUMENT, self)
        circle.setFixedSize(64, 64)
        circle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        circle.setFont(T.icon_font(26))
        circle.setStyleSheet(
            f"background-color: {rgba(T.ACCENT, 0.12)}; color: {T.ACCENT}; "
            "border: none; border-radius: 32px;"
        )
        self.body.addWidget(circle, 0, Qt.AlignmentFlag.AlignHCenter)

        title = QLabel("Пока нет профилей", self)
        title.setFont(T.make_font(16, 600))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent; border: none;")
        self.body.addWidget(title)

        description = QLabel(
            "Сгенерируйте бесплатный Cloudflare WARP, импортируйте файл .conf или QR-код "
            "либо создайте конфигурацию AmneziaWG вручную.",
            self,
        )
        description.setFont(T.make_font(13, 400))
        description.setWordWrap(True)
        description.setAlignment(Qt.AlignmentFlag.AlignCenter)
        description.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent; border: none;")
        self.body.addWidget(description)


class MissingPage(QWidget):
    """Заглушка листа, если профиль исчез между открытием и отрисовкой."""

    def __init__(self, model: AppViewModel, message: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._model = model
        self.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(16)
        layout.addStretch(1)

        icon = IconLabel(T.ICON_WARNING, 34, T.WARNING, self)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignHCenter)

        label = QLabel(message, self)
        label.setFont(T.make_font(15, 500))
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent;")
        layout.addWidget(label)

        button = ActionButton("Закрыть", kind="primary", height=44, radius=13, font_size=14, parent=self)
        button.setFixedWidth(200)
        button.clicked.connect(lambda _=False: self._model.close_route())
        layout.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)


# --------------------------------------------------------------- Главное окно


class MainWindow(QMainWindow):
    """Главное окно Portal WG: главный экран, листы-маршруты, трей и drag&drop."""

    def __init__(self, model: AppViewModel):
        super().__init__()
        self._model = model
        self._quitting = False
        self._hidden_to_tray = False
        self._tray_hint_shown = False
        self._tray: Optional[QSystemTrayIcon] = None
        self._tray_menu: Optional[QMenu] = None
        self._tray_connect_action = None
        self._tray_disconnect_action = None

        self.setWindowTitle("Portal WG")
        icon = QIcon(str(constants.asset_path("portalwg.ico")))
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.resize(480, 880)
        self.setMinimumSize(430, 640)
        self.setAcceptDrops(True)

        self._root = T.RootWidget(self)
        self.setCentralWidget(self._root)
        root_layout = QVBoxLayout(self._root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self._stack = QStackedWidget(self._root)
        self._stack.setStyleSheet("QStackedWidget { background: transparent; border: none; }")
        root_layout.addWidget(self._stack)

        self._home_page = self._build_home_page()
        self._stack.addWidget(self._home_page)
        self._page: QWidget = self._home_page

        self._toast = Toast(self._root)
        self._toast.raise_()

        self._setup_tray()
        self._connect_model()
        self._refresh_all()

    # ------------------------------------------------------------- Построение

    def _build_home_page(self) -> QWidget:
        page = QWidget(self._stack)
        page.setStyleSheet("background: transparent;")
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)

        scroll = QScrollArea(page)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setAutoFillBackground(False)

        content = QWidget()
        content.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(18, 10, 18, 36)
        layout.setSpacing(16)

        layout.addWidget(self._build_header(content))
        layout.addWidget(self._build_connection_card(content))

        stats_layout = QGridLayout()
        stats_layout.setContentsMargins(0, 0, 0, 0)
        stats_layout.setHorizontalSpacing(10)
        stats_layout.setVerticalSpacing(10)
        self._rx_tile = MetricTile(T.ICON_DOWNLOAD, "Принято", "—", T.SUCCESS, content)
        self._tx_tile = MetricTile(T.ICON_UPLOAD, "Отправлено", "—", T.CYAN, content)
        self._hs_tile = MetricTile(T.ICON_REFRESH, "Хендшейк", "—", T.ACCENT_SECONDARY, content)
        self._session_tile = MetricTile(T.ICON_CLOCK, "Сессия", "00:00", T.WARNING, content)
        stats_layout.addWidget(self._rx_tile, 0, 0)
        stats_layout.addWidget(self._tx_tile, 0, 1)
        stats_layout.addWidget(self._hs_tile, 1, 0)
        stats_layout.addWidget(self._session_tile, 1, 1)
        stats_layout.setColumnStretch(0, 1)
        stats_layout.setColumnStretch(1, 1)
        layout.addLayout(stats_layout)

        quick_layout = QHBoxLayout()
        quick_layout.setContentsMargins(0, 0, 0, 0)
        quick_layout.setSpacing(10)
        warp_button = QuickActionButton(T.ICON_BOLT, "WARP", "Cloudflare", T.GRADIENT_WARNING, content)
        warp_button.clicked.connect(lambda _=False: self._model.open_route("warp"))
        import_button = QuickActionButton(T.ICON_DOWNLOAD, "Импорт", ".conf / текст", T.GRADIENT_ACCENT, content)
        import_button.clicked.connect(lambda _=False: self._pick_import_files())
        scan_button = QuickActionButton(T.ICON_QR, "QR-код", "Сканировать", T.GRADIENT_SUCCESS, content)
        scan_button.clicked.connect(lambda _=False: self._model.open_route("scanner"))
        quick_layout.addWidget(warp_button)
        quick_layout.addWidget(import_button)
        quick_layout.addWidget(scan_button)
        layout.addLayout(quick_layout)

        layout.addWidget(self._build_profiles_section(content))
        layout.addWidget(self._build_footer(content))

        scroll.setWidget(content)
        page_layout.addWidget(scroll)
        return page

    def _build_header(self, parent: QWidget) -> QWidget:
        header = QWidget(parent)
        header.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(12)

        layout.addWidget(gradient_tile(T.ICON_NETWORK, 44, 14, T.GRADIENT_ACCENT, 19), 0, Qt.AlignmentFlag.AlignVCenter)

        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(1)
        brand = QLabel("PORTAL", header)
        brand_font = T.make_font(11, 800)
        brand_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3.5)
        brand.setFont(brand_font)
        brand.setStyleSheet(f"color: {T.ACCENT}; background: transparent; border: none;")
        titles.addWidget(brand)
        app_title = QLabel("Portal WG", header)
        app_title.setFont(T.make_font(25, 700))
        app_title.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent; border: none;")
        titles.addWidget(app_title)
        layout.addLayout(titles)
        layout.addStretch(1)

        self._diag_button = CircleIconButton(
            T.ICON_DIAGNOSTICS,
            diameter=42,
            icon_size=17,
            tint=T.TEXT_SECONDARY,
            bg_color=T.CARD,
            bg_alpha=0.85,
            parent=header,
        )
        self._diag_button.setToolTip("Диагностика")
        self._diag_button.setAccessibleName("Диагностика")
        self._diag_button.clicked.connect(lambda _=False: self._model.open_route("diagnostics"))
        layout.addWidget(self._diag_button, 0, Qt.AlignmentFlag.AlignVCenter)
        return header

    def _build_connection_card(self, parent: QWidget) -> Card:
        card = Card(parent, corner_radius=26, padding=18)
        card.body.setSpacing(12)
        self._conn_card = card

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        self._status_pill = StatusPill(self._model.vpn_status, card)
        top.addWidget(self._status_pill)
        top.addStretch(1)
        self._profile_chip = _ProfileChip(card)
        self._profile_chip.hide()
        top.addWidget(self._profile_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        card.body.addLayout(top)

        self._power_button = PowerButton(card)
        self._power_button.clicked.connect(self._model.toggle_connection)
        card.body.addWidget(self._power_button, 0, Qt.AlignmentFlag.AlignHCenter)

        text_box = QVBoxLayout()
        text_box.setContentsMargins(0, 0, 0, 0)
        text_box.setSpacing(5)
        self._headline_label = QLabel("VPN отключён", card)
        self._headline_label.setFont(T.make_font(19, 700))
        self._headline_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._headline_label.setWordWrap(True)
        self._headline_label.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent; border: none;")
        text_box.addWidget(self._headline_label)

        self._subtitle_label = QLabel("", card)
        self._subtitle_label.setFont(T.make_font(13, 500))
        self._subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._subtitle_label.setWordWrap(True)
        self._subtitle_label.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent; border: none;")
        text_box.addWidget(self._subtitle_label)
        card.body.addLayout(text_box)

        self._endpoint_pill = _EndpointPill(card)
        self._endpoint_pill.hide()
        card.body.addWidget(self._endpoint_pill, 0, Qt.AlignmentFlag.AlignHCenter)
        return card

    def _build_profiles_section(self, parent: QWidget) -> QWidget:
        section = QWidget(parent)
        section.setStyleSheet("background: transparent;")
        section_layout = QVBoxLayout(section)
        section_layout.setContentsMargins(0, 0, 0, 0)
        section_layout.setSpacing(12)

        self._create_button = ActionButton(
            "Создать",
            icon=T.ICON_ADD,
            kind="primary",
            height=34,
            radius=17,
            font_size=12,
            icon_size=11,
            weight=600,
            parent=section,
        )
        self._create_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._create_button.setToolTip("Создать профиль вручную")
        self._create_button.setAccessibleName("Создать профиль вручную")
        self._create_button.clicked.connect(lambda _=False: self._model.open_route("new"))

        self._profiles_header = SectionHeader(
            "Профили",
            "Нет сохранённых конфигураций",
            trailing=self._create_button,
            parent=section,
        )
        section_layout.addWidget(self._profiles_header)

        self._profiles_layout = QVBoxLayout()
        self._profiles_layout.setContentsMargins(0, 0, 0, 0)
        self._profiles_layout.setSpacing(12)
        section_layout.addLayout(self._profiles_layout)
        return section

    def _build_footer(self, parent: QWidget) -> QWidget:
        footer = QWidget(parent)
        footer.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(footer)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(4)
        first = QLabel("Portal WG · ядро AmneziaWG (amneziawg-go + Wintun)", footer)
        first.setFont(T.make_font(11, 500))
        first.setAlignment(Qt.AlignmentFlag.AlignCenter)
        first.setWordWrap(True)
        first.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent; border: none;")
        layout.addWidget(first)
        second = QLabel(f"{constants.app_version_line()} · профили хранятся только на устройстве", footer)
        second.setFont(T.make_font(10, 500))
        second.setAlignment(Qt.AlignmentFlag.AlignCenter)
        second.setWordWrap(True)
        second.setStyleSheet(f"color: {rgba(T.TEXT_TERTIARY, 0.8)}; background: transparent; border: none;")
        layout.addWidget(second)
        return footer

    # ------------------------------------------------------------------- Трей

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = QIcon(str(constants.asset_path("portalwg.ico")))
        if icon.isNull():
            icon = self.windowIcon()
        tray = QSystemTrayIcon(icon, self)
        tray.setToolTip("Portal WG")

        menu = QMenu(self)
        open_action = menu.addAction("Открыть Portal WG")
        open_action.triggered.connect(lambda _=False: self._restore_from_tray())
        self._tray_connect_action = menu.addAction("Подключить")
        self._tray_connect_action.triggered.connect(lambda _=False: self._model.connect_selected())
        self._tray_disconnect_action = menu.addAction("Отключить")
        self._tray_disconnect_action.triggered.connect(lambda _=False: self._model.disconnect_selected())
        menu.addSeparator()
        quit_action = menu.addAction("Выход")
        quit_action.triggered.connect(lambda _=False: self._quit_app())
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)

        self._tray_menu = menu
        self._tray = tray
        tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._restore_from_tray()

    def _restore_from_tray(self) -> None:
        self._hidden_to_tray = False
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _update_tray_actions(self) -> None:
        if self._tray is None:
            return
        active = self._model.is_tunnel_active
        busy = self._model.is_busy
        if self._tray_connect_action is not None:
            self._tray_connect_action.setEnabled(not busy and not active)
        if self._tray_disconnect_action is not None:
            self._tray_disconnect_action.setEnabled(not busy and active)

    def _quit_app(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        if self._tray is not None:
            self._tray.hide()
        self._model.shutdown()
        QApplication.quit()

    # ---------------------------------------------------------- Связи с моделью

    def _connect_model(self) -> None:
        model = self._model
        model.profiles_changed.connect(self._on_profiles_changed)
        model.selected_changed.connect(self._on_profiles_changed)
        model.vpn_status_changed.connect(self._on_vpn_status_changed)
        model.stats_changed.connect(self._refresh_stats)
        model.busy_changed.connect(self._on_busy_changed)
        model.engine_version_changed.connect(self._on_engine_version_changed)
        model.now_changed.connect(self._refresh_stats)
        model.toast_requested.connect(self._toast.show_message)
        model.alert_requested.connect(self._on_alert)
        model.route_changed.connect(self._on_route_changed)

    def _on_profiles_changed(self) -> None:
        self._refresh_profiles()
        self._refresh_home()

    def _on_vpn_status_changed(self, _status: str) -> None:
        self._refresh_home()
        self._refresh_profiles()
        self._update_tray_actions()

    def _on_busy_changed(self) -> None:
        self._refresh_home()
        self._refresh_profiles()
        self._update_tray_actions()

    def _on_engine_version_changed(self) -> None:
        # Версия движка отображается на экране диагностики; главный экран не требует обновления.
        pass

    def _refresh_all(self) -> None:
        self._refresh_profiles()
        self._refresh_home()
        self._update_tray_actions()

    # ------------------------------------------------------------ Главный экран

    def _refresh_home(self) -> None:
        model = self._model
        status = model.vpn_status
        self._status_pill.set_status(status)
        self._power_button.set_state(status, model.is_busy)
        self._conn_card.set_highlighted(model.is_tunnel_active)

        name = model.current_profile_name
        if name:
            self._profile_chip.set_name(name)
            self._profile_chip.show()
        else:
            self._profile_chip.hide()

        endpoint_profile = model.connected_profile or model.selected_profile
        if status == "connected" and endpoint_profile is not None:
            self._endpoint_pill.set_endpoint(endpoint_profile.endpoint_summary)
            self._endpoint_pill.show()
        else:
            self._endpoint_pill.hide()

        self._refresh_home_texts()
        self._refresh_stats_values()

    def _headline_text(self) -> str:
        model = self._model
        if model.is_busy and model.busy_message:
            return model.busy_message
        status = model.vpn_status
        if status == "connected":
            return "Защищённое соединение активно"
        if status in ("connecting", "reasserting"):
            return "Устанавливаем соединение…"
        if status == "disconnecting":
            return "Отключаем туннель…"
        return "VPN отключён"

    def _subtitle_text(self) -> str:
        model = self._model
        if model.is_busy and model.busy_message:
            busy = model.busy_message
            if busy == "Подключение…":
                return "Сохраняем настройки и запускаем туннель AmneziaWG."
            if busy == "Отключение…":
                return "Останавливаем сетевой туннель."
            return "Переключаем туннель на выбранный профиль."
        status = model.vpn_status
        if status == "connected":
            duration = PortalFormat.session_duration(model.status_since, model.now)
            handshake = model.stats.latest_handshake if model.stats is not None else None
            if handshake is not None and handshake > 0:
                return f"Сессия {duration} · хендшейк {PortalFormat.handshake_age(handshake, model.now)}"
            return f"Сессия {duration} · ожидаем первый хендшейк…"
        if status in ("connecting", "reasserting"):
            return "Движок amneziawg-go поднимает интерфейс Wintun и применяет маршруты."
        if status == "disconnecting":
            return "Останавливаем сетевой туннель."
        name = model.current_profile_name
        if name:
            return f"Нажмите кнопку, чтобы подключить профиль «{name}»."
        return "Добавьте профиль, чтобы подключиться."

    def _refresh_home_texts(self) -> None:
        headline = self._headline_text()
        if self._headline_label.text() != headline:
            self._headline_label.setText(headline)
        subtitle = self._subtitle_text()
        if self._subtitle_label.text() != subtitle:
            self._subtitle_label.setText(subtitle)

    def _refresh_stats_values(self) -> None:
        model = self._model
        if model.is_connected:
            stats = model.stats
            rx = stats.total_rx_bytes if stats is not None else 0
            tx = stats.total_tx_bytes if stats is not None else 0
            handshake = stats.latest_handshake if stats is not None else None
            self._rx_tile.set_value(PortalFormat.bytes(rx))
            self._tx_tile.set_value(PortalFormat.bytes(tx))
            self._hs_tile.set_value(PortalFormat.handshake_age(handshake, model.now))
            self._session_tile.set_value(PortalFormat.session_duration(model.status_since, model.now))
        else:
            self._rx_tile.set_value("—")
            self._tx_tile.set_value("—")
            self._hs_tile.set_value("—")
            self._session_tile.set_value("00:00")

    def _refresh_stats(self) -> None:
        self._refresh_stats_values()
        self._refresh_home_texts()

    # ---------------------------------------------------------------- Профили

    def _clear_profiles_layout(self) -> None:
        while self._profiles_layout.count():
            item = self._profiles_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _refresh_profiles(self) -> None:
        model = self._model
        self._clear_profiles_layout()
        if not model.profiles:
            self._profiles_header.set_subtitle("Нет сохранённых конфигураций")
            self._profiles_layout.addWidget(_EmptyProfilesView())
            return
        self._profiles_header.set_subtitle(
            f"Сохранено: {len(model.profiles)} · нажмите на карточку, чтобы выбрать"
        )
        is_tunnel_busy = model.is_busy or model.vpn_status == "disconnecting"
        for profile in model.profiles:
            is_selected = model.selected_profile is not None and model.selected_profile.id == profile.id
            is_active = (
                model.connected_profile_id is not None
                and model.connected_profile_id.upper() == profile.id.upper()
                and model.is_tunnel_active
            )
            card = _ProfileCard(
                profile,
                is_selected,
                is_active,
                is_tunnel_busy,
                on_select=self._select_profile_from_card,
                on_toggle=self._toggle_profile,
                on_edit=self._edit_profile,
                on_qr=self._show_profile_qr,
                on_share=self._share_profile,
                on_delete=self._request_delete,
            )
            self._profiles_layout.addWidget(card)

    def _select_profile_from_card(self, profile: Any) -> None:
        self._model.select_profile(profile.id)

    def _toggle_profile(self, profile: Any) -> None:
        model = self._model
        is_active = (
            model.connected_profile_id is not None
            and model.connected_profile_id.upper() == profile.id.upper()
            and model.is_tunnel_active
        )
        if is_active:
            model.disconnect_selected()
        else:
            model.connect(profile)

    def _edit_profile(self, profile: Any) -> None:
        self._model.open_route("edit", profile.id)

    def _show_profile_qr(self, profile: Any) -> None:
        self._model.open_route("qr", profile.id)

    def _share_profile(self, profile: Any) -> None:
        self._model.export_conf_file(self, profile)

    def _request_delete(self, profile: Any) -> None:
        confirmed = AlertDialog.confirm(
            self,
            "Удалить профиль?",
            self._model.delete_prompt_text(profile),
            confirm_text="Удалить",
            cancel_text="Отмена",
            destructive=True,
        )
        if confirmed:
            self._model.confirm_delete(profile.id)

    def _pick_import_files(self) -> None:
        documents = Path.home() / "Documents"
        downloads = Path.home() / "Downloads"
        start_dir = downloads if downloads.is_dir() else (documents if documents.is_dir() else Path.home())
        paths, _selected = QFileDialog.getOpenFileNames(
            self,
            "Импорт конфигураций",
            str(start_dir),
            "Конфигурации WireGuard/AmneziaWG (*.conf *.txt);;Все файлы (*)",
        )
        if paths:
            self._model.import_files(paths)

    # ---------------------------------------------------------------- Алерты

    def _on_alert(self, title: str, message: str) -> None:
        if self._hidden_to_tray:
            self._restore_from_tray()
        AlertDialog.show_message(self, title, message)

    # --------------------------------------------------------------- Маршруты

    def _on_route_changed(self) -> None:
        route = self._model.route
        if self._page is not self._home_page:
            old_page = self._page
            self._stack.removeWidget(old_page)
            old_page.hide()
            old_page.setParent(None)
            old_page.deleteLater()
            self._page = self._home_page
        if route is None:
            self._stack.setCurrentWidget(self._home_page)
            self._refresh_all()
            return
        kind, payload = route
        page = self._build_route_page(kind, payload)
        self._stack.addWidget(page)
        self._stack.setCurrentWidget(page)
        self._page = page

    def _build_route_page(self, kind: str, payload: Any) -> QWidget:
        if kind == "new":
            return ProfileEditorView(self._model, None, self._stack)
        if kind in ("edit", "qr"):
            profile = self._model.profile(payload)
            if profile is None:
                return MissingPage(
                    self._model,
                    "Профиль не найден — возможно, он был удалён.",
                    self._stack,
                )
            if kind == "edit":
                return ProfileEditorView(self._model, profile, self._stack)
            return QRCodeView(self._model, profile, self._stack)
        if kind == "warp":
            return WARPGeneratorView(self._model, self._stack)
        if kind == "scanner":
            return QRScannerView(self._model, self._stack)
        if kind == "diagnostics":
            return DiagnosticsView(self._model, self._stack)
        return MissingPage(self._model, "Раздел недоступен.", self._stack)

    # ------------------------------------------------------- События и drag&drop

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._toast.isVisible():
            self._toast.reposition()

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        mime = event.mimeData()
        if mime is not None and mime.hasUrls() and any(url.isLocalFile() for url in mime.urls()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        mime = event.mimeData()
        if mime is not None and mime.hasUrls() and any(url.isLocalFile() for url in mime.urls()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        mime = event.mimeData()
        paths: List[str] = []
        if mime is not None and mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile():
                    paths.append(url.toLocalFile())
        if paths:
            event.acceptProposedAction()
            self._model.import_files(paths)
        else:
            event.ignore()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._quitting or self._tray is None:
            self._quit_app()
            event.accept()
            return
        event.ignore()
        self._hidden_to_tray = True
        self.hide()
        if not self._tray_hint_shown:
            self._tray_hint_shown = True
            self._tray.showMessage(
                "Portal WG",
                "Приложение свёрнуто в трей. Туннель продолжает работать; для полного выхода выберите «Выход».",
                QSystemTrayIcon.MessageIcon.Information,
                3500,
            )
