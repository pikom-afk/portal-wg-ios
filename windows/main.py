"""Точка входа Portal WG для Windows.

Запуск:
    python windows/main.py             — обычный запуск приложения (нужны права администратора для Wintun);
    python windows/main.py --self-test — offscreen-проверка сборки UI без создания туннеля.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path


def _ensure_package_path() -> None:
    root = Path(__file__).resolve().parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))


def _selftest_config() -> str:
    import base64

    private_key = base64.b64encode(bytes(range(1, 33))).decode("ascii")
    public_key = base64.b64encode(bytes(range(33, 65))).decode("ascii")
    return "\n".join(
        [
            "[Interface]",
            f"PrivateKey = {private_key}",
            "Address = 172.16.0.2/32",
            "DNS = 1.1.1.1",
            "MTU = 1280",
            "",
            "[Peer]",
            f"PublicKey = {public_key}",
            "AllowedIPs = 0.0.0.0/0, ::/0",
            "Endpoint = 162.159.192.1:2408",
            "",
        ]
    )


def run_self_test() -> int:
    """Offscreen-проверка: окно, все маршруты, сохранение профиля — без запуска туннеля."""
    _ensure_package_path()
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    data_dir = tempfile.mkdtemp(prefix="portalwg-selftest-")
    os.environ["PORTALWG_DATA_DIR"] = data_dir
    exit_code = 1
    errors = []
    old_hook = sys.excepthook

    def _hook(exc_type, exc, tb):
        errors.append((exc_type, exc))
        traceback.print_exception(exc_type, exc, tb)

    sys.excepthook = _hook
    try:
        from PySide6.QtWidgets import QApplication

        from portalwg import theme
        from portalwg.app import AppViewModel
        from portalwg.main_window import MainWindow

        app = QApplication.instance() or QApplication(["portalwg-selftest"])
        theme.apply_app_theme(app)

        model = AppViewModel()
        window = MainWindow(model)
        alerts = []
        try:
            model.alert_requested.disconnect(window._on_alert)
        except (RuntimeError, TypeError):
            pass
        model.alert_requested.connect(lambda title, message: alerts.append((title, message)))

        window.show()
        app.processEvents()

        profile = model.save_profile(None, "Self-test", _selftest_config(), "manual")
        if profile is None:
            raise RuntimeError("Не удалось сохранить тестовый профиль")
        app.processEvents()

        routes = (
            ("new", None),
            ("edit", profile.id),
            ("qr", profile.id),
            ("warp", None),
            ("scanner", None),
            ("diagnostics", None),
            ("edit", "MISSING-PROFILE"),
        )
        for kind, payload in routes:
            model.open_route(kind, payload)
            app.processEvents()
            if window._page is None or window._page is window._home_page:
                raise RuntimeError(f"Маршрут {kind!r} не открылся")

        model.close_route()
        app.processEvents()
        if window._page is not window._home_page:
            raise RuntimeError("Главный экран не восстановлен после закрытия листа")

        if alerts:
            raise RuntimeError(f"Неожиданные алерты: {alerts!r}")
        if errors:
            raise RuntimeError(f"Ошибки в обработчиках Qt: {errors!r}")

        window.close()
        app.processEvents()
        print("SELF-TEST OK")
        exit_code = 0
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        print("SELF-TEST FAILED", file=sys.stderr)
    finally:
        sys.excepthook = old_hook
        shutil.rmtree(data_dir, ignore_errors=True)
    return exit_code


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in args:
        return run_self_test()

    _ensure_package_path()

    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from portalwg import constants, theme
    from portalwg.app import AppViewModel
    from portalwg.main_window import MainWindow

    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(constants.APP_USER_MODEL_ID)
        except Exception:  # noqa: BLE001
            pass

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv if argv is None else [sys.argv[0], *args])
    app.setApplicationName(constants.APP_NAME)
    app.setApplicationDisplayName(constants.APP_NAME)
    app.setOrganizationName("PortalWG")
    icon = QIcon(str(constants.asset_path("portalwg.ico")))
    if not icon.isNull():
        app.setWindowIcon(icon)
    theme.apply_app_theme(app)

    model = AppViewModel()
    window = MainWindow(model)
    app.aboutToQuit.connect(model.shutdown)
    window.show()
    model.on_appear()

    incoming = [arg for arg in args if arg and not arg.startswith("-")]
    if incoming:
        QTimer.singleShot(400, lambda: [model.handle_incoming_url(arg) for arg in incoming])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
