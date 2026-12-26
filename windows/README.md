# Portal WG для Windows (x64)

Десктопный аналог iOS-клиента **Portal WG**: тёмный интерфейс, профили WireGuard / AmneziaWG, встроенный генератор Cloudflare WARP, QR-импорт/экспорт, диагностика и системный трей. Сетевой движок — официальный [`amneziawg-go`](https://github.com/amnezia-vpn/amneziawg-go) (тег `v3.1.20261221`) с драйвером **Wintun 0.14.1**.

Стек: Python 3.12+ · PySide6 (Qt 6) · PyInstaller (`--onefile`, `--windowed`) · GitHub Actions (`windows-latest`).

## Возможности

- **Главный экран** — большая кнопка подключения/отключения с анимацией статуса, выбор активного профиля, текущий эндпоинт, живые счётчики Rx/Tx, возраст последнего хендшейка и длительность сессии.
- **Профили** — хранение в `%AppData%\PortalWG\profiles.json`, импорт `.conf` (файл, drag & drop, буфер обмена), распознавание QR-кода из картинки, файла, буфера или скриншота экрана, экспорт в `.conf` и QR-код, копирование текста.
- **Редактор профиля** — стандартный WireGuard и все параметры AmneziaWG: `Jc`, `Jmin`, `Jmax`, `S1–S4`, `H1–H4`, `I1–I5`, `HeaderProtectionKey`, `ContentPaddingAddition`, `RekeyAfterTime`, `RekeyTimeout`, `RejectAfterTime`, `KeepaliveTimeout`, `MaxHandshakeAttempts`, `RandomTrailers`, `DisableCookies`; DNS, MTU, AllowedIPs, несколько пиров.
- **Генератор Cloudflare WARP** — регистрация нового аккаунта в один клик через API Cloudflare (`warp_enabled: true`) с автоматической подстановкой AmneziaWG-совместимых параметров (`Jc = 120`, `Jmin = 23`, `Jmax = 911`, `H1–H4 = 1..4`, сигнатура `I1` включается/отключается).
- **Диагностика** — состояние туннеля, версия движка, каталог данных и живой журнал `portalwg.log` с кнопками копирования и сохранения.
- **Системный трей** — «Открыть Portal WG», «Подключить», «Отключить», «Выход»; закрытие окна сворачивает приложение в трей, туннель продолжает работать; полный выход корректно останавливает туннель.
- **UAC** — манифест `requireAdministrator` (Wintun создаёт сетевой адаптер и меняет маршруты, для этого нужны права администратора).

## Установка и запуск

1. Скачайте артефакт `PortalWG-Windows-x64` из вкладки **Actions** последнего успешного запуска workflow **Build Windows App**.
2. Распакуйте архив `PortalWG-Windows-x64-portable.zip` (или возьмите `PortalWG-Windows-x64.exe` напрямую). Установка не требуется — это один автономный `.exe` со встроенными `amneziawg-go.exe`, `wintun.dll` и иконками.
3. Запустите `PortalWG-Windows-x64.exe` и подтвердите запрос UAC.
4. Добавьте профиль: **WARP** (генерация в 1 клик), **Импорт** (`.conf`) или **QR-код**, либо создайте конфигурацию вручную кнопкой **Создать**.

> Требования: Windows 10/11 x64, права администратора, исходящий HTTPS к `api.cloudflareclient.com` (для генерации WARP) и доступ к выбранному VPN-серверу.

### Где хранятся данные

Каталог `%AppData%\PortalWG\`:

| Файл | Назначение |
| --- | --- |
| `profiles.json` | Сохранённые профили и выбранный профиль |
| `settings.json` | Настройки приложения (`connectedProfileID`) |
| `active.conf` | Конфигурация активного подключения |
| `portalwg.log` | Журнал событий и движка (до 192 КБ, с автообрезкой) |

Переменная окружения `PORTALWG_DATA_DIR` переопределяет каталог данных (используется тестами и self-test).

## Как это работает

- `TunnelEngine` (`portalwg/engine.py`) запускает `bin/amneziawg-go.exe PortalWG`, ждёт появления адаптера Wintun, применяет IP-адреса, DNS, MTU и маршруты через PowerShell (`Get-NetAdapter` / `New-NetRoute` / `Set-DnsClientServerAddress`).
- Настройка туннеля передаётся ядру через UAPI-команду `set=1` по именованному каналу `\\.\pipe\ProtectedPrefix\Administrators\AmneziaWG\PortalWG`.
- Статистика (`rx_bytes`, `tx_bytes`, `last_handshake_time_sec`, `endpoint`) опрашивается через UAPI `get=1` раз в секунду и отображается на главном экране.
- При выходе (в том числе из трея) туннель отключается, процесс `amneziawg-go.exe` завершается, временные маршруты удаляются.

## Сборка из исходников

Нужны Python 3.12+, git и Go 1.25+ (для ядра). Из каталога `windows/`:

```powershell
# 1. Зависимости Python
python -m pip install -r requirements.txt

# 2. wintun.dll 0.14.1 (amd64)
Invoke-WebRequest -Uri "https://www.wintun.net/builds/wintun-0.14.1.zip" -OutFile wintun.zip
Expand-Archive wintun.zip -DestinationPath wintun-tmp -Force
New-Item -ItemType Directory -Force bin | Out-Null
Copy-Item wintun-tmp\wintun\bin\amd64\wintun.dll bin\wintun.dll

# 3. Ядро amneziawg-go (CGO не нужен)
$repo = (Get-Location).Path
$awg = Join-Path $env:TEMP "amneziawg-go-src"
git clone --depth 1 --branch v3.1.20261221 https://github.com/amnezia-vpn/amneziawg-go $awg
if (Test-Path $awg) {
    git -C $awg checkout v3.1.20261221
    Push-Location $awg
    $env:CGO_ENABLED = "0"; $env:GOOS = "windows"; $env:GOARCH = "amd64"
    go build -trimpath -ldflags="-s -w" -o (Join-Path $repo "bin\amneziawg-go.exe") .
    Pop-Location
}

# 4. Сборка .exe
python -m PyInstaller --noconfirm --clean PortalWG.spec
# Результат: dist\PortalWG-Windows-x64.exe
```

Запуск из исходников без сборки: `python main.py` (для реального туннеля нужны права администратора и `bin/`).

### Автоматическая сборка (GitHub Actions)

Workflow `.github/workflows/build-windows.yml` запускается на `push` в `main` (изменения в `windows/**` или самом workflow) и вручную (`workflow_dispatch`):

1. Клонирует `amneziawg-go` тега `v3.1.20261221` и собирает `windows/bin/amneziawg-go.exe` (`CGO_ENABLED=0 GOOS=windows GOARCH=amd64`).
2. Скачивает `wintun.dll` 0.14.1 из официального архива Wintun.
3. Ставит Python 3.12 и зависимости из `requirements.txt`.
4. Прогоняет тесты (`python -m unittest discover -s tests -v`).
5. Собирает `dist/PortalWG-Windows-x64.exe` через `PortalWG.spec`, упаковывает портативный ZIP и загружает артефакт **PortalWG-Windows-x64**.

## Структура проекта

```
windows/
├── main.py                    # точка входа + --self-test
├── PortalWG.spec              # спецификация PyInstaller (onefile, x64)
├── app.manifest               # UAC requireAdministrator, PerMonitorV2, Common Controls 6
├── requirements.txt
├── assets/                    # portalwg.ico, portalwg.png
├── bin/                       # amneziawg-go.exe, wintun.dll (в .gitignore, готовит CI)
├── portalwg/
│   ├── constants.py           # имя, версия, пути, тег ядра
│   ├── config.py              # парсер/валидатор WireGuard + AmneziaWG
│   ├── storage.py             # profiles.json, active.conf
│   ├── runtime_stats.py       # разбор UAPI-статистики и форматирование
│   ├── engine.py              # TunnelEngine: amneziawg-go, UAPI, Wintun, маршруты
│   ├── warp.py                # генератор Cloudflare WARP
│   ├── qr.py                  # QR-генерация и распознавание
│   ├── logging_utils.py       # portalwg.log
│   ├── theme.py               # палитра и шрифты (порт Theme.swift)
│   ├── widgets.py             # общие виджеты (Card, PowerButton, AlertDialog…)
│   ├── app.py                 # AppViewModel: состояние, профили, VPN, маршруты
│   ├── main_window.py         # главное окно, трей, drag & drop
│   └── views/                 # editor, warp_view, diagnostics, qr_view, qr_scan
└── tests/                     # unittest-набор (offscreen)
```

## Тесты и проверка

Из каталога `windows/`:

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python -m unittest discover -s tests -v       # модульные и UI-тесты (движок подменён FakeEngine)
python main.py --self-test                    # быстрая offscreen-проверка окна и всех экранов
```

Собранный `.exe` также поддерживает `PortalWG-Windows-x64.exe --self-test` (запуск с правами администратора; результат — в коде возврата и файле `portalwg.log`).

## Ограничения

- Только Windows 10/11 x64.
- Для подключения нужны права администратора (UAC) — требование драйвера Wintun.
- WARP-совместимые параметры AmneziaWG (`H1–H4 = 1..4`, `S1 = S2 = 0`) выбраны так, чтобы handshake проходил через серверы Cloudflare; `I1` (QUIC-сигнатура) заметно увеличивает размер конфига, поэтому профиль WARP с включённым `I1` может не поместиться в QR-код (лимит 2200 байт) — для QR отключите сигнатуру или поделитесь файлом `.conf`.
- Приложение не устанавливает службу и не работает как Windows-сервис: туннель живёт, пока запущен процесс (в том числе свёрнутый в трей).
