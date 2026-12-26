"""Общие помощники тестов Portal WG для Windows.

Модуль настраивает offscreen-платформу Qt, добавляет каталог ``windows`` в
``sys.path`` и содержит фабрики конфигураций и тестовый двойник движка.
"""

from __future__ import annotations

import base64
import os
import sys
from pathlib import Path
from typing import List, Optional

WINDOWS_DIR = Path(__file__).resolve().parent.parent
if str(WINDOWS_DIR) not in sys.path:
    sys.path.insert(0, str(WINDOWS_DIR))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from portalwg import constants  # noqa: E402
from portalwg.runtime_stats import PortalRuntimeStats  # noqa: E402


# --------------------------------------------------------------------- Ключи


def key_from_seed(seed: int) -> str:
    """Base64-ключ из 32 байт (детерминированная последовательность)."""
    data = bytes((seed + index) % 256 for index in range(32))
    return base64.b64encode(data).decode("ascii")


PRIVATE_KEY_BYTES = bytes(range(1, 33))
PUBLIC_KEY_BYTES = bytes(range(33, 65))
PRIVATE_KEY = base64.b64encode(PRIVATE_KEY_BYTES).decode("ascii")
PUBLIC_KEY = base64.b64encode(PUBLIC_KEY_BYTES).decode("ascii")
PRESHARED_KEY = base64.b64encode(bytes(range(65, 97))).decode("ascii")


def sample_private_key() -> str:
    return PRIVATE_KEY


def sample_public_key() -> str:
    return PUBLIC_KEY


def sample_preshared_key() -> str:
    return PRESHARED_KEY


# -------------------------------------------------------------- Конфигурации


AMNEZIA_INTERFACE_LINES: List[str] = [
    "Jc = 120",
    "Jmin = 23",
    "Jmax = 911",
    "S1 = 15",
    "S2 = 16",
    "S3 = 17",
    "S4 = 18",
    "H1 = 1000001",
    "H2 = 1000002",
    "H3 = 1000003",
    "H4 = 1000004",
    "I1 = <b 0xdeadbeef>",
    "I2 = <c 0x01>",
    "I3 = <d 0x02>",
    "I4 = <e 0x03>",
    "I5 = <f 0x04>",
    f"HeaderProtectionKey = {PUBLIC_KEY}",
    "ContentPaddingAddition = 10-50",
    "RekeyAfterTime = 120",
    "RekeyTimeout = 5-10",
    "RejectAfterTime = 180",
    "KeepaliveTimeout = 10",
    "MaxHandshakeAttempts = 18",
    "RandomTrailers = on",
    "DisableCookies = off",
]


def make_config(
    *,
    amnezia: bool = False,
    endpoint: str = "162.159.192.1:2408",
    address: str = "172.16.0.2/32",
    dns: str = "1.1.1.1",
    mtu: str = "1280",
    keepalive: str = "25",
    allowed_ips: str = "0.0.0.0/0, ::/0",
    peer_count: int = 1,
    include_peer: bool = True,
    extra_interface: Optional[List[str]] = None,
    extra_peer: Optional[List[str]] = None,
    line_ending: str = "\n",
) -> str:
    """Собирает валидную конфигурацию WireGuard / AmneziaWG для тестов."""
    lines: List[str] = ["[Interface]", f"PrivateKey = {PRIVATE_KEY}"]
    if amnezia:
        lines.extend(AMNEZIA_INTERFACE_LINES)
    if address:
        lines.append(f"Address = {address}")
    if dns:
        lines.append(f"DNS = {dns}")
    if mtu:
        lines.append(f"MTU = {mtu}")
    if extra_interface:
        lines.extend(extra_interface)

    if include_peer:
        for index in range(max(1, peer_count)):
            public_key = PUBLIC_KEY if index == 0 else key_from_seed(100 + index)
            lines.extend(["", "[Peer]", f"PublicKey = {public_key}"])
            if index == 0 and extra_peer:
                lines.extend(extra_peer)
            if allowed_ips:
                lines.append(f"AllowedIPs = {allowed_ips}")
            if endpoint:
                lines.append(f"Endpoint = {endpoint}")
            if keepalive:
                lines.append(f"PersistentKeepalive = {keepalive}")
    return line_ending.join(lines) + line_ending


# -------------------------------------------------------------------- Qt / UI


def get_qapp() -> QApplication:
    """Единый QApplication на весь тестовый процесс (offscreen)."""
    app = QApplication.instance()
    if app is None:
        app = QApplication(["portalwg-tests"])
        from portalwg import theme

        theme.apply_app_theme(app)
    return app


# --------------------------------------------------------------- FakeEngine


class FakeEngine(QObject):
    """Тестовый двойник TunnelEngine с теми же сигналами и методами."""

    status_changed = Signal(str)
    stats_polled = Signal(object)
    connect_failed = Signal(str)
    unexpected_disconnect = Signal(str)

    def __init__(self, auto_connect: bool = True, auto_disconnect: bool = True, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.status = "disconnected"
        self.auto_connect = auto_connect
        self.auto_disconnect = auto_disconnect
        self.connect_calls: List[str] = []
        self.disconnect_calls = 0
        self.stats_requests = 0
        self.shutdown_calls = 0

    # --- API TunnelEngine --------------------------------------------------

    def connect(self, config_text: str) -> None:
        self.connect_calls.append(config_text)
        self.push_status("connecting")
        if self.auto_connect:
            self.push_status("connected")

    def disconnect(self) -> None:
        self.disconnect_calls += 1
        self.push_status("disconnecting")
        if self.auto_disconnect:
            self.push_status("disconnected")

    def request_stats(self) -> None:
        self.stats_requests += 1

    def shutdown(self) -> None:
        self.shutdown_calls += 1

    # --- Управление из тестов ---------------------------------------------

    def push_status(self, status: str) -> None:
        self.status = status
        self.status_changed.emit(status)

    def push_stats(self, stats: PortalRuntimeStats) -> None:
        self.stats_polled.emit(stats)


def sample_uapi_stats(
    rx_bytes: int = 1048576,
    tx_bytes: int = 524288,
    handshake: Optional[float] = None,
    *,
    listen_port: int = 51820,
    public_key_hex: Optional[str] = None,
    endpoint: str = "162.159.192.1:2408",
) -> PortalRuntimeStats:
    """Строит PortalRuntimeStats напрямую (без разбора текста UAPI)."""
    return PortalRuntimeStats.parse(
        build_uapi_stats_text(
            rx_bytes=rx_bytes,
            tx_bytes=tx_bytes,
            handshake=handshake,
            listen_port=listen_port,
            public_key_hex=public_key_hex,
            endpoint=endpoint,
        )
    )


def build_uapi_stats_text(
    rx_bytes: int = 1048576,
    tx_bytes: int = 524288,
    handshake: Optional[float] = None,
    *,
    listen_port: int = 51820,
    public_key_hex: Optional[str] = None,
    endpoint: str = "162.159.192.1:2408",
) -> str:
    lines = [f"private_key={PRIVATE_KEY_BYTES.hex()}", f"listen_port={listen_port}"]
    key_hex = public_key_hex or PUBLIC_KEY_BYTES.hex()
    lines.extend([f"public_key={key_hex}", f"endpoint={endpoint}"])
    if handshake is not None:
        seconds = int(handshake)
        nanos = int(round((handshake - seconds) * 1_000_000_000))
        lines.append(f"last_handshake_time_sec={seconds}")
        lines.append(f"last_handshake_time_nsec={nanos}")
    lines.extend(
        [
            f"rx_bytes={rx_bytes}",
            f"tx_bytes={tx_bytes}",
            "persistent_keepalive_interval=25",
            "",
            "errno=0",
            "",
            "",
        ]
    )
    return "\n".join(lines)


# ------------------------------------------------------------------- Прочее


def assert_data_dir() -> Path:
    """Проверяет, что тесты перенаправили каталог данных во временную папку."""
    data = constants.data_dir()
    assert "portalwg" in data.name.lower() or os.environ.get("PORTALWG_DATA_DIR"), data
    return data
