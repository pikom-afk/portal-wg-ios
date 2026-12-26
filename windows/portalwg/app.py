"""Состояние приложения Portal WG для Windows (порт AppViewModel.swift)."""

from __future__ import annotations

import codecs
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QFileDialog

from . import constants
from .config import PortalConfigError
from .logging_utils import PortalLog
from .qr import QRCodeService
from .runtime_stats import PortalRuntimeStats
from .storage import PortalProfile, PortalProfileStore
from .engine import TunnelEngine

# Статусы, при которых туннель считается активным (как в iOS-версии).
ACTIVE_STATUSES = ("connected", "connecting", "reasserting", "disconnecting")


class AppViewModel(QObject):
    """Единое состояние приложения: профили, VPN, статистика, импорт/экспорт, WARP и маршруты."""

    profiles_changed = Signal()
    selected_changed = Signal()
    vpn_status_changed = Signal(str)
    stats_changed = Signal()
    busy_changed = Signal()
    engine_version_changed = Signal()
    now_changed = Signal()
    toast_requested = Signal(str)
    alert_requested = Signal(str, str)
    route_changed = Signal()

    def __init__(self, engine: Optional[QObject] = None, store: Optional[PortalProfileStore] = None, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._store = store if store is not None else PortalProfileStore()
        self._engine = engine if engine is not None else TunnelEngine(self)

        self.profiles: List[PortalProfile] = list(self._store.profiles)
        self.selected_profile_id: Optional[str] = self._store.selected_profile_id
        self.vpn_status: str = "disconnected"
        self.stats: Optional[PortalRuntimeStats] = None
        self.status_since: Optional[float] = None
        self.connected_profile_id: Optional[str] = None
        self.last_error: Optional[str] = None
        self.is_busy: bool = False
        self.busy_message: Optional[str] = None
        self.now: float = time.time()
        self.engine_version: Optional[str] = None
        self.route: Optional[Tuple[str, Any]] = None
        self._shutdown_done = False

        # Внутреннее состояние подключения.
        self._awaiting_connection = False
        self._awaiting_disconnect = False
        self._pending_connect_profile: Optional[PortalProfile] = None
        self._watchdog_timer: Optional[QTimer] = None
        self._applied_profile_id: Optional[str] = None
        self._ping_pending = False

        self._stats_timer = QTimer(self)
        self._stats_timer.setInterval(1000)
        self._stats_timer.timeout.connect(self._tick)

        self._engine.status_changed.connect(self._handle_status_change)
        self._engine.stats_polled.connect(self._handle_stats)
        self._engine.connect_failed.connect(self._handle_connect_failed)
        self._engine.unexpected_disconnect.connect(self._handle_unexpected_disconnect)

    # ------------------------------------------------------------ Свойства

    @property
    def selected_profile(self) -> Optional[PortalProfile]:
        if self.selected_profile_id is None:
            return None
        return self.profile(self.selected_profile_id)

    @property
    def connected_profile(self) -> Optional[PortalProfile]:
        if self.connected_profile_id is None:
            return None
        return self.profile(self.connected_profile_id)

    @property
    def current_profile_name(self) -> Optional[str]:
        if self.connected_profile is not None and self.is_tunnel_active:
            return self.connected_profile.name
        selected = self.selected_profile
        return selected.name if selected is not None else None

    @property
    def is_tunnel_active(self) -> bool:
        return self.vpn_status in ACTIVE_STATUSES

    @property
    def is_connected(self) -> bool:
        return self.vpn_status == "connected"

    @property
    def is_connecting(self) -> bool:
        return self.vpn_status in ("connecting", "reasserting")

    @property
    def can_toggle_connection(self) -> bool:
        if self.is_busy:
            return False
        return self.vpn_status != "disconnecting"

    def profile(self, profile_id: Any) -> Optional[PortalProfile]:
        target = str(profile_id or "").upper()
        for profile in self.profiles:
            if profile.id.upper() == target:
                return profile
        return None

    # ------------------------------------------------------- Жизненный цикл

    def on_appear(self) -> None:
        PortalLog.info("App", f"Запуск Portal WG; каталог данных {constants.data_dir()}")
        self.refresh_status()

    def refresh_status(self) -> None:
        self._handle_status_change(self._engine.status)

    def shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._stop_stats_timer()
        self._cancel_watchdog()
        self._ping_pending = False
        try:
            self._engine.shutdown()
        except Exception as exc:  # noqa: BLE001
            PortalLog.warning("App", f"Ошибка остановки движка при выходе: {exc}")

    # ----------------------------------------------------------- Настройки

    @staticmethod
    def _read_settings() -> Dict[str, Any]:
        try:
            data = json.loads(constants.settings_file().read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _write_settings(data: Dict[str, Any]) -> None:
        try:
            path = constants.settings_file()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8", newline="\n")
            os.replace(tmp, path)
        except OSError as exc:
            PortalLog.warning("Settings", f"Не удалось сохранить settings.json: {exc}")

    def _remember_connected_profile(self, profile_id: Optional[str]) -> None:
        data = self._read_settings()
        if profile_id:
            data["connectedProfileID"] = profile_id
        else:
            data.pop("connectedProfileID", None)
        self._write_settings(data)

    def _remembered_connected_profile(self) -> Optional[str]:
        raw = self._read_settings().get("connectedProfileID")
        if isinstance(raw, str) and raw:
            found = self.profile(raw)
            if found is not None:
                return found.id
        return None

    # ----------------------------------------------------- Уведомления UI

    def show_toast(self, message: str) -> None:
        self.toast_requested.emit(message)

    def _show_alert(self, title: str, message: str) -> None:
        self.alert_requested.emit(title, message)

    def _present_later(self, title: str, message: str, delay: float = 0.5) -> None:
        QTimer.singleShot(max(0, int(delay * 1000)), self, lambda: self._show_alert(title, message))

    # ------------------------------------------------------------- Маршруты

    def open_route(self, kind: str, payload: Any = None) -> None:
        self.route = (kind, payload)
        self.route_changed.emit()

    def close_route(self) -> None:
        if self.route is None:
            return
        self.route = None
        self.route_changed.emit()

    # --------------------------------------------------------- Подключение

    def toggle_connection(self) -> None:
        if self.is_busy:
            return
        if self.vpn_status in ("connected", "connecting", "reasserting"):
            self.disconnect_selected()
        elif self.vpn_status == "disconnecting":
            return
        else:
            self.connect_selected()

    def connect_selected(self) -> None:
        profile = self.selected_profile
        if profile is None:
            self._show_alert(
                "Профиль не выбран",
                "Сначала добавьте профиль: сгенерируйте Cloudflare WARP, импортируйте файл .conf или QR-код "
                "либо создайте конфигурацию вручную.",
            )
            return
        self.connect(profile)

    def connect(self, profile: PortalProfile) -> None:
        """Подключает профиль; если туннель уже активен — сначала отключает его и переподключается."""
        if self.is_busy:
            return
        if self.is_tunnel_active:
            PortalLog.info("VPN", f"Переподключение на профиль «{profile.name}»")
            self._pending_connect_profile = profile
            self._awaiting_connection = False
            self._awaiting_disconnect = False
            self._cancel_watchdog()
            self.set_busy(True, "Переподключение…")
            self._engine.disconnect()

            pending_id = profile.id

            def after_disconnect_check() -> None:
                pending = self._pending_connect_profile
                if pending is None or pending.id != pending_id or self._awaiting_connection:
                    return
                live_status = self._engine.status
                if live_status in ("disconnected", "invalid"):
                    self._pending_connect_profile = None
                    self.begin_connect(pending)
                    return
                # Страховка: если движок так и не сообщил об отключении — не оставляем UI занятым.
                QTimer.singleShot(9000, self, lambda: after_switch_timeout(pending_id))

            def after_switch_timeout(expected_id: str) -> None:
                pending = self._pending_connect_profile
                if pending is None or pending.id != expected_id:
                    return
                self._pending_connect_profile = None
                self._awaiting_disconnect = False
                self._applied_profile_id = None
                self.set_busy(False, None)
                self._show_alert(
                    "Не удалось переключить профиль",
                    "Туннель не отключился для переподключения. Попробуйте отключить VPN вручную и подключиться снова.",
                )

            QTimer.singleShot(3000, self, after_disconnect_check)
            return
        self.begin_connect(profile)

    def begin_connect(self, profile: PortalProfile) -> None:
        self._pending_connect_profile = None
        self._awaiting_disconnect = False
        self.connected_profile_id = profile.id
        self._remember_connected_profile(profile.id)
        self.status_since = time.time()
        self.now = time.time()
        self.last_error = None
        self._awaiting_connection = True
        self.set_busy(True, "Подключение…")
        PortalLog.info("VPN", f"Подключение профиля «{profile.name}» ({profile.endpoint_summary})")
        self._schedule_watchdog()
        self._engine.connect(profile.config_text)

    def disconnect_selected(self) -> None:
        self._pending_connect_profile = None
        self._applied_profile_id = None
        if self._awaiting_connection:
            self._awaiting_connection = False
            self._cancel_watchdog()
        if self.vpn_status in ("connected", "connecting", "reasserting"):
            self._awaiting_disconnect = True
            self.set_busy(True, "Отключение…")
            PortalLog.info("VPN", "Отключение по запросу пользователя")
            self._engine.disconnect()
        elif self.vpn_status == "disconnecting":
            self._awaiting_disconnect = True
            self.set_busy(True, "Отключение…")
        else:
            if self.is_busy:
                self.set_busy(False, None)

    def set_busy(self, busy: bool, message: Optional[str]) -> None:
        self.is_busy = bool(busy)
        self.busy_message = message
        self.busy_changed.emit()

    def _reload_from_store(self) -> None:
        self.profiles = list(self._store.profiles)
        self.selected_profile_id = self._store.selected_profile_id
        self.profiles_changed.emit()
        self.selected_changed.emit()

    # ------------------------------------------------ Наблюдение за статусом

    def _handle_status_change(self, status: str) -> None:
        previous = self.vpn_status
        self.vpn_status = status
        self.now = time.time()
        self.vpn_status_changed.emit(status)
        self.now_changed.emit()

        if status == "connected":
            self._awaiting_disconnect = False
            if self._awaiting_connection:
                self._awaiting_connection = False
                self._cancel_watchdog()
                self.set_busy(False, None)
            if self.status_since is None:
                self.status_since = time.time()
            if self.connected_profile_id is None:
                self.connected_profile_id = self._remembered_connected_profile() or self.selected_profile_id
            if self.connected_profile_id is not None:
                self._remember_connected_profile(self.connected_profile_id)
            self._start_stats_timer()
            self._fetch_stats()
            self.refresh_engine_version()
            if previous != "connected":
                PortalLog.info("VPN", "Туннель подключён")
                self.show_toast("VPN подключён")
                self._maybe_announce_applied_profile()

        elif status in ("connecting", "reasserting"):
            if previous in ("disconnected", "invalid") or self.status_since is None:
                self.status_since = time.time()
            self._start_stats_timer()

        elif status == "disconnecting":
            pass

        else:  # disconnected / invalid
            was_attempting = self._awaiting_connection
            self._awaiting_connection = False
            self._ping_pending = False
            self._cancel_watchdog()

            if self._awaiting_disconnect:
                self._awaiting_disconnect = False
                self.set_busy(False, None)

            if was_attempting:
                self.set_busy(False, None)
                self.connected_profile_id = None
                self._remember_connected_profile(None)
                self.status_since = None
                self._applied_profile_id = None
                message = (
                    "Движок туннеля amneziawg-go завершился, не установив соединение. Проверьте права "
                    "администратора, файлы движка в папке установки и журнал раздела «Диагностика»."
                )
                self.last_error = message
                PortalLog.error("VPN", "Туннель завершился до подключения")
                self._show_alert("Туннель не запустился", message)

            self._stop_stats_timer()
            if self.stats is not None:
                self.stats = None
                self.stats_changed.emit()
            if self.engine_version is not None:
                self.engine_version = None
                self.engine_version_changed.emit()
            self.status_since = None
            self.now = time.time()
            self.now_changed.emit()

            if self._pending_connect_profile is None:
                if self.connected_profile_id is not None:
                    self.connected_profile_id = None
                    self._remember_connected_profile(None)
                if self.is_busy and self.busy_message == "Переподключение…":
                    self.set_busy(False, None)
            pending = self._pending_connect_profile
            if pending is not None:
                self._pending_connect_profile = None
                self.begin_connect(pending)

    def _handle_connect_failed(self, message: str) -> None:
        if self._awaiting_connection:
            self._awaiting_connection = False
            self._cancel_watchdog()
            self.set_busy(False, None)
            self.connected_profile_id = None
            self._remember_connected_profile(None)
            self.status_since = None
        self._applied_profile_id = None
        self.last_error = message
        PortalLog.error("VPN", f"Не удалось подключиться: {message}")
        self._show_alert("Не удалось подключиться", message)

    def _handle_unexpected_disconnect(self, message: str) -> None:
        self._applied_profile_id = None
        self.last_error = message
        PortalLog.error("VPN", f"Соединение прервано: {message}")
        self._show_alert("Соединение прервано", message)

    def _maybe_announce_applied_profile(self) -> None:
        applied_id = self._applied_profile_id
        if applied_id is None:
            return
        if self.connected_profile_id is None or self.connected_profile_id.upper() != applied_id.upper():
            return
        self._applied_profile_id = None
        profile = self.profile(applied_id)
        if profile is not None:
            self.show_toast(f"Профиль «{profile.name}» применён")

    # ------------------------------------------------------------- Watchdog

    def _schedule_watchdog(self) -> None:
        self._cancel_watchdog()
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(35_000)
        timer.timeout.connect(self._on_watchdog)
        self._watchdog_timer = timer
        timer.start()

    def _cancel_watchdog(self) -> None:
        timer = self._watchdog_timer
        self._watchdog_timer = None
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    def _on_watchdog(self) -> None:
        if self._watchdog_timer is not None:
            self._watchdog_timer.deleteLater()
            self._watchdog_timer = None
        if not self._awaiting_connection:
            return
        self._awaiting_connection = False
        self.set_busy(False, None)
        self.connected_profile_id = None
        self._remember_connected_profile(None)
        self.status_since = None
        self._stop_stats_timer()
        message = "Туннель не подключился за 35 секунд. Откройте раздел «Диагностика» и проверьте журнал."
        self.last_error = message
        self._show_alert("Туннель не запустился", message)
        if self.is_tunnel_active:
            self._engine.disconnect()

    # ----------------------------------------------------------- Статистика

    def _start_stats_timer(self) -> None:
        if not self._stats_timer.isActive():
            self._stats_timer.start()

    def _stop_stats_timer(self) -> None:
        self._stats_timer.stop()

    def _tick(self) -> None:
        self.now = time.time()
        self.now_changed.emit()
        if self.vpn_status == "connected":
            self._fetch_stats()

    def _fetch_stats(self) -> None:
        if self.vpn_status != "connected":
            return
        self._engine.request_stats()

    def _handle_stats(self, stats: Any) -> None:
        if self.vpn_status != "connected" or not isinstance(stats, PortalRuntimeStats):
            return
        self.stats = stats
        self.stats_changed.emit()
        if self._ping_pending:
            self._ping_pending = False
            self._show_alert("Движок на связи", "amneziawg-go ответил на запрос статистики по UAPI.")

    def refresh_engine_version(self) -> None:
        version: Optional[str] = None
        if self.vpn_status == "connected":
            version = f"amneziawg-go {constants.ENGINE_VERSION}"
        if version != self.engine_version:
            self.engine_version = version
            self.engine_version_changed.emit()

    def ping_extension(self) -> None:
        if self.vpn_status != "connected":
            self._show_alert("Туннель не подключён", "Проверить сетевой движок можно только при активном подключении.")
            return
        if self._ping_pending:
            return
        self._ping_pending = True
        self._engine.request_stats()
        QTimer.singleShot(2500, self, self._on_ping_timeout)

    def _on_ping_timeout(self) -> None:
        if not self._ping_pending:
            return
        self._ping_pending = False
        self._show_alert(
            "Движок не ответил",
            "Движок amneziawg-go не ответил на запрос статистики за 2,5 с. Проверьте журнал ниже и при "
            "необходимости переподключите VPN.",
        )

    # ------------------------------------------------------------- Профили

    def select_profile(self, profile_id: str) -> None:
        if self.selected_profile_id is not None and self.selected_profile_id.upper() == str(profile_id or "").upper():
            return
        target = self.profile(profile_id)
        if target is None:
            return
        self._store.select_profile(target.id)
        self._reload_from_store()
        PortalLog.info("Profiles", f"Выбран профиль «{target.name}»")

    def save_profile(
        self,
        editing_id: Optional[str],
        name: str,
        config_text: str,
        source: str = "manual",
    ) -> Optional[PortalProfile]:
        try:
            if editing_id:
                profile = self._store.update_profile(editing_id, name, config_text)
            else:
                base = (name or "").strip()
                final_name = self._store.unique_name(base if base else "Профиль")
                profile = self._store.add_profile(final_name, config_text, source)
            self._reload_from_store()
            PortalLog.info(
                "Profiles",
                f"Сохранён профиль «{profile.name}» ({profile.endpoint_summary}, пиров: {profile.peer_count})",
            )
            return profile
        except Exception as exc:  # noqa: BLE001
            self._show_alert("Не удалось сохранить профиль", str(exc) or "Неизвестная ошибка.")
            return None

    def delete_prompt_text(self, profile: PortalProfile) -> str:
        active = self.connected_profile_id is not None and self.connected_profile_id.upper() == profile.id.upper() and self.is_tunnel_active
        if active:
            return (
                f"Профиль «{profile.name}» используется активным подключением. VPN будет отключён, "
                "профиль будет удалён без возможности восстановления."
            )
        return f"Профиль «{profile.name}» будет удалён без возможности восстановления."

    def confirm_delete(self, profile_id: str) -> None:
        pending = self._pending_connect_profile
        if pending is not None and pending.id.upper() == str(profile_id or "").upper():
            self._pending_connect_profile = None
        active_id = self.connected_profile_id
        if active_id is not None and active_id.upper() == str(profile_id or "").upper() and self.is_tunnel_active:
            self.disconnect_selected()
        self._store.delete_profile(profile_id)
        self._reload_from_store()
        PortalLog.info("Profiles", f"Удалён профиль {profile_id}")
        self.show_toast("Профиль удалён")

    # -------------------------------------------------------------- Импорт

    @staticmethod
    def decode_text(data: bytes) -> str:
        if len(data) > 1_000_000:
            raise PortalConfigError.structure(
                "Файл слишком большой (более 1 МБ) — это не похоже на конфигурацию .conf."
            )
        if data.startswith(codecs.BOM_UTF8):
            try:
                return data.decode("utf-8-sig")
            except UnicodeDecodeError:
                pass
        # UTF-16 проверяем до UTF-8: текст с BOM UTF-16 может случайно оказаться валидным UTF-8.
        if data.startswith(codecs.BOM_UTF16_LE) or data.startswith(codecs.BOM_UTF16_BE):
            try:
                return data.decode("utf-16")
            except UnicodeDecodeError:
                pass
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            pass
        for encoding in ("cp1251", "latin-1"):
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise PortalConfigError.structure("Не удалось определить кодировку текста файла.")

    def import_files(self, paths: List[str]) -> None:
        file_paths = [Path(p) for p in paths if p]
        if not file_paths:
            return
        imported: List[PortalProfile] = []
        failures: List[str] = []
        for path in file_paths:
            try:
                data = path.read_bytes()
                text = self.decode_text(data)
                raw_name = path.stem.strip()
                base_name = raw_name if raw_name else "Импорт"
                profile = self._store.add_profile(self._store.unique_name(base_name), text, "imported")
                imported.append(profile)
                PortalLog.info("Import", f"Импортирован профиль «{profile.name}» из {path.name}")
            except Exception as exc:  # noqa: BLE001
                failures.append(f"{path.name}: {exc}")
                PortalLog.warning("Import", f"Не удалось импортировать {path.name}: {exc}")

        self._reload_from_store()

        if not imported and not failures:
            return
        lines: List[str] = []
        if imported:
            if len(imported) == 1:
                lines.append(f"Профиль «{imported[0].name}» сохранён и выбран.")
            else:
                lines.append(f"Импортировано профилей: {len(imported)}. Выбран «{imported[-1].name}».")
        if failures:
            if lines:
                lines.append("")
            lines.append(f"Не удалось импортировать ({len(failures)}):")
            lines.extend(failures)
        title = "Импорт завершён" if not failures else "Импорт завершён с ошибками"
        self._show_alert(title, "\n".join(lines))

    def import_config_text(
        self,
        text: str,
        name: str,
        source: str,
        success_title: str = "Профиль добавлен",
        success_delay: float = 0.0,
        show_success_alert: bool = True,
    ) -> Optional[PortalProfile]:
        try:
            profile = self._store.add_profile(self._store.unique_name(name), text, source)
            self._reload_from_store()
            PortalLog.info("Profiles", f"Добавлен профиль «{profile.name}» ({source})")
            if show_success_alert:
                message = (
                    f"Профиль «{profile.name}» сохранён и выбран.\n"
                    f"Эндпоинт: {profile.endpoint_summary}\n"
                    f"Пиров: {profile.peer_count}."
                )
                if success_delay > 0:
                    self._present_later(success_title, message, success_delay)
                else:
                    self._show_alert(success_title, message)
            return profile
        except Exception as exc:  # noqa: BLE001
            self._show_alert("Конфигурация не принята", str(exc) or "Неизвестная ошибка.")
            return None

    def import_scanned_payload(self, raw: str) -> None:
        """Импорт из QR-сканера: закрывает лист и показывает результат после его исчезновения."""
        self.close_route()
        text = QRCodeService.decode_payload(raw)
        if text is None:
            self._present_later(
                "QR-код не распознан",
                "В коде нет конфигурации WireGuard/AmneziaWG. Ожидается текст .conf, base64 или ссылка "
                "portalwg://import?data=….",
            )
            return
        try:
            profile = self._store.add_profile(self._store.unique_name("Импорт QR"), text, "qr")
            self._reload_from_store()
            PortalLog.info("Import", f"Профиль «{profile.name}» импортирован из QR-кода")
            self._present_later(
                "Профиль импортирован",
                f"Профиль «{profile.name}» сохранён и выбран.\n"
                f"Эндпоинт: {profile.endpoint_summary}\n"
                f"Пиров: {profile.peer_count}.",
            )
        except Exception as exc:  # noqa: BLE001
            self._present_later("Конфигурация не принята", str(exc) or "Неизвестная ошибка.")

    def handle_incoming_url(self, url: str) -> None:
        """Обработка внешних ссылок: portalwg://import?data=… или путь к файлу."""
        raw = (url or "").strip()
        if not raw:
            return
        lowered = raw.lower()
        if lowered.startswith("portalwg://"):
            text = QRCodeService.decode_payload(raw)
            if text is None:
                self._show_alert(
                    "Ссылка не распознана",
                    "Ожидается ссылка вида portalwg://import?data=<конфигурация в base64url>.",
                )
                return
            self.import_config_text(text, "Импорт по ссылке", "qr", success_title="Профиль импортирован")
            return
        if lowered.startswith("file://"):
            from urllib.parse import unquote, urlparse

            parsed = urlparse(raw)
            path = unquote(parsed.path)
            if os.name == "nt" and path.startswith("/") and len(path) > 2 and path[2] == ":":
                path = path[1:]
            self.import_files([path])
            return
        if os.path.exists(raw):
            self.import_files([raw])

    # ---------------------------------------------------------------- WARP

    def save_warp_result(self, result: Any, connect: bool) -> None:
        try:
            profile = self._store.add_profile(
                self._store.unique_name(result.profile_name), result.config_text, "warp"
            )
        except Exception as exc:  # noqa: BLE001
            self._show_alert("Не удалось сохранить профиль WARP", str(exc) or "Неизвестная ошибка.")
            return
        self._reload_from_store()
        PortalLog.info("WARP", f"Сохранён профиль «{profile.name}» (эндпоинт {result.endpoint})")
        self.close_route()
        if connect:
            QTimer.singleShot(400, self, lambda: self.connect(profile))
        else:
            message = (
                f"Профиль «{profile.name}» сохранён и выбран.\n"
                f"Эндпоинт: {profile.endpoint_summary}\n"
                f"Сигнатура I1: {'включена' if result.include_i1 else 'отключена'}."
            )
            self._present_later("Профиль WARP добавлен", message, 0.45)

    # --------------------------------------------------- Экспорт и буфер

    def sanitized_file_name(self, name: str) -> str:
        allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_ ")
        filtered = "".join(ch if ch in allowed else "_" for ch in (name or ""))
        base = filtered.strip()
        if not base:
            base = "PortalWG"
        return base[:48].replace(" ", "_")

    def export_conf_file(self, parent: Optional[QWidget], profile: PortalProfile) -> Optional[str]:  # type: ignore[name-defined]  # noqa: F821
        window = None
        if parent is not None:
            try:
                window = parent.window()
            except Exception:  # noqa: BLE001
                window = parent
        base_dir = Path.home() / "Documents"
        if not base_dir.is_dir():
            base_dir = Path.home()
        default_path = base_dir / (self.sanitized_file_name(profile.name) + ".conf")
        try:
            path, _selected = QFileDialog.getSaveFileName(
                window,
                "Сохранить конфигурацию .conf",
                str(default_path),
                "Конфигурация WireGuard (*.conf);;Все файлы (*)",
            )
        except Exception as exc:  # noqa: BLE001
            self._show_alert("Не удалось сохранить файл", str(exc))
            return None
        if not path:
            return None
        try:
            target = Path(path)
            if target.suffix == "":
                target = target.with_suffix(".conf")
            target.write_text(profile.config_text, encoding="utf-8", newline="\n")
        except OSError as exc:
            self._show_alert("Не удалось сохранить файл", str(exc))
            return None
        PortalLog.info("Profiles", f"Профиль «{profile.name}» экспортирован в {target}")
        self.show_toast(f"Файл «{target.name}» сохранён")
        return str(target)

    def copy_to_clipboard(self, text: str, toast_message: str) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        self.show_toast(toast_message)

    # ---------------------------------------------------------- Диагностика

    def reload_selected_profile_in_tunnel(self) -> None:
        if self.vpn_status != "connected":
            self._show_alert(
                "Туннель не подключён",
                "Применить профиль можно только при активном подключении: сначала подключите VPN.",
            )
            return
        profile = self.selected_profile
        if profile is None:
            self._show_alert("Профиль не выбран", "Выберите профиль в списке на главном экране.")
            return
        if self.is_busy:
            self._show_alert(
                "Дождитесь завершения операции",
                "Сейчас выполняется подключение или отключение туннеля. Повторите через несколько секунд.",
            )
            return
        PortalLog.info("VPN", f"Применение профиля «{profile.name}» переподключением туннеля")
        self._applied_profile_id = profile.id
        self.connect(profile)
