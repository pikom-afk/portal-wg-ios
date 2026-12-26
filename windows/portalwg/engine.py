"""Сетевой движок Portal WG для Windows.

Управляет процессом ``amneziawg-go.exe`` (Wintun + UAPI через именованный канал),
настраивает IP-адреса, DNS, MTU и маршруты через PowerShell, опрашивает статистику.
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import queue
import re
import socket
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, Signal

from . import constants
from .config import (
    UINT32_MAX,
    PortalConfigError,
    PortalEndpoint,
    PortalIP,
    PortalKey,
    PortalTunnelConfiguration,
    PortalValue,
)
from .logging_utils import PortalLog
from .runtime_stats import PortalRuntimeStats

IS_WINDOWS = os.name == "nt"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Коды ошибок UAPI из amneziawg-go (ipc/uapi_windows.go).
UAPI_ERROR_IO = -5
UAPI_ERROR_PROTOCOL = -71
UAPI_ERROR_INVALID = -22
UAPI_ERROR_PORT_IN_USE = -98
UAPI_ERROR_UNKNOWN = -55

_UAPI_ERRNO_RE = re.compile(rb"errno=(-?\d+)\r?\n\r?\n")
_UAPI_PIPE_TEMPLATE = r"\\.\pipe\ProtectedPrefix\Administrators\AmneziaWG\{name}"

_PIPE_OPEN_TIMEOUT = 12.0
_NETWORK_SCRIPT_TIMEOUT = 45.0


class EngineError(Exception):
    """Ошибка жизненного цикла туннеля (текст пригоден для показа пользователю)."""


def uapi_pipe_path(interface_name: str = constants.TUNNEL_INTERFACE_NAME) -> str:
    return _UAPI_PIPE_TEMPLATE.format(name=interface_name)


# --------------------------------------------------------------------------- UAPI


def _key_to_hex(raw: str) -> str:
    key = PortalKey.canonical(raw)
    if key is None:
        raise ValueError("некорректный ключ")
    data = base64.b64decode(key.encode("ascii"), validate=True)
    if len(data) != 32:
        raise ValueError("ключ должен содержать 32 байта")
    return data.hex()


def _range_text(raw: Optional[str], max_value: int) -> Optional[str]:
    value = PortalValue.non_empty(raw)
    if value is None:
        return None
    return PortalValue.canonical_range(value, max_value) or value


def config_to_uapi_set(
    config: PortalTunnelConfiguration,
    resolved_endpoints: Optional[Dict[int, str]] = None,
) -> List[str]:
    """Строки UAPI-команды ``set=1`` для конфигурации туннеля.

    ``resolved_endpoints`` сопоставляет индекс пира и числовой адрес ``host:port``
    (движок принимает в ``endpoint`` только числовой IP, без DNS-имён).
    """
    resolved_endpoints = resolved_endpoints or {}
    i = config.interface
    lines: List[str] = ["replace_peers=true"]

    private_key = PortalValue.non_empty(i.private_key)
    if private_key is not None:
        lines.append(f"private_key={_key_to_hex(private_key)}")

    listen_port = PortalValue.uint(i.listen_port or "", 65535)
    if listen_port is not None and listen_port != 0:
        lines.append(f"listen_port={listen_port}")

    for key, raw, max_value in (
        ("jc", i.junk_packet_count, 128),
        ("jmin", i.junk_packet_min_size, 1280),
        ("jmax", i.junk_packet_max_size, 1280),
        ("s1", i.init_packet_junk_size, 1280),
        ("s2", i.response_packet_junk_size, 1280),
        ("s3", i.cookie_reply_packet_junk_size, 1280),
        ("s4", i.transport_packet_junk_size, 1280),
    ):
        value = PortalValue.uint(raw or "", max_value)
        if value is not None:
            lines.append(f"{key}={value}")

    for key, raw in (
        ("h1", i.init_packet_magic_header),
        ("h2", i.response_packet_magic_header),
        ("h3", i.underload_packet_magic_header),
        ("h4", i.transport_packet_magic_header),
    ):
        value = _range_text(raw, UINT32_MAX)
        if value is not None:
            lines.append(f"{key}={value}")

    for key, raw in (
        ("i1", i.special_junk1),
        ("i2", i.special_junk2),
        ("i3", i.special_junk3),
        ("i4", i.special_junk4),
        ("i5", i.special_junk5),
    ):
        value = PortalValue.non_empty(raw)
        if value is not None:
            value = value.replace("\r", "").replace("\n", "")
            lines.append(f"{key}={value}")

    header_protection_key = PortalValue.non_empty(i.header_protection_key)
    if header_protection_key is not None:
        lines.append(f"header_protection_key={_key_to_hex(header_protection_key)}")

    for key, raw in (
        ("content_padding_addition", i.content_padding_addition),
        ("rekey_after_time", i.rekey_after_time),
        ("rekey_timeout", i.rekey_timeout),
        ("reject_after_time", i.reject_after_time),
        ("keepalive_timeout", i.keepalive_timeout),
        ("max_handshake_attempts", i.max_handshake_attempts),
    ):
        value = _range_text(raw, UINT32_MAX)
        if value is not None:
            lines.append(f"{key}={value}")

    for key, raw in (
        ("random_trailers", i.random_trailers),
        ("disable_cookies", i.disable_cookies),
    ):
        parsed = PortalValue.bool(PortalValue.non_empty(raw) or "")
        if parsed is not None:
            lines.append(f"{key}={'true' if parsed else 'false'}")

    for index, peer in enumerate(config.peers):
        public_key = PortalValue.non_empty(peer.public_key)
        if public_key is None:
            continue
        lines.append(f"public_key={_key_to_hex(public_key)}")
        preshared_key = PortalValue.non_empty(peer.preshared_key)
        if preshared_key is not None:
            lines.append(f"preshared_key={_key_to_hex(preshared_key)}")

        endpoint_raw = resolved_endpoints.get(index) or PortalValue.non_empty(peer.endpoint)
        if endpoint_raw:
            endpoint = PortalEndpoint.canonical(endpoint_raw) or endpoint_raw
            lines.append(f"endpoint={endpoint}")

        keepalive = _range_text(peer.persistent_keepalive, 65535)
        if keepalive is not None:
            lines.append(f"persistent_keepalive_interval={keepalive}")

        lines.append("replace_allowed_ips=true")
        for allowed in peer.allowed_ips:
            cidr = PortalIP.normalized_cidr(allowed) or (allowed or "").strip()
            if cidr:
                lines.append(f"allowed_ip={cidr}")

    return lines


def build_uapi_set_payload(lines: List[str]) -> bytes:
    body = "set=1\n" + "\n".join(lines) + "\n\n"
    return body.encode("utf-8")


def parse_uapi_errno(data: bytes) -> Optional[int]:
    match = _UAPI_ERRNO_RE.search(data or b"")
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


# --------------------------------------------------------------- PowerShell-скрипт

# Вывод: одна строка JSON {"ok": bool, "error": "...", "warnings": [...]}.
# Внутренние сообщения — ASCII; русские тексты формируются в Python.
NETWORK_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$script:okFlag = $false
$script:errText = ''
$warnings = New-Object System.Collections.ArrayList
$ifName = 'PortalWG'
$tunnelIndex = -1

function Add-Warn([string]$message) {
    [void]$warnings.Add($message)
}

function Get-PhysicalDefaultRoute([string]$family) {
    if ($family -eq 'IPv6') { $prefix = '::/0' } else { $prefix = '0.0.0.0/0' }
    try {
        $routes = @(Get-NetRoute -DestinationPrefix $prefix -AddressFamily $family -PolicyStore ActiveStore -ErrorAction SilentlyContinue)
    } catch {
        $routes = @()
    }
    $candidates = @($routes | Where-Object {
        $_.InterfaceIndex -ne $tunnelIndex -and
        $_.InterfaceAlias -ne $ifName -and
        $_.NextHop -ne '0.0.0.0' -and $_.NextHop -ne '::'
    })
    if ($candidates.Count -eq 0) { return $null }
    $sorted = @($candidates | Sort-Object -Property @{ Expression = { [int]$_.RouteMetric } }, @{ Expression = { [int]$_.InterfaceMetric } })
    return $sorted[0]
}

function Ensure-EndpointRoutes {
    foreach ($ip in @($cfg.endpoint_ips)) {
        $addr = ([string]$ip).Trim()
        if (-not $addr) { continue }
        if ($addr.Contains(':')) { $family = 'IPv6'; $prefix = "$addr/128" }
        else { $family = 'IPv4'; $prefix = "$addr/32" }
        $phys = Get-PhysicalDefaultRoute $family
        if ($null -eq $phys) {
            if ($family -eq 'IPv4') { throw 'NO_DEFAULT_ROUTE_V4' }
            Add-Warn "NO_DEFAULT_ROUTE_V6:$addr"
            continue
        }
        $existing = @(Get-NetRoute -DestinationPrefix $prefix -AddressFamily $family -PolicyStore ActiveStore -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceIndex -eq $phys.InterfaceIndex })
        if ($existing.Count -gt 0) { continue }
        try {
            New-NetRoute -DestinationPrefix $prefix -InterfaceIndex $phys.InterfaceIndex -NextHop $phys.NextHop -RouteMetric 1 -PolicyStore ActiveStore -ErrorAction Stop | Out-Null
        } catch {
            $msg = $_.Exception.Message
            if ($family -eq 'IPv6') { Add-Warn "ENDPOINT_ROUTE_V6_FAILED:$addr $msg" }
            else { throw "ENDPOINT_ROUTE_V4_FAILED $addr $msg" }
        }
    }
}

function Remove-EndpointRoutes {
    foreach ($ip in @($cfg.endpoint_ips)) {
        $addr = ([string]$ip).Trim()
        if (-not $addr) { continue }
        if ($addr.Contains(':')) { $family = 'IPv6'; $prefix = "$addr/128" }
        else { $family = 'IPv4'; $prefix = "$addr/32" }
        $routes = @()
        try {
            $routes = @(Get-NetRoute -DestinationPrefix $prefix -AddressFamily $family -PolicyStore ActiveStore -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceIndex -ne $tunnelIndex -and $_.InterfaceAlias -ne $ifName -and $_.RouteMetric -eq 1 })
        } catch {
            $routes = @()
        }
        foreach ($r in $routes) {
            try {
                Remove-NetRoute -InputObject $r -Confirm:$false -ErrorAction Stop
            } catch {
                Add-Warn "CLEANUP_ROUTE_FAILED:$prefix $($_.Exception.Message)"
            }
        }
    }
}

function Configure-TunnelRoutes {
    $hasV4Default = $false
    $hasV6Default = $false
    $seen = @{}
    foreach ($prefixRaw in @($cfg.allowed_ips)) {
        $prefix = ([string]$prefixRaw).Trim()
        if (-not $prefix) { continue }
        if ($prefix.Contains(':')) { $family = 'IPv6'; $hop = '::' }
        else { $family = 'IPv4'; $hop = '0.0.0.0' }
        if ($prefix -eq '0.0.0.0/0') { $hasV4Default = $true }
        if ($prefix -eq '::/0') { $hasV6Default = $true }
        $key = "$family|$prefix"
        if ($seen.ContainsKey($key)) { continue }
        $seen[$key] = $true
        $existing = @(Get-NetRoute -DestinationPrefix $prefix -AddressFamily $family -PolicyStore ActiveStore -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceIndex -eq $tunnelIndex })
        if ($existing.Count -gt 0) { continue }
        try {
            New-NetRoute -DestinationPrefix $prefix -InterfaceIndex $tunnelIndex -NextHop $hop -RouteMetric 0 -PolicyStore ActiveStore -ErrorAction Stop | Out-Null
        } catch {
            $msg = $_.Exception.Message
            if ($family -eq 'IPv6') { Add-Warn "TUNNEL_ROUTE_V6_FAILED:$prefix $msg" }
            else { throw "TUNNEL_ROUTE_V4_FAILED $prefix $msg" }
        }
    }
    if ($hasV4Default) {
        try {
            Set-NetIPInterface -InterfaceIndex $tunnelIndex -AddressFamily IPv4 -InterfaceMetric 1 -AutomaticMetric Disabled -ErrorAction Stop | Out-Null
        } catch {
            Add-Warn "METRIC_V4_FAILED $($_.Exception.Message)"
        }
    }
    if ($hasV6Default) {
        try {
            Set-NetIPInterface -InterfaceIndex $tunnelIndex -AddressFamily IPv6 -InterfaceMetric 1 -AutomaticMetric Disabled -ErrorAction Stop | Out-Null
        } catch {
            Add-Warn "METRIC_V6_FAILED $($_.Exception.Message)"
        }
    }
}

try {
    $raw = [Environment]::GetEnvironmentVariable('PORTALWG_NET_CONFIG')
    if ([string]::IsNullOrWhiteSpace($raw)) { throw 'EMPTY_CONFIG' }
    $cfg = $raw | ConvertFrom-Json
    $ifName = [string]$cfg.interface
    if ([string]::IsNullOrWhiteSpace($ifName)) { $ifName = 'PortalWG' }
    $action = [string]$cfg.action

    if ($action -eq 'cleanup') {
        $adapter = Get-NetAdapter -Name $ifName -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -ne $adapter) { $tunnelIndex = [int]$adapter.ifIndex }
        Remove-EndpointRoutes
        $script:okFlag = $true
    }
    else {
        $adapter = $null
        $deadline = (Get-Date).AddSeconds(20)
        while ((Get-Date) -lt $deadline) {
            $adapter = Get-NetAdapter -Name $ifName -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($null -ne $adapter) { break }
            Start-Sleep -Milliseconds 500
        }
        if ($null -eq $adapter) { throw 'ADAPTER_NOT_FOUND' }
        $tunnelIndex = [int]$adapter.ifIndex

        Ensure-EndpointRoutes

        foreach ($addrRaw in @($cfg.addresses)) {
            $addr = ([string]$addrRaw).Trim()
            if (-not $addr) { continue }
            $ip = $addr
            $plen = $null
            $slash = $addr.IndexOf('/')
            if ($slash -ge 0) {
                $ip = $addr.Substring(0, $slash)
                $plen = [int]$addr.Substring($slash + 1)
            }
            if ($ip.Contains(':')) { $family = 'IPv6'; if ($null -eq $plen) { $plen = 128 } }
            else { $family = 'IPv4'; if ($null -eq $plen) { $plen = 32 } }
            $existing = @(Get-NetIPAddress -InterfaceIndex $tunnelIndex -IPAddress $ip -AddressFamily $family -ErrorAction SilentlyContinue)
            if ($existing.Count -gt 0) { continue }
            try {
                New-NetIPAddress -InterfaceIndex $tunnelIndex -IPAddress $ip -PrefixLength $plen -AddressFamily $family -PolicyStore ActiveStore -ErrorAction Stop | Out-Null
            } catch {
                $msg = $_.Exception.Message
                if ($family -eq 'IPv6') { Add-Warn "ADDRESS_V6_FAILED:$addr $msg" }
                else { throw "ADDRESS_V4_FAILED $addr $msg" }
            }
        }

        $mtu = 0
        if ($null -ne $cfg.mtu) { $mtu = [int]$cfg.mtu }
        if ($mtu -ge 576) {
            try {
                Set-NetIPInterface -InterfaceIndex $tunnelIndex -NlMtuBytes $mtu -ErrorAction Stop | Out-Null
            } catch {
                Add-Warn "MTU_FAILED $($_.Exception.Message)"
            }
        }

        $dnsServers = @($cfg.dns | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) })
        if ($dnsServers.Count -gt 0) {
            try {
                Set-DnsClientServerAddress -InterfaceIndex $tunnelIndex -ServerAddresses $dnsServers -ErrorAction Stop | Out-Null
            } catch {
                Add-Warn "DNS_FAILED $($_.Exception.Message)"
            }
        }

        Configure-TunnelRoutes
        $script:okFlag = $true
    }
}
catch {
    $script:errText = [string]$_.Exception.Message
}

$result = @{ ok = [bool]$script:okFlag; error = [string]$script:errText; warnings = @($warnings) }
[Console]::Out.WriteLine(($result | ConvertTo-Json -Compress -Depth 4))
"""

# Человекочитаемые тексты для кодов ошибок PowerShell-скрипта.
_NETWORK_ERROR_PREFIXES = (
    ("ADAPTER_NOT_FOUND", "Сетевой адаптер PortalWG не появился в системе. Проверьте, что движок amneziawg-go запущен с правами администратора."),
    ("NO_DEFAULT_ROUTE_V4", "Не найден маршрут по умолчанию IPv4 для доступа к серверу VPN."),
    ("EMPTY_CONFIG", "Внутренняя ошибка: не переданы параметры сети."),
    ("ENDPOINT_ROUTE_V4_FAILED", "Не удалось добавить маршрут к серверу VPN. Подробности: "),
    ("ADDRESS_V4_FAILED", "Не удалось назначить IP-адрес туннеля. Подробности: "),
    ("TUNNEL_ROUTE_V4_FAILED", "Не удалось добавить маршрут туннеля. Подробности: "),
)


def translate_network_error(raw: str) -> str:
    text = (raw or "").strip()
    for code, message in _NETWORK_ERROR_PREFIXES:
        if text == code:
            return message
        if text.startswith(code + " "):
            return message + text[len(code) + 1:].strip()
    if text:
        return f"Не удалось настроить сеть туннеля: {text}"
    return "Не удалось настроить сеть туннеля (неизвестная ошибка)."


def _powershell_creationflags() -> int:
    # CREATE_NO_WINDOW; на не-Windows тестов не запускает скрипт.
    return CREATE_NO_WINDOW


# ------------------------------------------------------------------------ Движок


class TunnelEngine(QObject):
    """Потокобезопасная обёртка над amneziawg-go.exe и сетевыми настройками Windows."""

    status_changed = Signal(str)
    stats_polled = Signal(object)
    connect_failed = Signal(str)
    unexpected_disconnect = Signal(str)

    def __init__(
        self,
        parent: Optional[QObject] = None,
        exe_path: Optional[Path] = None,
        dll_path: Optional[Path] = None,
    ) -> None:
        super().__init__(parent)
        self._exe_path = Path(exe_path) if exe_path is not None else constants.engine_exe_path()
        self._dll_path = Path(dll_path) if dll_path is not None else constants.wintun_dll_path()
        self._lock = threading.RLock()
        self._status = "disconnected"
        self._connected = False
        self._abort_event: Optional[threading.Event] = None
        self._proc: Optional[subprocess.Popen] = None
        self._network_endpoint_ips: List[str] = []
        self._stats_in_flight = False
        self._engine_tail: Deque[str] = deque(maxlen=80)
        self._tail_lock = threading.Lock()
        self._reader_threads: List[threading.Thread] = []
        self._commands: "queue.Queue[Any]" = queue.Queue()
        self._worker: Optional[threading.Thread] = None
        self._worker_lock = threading.Lock()

    # ------------------------------------------------------------ Публичный API

    @property
    def status(self) -> str:
        with self._lock:
            return self._status

    def connect(self, config_text: str) -> None:
        """Запустить подключение с указанным текстом конфигурации.

        Повторный вызов во время активной операции отменяет предыдущую.
        """
        with self._lock:
            if self._abort_event is not None:
                self._abort_event.set()
            event = threading.Event()
            self._abort_event = event
        self._ensure_worker()
        self._commands.put(("connect", config_text, event))

    def disconnect(self) -> None:
        """Прервать текущее подключение (если идёт) и отключить туннель."""
        with self._lock:
            if self._abort_event is not None:
                self._abort_event.set()
        self._ensure_worker()
        self._commands.put(("stop",))

    def request_stats(self) -> None:
        """Запросить статистику по UAPI (не чаще одного запроса одновременно)."""
        with self._lock:
            if not self._connected or self._stats_in_flight:
                return
            self._stats_in_flight = True
        threading.Thread(target=self._poll_stats, name="PortalWGStats", daemon=True).start()

    def shutdown(self) -> None:
        """Корректно остановить туннель и рабочий поток (вызывается при выходе)."""
        self.disconnect()
        self._ensure_worker()
        self._commands.put(None)
        worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join(timeout=14.0)
        if worker is not None and worker.is_alive():
            PortalLog.warning("Engine", "Рабочий поток движка не завершился вовремя — принудительная остановка.")
        self._terminate_process()
        if self._network_endpoint_ips:
            try:
                self._cleanup_network()
            except Exception:  # noqa: BLE001
                pass
        # Сбрасываем возможные незавершённые фоновые чтения UAPI.
        with self._lock:
            self._connected = False
            self._stats_in_flight = False

    # ------------------------------------------------------------ Рабочий поток

    def _ensure_worker(self) -> None:
        with self._worker_lock:
            if self._worker is not None and self._worker.is_alive():
                return
            self._worker = threading.Thread(target=self._run, name="PortalWGEngine", daemon=True)
            self._worker.start()

    def _run(self) -> None:
        while True:
            try:
                cmd = self._commands.get(timeout=0.5)
            except queue.Empty:
                self._check_health()
                continue
            if cmd is None:
                break
            kind = cmd[0]
            try:
                if kind == "connect":
                    self._do_connect(cmd[1], cmd[2])
                elif kind == "stop":
                    self._do_stop()
            except Exception as exc:  # noqa: BLE001
                PortalLog.error("Engine", f"Внутренняя ошибка движка: {exc}")
                with self._lock:
                    self._connected = False
                self._terminate_process()
                if self._network_endpoint_ips:
                    try:
                        self._cleanup_network()
                    except Exception:  # noqa: BLE001
                        pass
                if kind == "connect" and not cmd[2].is_set():
                    self.connect_failed.emit(f"Внутренняя ошибка движка: {exc}")
                self._set_status("disconnected")

    def _check_health(self) -> None:
        with self._lock:
            connected = self._connected
            proc = self._proc
        if not connected or proc is None:
            return
        code = proc.poll()
        if code is None:
            return
        PortalLog.error("Engine", f"Движок туннеля неожиданно завершился (код {code}).")
        with self._lock:
            self._connected = False
        self._terminate_process()
        if self._network_endpoint_ips:
            try:
                self._cleanup_network()
            except Exception as exc:  # noqa: BLE001
                PortalLog.warning("Engine", f"Не удалось очистить маршруты после завершения движка: {exc}")
        message = f"Движок туннеля неожиданно завершился (код {code})."
        tail = self._tail_text(6)
        if tail:
            message += "\n\nЖурнал движка:\n" + tail
        self.unexpected_disconnect.emit(message)
        self._set_status("disconnected")

    def _set_status(self, status: str) -> None:
        with self._lock:
            changed = self._status != status
            self._status = status
        if changed:
            self.status_changed.emit(status)

    # ------------------------------------------------------------- Подключение

    def _validate_environment(self) -> Tuple[bool, str]:
        if not self._exe_path.is_file():
            return (
                False,
                f"Не найден сетевой движок {self._exe_path.name} ({self._exe_path}). Переустановите Portal WG.",
            )
        if not self._dll_path.is_file():
            return (
                False,
                f"Не найден драйвер Wintun {self._dll_path.name} ({self._dll_path}). Переустановите Portal WG.",
            )
        if IS_WINDOWS:
            try:
                if not ctypes.windll.shell32.IsUserAnAdmin():
                    return (
                        False,
                        "Для работы VPN требуются права администратора. Закройте Portal WG и запустите его от имени администратора.",
                    )
            except Exception:  # noqa: BLE001
                pass
        return True, ""

    def _do_connect(self, config_text: str, abort: threading.Event) -> None:
        self._set_status("connecting")
        # На случай, если предыдущий процесс/маршруты не были убраны.
        if self._proc is not None:
            with self._lock:
                self._connected = False
            self._terminate_process()
        if self._network_endpoint_ips:
            self._cleanup_network()
        if abort.is_set():
            self._set_status("disconnected")
            return

        PortalLog.info("Engine", "Запуск туннеля…")
        ok, error = self._validate_environment()
        if not ok:
            self._fail_connect(error, abort)
            return

        try:
            config = PortalTunnelConfiguration.parse(config_text)
            config.validate_for_use()
        except PortalConfigError as exc:
            self._fail_connect(f"Некорректная конфигурация: {exc}", abort)
            return

        try:
            resolved, endpoint_ips = self._resolve_endpoints(config)
        except EngineError as exc:
            self._fail_connect(str(exc), abort)
            return
        if abort.is_set():
            self._abort_connect()
            return

        endpoint = config.primary_endpoint or "—"
        PortalLog.info(
            "Engine",
            f"Подключение к {endpoint}; интерфейс {constants.TUNNEL_INTERFACE_NAME}, пиров: {len(config.peers)}",
        )
        try:
            proc = self._spawn_process()
        except OSError as exc:
            self._fail_connect(f"Не удалось запустить движок amneziawg-go: {exc}", abort)
            return
        with self._lock:
            self._proc = proc
        PortalLog.info("Engine", f"Движок amneziawg-go запущен (PID {proc.pid}).")

        pipe_ok, pipe_error = self._wait_for_uapi(proc, abort, _PIPE_OPEN_TIMEOUT)
        if not pipe_ok:
            if abort.is_set() or pipe_error == "aborted":
                self._abort_connect()
            else:
                self._fail_connect(pipe_error, abort)
            return

        try:
            lines = config_to_uapi_set(config, resolved)
            payload = build_uapi_set_payload(lines)
        except Exception as exc:  # noqa: BLE001
            self._fail_connect(f"Некорректная конфигурация: {exc}", abort)
            return

        code, _text, io_error = self._uapi_exchange(payload, timeout=8.0, abort=abort)
        if abort.is_set() or io_error == "aborted":
            self._abort_connect()
            return
        if io_error is not None or code is None:
            self._fail_connect(self._uapi_failure_message(io_error or "нет ответа", None), abort)
            return
        if code != 0:
            self._fail_connect(self._uapi_failure_message(None, code), abort)
            return

        PortalLog.info("Engine", "Параметры туннеля применены движком.")

        # Маршруты к серверу добавит скрипт; запоминаем адреса для очистки.
        with self._lock:
            self._network_endpoint_ips = list(endpoint_ips)
        net_ok, net_error, warnings = self._run_network_script(
            self._build_network_config(config, endpoint_ips),
            abort=abort,
            timeout=_NETWORK_SCRIPT_TIMEOUT,
        )
        for warning in warnings:
            PortalLog.warning("Engine", f"Настройка сети: {warning}")
        if net_error == "aborted" or abort.is_set():
            self._abort_connect()
            return
        if not net_ok:
            self._fail_connect(translate_network_error(net_error), abort)
            return

        with self._lock:
            self._connected = True
        if abort.is_set():
            # Отключение запросили в последний момент — не оставляем туннель включённым.
            with self._lock:
                self._connected = False
            self._abort_connect()
            return

        addresses = ", ".join(config.interface.addresses) or "—"
        dns_text = ", ".join(config.interface.dns) or "—"
        PortalLog.info("Engine", f"Туннель подключён: {endpoint}; адрес {addresses}; DNS {dns_text}.")
        self._set_status("connected")

    def _fail_connect(self, message: str, abort: Optional[threading.Event] = None) -> None:
        with self._lock:
            self._connected = False
        if abort is not None and abort.is_set():
            self._abort_connect()
            return
        PortalLog.error("Engine", f"Не удалось подключиться: {message}")
        self.connect_failed.emit(message)
        self._terminate_process()
        if self._network_endpoint_ips:
            self._cleanup_network()
        self._set_status("disconnected")

    def _abort_connect(self) -> None:
        with self._lock:
            self._connected = False
        self._terminate_process()
        if self._network_endpoint_ips:
            self._cleanup_network()
        PortalLog.info("Engine", "Подключение отменено.")
        self._set_status("disconnected")

    # ------------------------------------------------------------- Отключение

    def _do_stop(self) -> None:
        with self._lock:
            active = self._connected or self._proc is not None or self._network_endpoint_ips
            status = self._status
        if not active and status == "disconnected":
            return
        if not active:
            self._set_status("disconnected")
            return
        self._set_status("disconnecting")
        PortalLog.info("Engine", "Отключение туннеля…")
        with self._lock:
            self._connected = False
        self._terminate_process()
        if self._network_endpoint_ips:
            self._cleanup_network()
        PortalLog.info("Engine", "Туннель отключён.")
        self._set_status("disconnected")

    # ----------------------------------------------------------- Процесс движка

    def _spawn_process(self) -> subprocess.Popen:
        exe = str(self._exe_path)
        kwargs: Dict[str, Any] = {
            "cwd": str(self._exe_path.parent),
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
        }
        if IS_WINDOWS:
            kwargs["creationflags"] = CREATE_NO_WINDOW
        with self._tail_lock:
            self._engine_tail.clear()
        proc = subprocess.Popen([exe, constants.TUNNEL_INTERFACE_NAME], **kwargs)
        self._reader_threads = []
        for stream, is_error in ((proc.stdout, False), (proc.stderr, True)):
            if stream is None:
                continue
            thread = threading.Thread(
                target=self._read_engine_stream,
                args=(stream, is_error),
                name="PortalWGEngineLog",
                daemon=True,
            )
            thread.start()
            self._reader_threads.append(thread)
        return proc

    def _read_engine_stream(self, stream: Any, is_error: bool) -> None:
        try:
            while True:
                raw = stream.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                if not line.strip():
                    continue
                if "this is a test program for Windows" in line:
                    continue
                with self._tail_lock:
                    self._engine_tail.append(line)
                PortalLog.debug("Engine", line)
        except Exception:  # noqa: BLE001
            pass
        finally:
            try:
                stream.close()
            except Exception:  # noqa: BLE001
                pass

    def _tail_text(self, lines: int = 8) -> str:
        with self._tail_lock:
            items = list(self._engine_tail)
        return "\n".join(items[-lines:]) if items else ""

    def _engine_error_detail(self) -> str:
        with self._tail_lock:
            items = list(self._engine_tail)
        for line in reversed(items):
            if "ERROR:" in line or "Failed" in line or "failed" in line:
                return line.strip()
        return "\n".join(items[-4:]).strip()

    def _process_exit_message(self, code: int) -> str:
        message = f"Движок туннеля завершился с кодом {code}."
        tail = self._tail_text(6)
        if tail:
            message += "\n\nЖурнал движка:\n" + tail
        return message

    def _uapi_failure_message(self, io_error: Optional[str], code: Optional[int]) -> str:
        if code == UAPI_ERROR_INVALID:
            message = "Движок отклонил параметры туннеля (код -22)."
        elif code == UAPI_ERROR_PORT_IN_USE:
            message = "Не удалось открыть локальный UDP-порт для туннеля (код -98)."
        elif code == UAPI_ERROR_IO:
            message = "Ошибка ввода-вывода при обмене с движком (код -5)."
        elif code == UAPI_ERROR_PROTOCOL:
            message = "Нарушение протокола UAPI при обмене с движком (код -71)."
        elif code == UAPI_ERROR_UNKNOWN:
            message = "Движок вернул неизвестную ошибку (код -55)."
        elif code is not None:
            message = f"Движок вернул ошибку {code}."
        else:
            message = f"Не удалось передать настройки движку: {io_error or 'нет ответа'}."
        detail = self._engine_error_detail()
        if detail:
            message += "\n\n" + detail
        return message

    def _terminate_process(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=6.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=3.0)
                    except subprocess.TimeoutExpired:
                        pass
        except Exception:  # noqa: BLE001
            pass
        code = proc.poll()
        PortalLog.debug("Engine", f"Процесс движка остановлен (код {code}).")
        for thread in self._reader_threads:
            thread.join(timeout=1.0)
        self._reader_threads = []

    def _wait_for_uapi(
        self, proc: subprocess.Popen, abort: threading.Event, timeout: float
    ) -> Tuple[bool, str]:
        pipe = uapi_pipe_path()
        deadline = time.monotonic() + timeout
        while True:
            if abort.is_set():
                return False, "aborted"
            code = proc.poll()
            if code is not None:
                return False, self._process_exit_message(code)
            try:
                with open(pipe, "r+b", buffering=0):
                    return True, ""
            except OSError:
                pass
            if time.monotonic() >= deadline:
                return (
                    False,
                    f"Движок не создал интерфейс туннеля за {int(timeout)} секунд.\n\nЖурнал движка:\n"
                    + (self._tail_text(6) or "—"),
                )
            time.sleep(0.12)

    # -------------------------------------------------------------------- UAPI

    def _uapi_exchange(
        self,
        payload: bytes,
        timeout: float = 5.0,
        abort: Optional[threading.Event] = None,
    ) -> Tuple[Optional[int], str, Optional[str]]:
        """Отправить UAPI-команду и дождаться строки ``errno=<код>``.

        Возвращает ``(code, text, error)``; при ошибке/таймауте ``code is None``.
        """
        pipe = uapi_pipe_path()
        result: Dict[str, Any] = {}

        def worker() -> None:
            try:
                with open(pipe, "r+b", buffering=0) as handle:
                    handle.write(payload)
                    buffer = b""
                    while True:
                        chunk = handle.read(4096)
                        if not chunk:
                            result["error"] = "движок закрыл соединение"
                            return
                        buffer += chunk
                        match = _UAPI_ERRNO_RE.search(buffer)
                        if match:
                            result["code"] = int(match.group(1))
                            result["text"] = buffer.decode("utf-8", errors="replace")
                            return
            except OSError as exc:
                result["error"] = str(exc)
            except Exception as exc:  # noqa: BLE001
                result["error"] = str(exc)

        thread = threading.Thread(target=worker, name="PortalWGUapi", daemon=True)
        thread.start()
        deadline = time.monotonic() + timeout
        while thread.is_alive():
            if abort is not None and abort.is_set():
                return None, "", "aborted"
            if time.monotonic() >= deadline:
                return None, "", "таймаут ожидания ответа движка"
            thread.join(0.05)
        if "error" in result:
            return None, "", str(result["error"])
        return result.get("code"), str(result.get("text") or ""), None

    def _poll_stats(self) -> None:
        stats: Optional[PortalRuntimeStats] = None
        try:
            code, text, error = self._uapi_exchange(b"get=1\n\n", timeout=1.5)
            if code == 0 and text:
                stats = PortalRuntimeStats.parse(text)
            elif error and error != "aborted":
                PortalLog.debug("Engine", f"Не удалось запросить статистику: {error}")
        finally:
            with self._lock:
                self._stats_in_flight = False
        if stats is not None:
            self.stats_polled.emit(stats)

    # ------------------------------------------------------------------ Сеть

    def _resolve_endpoints(
        self, config: PortalTunnelConfiguration
    ) -> Tuple[Dict[int, str], List[str]]:
        resolved: Dict[int, str] = {}
        endpoint_ips: List[str] = []
        for index, peer in enumerate(config.peers):
            raw = PortalValue.non_empty(peer.endpoint)
            if raw is None:
                continue
            canonical = PortalEndpoint.canonical(raw)
            if canonical is None:
                raise EngineError(f"Некорректный адрес сервера: «{raw}».")
            host = PortalEndpoint.host(canonical) or ""
            try:
                port = int(canonical.rsplit(":", 1)[1])
            except (ValueError, IndexError):
                raise EngineError(f"Некорректный адрес сервера: «{raw}».")

            ip = PortalIP.normalized_ip(host)
            if ip is None:
                try:
                    infos = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)
                except (OSError, UnicodeError):
                    raise EngineError(f"Не удалось разрешить адрес сервера: {host}.")
                candidates: List[str] = []
                for info in infos:
                    try:
                        address = str(info[4][0])
                    except (IndexError, TypeError):
                        continue
                    normalized = PortalIP.normalized_ip(address)
                    if normalized is not None and normalized not in candidates:
                        candidates.append(normalized)
                if not candidates:
                    raise EngineError(f"Не удалось разрешить адрес сервера: {host}.")
                v4 = [item for item in candidates if ":" not in item]
                ip = v4[0] if v4 else candidates[0]

            if ":" in ip:
                resolved[index] = f"[{ip}]:{port}"
            else:
                resolved[index] = f"{ip}:{port}"
            if ip not in endpoint_ips:
                endpoint_ips.append(ip)
        return resolved, endpoint_ips

    @staticmethod
    def _build_network_config(
        config: PortalTunnelConfiguration, endpoint_ips: List[str]
    ) -> Dict[str, Any]:
        allowed_ips: List[str] = []
        for peer in config.peers:
            for allowed in peer.allowed_ips:
                cidr = PortalIP.normalized_cidr(allowed) or (allowed or "").strip()
                if cidr and cidr not in allowed_ips:
                    allowed_ips.append(cidr)
        mtu = 0
        try:
            if config.interface.mtu:
                mtu = int(config.interface.mtu)
        except (TypeError, ValueError):
            mtu = 0
        dns_servers: List[str] = []
        for server in config.interface.dns:
            normalized = PortalIP.normalized_ip(server)
            if normalized and normalized not in dns_servers:
                dns_servers.append(normalized)
        return {
            "action": "configure",
            "interface": constants.TUNNEL_INTERFACE_NAME,
            "addresses": list(config.interface.addresses),
            "dns": dns_servers,
            "mtu": mtu,
            "allowed_ips": allowed_ips,
            "endpoint_ips": list(endpoint_ips),
        }

    def _run_network_script(
        self,
        payload: Dict[str, Any],
        abort: Optional[threading.Event] = None,
        timeout: float = _NETWORK_SCRIPT_TIMEOUT,
    ) -> Tuple[bool, str, List[str]]:
        if not IS_WINDOWS:
            return False, "PowerShell-настройка сети доступна только в Windows.", []
        env = os.environ.copy()
        env["PORTALWG_NET_CONFIG"] = json.dumps(payload, ensure_ascii=True)
        args = [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            NETWORK_SCRIPT,
        ]
        kwargs: Dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "env": env,
        }
        if IS_WINDOWS:
            kwargs["creationflags"] = _powershell_creationflags()
        try:
            proc = subprocess.Popen(args, **kwargs)
        except OSError as exc:
            return False, f"PowerShell недоступен: {exc}", []

        stdout_data = b""
        stderr_data = b""
        deadline = time.monotonic() + timeout
        try:
            while True:
                if abort is not None and abort.is_set():
                    self._kill_script(proc)
                    return False, "aborted", []
                if time.monotonic() >= deadline:
                    self._kill_script(proc)
                    return False, "таймаут выполнения PowerShell-скрипта", []
                try:
                    stdout_data, stderr_data = proc.communicate(timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if proc.poll() is None:
                self._kill_script(proc)

        stdout_text = (stdout_data or b"").decode("utf-8", errors="replace")
        stderr_text = (stderr_data or b"").decode("utf-8", errors="replace").strip()
        parsed = self._parse_script_output(stdout_text)
        if parsed is not None:
            ok = bool(parsed.get("ok"))
            error = str(parsed.get("error") or "")
            raw_warnings = parsed.get("warnings") or []
            if isinstance(raw_warnings, str):
                raw_warnings = [raw_warnings]
            warnings = [str(item) for item in raw_warnings if str(item).strip()]
            return ok, error, warnings
        detail = stderr_text or stdout_text.strip() or f"код выхода {proc.returncode}"
        return False, f"PowerShell завершился с ошибкой: {detail[:500]}", []

    @staticmethod
    def _parse_script_output(text: str) -> Optional[Dict[str, Any]]:
        for line in reversed((text or "").splitlines()):
            candidate = line.strip()
            if not candidate.startswith("{"):
                continue
            try:
                data = json.loads(candidate)
            except ValueError:
                continue
            if isinstance(data, dict) and "ok" in data:
                return data
        return None

    @staticmethod
    def _kill_script(proc: subprocess.Popen) -> None:
        try:
            if proc.poll() is None:
                proc.kill()
        except Exception:  # noqa: BLE001
            pass
        for stream in (proc.stdout, proc.stderr):
            try:
                if stream is not None:
                    stream.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            proc.wait(timeout=2.0)
        except Exception:  # noqa: BLE001
            pass

    def _cleanup_network(self) -> None:
        with self._lock:
            endpoint_ips = list(self._network_endpoint_ips)
        if not endpoint_ips and not IS_WINDOWS:
            with self._lock:
                self._network_endpoint_ips = []
            return
        payload = {
            "action": "cleanup",
            "interface": constants.TUNNEL_INTERFACE_NAME,
            "endpoint_ips": endpoint_ips,
        }
        ok, error, warnings = self._run_network_script(payload, abort=None, timeout=15.0)
        for warning in warnings:
            PortalLog.debug("Engine", f"Очистка маршрутов: {warning}")
        if not ok and error and error != "aborted":
            PortalLog.warning("Engine", f"Не удалось очистить маршруты к серверу: {error}")
        else:
            PortalLog.debug("Engine", "Маршруты к серверу очищены.")
        with self._lock:
            self._network_endpoint_ips = []
