"""Общие константы, пути и сведения о сборке Portal WG для Windows."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Portal WG"
APP_VERSION = "1.0.0"
APP_BUILD = "1"
URL_SCHEME = "portalwg"

# --- Файлы данных (%AppData%\\PortalWG) -------------------------------------
DATA_DIR_NAME = "PortalWG"
PROFILES_FILE_NAME = "profiles.json"
ACTIVE_CONFIG_FILE_NAME = "active.conf"
LOG_FILE_NAME = "portalwg.log"
SETTINGS_FILE_NAME = "settings.json"

MAX_LOG_SIZE = 192 * 1024
LOG_TRIM_TARGET = 96 * 1024

# --- Сетевой движок ----------------------------------------------------------
ENGINE_EXE_NAME = "amneziawg-go.exe"
WINTUN_DLL_NAME = "wintun.dll"
ENGINE_REPO = "https://github.com/amnezia-vpn/amneziawg-go"
ENGINE_TAG = "v3.1.20261221"
ENGINE_VERSION = "0.0.20250522"
WINTUN_VERSION = "0.14.1"
TUNNEL_INTERFACE_NAME = "PortalWG"
TUNNEL_DISPLAY_NAME = "Portal WG"

# Идентификатор приложения для WM_SETTINGCHANGE / задач.
APP_USER_MODEL_ID = "PortalWG.Windows"


def is_frozen() -> bool:
    """True, если код запущен из собранного PyInstaller .exe."""
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path:
    """Каталог ресурсов: _MEIPASS для onefile или windows/ при запуске из исходников."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def bin_dir() -> Path:
    """Каталог с amneziawg-go.exe и wintun.dll."""
    return bundle_dir() / "bin"


def engine_exe_path() -> Path:
    return bin_dir() / ENGINE_EXE_NAME


def wintun_dll_path() -> Path:
    return bin_dir() / WINTUN_DLL_NAME


def asset_path(name: str) -> Path:
    return bundle_dir() / "assets" / name


def data_dir() -> Path:
    """Рабочий каталог приложения. Переопределяется переменной PORTALWG_DATA_DIR (тесты)."""
    override = os.environ.get("PORTALWG_DATA_DIR", "").strip()
    if override:
        base = Path(override).expanduser()
    else:
        appdata = os.environ.get("APPDATA", "").strip()
        if appdata:
            base = Path(appdata) / DATA_DIR_NAME
        else:
            base = Path.home() / "AppData" / "Roaming" / DATA_DIR_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def profiles_file() -> Path:
    return data_dir() / PROFILES_FILE_NAME


def active_config_file() -> Path:
    return data_dir() / ACTIVE_CONFIG_FILE_NAME


def log_file() -> Path:
    return data_dir() / LOG_FILE_NAME


def settings_file() -> Path:
    return data_dir() / SETTINGS_FILE_NAME


def app_version_line() -> str:
    return f"Версия {APP_VERSION} ({APP_BUILD})"
