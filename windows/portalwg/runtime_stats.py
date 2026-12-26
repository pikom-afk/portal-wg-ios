"""Статистика туннеля из UAPI-ответа amneziawg-go и форматирование значений."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class PortalPeerRuntimeStats:
    public_key_hex: str = ""
    endpoint: Optional[str] = None
    last_handshake: Optional[float] = None  # epoch seconds
    rx_bytes: int = 0
    tx_bytes: int = 0
    persistent_keepalive: Optional[str] = None


@dataclass
class PortalRuntimeStats:
    listen_port: Optional[int] = None
    peers: List[PortalPeerRuntimeStats] = field(default_factory=list)

    @property
    def total_rx_bytes(self) -> int:
        return sum(p.rx_bytes for p in self.peers)

    @property
    def total_tx_bytes(self) -> int:
        return sum(p.tx_bytes for p in self.peers)

    @property
    def latest_handshake(self) -> Optional[float]:
        values = [p.last_handshake for p in self.peers if p.last_handshake is not None]
        return max(values) if values else None

    def has_recent_handshake(self, now: Optional[float] = None, max_age: float = 180.0) -> bool:
        latest = self.latest_handshake
        if latest is None:
            return False
        current = time.time() if now is None else now
        return (current - latest) <= max_age

    @property
    def primary_peer(self) -> Optional[PortalPeerRuntimeStats]:
        if not self.peers:
            return None
        return max(
            self.peers,
            key=lambda p: p.last_handshake if p.last_handshake is not None else float("-inf"),
        )

    @staticmethod
    def parse(uapi: str) -> "PortalRuntimeStats":
        stats = PortalRuntimeStats()
        current: Optional[PortalPeerRuntimeStats] = None
        handshake_seconds = 0
        handshake_nanos = 0

        def flush_peer() -> None:
            nonlocal current, handshake_seconds, handshake_nanos
            if current is not None:
                if handshake_seconds != 0:
                    current.last_handshake = handshake_seconds + handshake_nanos / 1_000_000_000.0
                stats.peers.append(current)
            current = None
            handshake_seconds = 0
            handshake_nanos = 0

        normalized = (uapi or "").replace("\r\n", "\n")
        for raw_line in normalized.split("\n"):
            line = raw_line.strip()
            if not line:
                flush_peer()
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip().lower()
            value = value.strip()

            if key == "public_key":
                flush_peer()
                current = PortalPeerRuntimeStats(public_key_hex=value)
                continue
            if current is None:
                if key == "listen_port":
                    try:
                        stats.listen_port = int(value)
                    except ValueError:
                        pass
                continue
            if key == "endpoint":
                current.endpoint = value
            elif key == "rx_bytes":
                try:
                    current.rx_bytes = int(value)
                except ValueError:
                    current.rx_bytes = 0
            elif key == "tx_bytes":
                try:
                    current.tx_bytes = int(value)
                except ValueError:
                    current.tx_bytes = 0
            elif key == "last_handshake_time_sec":
                try:
                    handshake_seconds = int(value)
                except ValueError:
                    handshake_seconds = 0
            elif key == "last_handshake_time_nsec":
                try:
                    handshake_nanos = int(value)
                except ValueError:
                    handshake_nanos = 0
            elif key == "persistent_keepalive_interval":
                current.persistent_keepalive = value

        flush_peer()
        return stats


class PortalFormat:
    @staticmethod
    def bytes(value: int) -> str:
        units = ["Б", "КБ", "МБ", "ГБ", "ТБ"]
        amount = float(value)
        index = 0
        while amount >= 1024 and index < len(units) - 1:
            amount /= 1024.0
            index += 1
        if index == 0:
            return f"{int(amount)} {units[index]}"
        if amount >= 100:
            number = f"{amount:.0f}"
        else:
            number = f"{amount:.1f}".replace(".", ",")
        return f"{number} {units[index]}"

    @staticmethod
    def handshake_age(date: Optional[float], now: Optional[float] = None) -> str:
        if date is None or date <= 0:
            return "—"
        current = time.time() if now is None else now
        seconds = max(0, int(current - date))
        if seconds < 5:
            return "только что"
        if seconds < 60:
            return f"{seconds} с назад"
        if seconds < 3600:
            return f"{seconds // 60} мин назад"
        if seconds < 86400:
            return f"{seconds // 3600} ч назад"
        return f"{seconds // 86400} дн назад"

    @staticmethod
    def session_duration(since: Optional[float], now: Optional[float] = None) -> str:
        if since is None:
            return "00:00"
        current = time.time() if now is None else now
        total = max(0, int(current - since))
        hours = total // 3600
        minutes = (total % 3600) // 60
        seconds = total % 60
        if hours > 0:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

    @staticmethod
    def short_key(base64_key: str) -> str:
        if len(base64_key) <= 16:
            return base64_key
        return f"{base64_key[:8]}…{base64_key[-6:]}"
