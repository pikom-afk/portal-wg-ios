"""Модель и парсер конфигурации WireGuard / AmneziaWG (порт PortalTunnelConfiguration.swift)."""

from __future__ import annotations

import base64
import socket
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

UINT32_MAX = 4294967295


class PortalConfigError(Exception):
    """Ошибка разбора/валидации конфигурации.

    * структурная ошибка (``field is None``): текст как есть;
    * ошибка поля: отображается как ``"<field>: <message>"``.
    """

    def __init__(self, message: str, field: Optional[str] = None):
        super().__init__(message)
        self.message = message
        self.field = field

    @classmethod
    def structure(cls, message: str) -> "PortalConfigError":
        return cls(message)

    @classmethod
    def field_error(cls, field: str, message: str) -> "PortalConfigError":
        return cls(message, field=field)

    def __str__(self) -> str:
        if self.field:
            return f"{self.field}: {self.message}"
        return self.message


# ---------------------------------------------------------------------------
# Ключи Base64
# ---------------------------------------------------------------------------


class PortalKey:
    @staticmethod
    def canonical(raw: str) -> Optional[str]:
        trimmed = (raw or "").strip()
        if not trimmed:
            return None
        candidate = trimmed
        if len(candidate) == 43:
            candidate += "="
        if len(candidate) != 44:
            return None
        try:
            data = base64.b64decode(candidate.encode("ascii"), validate=True)
        except Exception:
            return None
        if len(data) != 32:
            return None
        return base64.b64encode(data).decode("ascii")

    @staticmethod
    def is_valid(raw: str) -> bool:
        return PortalKey.canonical(raw) is not None


# ---------------------------------------------------------------------------
# IP-адреса, CIDR, домены, endpoint
# ---------------------------------------------------------------------------


class PortalIP:
    @staticmethod
    def normalized_ipv4(raw: str) -> Optional[str]:
        value = (raw or "").strip()
        if not value or "%" in value:
            return None
        try:
            packed = socket.inet_pton(socket.AF_INET, value)
            return socket.inet_ntop(socket.AF_INET, packed)
        except OSError:
            return None

    @staticmethod
    def normalized_ipv6(raw: str) -> Optional[str]:
        value = (raw or "").strip()
        if not value or "%" in value:
            return None
        try:
            packed = socket.inet_pton(socket.AF_INET6, value)
            return socket.inet_ntop(socket.AF_INET6, packed)
        except OSError:
            return None

    @staticmethod
    def normalized_ip(raw: str) -> Optional[str]:
        v4 = PortalIP.normalized_ipv4(raw)
        if v4 is not None:
            return v4
        return PortalIP.normalized_ipv6(raw)

    @staticmethod
    def is_ipv4(raw: str) -> bool:
        return PortalIP.normalized_ipv4(raw) is not None

    @staticmethod
    def is_ipv6(raw: str) -> bool:
        return PortalIP.normalized_ipv6(raw) is not None

    @staticmethod
    def normalized_cidr(raw: str) -> Optional[str]:
        value = (raw or "").strip()
        if not value:
            return None
        parts = value.split("/")
        if len(parts) == 1:
            v4 = PortalIP.normalized_ipv4(parts[0])
            if v4 is not None:
                return f"{v4}/32"
            v6 = PortalIP.normalized_ipv6(parts[0])
            if v6 is not None:
                return f"{v6}/128"
            return None
        if len(parts) == 2:
            host = parts[0].strip()
            prefix_text = parts[1].strip()
            if not PortalValue.is_ascii_digits(prefix_text):
                return None
            prefix = int(prefix_text)
            v4 = PortalIP.normalized_ipv4(host)
            if v4 is not None:
                if prefix > 32:
                    return None
                return f"{v4}/{prefix}"
            v6 = PortalIP.normalized_ipv6(host)
            if v6 is not None:
                if prefix > 128:
                    return None
                return f"{v6}/{prefix}"
            return None
        return None

    @staticmethod
    def is_valid_search_domain(raw: str) -> bool:
        value = (raw or "").strip()
        if not value or len(value) > 253:
            return False
        if value.startswith(".") or value.endswith(".") or ".." in value:
            return False
        allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.")
        if any(ch not in allowed for ch in value):
            return False
        for label in value.split("."):
            if not label or len(label) > 63:
                return False
        return True


class PortalEndpoint:
    @staticmethod
    def canonical(raw: str) -> Optional[str]:
        value = (raw or "").strip()
        if not value or any(ch.isspace() for ch in value):
            return None

        if value.startswith("["):
            close = value.find("]")
            if close < 0:
                return None
            host = value[1:close]
            rest = value[close + 1:]
            if not rest.startswith(":"):
                return None
            port_text = rest[1:]
            v6 = PortalIP.normalized_ipv6(host)
            port = PortalEndpoint._parse_port(port_text)
            if v6 is None or port is None:
                return None
            return f"[{v6}]:{port}"

        colon = value.rfind(":")
        if colon < 0:
            return None
        host = value[:colon]
        port_text = value[colon + 1:]
        if ":" in host:
            return None
        port = PortalEndpoint._parse_port(port_text)
        if port is None:
            return None
        v4 = PortalIP.normalized_ipv4(host)
        if v4 is not None:
            return f"{v4}:{port}"
        lowered = host.lower()
        if not PortalEndpoint._is_valid_hostname(lowered):
            return None
        return f"{lowered}:{port}"

    @staticmethod
    def _parse_port(raw: str) -> Optional[int]:
        value = raw.strip()
        if not PortalValue.is_ascii_digits(value):
            return None
        port = int(value)
        if port <= 0 or port > 65535:
            return None
        return port

    @staticmethod
    def _is_valid_hostname(host: str) -> bool:
        if not host or len(host) > 253:
            return False
        if host.startswith(".") or host.endswith(".") or ".." in host:
            return False
        allowed = set("abcdefghijklmnopqrstuvwxyz0123456789-_.")
        if any(ch not in allowed for ch in host):
            return False
        for label in host.split("."):
            if not label or len(label) > 63:
                return False
            if label.startswith("-") or label.endswith("-"):
                return False
        return True

    @staticmethod
    def host(raw: Optional[str]) -> Optional[str]:
        if raw is None:
            return None
        canonical = PortalEndpoint.canonical(raw)
        if canonical is None:
            return None
        if canonical.startswith("["):
            close = canonical.find("]")
            if close < 0:
                return None
            return canonical[1:close]
        colon = canonical.rfind(":")
        if colon < 0:
            return None
        return canonical[:colon]


class PortalValue:
    @staticmethod
    def is_ascii_digits(value: str) -> bool:
        return bool(value) and all("0" <= ch <= "9" for ch in value)

    @staticmethod
    def non_empty(raw: Optional[str]) -> Optional[str]:
        if raw is None:
            return None
        trimmed = raw.strip()
        return trimmed if trimmed else None

    @staticmethod
    def split_list(raw: str) -> List[str]:
        return [part.strip() for part in (raw or "").split(",") if part.strip()]

    @staticmethod
    def uint(raw: str, max_value: int) -> Optional[int]:
        value = (raw or "").strip()
        if not PortalValue.is_ascii_digits(value):
            return None
        parsed = int(value)
        if parsed > max_value:
            return None
        return parsed

    @staticmethod
    def canonical_uint(raw: str, max_value: int) -> Optional[str]:
        value = PortalValue.uint(raw, max_value)
        return None if value is None else str(value)

    @staticmethod
    def range(raw: str, max_value: int) -> Optional[Tuple[int, int]]:
        value = (raw or "").strip()
        parts = value.split("-")
        if len(parts) not in (1, 2):
            return None
        low = PortalValue.uint(parts[0], max_value)
        if low is None:
            return None
        if len(parts) == 1:
            return (low, low)
        high = PortalValue.uint(parts[1], max_value)
        if high is None or low > high:
            return None
        return (low, high)

    @staticmethod
    def canonical_range(raw: str, max_value: int) -> Optional[str]:
        parsed = PortalValue.range(raw, max_value)
        if parsed is None:
            return None
        low, high = parsed
        if low == high:
            return str(low)
        return f"{low}-{high}"

    @staticmethod
    def bool(raw: str) -> Optional[bool]:
        value = (raw or "").strip().lower()
        if value in ("on", "1", "true", "t", "yes", "y"):
            return True
        if value in ("off", "0", "false", "f", "no", "n"):
            return False
        return None

    @staticmethod
    def canonical_bool(raw: str) -> Optional[str]:
        value = PortalValue.bool(raw)
        if value is None:
            return None
        return "on" if value else "off"


# ---------------------------------------------------------------------------
# Модели
# ---------------------------------------------------------------------------


@dataclass
class PortalInterfaceConfiguration:
    private_key: str = ""
    listen_port: Optional[str] = None
    addresses: List[str] = field(default_factory=list)
    dns: List[str] = field(default_factory=list)
    dns_search: List[str] = field(default_factory=list)
    mtu: Optional[str] = None

    # AmneziaWG: Junk packets / sizes
    junk_packet_count: Optional[str] = None       # Jc
    junk_packet_min_size: Optional[str] = None    # Jmin
    junk_packet_max_size: Optional[str] = None    # Jmax
    init_packet_junk_size: Optional[str] = None   # S1
    response_packet_junk_size: Optional[str] = None  # S2
    cookie_reply_packet_junk_size: Optional[str] = None  # S3
    transport_packet_junk_size: Optional[str] = None  # S4

    # AmneziaWG: Magic headers
    init_packet_magic_header: Optional[str] = None      # H1
    response_packet_magic_header: Optional[str] = None  # H2
    underload_packet_magic_header: Optional[str] = None  # H3
    transport_packet_magic_header: Optional[str] = None  # H4

    # AmneziaWG: Special junk packets
    special_junk1: Optional[str] = None  # I1
    special_junk2: Optional[str] = None  # I2
    special_junk3: Optional[str] = None  # I3
    special_junk4: Optional[str] = None  # I4
    special_junk5: Optional[str] = None  # I5

    # AmneziaWG 2/3: Header protection, padding, timings, flags
    header_protection_key: Optional[str] = None
    content_padding_addition: Optional[str] = None
    rekey_after_time: Optional[str] = None
    rekey_timeout: Optional[str] = None
    reject_after_time: Optional[str] = None
    keepalive_timeout: Optional[str] = None
    max_handshake_attempts: Optional[str] = None
    random_trailers: Optional[str] = None
    disable_cookies: Optional[str] = None

    @property
    def combined_dns(self) -> List[str]:
        return list(self.dns) + list(self.dns_search)


@dataclass
class PortalPeerConfiguration:
    public_key: str = ""
    preshared_key: Optional[str] = None
    allowed_ips: List[str] = field(default_factory=list)
    endpoint: Optional[str] = None
    persistent_keepalive: Optional[str] = None


_INTERFACE_KEYS = {
    "privatekey", "listenport", "address", "dns", "mtu",
    "jc", "jmin", "jmax", "s1", "s2", "s3", "s4",
    "h1", "h2", "h3", "h4", "i1", "i2", "i3", "i4", "i5",
    "headerprotectionkey", "contentpaddingaddition",
    "rekeyaftertime", "rekeytimeout", "rejectaftertime", "keepalivetimeout",
    "maxhandshakeattempts", "randomtrailers", "disablecookies",
}

_PEER_KEYS = {
    "publickey", "presharedkey", "allowedips", "endpoint", "persistentkeepalive",
}

_MULTI_ENTRY_KEYS = {"address", "dns", "allowedips"}


class _RawBlock:
    __slots__ = ("values", "lines")

    def __init__(self) -> None:
        self.values: Dict[str, str] = {}
        self.lines: Dict[str, int] = {}


@dataclass
class PortalTunnelConfiguration:
    name: Optional[str] = None
    interface: PortalInterfaceConfiguration = field(default_factory=PortalInterfaceConfiguration)
    peers: List[PortalPeerConfiguration] = field(default_factory=list)

    # ------------------------------------------------------------------ Разбор

    @staticmethod
    def parse(text: str, name: Optional[str] = None) -> "PortalTunnelConfiguration":
        unified = text.replace("\r\n", "\n").replace("\r", "\n")
        raw_lines = unified.split("\n")

        section = "none"  # none | interface | peer
        block = _RawBlock()
        interface_block: Optional[_RawBlock] = None
        peer_blocks: List[_RawBlock] = []

        def finish_current_block() -> None:
            nonlocal block, interface_block
            if section == "interface":
                if interface_block is not None:
                    raise PortalConfigError.structure(
                        "В конфигурации допускается только одна секция [Interface]."
                    )
                interface_block = block
            elif section == "peer":
                peer_blocks.append(block)
            block = _RawBlock()

        for index, raw_line in enumerate(raw_lines):
            line_number = index + 1
            line = raw_line
            hash_index = line.find("#")
            if hash_index >= 0:
                line = line[:hash_index]
            line = line.strip()
            if not line:
                continue

            if line.startswith("[") and line.endswith("]"):
                header = line[1:-1].strip().lower()
                finish_current_block()
                if header == "interface":
                    if interface_block is not None:
                        raise PortalConfigError.structure(
                            f"Строка {line_number}: секция [Interface] уже была объявлена выше."
                        )
                    section = "interface"
                elif header == "peer":
                    section = "peer"
                else:
                    raise PortalConfigError.structure(
                        f"Строка {line_number}: неизвестная секция «{line}». Поддерживаются только [Interface] и [Peer]."
                    )
                continue

            equals_index = line.find("=")
            if equals_index < 0:
                raise PortalConfigError.structure(
                    f"Строка {line_number}: не удалось разобрать «{line}». Ожидается «Ключ = Значение» или заголовок секции в квадратных скобках."
                )
            if section == "none":
                raise PortalConfigError.structure(
                    f"Строка {line_number}: параметр должен находиться внутри секции [Interface] или [Peer]."
                )

            raw_key = line[:equals_index].strip()
            key = raw_key.lower()
            value = line[equals_index + 1:].strip()
            if not key:
                raise PortalConfigError.structure(f"Строка {line_number}: пустое имя параметра.")

            allowed_keys = _INTERFACE_KEYS if section == "interface" else _PEER_KEYS
            if key not in allowed_keys:
                section_name = "[Interface]" if section == "interface" else "[Peer]"
                raise PortalConfigError.structure(
                    f"Строка {line_number}: неизвестный параметр «{raw_key}» в секции {section_name}."
                )

            if key in block.lines:
                if key in _MULTI_ENTRY_KEYS:
                    block.values[key] = block.values.get(key, "") + "," + value
                else:
                    first_line = block.lines[key]
                    raise PortalConfigError.structure(
                        f"Строка {line_number}: параметр «{raw_key}» уже задан (строка {first_line})."
                    )
            else:
                block.values[key] = value
                block.lines[key] = line_number

        finish_current_block()

        if interface_block is None:
            raise PortalConfigError.structure("В конфигурации отсутствует секция [Interface].")

        config = PortalTunnelConfiguration(
            name=name,
            interface=PortalTunnelConfiguration._make_interface(interface_block.values),
            peers=[PortalTunnelConfiguration._make_peer(b.values) for b in peer_blocks],
        )
        config.validate()
        return config.normalized()

    @staticmethod
    def _non_empty(raw: Optional[str]) -> Optional[str]:
        return PortalValue.non_empty(raw)

    @staticmethod
    def _split_list(raw: str) -> List[str]:
        return PortalValue.split_list(raw)

    @staticmethod
    def _make_interface(values: Dict[str, str]) -> PortalInterfaceConfiguration:
        iface = PortalInterfaceConfiguration()
        ne = PortalTunnelConfiguration._non_empty
        iface.private_key = values.get("privatekey", "")
        iface.listen_port = ne(values.get("listenport"))
        iface.addresses = PortalTunnelConfiguration._split_list(values.get("address", ""))

        dns_tokens = PortalTunnelConfiguration._split_list(values.get("dns", ""))
        servers: List[str] = []
        search: List[str] = []
        for token in dns_tokens:
            if PortalIP.normalized_ip(token) is not None:
                servers.append(token)
            else:
                search.append(token)
        iface.dns = servers
        iface.dns_search = search

        iface.mtu = ne(values.get("mtu"))
        iface.junk_packet_count = ne(values.get("jc"))
        iface.junk_packet_min_size = ne(values.get("jmin"))
        iface.junk_packet_max_size = ne(values.get("jmax"))
        iface.init_packet_junk_size = ne(values.get("s1"))
        iface.response_packet_junk_size = ne(values.get("s2"))
        iface.cookie_reply_packet_junk_size = ne(values.get("s3"))
        iface.transport_packet_junk_size = ne(values.get("s4"))
        iface.init_packet_magic_header = ne(values.get("h1"))
        iface.response_packet_magic_header = ne(values.get("h2"))
        iface.underload_packet_magic_header = ne(values.get("h3"))
        iface.transport_packet_magic_header = ne(values.get("h4"))
        iface.special_junk1 = ne(values.get("i1"))
        iface.special_junk2 = ne(values.get("i2"))
        iface.special_junk3 = ne(values.get("i3"))
        iface.special_junk4 = ne(values.get("i4"))
        iface.special_junk5 = ne(values.get("i5"))
        iface.header_protection_key = ne(values.get("headerprotectionkey"))
        iface.content_padding_addition = ne(values.get("contentpaddingaddition"))
        iface.rekey_after_time = ne(values.get("rekeyaftertime"))
        iface.rekey_timeout = ne(values.get("rekeytimeout"))
        iface.reject_after_time = ne(values.get("rejectaftertime"))
        iface.keepalive_timeout = ne(values.get("keepalivetimeout"))
        iface.max_handshake_attempts = ne(values.get("maxhandshakeattempts"))
        iface.random_trailers = ne(values.get("randomtrailers"))
        iface.disable_cookies = ne(values.get("disablecookies"))
        return iface

    @staticmethod
    def _make_peer(values: Dict[str, str]) -> PortalPeerConfiguration:
        peer = PortalPeerConfiguration()
        ne = PortalTunnelConfiguration._non_empty
        peer.public_key = values.get("publickey", "")
        peer.preshared_key = ne(values.get("presharedkey"))
        peer.allowed_ips = PortalTunnelConfiguration._split_list(values.get("allowedips", ""))
        peer.endpoint = ne(values.get("endpoint"))
        peer.persistent_keepalive = ne(values.get("persistentkeepalive"))
        return peer

    # ---------------------------------------------------------------- Валидация

    @staticmethod
    def _require_uint(raw: Optional[str], field_name: str, low: int, high: int) -> Optional[int]:
        value = PortalValue.non_empty(raw)
        if value is None:
            return None
        parsed = PortalValue.uint(value, high)
        if parsed is None or parsed < low:
            raise PortalConfigError.field_error(
                field_name,
                f"«{value}» — ожидается целое число от {low} до {high}.",
            )
        return parsed

    def validate(self) -> None:
        i = self.interface
        field_error = PortalConfigError.field_error
        require_uint = PortalTunnelConfiguration._require_uint

        # PrivateKey
        private_key_value = (i.private_key or "").strip()
        if not private_key_value:
            raise field_error("PrivateKey", "не задан приватный ключ интерфейса.")
        if PortalKey.canonical(private_key_value) is None:
            raise field_error(
                "PrivateKey",
                "некорректный ключ: ожидается Base64-строка из 32 байт (44 символа).",
            )

        # ListenPort
        require_uint(i.listen_port, "ListenPort", 0, 65535)

        # Address
        for address in i.addresses:
            if PortalIP.normalized_cidr(address) is None:
                raise field_error(
                    "Address",
                    f"«{address}» не является IP-адресом или CIDR (примеры: 172.16.0.2/32, fd00::1/128).",
                )

        # DNS
        for server in i.dns:
            if PortalIP.normalized_ip(server) is None:
                raise field_error("DNS", f"«{server}» не является IP-адресом.")
        for domain in i.dns_search:
            if not PortalIP.is_valid_search_domain(domain):
                raise field_error(
                    "DNS",
                    f"«{domain}» не является ни IP-адресом, ни корректным доменом поиска.",
                )

        # MTU: 0 — авто, либо 576...65535
        mtu_value = PortalValue.non_empty(i.mtu)
        if mtu_value is not None:
            mtu = PortalValue.uint(mtu_value, 65535)
            if mtu is None or not (mtu == 0 or mtu >= 576):
                raise field_error(
                    "MTU",
                    f"«{mtu_value}» — ожидается 0 (авто) или целое число от 576 до 65535.",
                )

        # AmneziaWG junk packets
        require_uint(i.junk_packet_count, "Jc", 0, 128)
        jmin = require_uint(i.junk_packet_min_size, "Jmin", 0, 1280)
        jmax = require_uint(i.junk_packet_max_size, "Jmax", 0, 1280)
        if jmin is not None and jmax is not None and jmin > jmax:
            raise field_error(
                "Jmin / Jmax",
                f"Jmin ({jmin}) не может быть больше Jmax ({jmax}).",
            )
        require_uint(i.init_packet_junk_size, "S1", 0, 1280)
        require_uint(i.response_packet_junk_size, "S2", 0, 1280)
        require_uint(i.cookie_reply_packet_junk_size, "S3", 0, 1280)
        require_uint(i.transport_packet_junk_size, "S4", 0, 1280)

        # AmneziaWG magic headers: 32-битные уникальные значения
        header_fields = [
            ("H1", i.init_packet_magic_header),
            ("H2", i.response_packet_magic_header),
            ("H3", i.underload_packet_magic_header),
            ("H4", i.transport_packet_magic_header),
        ]
        seen_headers: Dict[int, str] = {}
        for name, raw_value in header_fields:
            value = require_uint(raw_value, name, 0, UINT32_MAX)
            if value is not None:
                if value in seen_headers:
                    raise field_error(
                        name,
                        f"значение {value} уже используется параметром {seen_headers[value]}; H1–H4 должны быть уникальны.",
                    )
                seen_headers[value] = name

        # AmneziaWG special junk packets I1-I5
        junk_fields = [
            ("I1", i.special_junk1), ("I2", i.special_junk2), ("I3", i.special_junk3),
            ("I4", i.special_junk4), ("I5", i.special_junk5),
        ]
        for name, raw_value in junk_fields:
            value = PortalValue.non_empty(raw_value)
            if value is not None:
                if len(value) > 4096:
                    raise field_error(
                        name,
                        f"слишком длинное значение: {len(value)} символов (максимум 4096).",
                    )
                if "\n" in value or "\r" in value:
                    raise field_error(name, "значение не должно содержать переводы строк.")

        # HeaderProtectionKey
        hp_value = PortalValue.non_empty(i.header_protection_key)
        if hp_value is not None and PortalKey.canonical(hp_value) is None:
            raise field_error(
                "HeaderProtectionKey",
                "некорректный ключ: ожидается Base64-строка из 32 байт (44 символа).",
            )

        # AmneziaWG 3 timings: число или диапазон «N-M»
        timing_fields = [
            ("ContentPaddingAddition", i.content_padding_addition),
            ("RekeyAfterTime", i.rekey_after_time),
            ("RekeyTimeout", i.rekey_timeout),
            ("RejectAfterTime", i.reject_after_time),
            ("KeepaliveTimeout", i.keepalive_timeout),
            ("MaxHandshakeAttempts", i.max_handshake_attempts),
        ]
        for name, raw_value in timing_fields:
            value = PortalValue.non_empty(raw_value)
            if value is not None and PortalValue.range(value, UINT32_MAX) is None:
                raise field_error(
                    name,
                    f"«{value}» — ожидается число или диапазон «N-M» (0 ≤ N ≤ M ≤ {UINT32_MAX}).",
                )

        # AmneziaWG flags
        flag_fields = [
            ("RandomTrailers", i.random_trailers),
            ("DisableCookies", i.disable_cookies),
        ]
        for name, raw_value in flag_fields:
            value = PortalValue.non_empty(raw_value)
            if value is not None and PortalValue.bool(value) is None:
                raise field_error(
                    name,
                    f"«{value}» — ожидается on/off (также допустимы true/false, 1/0, yes/no).",
                )

        # Peers
        seen_public_keys: Dict[str, int] = {}
        for index, peer in enumerate(self.peers):
            number = index + 1

            public_key_raw = (peer.public_key or "").strip()
            if not public_key_raw:
                raise field_error(f"PublicKey (пир {number})", "не задан публичный ключ пира.")
            public_key = PortalKey.canonical(public_key_raw)
            if public_key is None:
                raise field_error(
                    f"PublicKey (пир {number})",
                    "некорректный ключ: ожидается Base64-строка из 32 байт (44 символа).",
                )
            if public_key in seen_public_keys:
                raise field_error(
                    f"PublicKey (пир {number})",
                    f"такой же ключ уже используется пиром {seen_public_keys[public_key]}.",
                )
            seen_public_keys[public_key] = number

            psk_value = PortalValue.non_empty(peer.preshared_key)
            if psk_value is not None and PortalKey.canonical(psk_value) is None:
                raise field_error(
                    f"PresharedKey (пир {number})",
                    "некорректный ключ: ожидается Base64-строка из 32 байт (44 символа).",
                )

            for allowed in peer.allowed_ips:
                if PortalIP.normalized_cidr(allowed) is None:
                    raise field_error(
                        f"AllowedIPs (пир {number})",
                        f"«{allowed}» не является IP-адресом или CIDR (примеры: 0.0.0.0/0, ::/0).",
                    )

            endpoint_value = PortalValue.non_empty(peer.endpoint)
            if endpoint_value is not None and PortalEndpoint.canonical(endpoint_value) is None:
                raise field_error(
                    f"Endpoint (пир {number})",
                    f"«{endpoint_value}» — ожидается host:port, например 162.159.192.1:2408 или [2606:4700::1]:2408.",
                )

            keepalive_value = PortalValue.non_empty(peer.persistent_keepalive)
            if keepalive_value is not None and PortalValue.range(keepalive_value, 65535) is None:
                raise field_error(
                    f"PersistentKeepalive (пир {number})",
                    f"«{keepalive_value}» — ожидается число или диапазон «N-M» от 0 до 65535 (например, 25).",
                )

    def validate_for_use(self) -> None:
        self.validate()
        field_error = PortalConfigError.field_error
        if not self.interface.addresses:
            raise field_error(
                "Address",
                "укажите хотя бы один IP-адрес интерфейса (например, 172.16.0.2/32).",
            )
        if not self.peers:
            raise field_error("Peer", "добавьте хотя бы одну секцию [Peer] с сервером.")
        for index, peer in enumerate(self.peers):
            number = index + 1
            if not peer.allowed_ips:
                raise field_error(
                    f"AllowedIPs (пир {number})",
                    "укажите хотя бы одну подсеть, например 0.0.0.0/0 и ::/0.",
                )
            if PortalValue.non_empty(peer.endpoint) is None:
                raise field_error(
                    f"Endpoint (пир {number})",
                    "укажите адрес и порт сервера, например 162.159.192.1:2408.",
                )

    # ------------------------------------------------------------- Нормализация

    def normalized(self) -> "PortalTunnelConfiguration":
        iface = PortalInterfaceConfiguration(**vars(self.interface))
        c = iface
        c.private_key = PortalKey.canonical(c.private_key) or (c.private_key or "").strip()
        c.listen_port = (
            PortalValue.canonical_uint(c.listen_port or "", 65535)
            or PortalValue.non_empty(c.listen_port)
        )
        c.addresses = [
            PortalIP.normalized_cidr(a) or a
            for a in (PortalValue.non_empty(x) for x in c.addresses)
            if a is not None
        ]

        dns_servers: List[str] = []
        search_domains: List[str] = []
        for item in list(c.dns) + list(c.dns_search):
            token = PortalValue.non_empty(item)
            if token is None:
                continue
            ip = PortalIP.normalized_ip(token)
            if ip is not None:
                if ip not in dns_servers:
                    dns_servers.append(ip)
            elif token not in search_domains:
                search_domains.append(token)
        c.dns = dns_servers
        c.dns_search = search_domains

        c.mtu = PortalValue.canonical_uint(c.mtu or "", 65535) or PortalValue.non_empty(c.mtu)
        c.junk_packet_count = (
            PortalValue.canonical_uint(c.junk_packet_count or "", 128)
            or PortalValue.non_empty(c.junk_packet_count)
        )
        for attr in (
            "junk_packet_min_size", "junk_packet_max_size",
            "init_packet_junk_size", "response_packet_junk_size",
            "cookie_reply_packet_junk_size", "transport_packet_junk_size",
        ):
            raw = getattr(c, attr)
            setattr(c, attr, PortalValue.canonical_uint(raw or "", 1280) or PortalValue.non_empty(raw))
        for attr in (
            "init_packet_magic_header", "response_packet_magic_header",
            "underload_packet_magic_header", "transport_packet_magic_header",
        ):
            raw = getattr(c, attr)
            setattr(c, attr, PortalValue.canonical_uint(raw or "", UINT32_MAX) or PortalValue.non_empty(raw))
        for attr in (
            "special_junk1", "special_junk2", "special_junk3", "special_junk4", "special_junk5",
        ):
            setattr(c, attr, PortalValue.non_empty(getattr(c, attr)))
        c.header_protection_key = (
            PortalKey.canonical(c.header_protection_key or "")
            or PortalValue.non_empty(c.header_protection_key)
        )
        for attr in (
            "content_padding_addition", "rekey_after_time", "rekey_timeout",
            "reject_after_time", "keepalive_timeout", "max_handshake_attempts",
        ):
            raw = getattr(c, attr)
            setattr(c, attr, PortalValue.canonical_range(raw or "", UINT32_MAX) or PortalValue.non_empty(raw))
        for attr in ("random_trailers", "disable_cookies"):
            raw = getattr(c, attr)
            setattr(c, attr, PortalValue.canonical_bool(raw or "") or PortalValue.non_empty(raw))

        peers: List[PortalPeerConfiguration] = []
        for peer in self.peers:
            p = PortalPeerConfiguration(**vars(peer))
            p.public_key = PortalKey.canonical(p.public_key) or (p.public_key or "").strip()
            p.preshared_key = (
                PortalKey.canonical(p.preshared_key or "")
                or PortalValue.non_empty(p.preshared_key)
            )
            p.allowed_ips = [
                PortalIP.normalized_cidr(a) or a
                for a in (PortalValue.non_empty(x) for x in p.allowed_ips)
                if a is not None
            ]
            p.endpoint = (
                PortalEndpoint.canonical(p.endpoint or "")
                or PortalValue.non_empty(p.endpoint)
            )
            p.persistent_keepalive = (
                PortalValue.canonical_range(p.persistent_keepalive or "", 65535)
                or PortalValue.non_empty(p.persistent_keepalive)
            )
            peers.append(p)

        return PortalTunnelConfiguration(
            name=PortalValue.non_empty(self.name),
            interface=c,
            peers=peers,
        )

    # ------------------------------------------------------------ Сериализация

    def serialized(self) -> str:
        output: List[str] = ["[Interface]"]
        i = self.interface

        def add(key: str, value: Optional[str]) -> None:
            v = PortalValue.non_empty(value)
            if v is not None:
                output.append(f"{key} = {v}")

        add("PrivateKey", i.private_key)
        add("ListenPort", i.listen_port)
        add("Jc", i.junk_packet_count)
        add("Jmin", i.junk_packet_min_size)
        add("Jmax", i.junk_packet_max_size)
        add("S1", i.init_packet_junk_size)
        add("S2", i.response_packet_junk_size)
        add("S3", i.cookie_reply_packet_junk_size)
        add("S4", i.transport_packet_junk_size)
        add("H1", i.init_packet_magic_header)
        add("H2", i.response_packet_magic_header)
        add("H3", i.underload_packet_magic_header)
        add("H4", i.transport_packet_magic_header)
        add("I1", i.special_junk1)
        add("I2", i.special_junk2)
        add("I3", i.special_junk3)
        add("I4", i.special_junk4)
        add("I5", i.special_junk5)
        add("HeaderProtectionKey", i.header_protection_key)
        add("ContentPaddingAddition", i.content_padding_addition)
        add("RekeyAfterTime", i.rekey_after_time)
        add("RekeyTimeout", i.rekey_timeout)
        add("RejectAfterTime", i.reject_after_time)
        add("KeepaliveTimeout", i.keepalive_timeout)
        add("MaxHandshakeAttempts", i.max_handshake_attempts)
        add("RandomTrailers", i.random_trailers)
        add("DisableCookies", i.disable_cookies)

        address_value = ", ".join(
            a.strip() for a in i.addresses if a.strip()
        )
        add("Address", address_value)

        dns_value = ", ".join(
            d.strip() for d in (list(i.dns) + list(i.dns_search)) if d.strip()
        )
        add("DNS", dns_value)
        add("MTU", i.mtu)

        for peer in self.peers:
            output.append("")
            output.append("[Peer]")
            add("PublicKey", peer.public_key)
            add("PresharedKey", peer.preshared_key)
            allowed_value = ", ".join(a.strip() for a in peer.allowed_ips if a.strip())
            add("AllowedIPs", allowed_value)
            add("Endpoint", peer.endpoint)
            add("PersistentKeepalive", peer.persistent_keepalive)
        return "\n".join(output) + "\n"

    # ------------------------------------------------------ Производные свойства

    @property
    def primary_endpoint(self) -> Optional[str]:
        for peer in self.peers:
            raw = PortalValue.non_empty(peer.endpoint)
            if raw is not None:
                return PortalEndpoint.canonical(raw) or raw
        return None

    @property
    def uses_amnezia_obfuscation(self) -> bool:
        i = self.interface
        fields = [
            i.junk_packet_count, i.junk_packet_min_size, i.junk_packet_max_size,
            i.init_packet_junk_size, i.response_packet_junk_size,
            i.cookie_reply_packet_junk_size, i.transport_packet_junk_size,
            i.init_packet_magic_header, i.response_packet_magic_header,
            i.underload_packet_magic_header, i.transport_packet_magic_header,
            i.special_junk1, i.special_junk2, i.special_junk3, i.special_junk4, i.special_junk5,
            i.header_protection_key,
        ]
        return any(PortalValue.non_empty(f) is not None for f in fields)
