"""UI-тесты главного окна и модели приложения (offscreen, движок — FakeEngine)."""

from __future__ import annotations

import codecs
import json
import os
import sys
import tempfile
import time
import traceback
import unittest
from pathlib import Path

from _support import (
    PUBLIC_KEY,
    FakeEngine,
    get_qapp,
    make_config,
    sample_uapi_stats,
)

from PySide6.QtWidgets import QApplication, QLabel

from portalwg import constants
from portalwg.app import AppViewModel
from portalwg.config import PortalConfigError, PortalTunnelConfiguration
from portalwg.main_window import (
    MainWindow,
    MissingPage,
    _EmptyProfilesView,
    _ProfileCard,
)
from portalwg.qr import QRCodeService
from portalwg.warp import WARPGenerationResult
from portalwg.widgets import ActionButton, ProfileActionButton
from portalwg.views.diagnostics import DiagnosticsView
from portalwg.views.editor import ProfileEditorView
from portalwg.views.qr_scan import QRScannerView
from portalwg.views.qr_view import QRCodeView
from portalwg.views.warp_view import WARPGeneratorView


class TestWindow(MainWindow):
    """MainWindow с перехватом модальных алертов (иначе offscreen-диалог блокирует тест)."""

    def __init__(self, model: AppViewModel):
        self.recorded_alerts = []
        super().__init__(model)

    def _on_alert(self, title: str, message: str) -> None:
        self.recorded_alerts.append((title, message))


def make_warp_result(
    *,
    profile_name: str = "WARP 26.12 14:05",
    config_text: str = None,
    include_i1: bool = True,
    endpoint: str = "162.159.192.1:2408",
    warp_enabled: bool = True,
    notes=None,
) -> WARPGenerationResult:
    text = make_config(amnezia=True) if config_text is None else config_text
    config = None
    try:
        config = PortalTunnelConfiguration.parse(text)
    except PortalConfigError:
        config = None
    return WARPGenerationResult(
        profile_name=profile_name,
        config_text=text,
        endpoint=endpoint,
        peer_public_key=PUBLIC_KEY,
        assigned_ipv4="172.16.0.2",
        assigned_ipv6="2606:4700:110:8a36::1",
        include_i1=include_i1,
        warp_enabled=warp_enabled,
        notes=list(notes or []),
        config=config,
    )


class AppUITestCase(unittest.TestCase):
    """База: временный каталог данных, offscreen-приложение, сбор ошибок слотов Qt."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="portalwg-ui-")
        self.tmp = Path(self._tmp.name)
        self._old_data_dir = os.environ.get("PORTALWG_DATA_DIR")
        os.environ["PORTALWG_DATA_DIR"] = str(self.tmp)
        self.app = get_qapp()
        self._errors = []
        self._old_hook = sys.excepthook

        def hook(exc_type, exc, tb):
            self._errors.append((exc_type, exc, "".join(traceback.format_exception(exc_type, exc, tb))))

        sys.excepthook = hook
        self._leaked = []
        self.model = None
        self.window = None
        self.engine = None
        self.alerts = []
        self.toasts = []
        self.new_fixture()

    def tearDown(self):
        # Снимаем окна с показа, останавливаем движки; объекты не удаляем до конца теста.
        for model, window, engine in self._leaked:
            try:
                window._quitting = True
                window.close()
                model.shutdown()
            except Exception:  # noqa: BLE001
                pass
        self._leaked.clear()
        self.app.processEvents()
        sys.excepthook = self._old_hook
        if self._old_data_dir is None:
            os.environ.pop("PORTALWG_DATA_DIR", None)
        else:
            os.environ["PORTALWG_DATA_DIR"] = self._old_data_dir
        self._tmp.cleanup()
        errors = list(self._errors)
        self._errors.clear()
        if errors:
            self.fail("Ошибки в обработчиках Qt:\n" + "\n".join(tb for _t, _e, tb in errors))

    # ------------------------------------------------------------ Помощники

    def new_fixture(self, engine: FakeEngine = None):
        if self.model is not None:
            self.model.shutdown()
            self.window._quitting = True
            self.window.close()
            self._leaked.append((self.model, self.window, self.engine))
            self.app.processEvents()
        engine = engine or FakeEngine()
        model = AppViewModel(engine=engine)
        window = TestWindow(model)
        window.show()
        self.app.processEvents()
        self.engine = engine
        self.model = model
        self.window = window
        self.alerts = window.recorded_alerts
        self.toasts = []
        model.toast_requested.connect(self.toasts.append)
        return model, window, engine

    def leak(self, model: AppViewModel, window: MainWindow, engine: FakeEngine):
        self._leaked.append((model, window, engine))

    def pump(self, ms: int = 0) -> None:
        self.app.processEvents()
        if ms > 0:
            time.sleep(ms / 1000.0)
            self.app.processEvents()

    def wait_until(self, predicate, timeout: float = 3.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        self.app.processEvents()
        return bool(predicate())

    def save_profile(self, name: str, config_text: str = None, source: str = "manual"):
        profile = self.model.save_profile(None, name, make_config() if config_text is None else config_text, source)
        self.assertIsNotNone(profile)
        self.pump()
        return profile

    def settings(self) -> dict:
        path = constants.settings_file()
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def card_widgets(self):
        layout = self.window._profiles_layout
        return [layout.itemAt(i).widget() for i in range(layout.count())]

    def card_buttons(self, card: _ProfileCard):
        return card.findChildren(ActionButton)

    def find_action(self, card: _ProfileCard, text: str) -> ActionButton:
        for button in self.card_buttons(card):
            if button._text == text:
                return button
        self.fail(f"Кнопка «{text}» не найдена в карточке профиля")

    def find_profile_action(self, card: _ProfileCard, tooltip: str) -> ProfileActionButton:
        for button in card.findChildren(ProfileActionButton):
            if button.toolTip() == tooltip:
                return button
        self.fail(f"Кнопка «{tooltip}» не найдена в карточке профиля")


class StartupAndHomeTests(AppUITestCase):
    def test_initial_state(self):
        model, window = self.model, self.window
        self.assertEqual(model.vpn_status, "disconnected")
        self.assertFalse(model.is_busy)
        self.assertFalse(model.is_tunnel_active)
        self.assertIsNone(model.selected_profile)
        self.assertEqual(model.profiles, [])
        self.assertEqual(window.size().width(), 480)
        self.assertEqual(window.size().height(), 880)
        self.assertIs(window._page, window._home_page)
        self.assertEqual(window._stack.count(), 1)
        self.assertEqual(window.windowTitle(), "Portal WG")

        self.assertEqual(window._headline_label.text(), "VPN отключён")
        self.assertEqual(window._subtitle_label.text(), "Добавьте профиль, чтобы подключиться.")
        self.assertFalse(window._profile_chip.isVisible())
        self.assertFalse(window._endpoint_pill.isVisible())
        self.assertEqual(window._rx_tile._value.text(), "—")
        self.assertEqual(window._tx_tile._value.text(), "—")
        self.assertEqual(window._hs_tile._value.text(), "—")
        self.assertEqual(window._session_tile._value.text(), "00:00")

        cards = self.card_widgets()
        self.assertEqual(len(cards), 1)
        self.assertIsInstance(cards[0], _EmptyProfilesView)
        self.assertEqual(window._profiles_header.subtitle_label.text(), "Нет сохранённых конфигураций")

        model.connect_selected()
        self.assertEqual(len(self.alerts), 1)
        title, message = self.alerts[0]
        self.assertEqual(title, "Профиль не выбран")
        self.assertIn("добавьте профиль", message.lower())
        self.assertEqual(model.vpn_status, "disconnected")

    def test_create_button_and_quick_actions(self):
        model, window, engine = self.model, self.window, self.engine
        window._create_button.click()
        self.pump()
        self.assertIsInstance(window._page, ProfileEditorView)
        model.close_route()
        self.pump()
        self.assertIs(window._page, window._home_page)

        window._diag_button.click()
        self.pump()
        self.assertIsInstance(window._page, DiagnosticsView)
        model.close_route()
        self.pump()

        # Быстрые действия: WARP и сканер QR.
        from portalwg.widgets import QuickActionButton

        quick_buttons = window._home_page.findChildren(QuickActionButton)
        warp_buttons = [b for b in quick_buttons if b._title == "WARP"]
        scan_buttons = [b for b in quick_buttons if b._title == "QR-код"]
        self.assertEqual(len(warp_buttons), 1)
        self.assertEqual(len(scan_buttons), 1)
        self.assertEqual(len(quick_buttons), 3)
        warp_buttons[0].click()
        self.pump()
        self.assertIsInstance(window._page, WARPGeneratorView)
        model.close_route()
        self.pump()
        scan_buttons[0].click()
        self.pump()
        self.assertIsInstance(window._page, QRScannerView)
        model.close_route()
        self.pump()
        self.assertEqual(engine.connect_calls, [])
        self.assertEqual(self.alerts, [])

    def test_save_select_update_profile(self):
        model, window = self.model, self.window
        p1 = self.save_profile("Дом", make_config(amnezia=True), "warp")
        self.assertEqual(len(model.profiles), 1)
        self.assertIs(model.selected_profile, p1)
        self.assertEqual(window._profiles_header.subtitle_label.text(), "Сохранено: 1 · нажмите на карточку, чтобы выбрать")
        cards = self.card_widgets()
        self.assertEqual(len(cards), 1)
        self.assertIsInstance(cards[0], _ProfileCard)

        p2 = self.save_profile("Дом", make_config(), "manual")
        self.assertEqual(p2.name, "Дом (2)")
        self.assertEqual(p2.source, "manual")
        self.assertEqual(model.selected_profile_id, p2.id)
        self.assertEqual(len(self.card_widgets()), 2)

        # Выбор профиля по id (без учёта регистра).
        model.select_profile(p1.id.lower())
        self.pump()
        self.assertEqual(model.selected_profile_id, p1.id)
        self.assertEqual(model.selected_profile.name, "Дом")
        self.assertTrue(p1.id == model.selected_profile_id)
        # Повторный выбор того же профиля — без изменений.
        model.select_profile(p1.id)
        self.assertEqual(model.selected_profile_id, p1.id)

        # Обновление сохраняет id, source и createdAt.
        updated = model.save_profile(p1.id, "  Дом обновлён  ", make_config(mtu="1400"), "manual")
        self.pump()
        self.assertIsNotNone(updated)
        self.assertEqual(updated.id, p1.id)
        self.assertEqual(updated.name, "Дом обновлён")
        self.assertEqual(updated.source, "warp")
        self.assertEqual(updated.created_at, p1.created_at)
        self.assertEqual(updated.endpoint_summary, "162.159.192.1:2408")
        self.assertEqual(len(model.profiles), 2)
        self.assertEqual(model.profile(p1.id).name, "Дом обновлён")
        self.assertIn("MTU = 1400", model.profile(p1.id).config_text)
        self.assertEqual(self.alerts, [])

        # Ошибка сохранения — алерт, список не меняется.
        self.assertIsNone(model.save_profile(None, "Плохой", "это не конфигурация", "manual"))
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.alerts[0][0], "Не удалось сохранить профиль")
        self.assertEqual(len(model.profiles), 2)


class ConnectionFlowTests(AppUITestCase):
    def test_toggle_connection_with_fake_engine(self):
        model, window, engine = self.model, self.window, self.engine
        p1 = self.save_profile("Дом", make_config(), "manual")
        before = time.time()
        model.toggle_connection()
        after = time.time()
        self.pump()

        self.assertEqual(engine.connect_calls, [p1.config_text])
        self.assertEqual(model.vpn_status, "connected")
        self.assertEqual(model.connected_profile_id, p1.id)
        self.assertEqual(model.engine_version, "amneziawg-go 0.0.20250522")
        self.assertIn("VPN подключён", self.toasts)
        self.assertIsNotNone(model.status_since)
        self.assertGreaterEqual(model.status_since, before - 0.01)
        self.assertLessEqual(model.status_since, after + 0.01)
        self.assertEqual(self.settings().get("connectedProfileID"), p1.id)
        self.assertFalse(model.is_busy)

        self.assertEqual(window._headline_label.text(), "Защищённое соединение активно")
        self.assertEqual(window._subtitle_label.text(), "Сессия 00:00 · ожидаем первый хендшейк…")
        self.assertTrue(window._profile_chip.isVisible())
        self.assertEqual(window._profile_chip._name, "Дом")
        self.assertTrue(window._endpoint_pill.isVisible())
        self.assertEqual(window._endpoint_pill._label.fullText(), "162.159.192.1:2408")
        self.assertEqual(window._rx_tile._value.text(), "0 Б")
        self.assertEqual(window._tx_tile._value.text(), "0 Б")
        self.assertEqual(window._hs_tile._value.text(), "—")
        self.assertEqual(window._session_tile._value.text(), "00:00")

        # Статистика с хендшейком 12 секунд назад.
        model.now = model.status_since + 12.0
        engine.push_stats(sample_uapi_stats(rx_bytes=1048576, tx_bytes=524288, handshake=model.now - 12.0))
        self.pump()
        self.assertIsNotNone(model.stats)
        self.assertEqual(window._rx_tile._value.text(), "1,0 МБ")
        self.assertEqual(window._tx_tile._value.text(), "512 КБ")
        self.assertEqual(window._hs_tile._value.text(), "12 с назад")
        self.assertEqual(window._session_tile._value.text(), "00:12")
        self.assertEqual(
            window._subtitle_label.text(),
            "Сессия 00:12 · хендшейк 12 с назад",
        )

        # Идёт время сессии.
        model.now = model.status_since + 65.0
        model.now_changed.emit()
        self.pump()
        self.assertEqual(window._session_tile._value.text(), "01:05")
        self.assertEqual(window._hs_tile._value.text(), "1 мин назад")
        self.assertEqual(
            window._subtitle_label.text(),
            "Сессия 01:05 · хендшейк 1 мин назад",
        )

        # Данные не того типа / пустая статистика игнорируются.
        engine.push_stats("not-stats")
        self.assertIsNotNone(model.stats)

        # Повторный toggle — отключение.
        model.toggle_connection()
        self.pump()
        self.assertEqual(engine.disconnect_calls, 1)
        self.assertEqual(model.vpn_status, "disconnected")
        self.assertFalse(model.is_busy)
        self.assertIsNone(model.connected_profile_id)
        self.assertIsNone(model.stats)
        self.assertIsNone(model.engine_version)
        self.assertIsNone(model.status_since)
        self.assertNotIn("connectedProfileID", self.settings())
        self.assertEqual(window._rx_tile._value.text(), "—")
        self.assertEqual(window._tx_tile._value.text(), "—")
        self.assertEqual(window._hs_tile._value.text(), "—")
        self.assertEqual(window._session_tile._value.text(), "00:00")
        self.assertEqual(window._headline_label.text(), "VPN отключён")
        self.assertEqual(window._subtitle_label.text(), "Нажмите кнопку, чтобы подключить профиль «Дом».")
        self.assertFalse(window._endpoint_pill.isVisible())
        self.assertEqual(self.alerts, [])

    def test_manual_connect_failure_flow(self):
        engine = FakeEngine(auto_connect=False)
        model, window, engine = self.new_fixture(engine)
        self.save_profile("Ручной")
        model.toggle_connection()
        self.pump()
        self.assertEqual(model.vpn_status, "connecting")
        self.assertTrue(model.is_busy)
        self.assertEqual(model.busy_message, "Подключение…")
        self.assertEqual(window._headline_label.text(), "Подключение…")
        self.assertEqual(
            window._subtitle_label.text(),
            "Сохраняем настройки и запускаем туннель AmneziaWG.",
        )

        engine.connect_failed.emit("Движок не найден: amneziawg-go.exe")
        self.pump()
        self.assertFalse(model.is_busy)
        self.assertIsNone(model.busy_message)
        self.assertIsNone(model.connected_profile_id)
        self.assertEqual(model.last_error, "Движок не найден: amneziawg-go.exe")
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.alerts[0], ("Не удалось подключиться", "Движок не найден: amneziawg-go.exe"))

        # Последующий статус disconnected от движка не показывает второй алерт.
        engine.push_status("disconnected")
        self.pump()
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(model.vpn_status, "disconnected")
        self.assertNotIn("connectedProfileID", self.settings())
        self.assertEqual(window._headline_label.text(), "VPN отключён")

    def test_disconnected_while_awaiting_connection(self):
        engine = FakeEngine(auto_connect=False)
        model, window, engine = self.new_fixture(engine)
        self.save_profile("Падает")
        model.toggle_connection()
        self.pump()
        self.assertTrue(model.is_busy)
        engine.push_status("disconnected")
        self.pump()
        self.assertEqual(len(self.alerts), 1)
        title, message = self.alerts[0]
        self.assertEqual(title, "Туннель не запустился")
        self.assertIn("amneziawg-go", message)
        self.assertIsNone(model.connected_profile_id)
        self.assertFalse(model.is_busy)
        self.assertEqual(model.last_error, message)
        self.assertNotIn("connectedProfileID", self.settings())
        self.assertEqual(window._rx_tile._value.text(), "—")

    def test_unexpected_disconnect(self):
        model, window, engine = self.model, self.window, self.engine
        self.save_profile("Обрыв")
        model.toggle_connection()
        self.pump()
        engine.unexpected_disconnect.emit("TUN-адаптер удалён")
        self.pump()
        self.assertEqual(self.alerts, [("Соединение прервано", "TUN-адаптер удалён")])
        self.assertEqual(model.last_error, "TUN-адаптер удалён")

    def test_switch_profile_waits_for_disconnect(self):
        engine = FakeEngine(auto_connect=True, auto_disconnect=False)
        model, window, engine = self.new_fixture(engine)
        p1 = self.save_profile("Первый")
        model.connect(p1)
        self.pump()
        self.assertEqual(model.vpn_status, "connected")
        self.assertEqual(engine.connect_calls, [p1.config_text])

        p2 = self.save_profile("Второй", make_config(mtu="1400"))
        model.connect(p2)
        self.pump()
        self.assertIs(model._pending_connect_profile, p2)
        self.assertEqual(model.busy_message, "Переподключение…")
        self.assertTrue(model.is_busy)
        self.assertEqual(engine.disconnect_calls, 1)
        self.assertEqual(engine.connect_calls, [p1.config_text])
        self.assertEqual(model.vpn_status, "disconnecting")
        self.assertEqual(window._headline_label.text(), "Переподключение…")
        self.assertEqual(window._subtitle_label.text(), "Переключаем туннель на выбранный профиль.")

        # Движок сообщил об отключении — запускается подключение нового профиля.
        engine.push_status("disconnected")
        self.pump()
        self.assertEqual(engine.connect_calls, [p1.config_text, p2.config_text])
        self.assertEqual(model.vpn_status, "connected")
        self.assertEqual(model.connected_profile_id, p2.id)
        self.assertIsNone(model._pending_connect_profile)
        self.assertFalse(model.is_busy)
        self.assertEqual(window._headline_label.text(), "Защищённое соединение активно")
        self.assertEqual(window._profile_chip._name, "Второй")
        # Выбранный профиль тоже второй (save_profile выбрал его).
        self.assertEqual(model.selected_profile_id, p2.id)

    def test_switch_profile_synchronous(self):
        model, window, engine = self.model, self.window, self.engine
        p1 = self.save_profile("Первый")
        model.connect(p1)
        self.pump()
        p2 = self.save_profile("Второй", make_config(mtu="1400"))
        model.connect(p2)
        self.pump()
        self.assertEqual(engine.connect_calls, [p1.config_text, p2.config_text])
        self.assertEqual(engine.disconnect_calls, 1)
        self.assertIsNone(model._pending_connect_profile)
        self.assertEqual(model.vpn_status, "connected")
        self.assertEqual(model.connected_profile_id, p2.id)
        self.assertFalse(model.is_busy)
        self.assertEqual(self.settings().get("connectedProfileID"), p2.id)
        self.assertEqual(self.alerts, [])

    def test_toggle_ignored_while_busy_or_disconnecting(self):
        engine = FakeEngine(auto_connect=False, auto_disconnect=False)
        model, window, engine = self.new_fixture(engine)
        self.save_profile("Занят")
        model.toggle_connection()
        self.pump()
        self.assertTrue(model.is_busy)
        calls_before = len(engine.connect_calls)
        model.toggle_connection()
        self.pump()
        self.assertEqual(len(engine.connect_calls), calls_before)
        self.assertEqual(engine.disconnect_calls, 0)
        self.assertEqual(model.vpn_status, "connecting")


class ImportTests(AppUITestCase):
    def test_import_files_encodings_and_errors(self):
        model = self.model
        folder = self.tmp / "imports"
        folder.mkdir()

        utf8 = folder / "Дом.conf"
        utf8.write_text("# Комментарий\n" + make_config(), encoding="utf-8")

        cp1251 = folder / "Офис.conf"
        cp1251.write_bytes(("# Комментарий\n" + make_config(endpoint="203.0.113.5:51820")).encode("cp1251"))

        bom_crlf = folder / "BOM.conf"
        bom_crlf.write_bytes(codecs.BOM_UTF8 + ("# BOM\n" + make_config(line_ending="\r\n")).encode("utf-8"))

        broken = folder / "Сломанный.conf"
        broken.write_text("это не конфигурация WireGuard", encoding="utf-8")

        model.import_files([str(utf8), str(cp1251), str(bom_crlf), str(broken)])
        self.pump()
        self.assertEqual(len(model.profiles), 3)
        names = [p.name for p in model.profiles]
        self.assertEqual(names, ["Дом", "Офис", "BOM"])
        self.assertTrue(all(p.source == "imported" for p in model.profiles))
        self.assertEqual(model.profiles[0].endpoint_summary, "162.159.192.1:2408")
        self.assertEqual(model.profiles[1].endpoint_summary, "203.0.113.5:51820")
        # Выбран последний успешно импортированный.
        self.assertEqual(model.selected_profile.name, "BOM")

        self.assertEqual(len(self.alerts), 1)
        title, message = self.alerts[0]
        self.assertEqual(title, "Импорт завершён с ошибками")
        self.assertIn("Импортировано профилей: 3. Выбран «BOM».", message)
        self.assertIn("Не удалось импортировать (1):", message)
        self.assertIn("Сломанный.conf:", message)
        self.assertNotIn("Дом.conf:", message)

        # Успешный одиночный импорт.
        single = folder / "Один.conf"
        single.write_text(make_config(), encoding="utf-8")
        model.import_files([str(single)])
        self.pump()
        self.assertEqual(len(self.alerts), 2)
        title, message = self.alerts[1]
        self.assertEqual(title, "Импорт завершён")
        self.assertEqual(message, "Профиль «Один» сохранён и выбран.")
        self.assertEqual(model.selected_profile.name, "Один")
        self.assertEqual(model.selected_profile.source, "imported")

        # Повторный импорт даёт уникальное имя.
        model.import_files([str(single)])
        self.pump()
        self.assertEqual(model.profiles[-1].name, "Один (2)")

        # Пустой список — без алертов.
        alerts_before = len(self.alerts)
        model.import_files([])
        self.assertEqual(len(self.alerts), alerts_before)

    def test_import_files_only_failures(self):
        model = self.model
        folder = self.tmp / "bad"
        folder.mkdir()
        bad = folder / "Пустой.conf"
        bad.write_text("", encoding="utf-8")
        model.import_files([str(bad)])
        self.pump()
        self.assertEqual(model.profiles, [])
        self.assertEqual(len(self.alerts), 1)
        title, message = self.alerts[0]
        self.assertEqual(title, "Импорт завершён с ошибками")
        self.assertIn("Не удалось импортировать (1):", message)
        self.assertNotIn("Импортировано профилей", message)

    def test_decode_text(self):
        decode = AppViewModel.decode_text
        text = make_config()
        self.assertEqual(decode(text.encode("utf-8")), text)
        self.assertEqual(decode(codecs.BOM_UTF8 + ("# Привет\n" + text).encode("utf-8")), "# Привет\n" + text)
        self.assertEqual(decode(("# Комментарий\n" + text).encode("cp1251")), "# Комментарий\n" + text)
        utf16_text = "# Цена 5 €\n" + text
        self.assertEqual(decode(utf16_text.encode("utf-16")), utf16_text)
        # Байты, не являющиеся UTF-8, читаются как cp1251/latin-1 без исключения.
        self.assertIsInstance(decode(b"\xff\xfe\xfd"), str)
        self.assertEqual(decode(b"\xff\xfe\xfd"), "яюэ")
        with self.assertRaises(PortalConfigError) as ctx:
            decode(b"a" * 1_000_001)
        self.assertIn("слишком большой", str(ctx.exception))

    def test_import_scanned_payload(self):
        model, window = self.model, self.window
        model.open_route("scanner")
        self.pump()
        self.assertIsInstance(window._page, QRScannerView)

        # Валидный payload: лист закрывается сразу, алерт приходит позже (500 мс).
        payload = QRCodeService.encode_share_payload(make_config())
        model.import_scanned_payload(payload)
        self.pump()
        self.assertIsNone(model.route)
        self.assertIs(window._page, window._home_page)
        self.assertEqual(len(model.profiles), 1)
        self.assertEqual(self.alerts, [])
        self.assertTrue(self.wait_until(lambda: len(self.alerts) == 1, timeout=3.0))
        title, message = self.alerts[0]
        self.assertEqual(title, "Профиль импортирован")
        self.assertIn("Импорт QR", message)
        self.assertIn("162.159.192.1:2408", message)
        self.assertIn("Пиров: 1.", message)
        profile = model.profiles[0]
        self.assertEqual(profile.name, "Импорт QR")
        self.assertEqual(profile.source, "qr")
        self.assertEqual(model.selected_profile_id, profile.id)

        # Мусор: алерт «QR-код не распознан», профиль не добавлен.
        model.open_route("scanner")
        self.pump()
        model.import_scanned_payload("совсем не qr")
        self.pump()
        self.assertIsNone(model.route)
        self.assertEqual(len(model.profiles), 1)
        self.assertTrue(self.wait_until(lambda: len(self.alerts) == 2, timeout=3.0))
        title, message = self.alerts[1]
        self.assertEqual(title, "QR-код не распознан")
        self.assertIn("portalwg://import?data=", message)

        # Повторный валидный импорт — имя «Импорт QR (2)».
        model.import_scanned_payload(make_config())
        self.assertTrue(self.wait_until(lambda: len(model.profiles) == 2, timeout=1.0))
        self.assertEqual(model.profiles[1].name, "Импорт QR (2)")
        self.assertTrue(self.wait_until(lambda: len(self.alerts) == 3, timeout=3.0))
        self.assertEqual(self.alerts[2][0], "Профиль импортирован")
        self.assertIn("Импорт QR (2)", self.alerts[2][1])

    def test_handle_incoming_url(self):
        model = self.model
        folder = self.tmp / "url"
        folder.mkdir()

        # Ссылка portalwg://import?data=...
        config_text = make_config(amnezia=False)
        model.handle_incoming_url(QRCodeService.encode_share_payload(config_text))
        self.pump()
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.alerts[0][0], "Профиль импортирован")
        self.assertEqual(model.profiles[0].name, "Импорт по ссылке")
        self.assertEqual(model.profiles[0].source, "qr")
        self.assertEqual(model.profiles[0].config_text, PortalTunnelConfiguration.parse(config_text).serialized())

        # Битая ссылка.
        model.handle_incoming_url("portalwg://import?data=bm90LWEtY29uZmln")
        self.pump()
        self.assertEqual(len(self.alerts), 2)
        title, message = self.alerts[1]
        self.assertEqual(title, "Ссылка не распознана")
        self.assertIn("portalwg://import?data=", message)
        self.assertEqual(len(model.profiles), 1)

        # Пустой аргумент игнорируется.
        model.handle_incoming_url("   ")
        self.assertEqual(len(self.alerts), 2)

        # Путь к файлу.
        conf = folder / "Локальный.conf"
        conf.write_text(make_config(mtu="1420"), encoding="utf-8")
        model.handle_incoming_url(str(conf))
        self.pump()
        self.assertEqual(len(model.profiles), 2)
        self.assertEqual(model.profiles[1].name, "Локальный")
        self.assertEqual(self.alerts[2][0], "Импорт завершён")

        # file:/// URI.
        uri_file = folder / "FromUri.conf"
        uri_file.write_text(make_config(mtu="1380"), encoding="utf-8")
        model.handle_incoming_url(uri_file.as_uri())
        self.pump()
        self.assertEqual(len(model.profiles), 3)
        self.assertEqual(model.profiles[2].name, "FromUri")
        self.assertEqual(self.alerts[3][0], "Импорт завершён")

        # Несуществующий путь и обычный текст — ничего не происходит.
        model.handle_incoming_url(str(folder / "missing.conf"))
        model.handle_incoming_url("обычный текст")
        self.assertEqual(len(model.profiles), 3)
        self.assertEqual(len(self.alerts), 4)


class RouteTests(AppUITestCase):
    def test_routes_open_and_close(self):
        model, window = self.model, self.window
        profile = self.save_profile("Маршруты")
        cases = (
            ("new", None, ProfileEditorView),
            ("edit", profile.id, ProfileEditorView),
            ("qr", profile.id, QRCodeView),
            ("warp", None, WARPGeneratorView),
            ("scanner", None, QRScannerView),
            ("diagnostics", None, DiagnosticsView),
        )
        for kind, payload, expected_type in cases:
            model.open_route(kind, payload)
            self.pump()
            self.assertIsInstance(window._page, expected_type, kind)
            self.assertIsNot(window._page, window._home_page, kind)
            self.assertEqual(window._stack.count(), 2, kind)
            self.assertIs(window._stack.currentWidget(), window._page, kind)
            self.assertIsInstance(model.route, tuple)
            self.assertEqual(model.route[0], kind)
            model.close_route()
            self.pump()
            self.assertIs(window._page, window._home_page, kind)
            self.assertEqual(window._stack.count(), 1, kind)
            self.assertIsNone(model.route)

        # Переход напрямую из одного листа в другой не копит страницы.
        model.open_route("warp")
        self.pump()
        model.open_route("diagnostics")
        self.pump()
        self.assertEqual(window._stack.count(), 2)
        self.assertIsInstance(window._page, DiagnosticsView)
        # Повторный close_route при отсутствии маршрута безопасен.
        model.close_route()
        self.pump()
        model.close_route()
        self.pump()
        self.assertIs(window._page, window._home_page)

    def test_missing_profile_pages(self):
        model, window = self.model, self.window
        for kind in ("edit", "qr"):
            model.open_route(kind, "NO-SUCH-PROFILE")
            self.pump()
            page = window._page
            self.assertIsInstance(page, MissingPage, kind)
            self.assertEqual(window._stack.count(), 2)
            texts = [label.text() for label in page.findChildren(QLabel)]
            self.assertIn("Профиль не найден — возможно, он был удалён.", texts)
            close_buttons = [b for b in page.findChildren(ActionButton) if b._text == "Закрыть"]
            self.assertEqual(len(close_buttons), 1)
            close_buttons[0].click()
            self.pump()
            self.assertIs(window._page, window._home_page)
            self.assertEqual(window._stack.count(), 1)

        # Неизвестный маршрут.
        model.open_route("unknown-route")
        self.pump()
        self.assertIsInstance(window._page, MissingPage)
        texts = [label.text() for label in window._page.findChildren(QLabel)]
        self.assertIn("Раздел недоступен.", texts)
        model.close_route()
        self.pump()
        self.assertIs(window._page, window._home_page)

    def test_close_route_without_route_is_noop(self):
        model, window = self.model, self.window
        model.close_route()
        self.pump()
        self.assertIs(window._page, window._home_page)
        self.assertIsNone(model.route)


class DeleteAndExportTests(AppUITestCase):
    def test_delete_prompt_and_confirm(self):
        model, window, engine = self.model, self.window, self.engine
        p1 = self.save_profile("Первый")
        p2 = self.save_profile("Второй")

        self.assertEqual(
            model.delete_prompt_text(p1),
            "Профиль «Первый» будет удалён без возможности восстановления.",
        )
        self.assertEqual(
            model.delete_prompt_text(p2),
            "Профиль «Второй» будет удалён без возможности восстановления.",
        )

        # Подключаем второй профиль: его удаление должно отключить туннель.
        model.connect(p2)
        self.pump()
        self.assertEqual(model.vpn_status, "connected")
        self.assertEqual(
            model.delete_prompt_text(p2),
            "Профиль «Второй» используется активным подключением. VPN будет отключён, "
            "профиль будет удалён без возможности восстановления.",
        )
        model.confirm_delete(p2.id)
        self.pump()
        self.assertEqual(engine.disconnect_calls, 1)
        self.assertEqual(model.vpn_status, "disconnected")
        self.assertIsNone(model.connected_profile_id)
        self.assertEqual([p.id for p in model.profiles], [p1.id])
        self.assertIn("Профиль удалён", self.toasts)
        self.assertNotIn("connectedProfileID", self.settings())

        # Удаление последнего профиля → пустое состояние.
        model.confirm_delete(p1.id)
        self.pump()
        self.assertEqual(model.profiles, [])
        self.assertIsNone(model.selected_profile)
        cards = self.card_widgets()
        self.assertEqual(len(cards), 1)
        self.assertIsInstance(cards[0], _EmptyProfilesView)
        self.assertEqual(window._headline_label.text(), "VPN отключён")
        self.assertEqual(window._subtitle_label.text(), "Добавьте профиль, чтобы подключиться.")
        self.assertEqual(self.toasts.count("Профиль удалён"), 2)

    def test_sanitized_file_name(self):
        model = self.model
        self.assertEqual(model.sanitized_file_name("WARP 26.12"), "WARP_26_12")
        self.assertEqual(model.sanitized_file_name(""), "PortalWG")
        self.assertEqual(model.sanitized_file_name("   "), "PortalWG")
        self.assertEqual(model.sanitized_file_name("a/b:c*d?e"), "a_b_c_d_e")
        self.assertEqual(model.sanitized_file_name("  leading and trailing  "), "leading_and_trailing")
        self.assertEqual(len(model.sanitized_file_name("x" * 100)), 48)
        self.assertEqual(model.sanitized_file_name("Имя"), "___")

    def test_copy_to_clipboard(self):
        model = self.model
        model.copy_to_clipboard("тестовый текст", "Скопировано в буфер")
        self.pump()
        clipboard = QApplication.clipboard()
        self.assertIsNotNone(clipboard)
        self.assertEqual(clipboard.text(), "тестовый текст")
        self.assertIn("Скопировано в буфер", self.toasts)


class WarpAndEngineActionTests(AppUITestCase):
    def test_save_warp_result_without_connect(self):
        model, window, engine = self.model, self.window, self.engine
        model.open_route("warp")
        self.pump()
        self.assertIsInstance(window._page, WARPGeneratorView)

        result = make_warp_result()
        model.save_warp_result(result, connect=False)
        self.pump()
        self.assertIsNone(model.route)
        self.assertIs(window._page, window._home_page)
        self.assertEqual(len(model.profiles), 1)
        profile = model.profiles[0]
        self.assertEqual(profile.name, "WARP 26.12 14:05")
        self.assertEqual(profile.source, "warp")
        self.assertEqual(profile.id, model.selected_profile_id)
        self.assertTrue(profile.is_amnezia)
        self.assertEqual(engine.connect_calls, [])
        # Алерт отложенный (450 мс).
        self.assertEqual(self.alerts, [])
        self.assertTrue(self.wait_until(lambda: len(self.alerts) == 1, timeout=3.0))
        title, message = self.alerts[0]
        self.assertEqual(title, "Профиль WARP добавлен")
        self.assertIn("WARP 26.12 14:05", message)
        self.assertIn("162.159.192.1:2408", message)
        self.assertIn("Сигнатура I1: включена", message)

        # Второй профиль с тем же именем получает суффикс (2), I1 отключена.
        model.open_route("warp")
        self.pump()
        result2 = make_warp_result(include_i1=False, config_text=make_config())
        model.save_warp_result(result2, connect=False)
        self.pump()
        self.assertEqual(model.profiles[1].name, "WARP 26.12 14:05 (2)")
        self.assertTrue(self.wait_until(lambda: len(self.alerts) == 2, timeout=3.0))
        self.assertIn("Сигнатура I1: отключена", self.alerts[1][1])

    def test_save_warp_result_with_connect(self):
        model, window, engine = self.model, self.window, self.engine
        model.open_route("warp")
        self.pump()
        result = make_warp_result(profile_name="WARP Connect", include_i1=False, config_text=make_config())
        model.save_warp_result(result, connect=True)
        self.pump()
        self.assertIsNone(model.route)
        self.assertEqual(len(model.profiles), 1)
        profile = model.profiles[0]
        self.assertEqual(profile.source, "warp")
        # Подключение отложено на 400 мс.
        self.assertEqual(engine.connect_calls, [])
        self.assertTrue(self.wait_until(lambda: model.vpn_status == "connected", timeout=3.0))
        self.assertEqual(engine.connect_calls, [profile.config_text])
        self.assertEqual(model.connected_profile_id, profile.id)
        self.assertEqual(self.alerts, [])
        self.assertIn("VPN подключён", self.toasts)
        self.assertIs(window._page, window._home_page)
        self.assertEqual(window._headline_label.text(), "Защищённое соединение активно")

    def test_save_warp_result_with_broken_config(self):
        model, window = self.model, self.window
        model.open_route("warp")
        self.pump()
        result = make_warp_result(config_text="это не конфигурация", include_i1=False)
        self.assertIsNone(result.config)
        model.save_warp_result(result, connect=False)
        self.pump()
        self.assertEqual(model.profiles, [])
        self.assertEqual(model.route[0], "warp")
        self.assertIsInstance(window._page, WARPGeneratorView)
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.alerts[0][0], "Не удалось сохранить профиль WARP")
        # Отложенных алертов об успехе нет.
        time.sleep(0.6)
        self.pump()
        self.assertEqual(len(self.alerts), 1)

    def test_ping_extension(self):
        model = self.model
        engine = self.engine
        model.ping_extension()
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.alerts[0][0], "Туннель не подключён")
        self.assertEqual(engine.stats_requests, 0)

        self.save_profile("Пинг")
        model.toggle_connection()
        self.pump()
        self.assertEqual(model.vpn_status, "connected")
        # При подключении статистика запрашивается сразу.
        self.assertEqual(engine.stats_requests, 1)
        self.alerts.clear()

        model.ping_extension()
        self.assertEqual(engine.stats_requests, 2)
        engine.push_stats(sample_uapi_stats())
        self.pump()
        self.assertEqual(
            self.alerts,
            [("Движок на связи", "amneziawg-go ответил на запрос статистики по UAPI.")],
        )
        self.assertFalse(model._ping_pending)

        # Нет ответа за 2,5 с — алерт по таймауту.
        self.alerts.clear()
        model.ping_extension()
        self.assertEqual(engine.stats_requests, 3)
        self.assertTrue(model._ping_pending)
        self.assertEqual(self.alerts, [])
        self.assertTrue(
            self.wait_until(lambda: len(self.alerts) == 1, timeout=4.5),
            "не дождались таймаута ping_extension",
        )
        title, message = self.alerts[0]
        self.assertEqual(title, "Движок не ответил")
        self.assertIn("2,5 с", message)
        self.assertFalse(model._ping_pending)

    def test_on_appear_restores_connected_profile(self):
        engine = FakeEngine()
        model, window, engine = self.new_fixture(engine)
        profile = self.save_profile("Восстановление", make_config(), "warp")
        model.toggle_connection()
        self.pump()
        self.assertEqual(model.vpn_status, "connected")
        self.assertEqual(self.settings().get("connectedProfileID"), profile.id)
        model.shutdown()

        # «Новый запуск»: движок уже подключён (например, после перезапуска UI у живого туннеля).
        engine2 = FakeEngine()
        engine2.status = "connected"
        model2 = AppViewModel(engine=engine2)
        model2.on_appear()
        window2 = TestWindow(model2)
        window2.show()
        self.pump()
        self.assertEqual(model2.vpn_status, "connected")
        self.assertEqual(model2.connected_profile_id, profile.id)
        self.assertEqual(window2._headline_label.text(), "Защищённое соединение активно")
        self.assertEqual(window2._profile_chip._name, "Восстановление")
        self.assertEqual(model2.engine_version, "amneziawg-go 0.0.20250522")
        self.leak(model2, window2, engine2)

    def test_close_shuts_down_engine(self):
        model, window, engine = self.model, self.window, self.engine
        window.close()
        self.pump()
        self.assertTrue(window._quitting)
        self.assertEqual(engine.shutdown_calls, 1)
        # Повторный shutdown идемпотентен.
        model.shutdown()
        model.shutdown()
        self.assertEqual(engine.shutdown_calls, 1)


class ProfileCardInteractionTests(AppUITestCase):
    def test_card_buttons_toggle_and_navigation(self):
        model, window, engine = self.model, self.window, self.engine
        profile = self.save_profile("Кнопки", make_config(amnezia=True), "warp")
        self.assertEqual(len(self.card_widgets()), 1)
        self.assertIsInstance(self.card_widgets()[0], _ProfileCard)
        self.assertEqual(model.selected_profile_id, profile.id)

        # Кнопка «Подключить» в карточке.
        card = self.card_widgets()[0]
        self.find_action(card, "Подключить").click()
        self.pump()
        self.assertEqual(engine.connect_calls, [profile.config_text])
        self.assertEqual(model.vpn_status, "connected")
        self.assertEqual(model.connected_profile_id, profile.id)

        # После перерисовки карточка содержит «Отключить».
        card = self.card_widgets()[0]
        self.assertIsInstance(card, _ProfileCard)
        self.find_action(card, "Отключить").click()
        self.pump()
        self.assertEqual(engine.disconnect_calls, 1)
        self.assertEqual(model.vpn_status, "disconnected")

        # Кнопка «Изменить профиль» открывает редактор.
        card = self.card_widgets()[0]
        self.find_profile_action(card, "Изменить профиль").click()
        self.pump()
        self.assertIsInstance(window._page, ProfileEditorView)
        model.close_route()
        self.pump()
        self.assertIs(window._page, window._home_page)

        # Кнопка «QR-код профиля» открывает QR-экран.
        card = self.card_widgets()[0]
        self.find_profile_action(card, "QR-код профиля").click()
        self.pump()
        self.assertIsInstance(window._page, QRCodeView)
        model.close_route()
        self.pump()
        self.assertIs(window._page, window._home_page)

        # Кнопка «Поделиться .conf» вызывает диалог сохранения; подменяем диалог в модуле app.
        import portalwg.app as app_module

        target = self.tmp / "exported.conf"
        saved = {}

        class FakeFileDialog:
            @staticmethod
            def getSaveFileName(parent, title, path, filt):  # noqa: ANN001, N802
                saved["parent"] = parent
                saved["title"] = title
                saved["path"] = path
                saved["filter"] = filt
                return str(target), filt

        original_dialog = app_module.QFileDialog
        app_module.QFileDialog = FakeFileDialog  # type: ignore[assignment]
        try:
            card = self.card_widgets()[0]
            self.find_profile_action(card, "Поделиться .conf").click()
            self.pump()
        finally:
            app_module.QFileDialog = original_dialog  # type: ignore[assignment]
        self.assertTrue(target.exists())
        self.assertEqual(target.read_text(encoding="utf-8"), profile.config_text)
        self.assertTrue(self.toasts and "exported.conf" in self.toasts[-1])
        # Кириллица в имени файла заменяется на '_' (как в iOS-версии), путь — в «Документах».
        self.assertEqual(saved["parent"], window)
        self.assertTrue(saved["path"].endswith("______.conf"))
        self.assertTrue(saved["path"].startswith(str(Path.home())))
        self.assertEqual(self.alerts, [])

        # Отмена диалога: файл не создаётся, алертов нет.
        class CancelFileDialog:
            @staticmethod
            def getSaveFileName(parent, title, path, filt):  # noqa: ANN001, N802
                return "", filt

        app_module.QFileDialog = CancelFileDialog  # type: ignore[assignment]
        try:
            card = self.card_widgets()[0]
            self.find_profile_action(card, "Поделиться .conf").click()
            self.pump()
        finally:
            app_module.QFileDialog = original_dialog  # type: ignore[assignment]
        self.assertEqual(self.alerts, [])

        # Ошибка записи файла (каталог не существует) → алерт.
        class BadFileDialog:
            @staticmethod
            def getSaveFileName(parent, title, path, filt):  # noqa: ANN001, N802
                return str(self.tmp / "no-such-dir" / "out.conf"), filt

        app_module.QFileDialog = BadFileDialog  # type: ignore[assignment]
        try:
            card = self.card_widgets()[0]
            self.find_profile_action(card, "Поделиться .conf").click()
            self.pump()
        finally:
            app_module.QFileDialog = original_dialog  # type: ignore[assignment]
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.alerts[0][0], "Не удалось сохранить файл")

    def test_card_click_selects_profile(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        model, window = self.model, self.window
        p1 = self.save_profile("Первый")
        p2 = self.save_profile("Второй")
        self.assertEqual(model.selected_profile_id, p2.id)
        cards = self.card_widgets()
        self.assertEqual(len(cards), 2)
        # Клик по карточке первого профиля выбирает его (тот же путь, что и в приложении).
        QTest.mouseClick(cards[0], Qt.MouseButton.LeftButton)
        self.pump()
        self.assertEqual(model.selected_profile_id, p1.id)
        cards = self.card_widgets()
        self.assertEqual(cards[0]._profile.id, p1.id)
        self.assertEqual(cards[1]._profile.id, p2.id)
        # Клик по второй карточке возвращает выбор на второй профиль.
        QTest.mouseClick(cards[1], Qt.MouseButton.LeftButton)
        self.pump()
        self.assertEqual(model.selected_profile_id, p2.id)


if __name__ == "__main__":
    unittest.main()
