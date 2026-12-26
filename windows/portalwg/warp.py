"""Генератор профиля Cloudflare WARP (порт WARPPreset.swift и WARPGenerator.swift)."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from .config import (
    PortalConfigError,
    PortalEndpoint,
    PortalIP,
    PortalInterfaceConfiguration,
    PortalKey,
    PortalPeerConfiguration,
    PortalTunnelConfiguration,
)
from .logging_utils import PortalLog
from .runtime_stats import PortalFormat


@dataclass(frozen=True)
class WARPEndpoint:
    title: str
    host: str
    port: int

    @property
    def address(self) -> str:
        return f"{self.host}:{self.port}"


class WARPPreset:
    api_base_url = "https://api.cloudflareclient.com"
    api_versions = ["v0i1909051800", "v0a2158"]
    api_user_agent = "okhttp/3.12.1"
    api_client_version = "a-6.30.0"

    default_peer_public_key = "bmXOC+F1FxEMF9dyiK2H5/1SUtzH0JuVo51h2wPfgyo="

    endpoints: List[WARPEndpoint] = [
        WARPEndpoint("162.159.192.1", "162.159.192.1", 2408),
        WARPEndpoint("162.159.193.1", "162.159.193.1", 2408),
        WARPEndpoint("162.159.195.1", "162.159.195.1", 2408),
        WARPEndpoint("162.159.204.1", "162.159.204.1", 2408),
        WARPEndpoint("188.114.96.1", "188.114.96.1", 2408),
        WARPEndpoint("188.114.97.1", "188.114.97.1", 2408),
        WARPEndpoint("188.114.98.1", "188.114.98.1", 2408),
        WARPEndpoint("188.114.99.1", "188.114.99.1", 2408),
        WARPEndpoint("engage.cloudflareclient.com", "engage.cloudflareclient.com", 2408),
    ]
    default_endpoint = endpoints[0]
    fallback_endpoint = "162.159.192.1:2408"

    dns_servers = ["1.1.1.1", "1.0.0.1", "2606:4700:4700::1111", "2606:4700:4700::1001"]
    allowed_ips = ["0.0.0.0/0", "::/0"]
    mtu = "1280"
    persistent_keepalive = "25"

    # WARP-совместимые параметры обфускации AmneziaWG:
    # H1-H4 и S1/S2 у WARP должны оставаться стандартными (1..4 и 0),
    # иначе сервер не примет handshake. Junk-пакеты и I1 сервер игнорирует.
    junk_packet_count = "120"       # Jc
    junk_packet_min_size = "23"     # Jmin
    junk_packet_max_size = "911"    # Jmax
    init_packet_junk_size = "0"     # S1
    response_packet_junk_size = "0"  # S2
    magic_headers = ["1", "2", "3", "4"]

    # QUIC-подобная сигнатура для I1 (из ImMALWARE/bash-warp-generator, 2510 символов).
    quic_signature = '<b 0xc2000000011419fa4bb3599f336777de79f81ca9a8d80d91eeec000044c635cef024a885dcb66d1420a91a8c427e87d6cf8e08b563932f449412cddf77d3e2594ea1c7a183c238a89e9adb7ffa57c133e55c59bec101634db90afb83f75b19fe703179e26a31902324c73f82d9354e1ed8da39af610afcb27e6590a44341a0828e5a3d2f0e0f7b0945d7bf3402feea0ee6332e19bdf48ffc387a97227aa97b205a485d282cd66d1c384bafd63dc42f822c4df2109db5b5646c458236ddcc01ae1c493482128bc0830c9e1233f0027a0d262f92b49d9d8abd9a9e0341f6e1214761043c021d7aa8c464b9d865f5fbe234e49626e00712031703a3e23ef82975f014ee1e1dc428521dc23ce7c6c13663b19906240b3efe403cf30559d798871557e4e60e86c29ea4504ed4d9bb8b549d0e8acd6c334c39bb8fb42ede68fb2aadf00cfc8bcc12df03602bbd4fe701d64a39f7ced112951a83b1dbbe6cd696dd3f15985c1b9fef72fa8d0319708b633cc4681910843ce753fac596ed9945d8b839aeff8d3bf0449197bd0bb22ab8efd5d63eb4a95db8d3ffc796ed5bcf2f4a136a8a36c7a0c65270d511aebac733e61d414050088a1c3d868fb52bc7e57d3d9fd132d78b740a6ecdc6c24936e92c28672dbe00928d89b891865f885aeb4c4996d50c2bbbb7a99ab5de02ac89b3308e57bcecf13f2da0333d1420e18b66b4c23d625d836b538fc0c221d6bd7f566a31fa292b85be96041d8e0bfe655d5dc1afed23eb8f2b3446561bbee7644325cc98d31cea38b865bdcc507e48c6ebdc7553be7bd6ab963d5a14615c4b81da7081c127c791224853e2d19bafdc0d9f3f3a6de898d14abb0e2bc849917e0a599ed4a541268ad0e60ea4d147dc33d17fa82f22aa505ccb53803a31d10a7ca2fea0b290a52ee92c7bf4aab7cea4e3c07b1989364eed87a3c6ba65188cd349d37ce4eefde9ec43bab4b4dc79e03469c2ad6b902e28e0bbbbf696781ad4edf424ffb35ce0236d373629008f142d04b5e08a124237e03e3149f4cdde92d7fae581a1ac332e26b2c9c1a6bdec5b3a9c7a2a870f7a0c25fc6ce245e029b686e346c6d862ad8df6d9b62474fbc31dbb914711f78074d4441f4e6e9edca3c52315a5c0653856e23f681558d669f4a4e6915bcf42b56ce36cb7dd3983b0b1d6fdf0f8efddb68e7ca0ae9dd4570fe6978fbb524109f6ec957ca61f1767ef74eb803b0f16abd0087cf2d01bc1db1c01d97ac81b3196c934586963fe7cf2d310e0739621e8bd00dc23fded18576d8c8f285d7bb5f43b547af3c76235de8b6f757f817683b2151600b11721219212bf27558edd439e73fce951f61d582320e5f4d6c315c71129b719277fc144bbe8ded25ab6d29b6e189c9bd9b16538faf60cc2aab3c3bb81fc2213657f2dd0ceb9b3b871e1423d8d3e8cc008721ef03b28e0ee7bb66b8f2a2ac01ef88df1f21ed49bf1ce435df31ac34485936172567488812429c269b49ee9e3d99652b51a7a614b7c460bf0d2d64d8349ded7345bedab1ea0a766a8470b1242f38d09f7855a32db39516c2bd4bcc538c52fa3a90c8714d4b006a15d9c7a7d04919a1cab48da7cce0d5de1f9e5f8936cffe469132991c6eb84c5191d1bcf69f70c58d9a7b66846440a9f0eef25ee6ab62715b50ca7bef0bc3013d4b62e1639b5028bdf757454356e9326a4c76dabfb497d451a3a1d2dbd46ec283d255799f72dfe878ae25892e25a2542d3ca9018394d8ca35b53ccd94947a8>'


class WARPGeneratorError(Exception):
    def __init__(self, kind: str, details: Any = None, message: str = ""):
        super().__init__(message or str(details))
        self.kind = kind
        self.details = details
        self.message = message or self._describe()

    def _describe(self) -> str:
        k = self.kind
        if k == "invalid_endpoint":
            return f"Некорректный эндпоинт «{self.details}». Ожидается host:port, например 162.159.192.1:2408."
        if k == "network":
            return f"Сетевая ошибка при обращении к Cloudflare WARP API: {self.details}"
        if k == "server":
            status, message = self.details
            return f"Cloudflare WARP API вернул ошибку {status}: {message}"
        if k == "rate_limited":
            return f"Cloudflare ограничил частоту запросов. Подождите минуту и попробуйте снова. ({self.details})"
        if k == "invalid_response":
            return f"Неожиданный ответ Cloudflare WARP API: {self.details}"
        if k == "configuration":
            return f"Не удалось собрать конфигурацию: {self.details}"
        return str(self.details)

    def __str__(self) -> str:
        return self.message


@dataclass
class WARPGenerationOptions:
    endpoint: Optional[str] = None
    include_quic_signature: bool = True


@dataclass
class WARPGenerationResult:
    profile_name: str
    config_text: str
    endpoint: str
    peer_public_key: str
    assigned_ipv4: str
    assigned_ipv6: Optional[str]
    include_i1: bool
    warp_enabled: bool
    notes: List[str]
    config: PortalTunnelConfiguration


@dataclass
class _WARPRegistration:
    api_version: str
    id: str
    token: str
    peer_public_key: Optional[str]
    api_endpoint: Optional[str]
    ipv4: Optional[str]
    ipv6: Optional[str]


class WARPGenerator:
    def __init__(self, timeout: float = 20.0, log: bool = True):
        self.timeout = timeout
        self.log = log

    # ------------------------------------------------------------ Публичный API

    def generate(self, options: Optional[WARPGenerationOptions] = None) -> WARPGenerationResult:
        options = options or WARPGenerationOptions()
        if options.endpoint is not None and options.endpoint.strip():
            canonical = PortalEndpoint.canonical(options.endpoint)
            if canonical is None:
                raise WARPGeneratorError("invalid_endpoint", options.endpoint)
            endpoint_address = canonical
        else:
            endpoint_address = WARPPreset.default_endpoint.address

        try:
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
        except Exception as exc:  # noqa: BLE001
            raise WARPGeneratorError("configuration", f"криптография недоступна: {exc}") from exc

        private_key = X25519PrivateKey.generate()
        private_raw = private_key.private_bytes(
            serialization.Encoding.Raw,
            serialization.PrivateFormat.Raw,
            serialization.NoEncryption(),
        )
        public_raw = private_key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        private_key_base64 = base64.b64encode(private_raw).decode("ascii")
        public_key_base64 = base64.b64encode(public_raw).decode("ascii")
        self._log("info", f"Сгенерирована пара Curve25519, публичный ключ {PortalFormat.short_key(public_key_base64)}")

        try:
            registration = self._register(public_key_base64)
        except WARPGeneratorError as error:
            self._log("error", f"Регистрация не удалась: {error}")
            raise

        self._log("info", f"Регистрация успешна (API {registration.api_version}), включаем warp_enabled")

        warp_enabled = False
        notes: List[str] = []
        try:
            enabled = self._enable_warp(registration)
            warp_enabled = enabled
            if not enabled:
                notes.append("Cloudflare не подтвердил warp_enabled=true, но конфигурация пира активна.")
        except WARPGeneratorError as error:
            notes.append(
                f"Не удалось включить warp_enabled: {error}. Конфигурация пира всё равно активна."
            )
            self._log("warning", notes[0])

        try:
            result = self._build_result(
                registration,
                private_key_base64,
                endpoint_address,
                options.include_quic_signature,
                warp_enabled,
                notes,
            )
        except PortalConfigError as error:
            raise WARPGeneratorError("configuration", str(error)) from error

        self._log(
            "info",
            f"Профиль «{result.profile_name}» готов: {result.endpoint}, IPv4 {result.assigned_ipv4}, IPv6 {result.assigned_ipv6 or 'нет'}",
        )
        return result

    def _log(self, level: str, message: str) -> None:
        if not self.log:
            return
        getattr(PortalLog, level)("WARP", message)

    # ---------------------------------------------------------------------- HTTP

    @staticmethod
    def _default_headers() -> Dict[str, str]:
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": WARPPreset.api_user_agent,
            "CF-Client-Version": WARPPreset.api_client_version,
        }

    def _request(self, url: str, method: str, body: Optional[bytes], headers: Dict[str, str]) -> Tuple[int, bytes]:
        request = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return int(response.status), response.read()
        except urllib.error.HTTPError as error:
            try:
                data = error.read()
            except Exception:  # noqa: BLE001
                data = b""
            return int(error.code), data
        except urllib.error.URLError as error:
            raise WARPGeneratorError("network", str(error.reason)) from error
        except (TimeoutError, OSError) as error:
            raise WARPGeneratorError("network", str(error)) from error

    def _register(self, public_key_base64: str) -> _WARPRegistration:
        versions = WARPPreset.api_versions
        first_failure: Optional[WARPGeneratorError] = None
        for version in versions:
            url = f"{WARPPreset.api_base_url}/{version}/reg"
            tos = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z"
            body_obj = {
                "install_id": "",
                "tos": tos,
                "key": public_key_base64,
                "fcm_token": "",
                "type": "ios",
                "locale": "en_US",
            }
            body = json.dumps(body_obj, separators=(",", ":")).encode("utf-8")
            try:
                status, data = self._request(url, "POST", body, self._default_headers())
            except WARPGeneratorError as error:
                if first_failure is None:
                    first_failure = error
                continue

            raw = data.decode("utf-8", errors="replace") if data else ""
            if status in (200, 201):
                payload = self._unwrap_payload(data)
                if payload is None:
                    self._log("warning", f"POST /{version}/reg → HTTP {status}: некорректный JSON")
                else:
                    reg_id = payload.get("id")
                    token = payload.get("token")
                    if isinstance(reg_id, str) and reg_id and isinstance(token, str) and token:
                        peer_key, peer_endpoint = self._extract_peer(payload)
                        ipv4, ipv6 = self._extract_addresses(payload)
                        return _WARPRegistration(
                            api_version=version,
                            id=reg_id,
                            token=token,
                            peer_public_key=peer_key,
                            api_endpoint=peer_endpoint,
                            ipv4=ipv4,
                            ipv6=ipv6,
                        )
                # 200/201, но без id/token — не пробуем другие версии, как в iOS.
                raise WARPGeneratorError("invalid_response", "в ответе регистрации нет id или token")

            message = self._error_message(data, fallback=f"HTTP {status} {raw[:200]}")
            self._log("warning", f"POST /{version}/reg → HTTP {status}: {message}")
            failure = self._map_http_failure(status, message)
            if first_failure is None:
                first_failure = failure
            if status in (429, 401):
                raise failure
            # Пробуем следующую версию API.

        if first_failure is not None:
            raise first_failure
        raise WARPGeneratorError(
            "server",
            (0, f"все версии API ({', '.join(versions)}) недоступны"),
        )

    def _enable_warp(self, registration: _WARPRegistration) -> bool:
        encoded_id = urllib.parse.quote(registration.id, safe="-._~!$&'()*+,;=:@")
        url = f"{WARPPreset.api_base_url}/{registration.api_version}/reg/{encoded_id}"
        headers = self._default_headers()
        headers["Authorization"] = f"Bearer {registration.token}"
        status, data = self._request(url, "PATCH", b'{"warp_enabled":true}', headers)
        if status not in (200, 204):
            message = self._error_message(data, fallback=f"HTTP {status}")
            self._log("warning", f"PATCH /{registration.api_version}/reg/{{id}} → HTTP {status}: {message}")
            raise self._map_http_failure(status, message)
        payload = self._unwrap_payload(data)
        enabled = payload.get("warp_enabled") if payload is not None else None
        if not isinstance(enabled, bool):
            enabled = True
        return enabled

    @staticmethod
    def _map_http_failure(status: int, message: str) -> WARPGeneratorError:
        if status == 429:
            return WARPGeneratorError("rate_limited", message)
        return WARPGeneratorError("server", (status, message))

    # -------------------------------------------------------------- Разбор JSON

    @staticmethod
    def _unwrap_payload(data: Optional[bytes]) -> Optional[Dict[str, Any]]:
        if not data:
            return None
        try:
            root = json.loads(data.decode("utf-8", errors="replace"))
        except Exception:  # noqa: BLE001
            return None
        if not isinstance(root, dict):
            return None
        result = root.get("result")
        if isinstance(result, dict):
            return result
        return root

    @staticmethod
    def _error_message(data: Optional[bytes], fallback: str) -> str:
        if not data:
            return fallback
        try:
            root = json.loads(data.decode("utf-8", errors="replace"))
        except Exception:  # noqa: BLE001
            return fallback
        if not isinstance(root, dict):
            return fallback
        errors = root.get("errors")
        if isinstance(errors, list):
            messages: List[str] = []
            for item in errors:
                if isinstance(item, dict):
                    msg = item.get("message")
                    if isinstance(msg, str):
                        messages.append(msg)
                elif isinstance(item, str):
                    messages.append(item)
            if messages:
                return "; ".join(messages)
        message = root.get("message")
        if isinstance(message, str) and message:
            return message
        return fallback

    @staticmethod
    def _extract_peer(payload: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
        config = payload.get("config")
        if not isinstance(config, dict):
            return None, None
        peers = config.get("peers")
        if not isinstance(peers, list) or not peers or not isinstance(peers[0], dict):
            return None, None
        first = peers[0]
        key = first.get("public_key") if isinstance(first.get("public_key"), str) else None
        endpoint: Optional[str] = None
        endpoint_dict = first.get("endpoint")
        if isinstance(endpoint_dict, dict):
            host = endpoint_dict.get("host")
            if isinstance(host, str) and PortalEndpoint.canonical(host) is not None:
                endpoint = host
        return key, endpoint

    @staticmethod
    def _extract_addresses(payload: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
        config = payload.get("config")
        if not isinstance(config, dict):
            return None, None
        interface = config.get("interface")
        if not isinstance(interface, dict):
            return None, None
        addresses = interface.get("addresses")
        if not isinstance(addresses, dict):
            return None, None
        v4 = addresses.get("v4") if isinstance(addresses.get("v4"), str) else None
        v6 = addresses.get("v6") if isinstance(addresses.get("v6"), str) else None
        return v4, v6

    # ----------------------------------------------------- Сборка конфигурации

    def _build_result(
        self,
        registration: _WARPRegistration,
        private_key_base64: str,
        endpoint: str,
        include_i1: bool,
        warp_enabled: bool,
        notes: List[str],
    ) -> WARPGenerationResult:
        ipv4 = PortalIP.normalized_ipv4(registration.ipv4) if registration.ipv4 else None
        if ipv4 is None:
            raise WARPGeneratorError("invalid_response", "API не вернул IPv4-адрес интерфейса")
        ipv6 = PortalIP.normalized_ipv6(registration.ipv6) if registration.ipv6 else None

        peer_key: str
        if registration.peer_public_key:
            canonical = PortalKey.canonical(registration.peer_public_key)
            peer_key = canonical if canonical is not None else WARPPreset.default_peer_public_key
        else:
            peer_key = WARPPreset.default_peer_public_key

        interface = PortalInterfaceConfiguration()
        interface.private_key = private_key_base64
        addresses = [f"{ipv4}/32"]
        if ipv6 is not None:
            addresses.append(f"{ipv6}/128")
        interface.addresses = addresses
        interface.dns = list(WARPPreset.dns_servers)
        interface.mtu = WARPPreset.mtu
        interface.junk_packet_count = WARPPreset.junk_packet_count
        interface.junk_packet_min_size = WARPPreset.junk_packet_min_size
        interface.junk_packet_max_size = WARPPreset.junk_packet_max_size
        interface.init_packet_junk_size = WARPPreset.init_packet_junk_size
        interface.response_packet_junk_size = WARPPreset.response_packet_junk_size
        interface.init_packet_magic_header = WARPPreset.magic_headers[0]
        interface.response_packet_magic_header = WARPPreset.magic_headers[1]
        interface.underload_packet_magic_header = WARPPreset.magic_headers[2]
        interface.transport_packet_magic_header = WARPPreset.magic_headers[3]
        interface.special_junk1 = WARPPreset.quic_signature if include_i1 else None

        peer = PortalPeerConfiguration()
        peer.public_key = peer_key
        peer.allowed_ips = list(WARPPreset.allowed_ips)
        peer.endpoint = endpoint
        peer.persistent_keepalive = WARPPreset.persistent_keepalive

        name = "WARP " + datetime.now().strftime("%d.%m %H:%M")
        config = PortalTunnelConfiguration(name=name, interface=interface, peers=[peer])
        config.validate_for_use()
        config = config.normalized()

        return WARPGenerationResult(
            profile_name=name,
            config_text=config.serialized(),
            endpoint=endpoint,
            peer_public_key=peer_key,
            assigned_ipv4=ipv4,
            assigned_ipv6=ipv6,
            include_i1=include_i1,
            warp_enabled=warp_enabled,
            notes=notes,
            config=config,
        )
