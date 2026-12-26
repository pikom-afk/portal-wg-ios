"""Редактор профиля Portal WG (порт ProfileEditorView.swift).

Форма по всем полям WireGuard / AmneziaWG и вкладка с полным текстом `.conf`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import theme as T
from ..config import (
    PortalConfigError,
    PortalInterfaceConfiguration,
    PortalPeerConfiguration,
    PortalTunnelConfiguration,
    PortalValue,
)
from ..widgets import (
    ActionButton,
    Card,
    CircleCloseButton,
    FormField,
    FormTextArea,
    IconLabel,
)


def portal_split_tokens(raw: str) -> List[str]:
    """Разбивает ввод (запятые, пробелы, переводы строк) на список значений."""
    tokens: List[str] = []
    for chunk in (raw or "").replace(",", " ").replace("\t", " ").replace("\n", " ").replace("\r", " ").split(" "):
        value = chunk.strip()
        if value:
            tokens.append(value)
    return tokens


@dataclass
class PeerDraft:
    public_key: str = ""
    preshared_key: str = ""
    allowed_ips_text: str = ""
    endpoint: str = ""
    persistent_keepalive: str = ""

    @classmethod
    def from_peer(cls, peer: PortalPeerConfiguration) -> "PeerDraft":
        return cls(
            public_key=peer.public_key or "",
            preshared_key=peer.preshared_key or "",
            allowed_ips_text=", ".join(peer.allowed_ips),
            endpoint=peer.endpoint or "",
            persistent_keepalive=peer.persistent_keepalive or "",
        )

    def to_peer(self) -> PortalPeerConfiguration:
        peer = PortalPeerConfiguration()
        peer.public_key = self.public_key.strip()
        peer.preshared_key = PortalValue.non_empty(self.preshared_key)
        peer.allowed_ips = portal_split_tokens(self.allowed_ips_text)
        peer.endpoint = PortalValue.non_empty(self.endpoint)
        peer.persistent_keepalive = PortalValue.non_empty(self.persistent_keepalive)
        return peer


class _ErrorBanner(QFrame):
    """Красная плашка с текстом ошибки в нижней панели редактора."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setStyleSheet(
            "QFrame { background: rgba(255, 93, 115, 0.14); border: 1px solid rgba(255, 93, 115, 0.40); border-radius: 14px; }"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(9)
        icon = IconLabel(T.ICON_WARNING, 13, T.DANGER)
        icon.setFixedWidth(18)
        layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        self.label = QLabel("")
        self.label.setWordWrap(True)
        self.label.setFont(T.make_font(12, 500))
        self.label.setStyleSheet("color: #FFD0D7; background: transparent; border: none;")
        layout.addWidget(self.label, 1)
        self.hide()

    def set_message(self, message: str) -> None:
        text = (message or "").strip()
        if not text:
            self.label.setText("")
            self.hide()
            return
        self.label.setText(text)
        self.show()


class _PeerEditor(Card):
    """Карточка одного пира [Peer] в форме редактора."""

    def __init__(self, draft: PeerDraft, number: int, on_remove: Callable[[], None], parent: Optional[QWidget] = None):
        super().__init__(parent, corner_radius=20, padding=14)
        self.body.setSpacing(12)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(IconLabel(T.ICON_SERVER, 13, T.CYAN))
        title = QLabel(f"Пир {number}")
        title.setFont(T.make_font(15, 700))
        title.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        header.addWidget(title)
        header.addStretch(1)
        self.body.addLayout(header)

        self.public_key = FormField("PublicKey", "Base64, 44 символа", draft.public_key)
        self.preshared_key = FormField("PresharedKey (необязательно)", "Base64, 44 символа", draft.preshared_key)
        self.allowed_ips = FormTextArea(
            "AllowedIPs",
            "0.0.0.0/0, ::/0",
            draft.allowed_ips_text,
            height=54,
            hint="Подсети, которые идут в туннель, через запятую.",
        )
        self.body.addWidget(self.public_key)
        self.body.addWidget(self.preshared_key)
        self.body.addWidget(self.allowed_ips)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.endpoint = FormField("Endpoint", "162.159.192.1:2408", draft.endpoint)
        self.keepalive = FormField("Keepalive", "25", draft.persistent_keepalive)
        self.keepalive.setFixedWidth(92)
        row.addWidget(self.endpoint, 1)
        row.addWidget(self.keepalive, 0, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(row)

        delete_row = QHBoxLayout()
        delete_row.setContentsMargins(0, 0, 0, 0)
        delete_row.setSpacing(0)
        delete_row.addStretch(1)
        remove_btn = ActionButton(
            "Удалить пир",
            icon=T.ICON_DELETE,
            kind="secondary",
            tint=T.DANGER,
            height=32,
            radius=16,
            font_size=12,
            icon_size=11,
            tinted=True,
            bg_alpha=0.10,
            border_alpha=0.25,
        )
        remove_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        remove_btn.clicked.connect(on_remove)
        delete_row.addWidget(remove_btn)
        self.body.addLayout(delete_row)

    def to_draft(self) -> PeerDraft:
        return PeerDraft(
            public_key=self.public_key.text(),
            preshared_key=self.preshared_key.text(),
            allowed_ips_text=self.allowed_ips.text(),
            endpoint=self.endpoint.text(),
            persistent_keepalive=self.keepalive.text(),
        )

    def to_peer(self) -> PortalPeerConfiguration:
        return self.to_draft().to_peer()


class ProfileEditorView(QWidget):
    """Редактор профиля: форма и вкладка «Конфиг»."""

    MODE_FORM = "form"
    MODE_CONFIG = "config"

    def __init__(self, model, profile=None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._model = model
        self._profile = profile
        self._mode = self.MODE_FORM
        self._show_advanced = False
        self._peer_drafts: List[PeerDraft] = []
        self._peer_editors: List[_PeerEditor] = []
        self._opt_fields: Dict[str, QWidget] = {}

        self._build_ui()
        self._load_initial_state()

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Шапка.
        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 18, 18, 12)
        header_layout.setSpacing(10)
        titles = QVBoxLayout()
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(2)
        self._title_label = QLabel("Новый профиль" if self._profile is None else "Редактирование профиля")
        self._title_label.setFont(T.make_font(19, 700))
        self._title_label.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        self._subtitle_label = QLabel("")
        self._subtitle_label.setFont(T.make_font(12, 500))
        self._subtitle_label.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent;")
        titles.addWidget(self._title_label)
        titles.addWidget(self._subtitle_label)
        header_layout.addLayout(titles, 1)
        self._close_button = CircleCloseButton(self)
        self._close_button.setToolTip("Закрыть редактор")
        self._close_button.clicked.connect(self._model.close_route)
        header_layout.addWidget(self._close_button, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(header)

        # Прокручиваемая область.
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setAutoFillBackground(False)
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(18, 4, 18, 24)
        content_layout.setSpacing(14)

        # Переключатель «Форма / Конфиг».
        mode_bar = QFrame()
        mode_bar.setObjectName("editorModeBar")
        mode_bar.setStyleSheet(
            "#editorModeBar { background: rgba(17, 26, 46, 0.82); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 15px; }"
        )
        mode_layout = QHBoxLayout(mode_bar)
        mode_layout.setContentsMargins(4, 4, 4, 4)
        mode_layout.setSpacing(4)
        self._btn_form = ActionButton(
            "Форма", kind="primary", height=36, radius=11, font_size=13, weight=600
        )
        self._btn_config = ActionButton(
            "Конфиг", kind="ghost", tint=T.TEXT_SECONDARY, height=36, radius=11, font_size=13, weight=600
        )
        self._btn_form.clicked.connect(lambda: self._switch_mode(self.MODE_FORM))
        self._btn_config.clicked.connect(lambda: self._switch_mode(self.MODE_CONFIG))
        mode_layout.addWidget(self._btn_form, 1)
        mode_layout.addWidget(self._btn_config, 1)
        content_layout.addWidget(mode_bar)

        # Страница формы.
        self._form_container = QWidget()
        self._form_container.setStyleSheet("background: transparent;")
        form_layout = QVBoxLayout(self._form_container)
        form_layout.setContentsMargins(0, 0, 0, 0)
        form_layout.setSpacing(14)
        form_layout.addWidget(self._build_name_section())
        form_layout.addWidget(self._build_interface_section())
        form_layout.addWidget(self._build_obfuscation_section())
        form_layout.addWidget(self._build_extras_section())
        form_layout.addWidget(self._build_peers_section())
        content_layout.addWidget(self._form_container)

        # Страница «Конфиг».
        self._config_container = QWidget()
        self._config_container.setStyleSheet("background: transparent;")
        config_layout = QVBoxLayout(self._config_container)
        config_layout.setContentsMargins(0, 0, 0, 0)
        config_layout.setSpacing(12)
        config_card = Card(corner_radius=20, padding=14)
        config_card.body.setSpacing(12)
        self._config_area = FormTextArea(
            "Текст конфигурации .conf",
            "[Interface]\nPrivateKey = …\nAddress = 172.16.0.2/32\nDNS = 1.1.1.1\nMTU = 1280\n\n"
            "[Peer]\nPublicKey = …\nAllowedIPs = 0.0.0.0/0, ::/0\nEndpoint = 162.159.192.1:2408",
            height=360,
            hint=(
                "Поддерживаются все ключи WireGuard и AmneziaWG: Jc, Jmin, Jmax, S1–S4, H1–H4, I1–I5, "
                "HeaderProtectionKey, ContentPaddingAddition, RekeyAfterTime, RekeyTimeout, RejectAfterTime, "
                "KeepaliveTimeout, MaxHandshakeAttempts, RandomTrailers, DisableCookies."
            ),
        )
        config_card.body.addWidget(self._config_area)
        paste_btn = ActionButton(
            "Вставить из буфера обмена",
            icon=T.ICON_PASTE,
            kind="secondary",
            tint=T.CYAN,
            height=42,
            radius=13,
            font_size=13,
        )
        paste_btn.clicked.connect(self._paste_from_clipboard)
        config_card.body.addWidget(paste_btn)
        config_layout.addWidget(config_card)
        content_layout.addWidget(self._config_container)
        content_layout.addStretch(1)

        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        # Нижняя панель.
        bottom = QFrame()
        bottom.setObjectName("editorBottomBar")
        bottom.setStyleSheet(
            "#editorBottomBar { background: rgba(6, 9, 19, 0.96); border: none; border-top: 1px solid rgba(255, 255, 255, 0.08); }"
        )
        bottom_layout = QVBoxLayout(bottom)
        bottom_layout.setContentsMargins(18, 12, 18, 10)
        bottom_layout.setSpacing(10)
        self._error_banner = _ErrorBanner()
        bottom_layout.addWidget(self._error_banner)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(10)
        cancel_btn = ActionButton(
            "Отмена", kind="secondary", tint=T.TEXT_SECONDARY, height=48, radius=14, font_size=14
        )
        cancel_btn.setFixedWidth(108)
        cancel_btn.clicked.connect(self._model.close_route)
        buttons.addWidget(cancel_btn)
        self._save_button = ActionButton(
            "Сохранить профиль" if self._profile is None else "Сохранить изменения",
            icon=T.ICON_CHECK_CIRCLE,
            kind="primary",
            height=48,
            radius=14,
            font_size=15,
            icon_size=14,
        )
        self._save_button.clicked.connect(self._handle_save)
        buttons.addWidget(self._save_button, 1)
        bottom_layout.addLayout(buttons)
        root.addWidget(bottom)

    @staticmethod
    def _section_card(title: str, icon: str, tint: str) -> Card:
        card = Card(corner_radius=20, padding=14)
        card.body.setSpacing(12)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(IconLabel(icon, 13, tint))
        label = QLabel(title)
        label.setFont(T.make_font(15, 700))
        label.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        header.addWidget(label)
        header.addStretch(1)
        card.body.addLayout(header)
        return card

    @staticmethod
    def _hint_label(text: str, size: int = 10) -> QLabel:
        label = QLabel(text)
        label.setFont(T.make_font(size, 500))
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent; border: none;")
        return label

    @staticmethod
    def _row(*widgets: QWidget, spacing: int = 10) -> QHBoxLayout:
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(spacing)
        for widget in widgets:
            layout.addWidget(widget, 1)
        return layout

    def _build_name_section(self) -> Card:
        card = self._section_card("Название", T.ICON_TAG, T.ACCENT)
        self._name_field = FormField(
            "Имя профиля", "Например, WARP или Домашний сервер", mono=False
        )
        card.body.addWidget(self._name_field)
        return card

    def _build_interface_section(self) -> Card:
        card = self._section_card("Интерфейс", T.ICON_NETWORK, T.ACCENT)
        self._private_key = FormField(
            "PrivateKey",
            "Base64, 44 символа",
            hint="Закрытый ключ Curve25519. Хранится только на устройстве и никуда не отправляется.",
        )
        self._addresses = FormTextArea(
            "Address",
            "172.16.0.2/32, 2606:4700:110:…/128",
            height=58,
            hint="Через запятую или с новой строки. Без маски IPv4 получит /32, IPv6 — /128.",
        )
        self._dns = FormTextArea(
            "DNS",
            "1.1.1.1, 1.0.0.1, 2606:4700:4700::1111",
            height=58,
            hint="IP-адреса серверов и/или домены поиска через запятую.",
        )
        self._mtu = FormField("MTU", "1280")
        self._listen_port = FormField("ListenPort", "не задан")
        card.body.addWidget(self._private_key)
        card.body.addWidget(self._addresses)
        card.body.addWidget(self._dns)
        card.body.addLayout(self._row(self._mtu, self._listen_port))
        return card

    def _build_obfuscation_section(self) -> Card:
        card = self._section_card("Обфускация AmneziaWG", T.ICON_SHIELD_LOCK, T.ACCENT_SECONDARY)
        card.body.addWidget(
            self._hint_label(
                "Jc / Jmin / Jmax — параметры мусорных пакетов, S1–S4 — их размеры, H1–H4 — магические заголовки, "
                "I1–I5 — специальные пакеты. Для обычного WireGuard оставьте поля пустыми.",
                size=11,
            )
        )

        def add_opt(attr: str, field: QWidget) -> QWidget:
            self._opt_fields[attr] = field
            return field

        card.body.addLayout(
            self._row(
                add_opt("junk_packet_count", FormField("Jc", "0–128")),
                add_opt("junk_packet_min_size", FormField("Jmin", "0–1280")),
                add_opt("junk_packet_max_size", FormField("Jmax", "0–1280")),
            )
        )
        card.body.addLayout(
            self._row(
                add_opt("init_packet_junk_size", FormField("S1", "0–1280")),
                add_opt("response_packet_junk_size", FormField("S2", "0–1280")),
            )
        )
        card.body.addLayout(
            self._row(
                add_opt("cookie_reply_packet_junk_size", FormField("S3", "0–1280")),
                add_opt("transport_packet_junk_size", FormField("S4", "0–1280")),
            )
        )
        card.body.addLayout(
            self._row(
                add_opt("init_packet_magic_header", FormField("H1", "1")),
                add_opt("response_packet_magic_header", FormField("H2", "2")),
            )
        )
        card.body.addLayout(
            self._row(
                add_opt("underload_packet_magic_header", FormField("H3", "3")),
                add_opt("transport_packet_magic_header", FormField("H4", "4")),
            )
        )
        card.body.addWidget(
            self._hint_label(
                "H1–H4 — уникальные 32-битные числа (0…4294967295). Если задан хотя бы один из H1–H4, "
                "должны быть заданы все четыре."
            )
        )

        card.body.addWidget(
            add_opt(
                "special_junk1",
                FormTextArea(
                    "I1",
                    "Специальный пакет (например, QUIC-сигнатура WARP)",
                    height=70,
                    hint="До 4096 символов. Длинная сигнатура I1 может не поместиться в QR-код.",
                ),
            )
        )
        for number in range(2, 6):
            card.body.addWidget(
                add_opt(
                    f"special_junk{number}",
                    FormTextArea(f"I{number}", "Необязательно", height=52),
                )
            )
        return card

    def _build_extras_section(self) -> Card:
        card = self._section_card("Дополнительные параметры", T.ICON_SETTINGS, T.CYAN)
        self._extras_toggle = ActionButton(
            "Показать поля AmneziaWG 1.5 / WireGuard",
            icon=T.ICON_CHEVRON_DOWN,
            kind="ghost",
            tint=T.CYAN,
            height=32,
            radius=10,
            font_size=12,
            icon_size=11,
            weight=600,
        )
        self._extras_toggle.clicked.connect(self._toggle_extras)
        card.body.addWidget(self._extras_toggle)

        self._extras_body = QWidget()
        self._extras_body.setStyleSheet("background: transparent;")
        extras_layout = QVBoxLayout(self._extras_body)
        extras_layout.setContentsMargins(0, 0, 0, 0)
        extras_layout.setSpacing(12)

        def add_opt(attr: str, field: QWidget) -> None:
            self._opt_fields[attr] = field
            extras_layout.addWidget(field)

        add_opt(
            "header_protection_key",
            FormField(
                "HeaderProtectionKey",
                "Base64, 44 символа",
                hint="Ключ защиты заголовков (32 байта).",
            ),
        )
        add_opt(
            "content_padding_addition",
            FormField("ContentPaddingAddition", "Число или диапазон, например 0-128"),
        )
        add_opt("rekey_after_time", FormField("RekeyAfterTime", "120"))
        add_opt("rekey_timeout", FormField("RekeyTimeout", "5"))
        add_opt("reject_after_time", FormField("RejectAfterTime", "180"))
        add_opt("keepalive_timeout", FormField("KeepaliveTimeout", "10"))
        add_opt("max_handshake_attempts", FormField("MaxHandshakeAttempts", "18"))
        add_opt(
            "random_trailers",
            FormField("RandomTrailers", "on / off", hint="on / off, 1 / 0 или true / false."),
        )
        add_opt(
            "disable_cookies",
            FormField("DisableCookies", "on / off", hint="on / off, 1 / 0 или true / false."),
        )
        extras_layout.addStretch(1)
        self._extras_body.hide()
        card.body.addWidget(self._extras_body)
        return card

    def _build_peers_section(self) -> QWidget:
        section = QWidget()
        section.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 0)
        header.setSpacing(8)
        header.addWidget(IconLabel(T.ICON_SERVER, 13, T.SUCCESS))
        title = QLabel("Пиры")
        title.setFont(T.make_font(15, 700))
        title.setStyleSheet(f"color: {T.TEXT_PRIMARY}; background: transparent;")
        header.addWidget(title)
        self._peer_count_label = QLabel("0")
        count_font = T.make_font(11, 700)
        count_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.3)
        self._peer_count_label.setFont(count_font)
        self._peer_count_label.setStyleSheet(
            "color: #2EE6A8; background: rgba(46, 230, 168, 0.14); border-radius: 9px; padding: 2px 7px;"
        )
        header.addWidget(self._peer_count_label)
        header.addStretch(1)
        layout.addLayout(header)

        self._peers_container = QWidget()
        self._peers_container.setStyleSheet("background: transparent;")
        self._peers_layout = QVBoxLayout(self._peers_container)
        self._peers_layout.setContentsMargins(0, 0, 0, 0)
        self._peers_layout.setSpacing(12)
        layout.addWidget(self._peers_container)
        return section

    # -------------------------------------------------------- Загрузка состояния

    def _load_initial_state(self) -> None:
        profile = self._profile
        if profile is None:
            self._config_area.set_text("")
            self._apply_config_to_form(None)
            self._set_mode_ui(self.MODE_FORM)
            return
        self._name_field.set_text(profile.name)
        config = profile.configuration
        if config is not None:
            self._config_area.set_text(profile.config_text)
            self._apply_config_to_form(config)
            self._set_mode_ui(self.MODE_FORM)
        else:
            self._config_area.set_text(profile.config_text)
            self._apply_config_to_form(None)
            self._set_mode_ui(self.MODE_CONFIG)

    def _apply_config_to_form(self, config: Optional[PortalTunnelConfiguration]) -> None:
        if config is None:
            self._private_key.set_text("")
            self._addresses.set_text("")
            self._dns.set_text("")
            self._mtu.set_text("")
            self._listen_port.set_text("")
            for widget in self._opt_fields.values():
                widget.set_text("")
            self._peer_drafts = []
            self._rebuild_peers()
            return
        iface = config.interface
        self._private_key.set_text(iface.private_key or "")
        self._addresses.set_text(", ".join(iface.addresses))
        self._dns.set_text(", ".join(list(iface.dns) + list(iface.dns_search)))
        self._mtu.set_text(iface.mtu or "")
        self._listen_port.set_text(iface.listen_port or "")
        for attr, widget in self._opt_fields.items():
            widget.set_text(getattr(iface, attr, None) or "")
        self._peer_drafts = [PeerDraft.from_peer(peer) for peer in config.peers]
        self._rebuild_peers()

    # --------------------------------------------------------------- Режим формы

    def _set_mode_ui(self, mode: str) -> None:
        self._mode = mode
        if mode == self.MODE_FORM:
            self._btn_form.set_kind("primary")
            self._btn_form.set_tint(T.TEXT_PRIMARY)
            self._btn_config.set_kind("ghost")
            self._btn_config.set_tint(T.TEXT_SECONDARY)
            self._subtitle_label.setText("Все поля конфигурации WireGuard / AmneziaWG")
            self._form_container.show()
            self._config_container.hide()
        else:
            self._btn_form.set_kind("ghost")
            self._btn_form.set_tint(T.TEXT_SECONDARY)
            self._btn_config.set_kind("primary")
            self._btn_config.set_tint(T.TEXT_PRIMARY)
            self._subtitle_label.setText("Полный текст .conf в формате wg-quick")
            self._form_container.hide()
            self._config_container.show()

    def _switch_mode(self, new_mode: str) -> None:
        if new_mode == self._mode:
            return
        self._set_error("")
        if new_mode == self.MODE_CONFIG:
            self._config_area.set_text(self._compose_configuration().serialized())
            self._set_mode_ui(self.MODE_CONFIG)
        else:
            try:
                parsed = PortalTunnelConfiguration.parse(self._config_area.text())
                parsed.validate()
            except PortalConfigError as exc:
                self._set_error(f"Не удалось перейти к форме: {exc}")
                return
            self._apply_config_to_form(parsed)
            self._set_mode_ui(self.MODE_FORM)

    # ------------------------------------------------------------------- Ошибки

    def _set_error(self, message: str) -> None:
        self._error_banner.set_message(message)

    # ------------------------------------------------------------- Доп. параметры

    def _toggle_extras(self) -> None:
        self._show_advanced = not self._show_advanced
        if self._show_advanced:
            self._extras_toggle.set_text("Свернуть")
            self._extras_toggle.set_icon(T.ICON_CHEVRON_UP)
        else:
            self._extras_toggle.set_text("Показать поля AmneziaWG 1.5 / WireGuard")
            self._extras_toggle.set_icon(T.ICON_CHEVRON_DOWN)
        self._extras_body.setVisible(self._show_advanced)

    # --------------------------------------------------------------------- Пиры

    def _sync_peer_drafts(self) -> None:
        self._peer_drafts = [editor.to_draft() for editor in self._peer_editors]

    def _rebuild_peers(self) -> None:
        self._peer_editors = []
        while self._peers_layout.count():
            item = self._peers_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._peer_count_label.setText(str(len(self._peer_drafts)))

        if not self._peer_drafts:
            card = Card(corner_radius=20, padding=16)
            card.body.setSpacing(12)
            card.body.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            plus_icon = IconLabel(T.ICON_ADD, 26, T.TEXT_TERTIARY)
            card.body.addWidget(plus_icon, 0, Qt.AlignmentFlag.AlignHCenter)
            title = QLabel("Пиры не добавлены")
            title.setFont(T.make_font(14, 600))
            title.setStyleSheet(f"color: {T.TEXT_SECONDARY}; background: transparent;")
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card.body.addWidget(title, 0, Qt.AlignmentFlag.AlignHCenter)
            desc = QLabel(
                "Для подключения нужен хотя бы один сервер [Peer] с PublicKey, AllowedIPs и Endpoint."
            )
            desc.setFont(T.make_font(12, 500))
            desc.setWordWrap(True)
            desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
            desc.setStyleSheet(f"color: {T.TEXT_TERTIARY}; background: transparent;")
            card.body.addWidget(desc)
            add_btn = ActionButton(
                "Добавить пир", icon=T.ICON_ADD, kind="secondary", tint=T.CYAN, height=42, radius=13, font_size=13
            )
            add_btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            add_btn.clicked.connect(self._add_peer)
            card.body.addWidget(add_btn, 0, Qt.AlignmentFlag.AlignHCenter)
            self._peers_layout.addWidget(card)
            return

        for index, draft in enumerate(self._peer_drafts):
            editor = _PeerEditor(draft, index + 1, lambda idx=index: self._remove_peer(idx))
            self._peer_editors.append(editor)
            self._peers_layout.addWidget(editor)
        add_btn = ActionButton(
            "Добавить пир", icon=T.ICON_ADD, kind="secondary", tint=T.CYAN, height=44, radius=13, font_size=14
        )
        add_btn.clicked.connect(self._add_peer)
        self._peers_layout.addWidget(add_btn)

    def _add_peer(self) -> None:
        self._sync_peer_drafts()
        self._peer_drafts.append(PeerDraft())
        self._rebuild_peers()

    def _remove_peer(self, index: int) -> None:
        self._sync_peer_drafts()
        if 0 <= index < len(self._peer_drafts):
            self._peer_drafts.pop(index)
        self._rebuild_peers()

    # ---------------------------------------------------------------- Композиция

    def _compose_configuration(self) -> PortalTunnelConfiguration:
        iface = PortalInterfaceConfiguration()
        iface.private_key = self._private_key.text().strip()
        iface.listen_port = PortalValue.non_empty(self._listen_port.text())
        iface.mtu = PortalValue.non_empty(self._mtu.text())
        iface.addresses = portal_split_tokens(self._addresses.text())
        iface.dns = portal_split_tokens(self._dns.text())
        iface.dns_search = []
        for attr, widget in self._opt_fields.items():
            setattr(iface, attr, PortalValue.non_empty(widget.text()))
        peers = [editor.to_peer() for editor in self._peer_editors]
        return PortalTunnelConfiguration(name=None, interface=iface, peers=peers)

    # ----------------------------------------------------------- Действия формы

    def _paste_from_clipboard(self) -> None:
        clipboard = QApplication.clipboard()
        pasted = clipboard.text() if clipboard is not None else ""
        if not pasted:
            self._set_error("Буфер обмена пуст.")
            return
        self._config_area.set_text(pasted)
        self._set_error("")

    def _handle_save(self) -> None:
        self._set_error("")
        if self._mode == self.MODE_FORM:
            raw_text = self._compose_configuration().serialized()
        else:
            raw_text = self._config_area.text()
        try:
            parsed = PortalTunnelConfiguration.parse(raw_text)
            parsed.validate_for_use()
            canonical = parsed.normalized().serialized()
        except Exception as exc:  # noqa: BLE001
            self._set_error(str(exc) or "Не удалось сохранить профиль.")
            return
        editing_id = self._profile.id if self._profile is not None else None
        saved = self._model.save_profile(editing_id, self._name_field.text().strip(), canonical, "manual")
        if saved is not None:
            self._model.show_toast(f"Профиль «{saved.name}» сохранён")
            self._model.close_route()
        else:
            self._set_error("Не удалось сохранить профиль. Проверьте журнал в разделе «Диагностика».")
