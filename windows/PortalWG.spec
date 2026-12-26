# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller-спецификация Portal WG для Windows (onefile, x64).

Собирает dist/PortalWG-Windows-x64.exe со встроенными:
  * amneziawg-go.exe и wintun.dll  -> bin/
  * portalwg.ico, portalwg.png     -> assets/
  * манифестом app.manifest (requireAdministrator, PerMonitorV2)

Запуск из каталога windows/:
    pyinstaller --noconfirm --clean PortalWG.spec
"""

from pathlib import Path

root = Path(SPECPATH).resolve()  # noqa: F821 - SPECPATH задаёт PyInstaller

engine_exe = root / "bin" / "amneziawg-go.exe"
wintun_dll = root / "bin" / "wintun.dll"
icon_file = root / "assets" / "portalwg.ico"
logo_file = root / "assets" / "portalwg.png"
manifest_file = root / "app.manifest"

for required in (engine_exe, wintun_dll, icon_file, logo_file, manifest_file):
    if not required.is_file():
        raise SystemExit(
            f"Не найден обязательный файл: {required}. "
            "Перед сборкой скачайте wintun.dll и соберите amneziawg-go.exe в windows/bin/ "
            "(см. .github/workflows/build-windows.yml)."
        )

hiddenimports = [
    "portalwg",
    "portalwg.app",
    "portalwg.config",
    "portalwg.constants",
    "portalwg.engine",
    "portalwg.logging_utils",
    "portalwg.main_window",
    "portalwg.qr",
    "portalwg.runtime_stats",
    "portalwg.storage",
    "portalwg.theme",
    "portalwg.warp",
    "portalwg.widgets",
    "portalwg.views",
    "portalwg.views.diagnostics",
    "portalwg.views.editor",
    "portalwg.views.qr_scan",
    "portalwg.views.qr_view",
    "portalwg.views.warp_view",
]

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=[
        (str(engine_exe), "bin"),
        (str(wintun_dll), "bin"),
    ],
    datas=[
        (str(icon_file), "assets"),
        (str(logo_file), "assets"),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PortalWG-Windows-x64",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon_file),
    uac_admin=True,
    manifest=str(manifest_file),
)
