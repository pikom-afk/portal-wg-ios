# Portal WG — AmneziaWG-клиент для iOS

Нативное iOS-приложение (Swift + SwiftUI) с собственным сетевым расширением
`PacketTunnelProvider` на движке [amneziawg-apple](https://github.com/amnezia-vpn/amneziawg-apple) v3.1.6
(AmneziaWG + Xray): подключение, полный редактор `.conf`, генератор бесплатных
профилей Cloudflare WARP, импорт/экспорт `.conf` и QR-коды.

Сборка рассчитана на **GitHub Actions** (`macos-15-intel`, Xcode 16.4 / iOS 18.5 SDK): Mac и Apple Developer
Account для получения `.ipa` не нужны. В артефакте CI лежат два IPA — один для
установки через **TrollStore**, второй полностью неподписанный (для ручной
подписи).

> **Важно про бесплатный Apple ID.** Учётная запись Apple ID без платной подписки
> Apple Developer Program (Personal Team) **не позволяет** использовать
> entitlements `Network Extension` (`packet-tunnel-provider`) и `App Groups`.
> Приложение удастся установить и открыть (Sideloadly / AltStore / Xcode), но
> создать VPN-туннель и сохранить профили в общий контейнер не получится.
> Рабочие варианты: **TrollStore** (без сертификата) или **платный Apple
> Developer Account** (99 $/год) для ручной подписи. Подробности — в разделах
> ниже.

---

## Возможности

- **Подключение в одно касание.** Кнопка «Подключить / Отключить», живой статус
  туннеля, таймер, скорость и переданный трафик (приём/передача), версия
  сетевого движка.
- **Профили.** Список, выбор активного, переименование, удаление, создание с
  нуля; профили и настройки хранятся только на устройстве.
- **Полный редактор конфигурации** WireGuard / AmneziaWG: `[Interface]`
  (`PrivateKey`, `Address`, `DNS`, `ListenPort`, `MTU`) и `[Peer]`
  (`PublicKey`, `PresharedKey`, `AllowedIPs`, `Endpoint`, `PersistentKeepalive`)
  плюс все AmneziaWG-поля: `Jc`, `Jmin`, `Jmax`, `S1`–`S4`, `H1`–`H4`,
  `I1`–`I5`, `HeaderProtectionKey`, `ContentPaddingAddition`,
  `RekeyAfterTime`, `RekeyTimeout`, `RejectAfterTime`, `KeepaliveTimeout`,
  `MaxHandshakeAttempts`, `RandomTrailers`, `DisableCookies`.
  Есть режим «Форма» и режим «Текст», понятные ошибки валидации на русском.
- **Импорт** `.conf` из «Файлов» / «Открыть в…», по URL-схеме
  `portalwg://import?data=...`, из QR-кода (камера) или вставкой base64 / текста.
- **Экспорт**: поделиться файлом `.conf`, скопировать текст, показать QR-код.
- **Генератор Cloudflare WARP.** По нажатию кнопки создаётся ключевая пара
  Curve25519 (CryptoKit), публичный ключ регистрируется в Cloudflare WARP API,
  включается `warp_enabled:true`, выбирается один из 9 эндпоинтов WARP или
  свой `host:port`, подставляются параметры обфускации AmneziaWG
  (`Jc=120`, `Jmin=23`, `Jmax=911`, `S1=S2=0`, `H1..H4=1..4`, `MTU=1280`,
  DNS `1.1.1.1`/`1.0.0.1` + IPv6, `AllowedIPs 0.0.0.0/0, ::/0`,
  `PersistentKeepalive=25`) и опционально сигнатура `I1` (QUIC-совместимая,
  2510 символов). Готовый профиль можно сразу сохранить и подключить.
- **Диагностика**: состояние туннеля и App Group, пинг расширения, версия
  ядра, операции «применить профиль без перезапуска» и «очистить журнал»,
  журнал событий приложения и расширения.
- **Тёмный минималистичный интерфейс**, iOS 15.0+, только iPhone (портрет).

---

## Структура репозитория

```
.github/workflows/build.yml       CI: клонирование зависимостей, Go из go.mod, XcodeGen, сборка, упаковка IPA
project.yml                       Спецификация XcodeGen (2 таргета + scheme PortalWG)
scripts/
  bootstrap-deps.sh               Клонирует amneziawg-apple и переключает на закреплённый коммит v3.1.6
  build-wireguard-go.sh           Собирает статическую libwg-go.a (AmneziaWG + Xray) под iOS arm64
  package-ipa.sh                  Упаковывает .xcarchive в unsigned IPA и fakesign IPA (ldid)
  generate-icon.py                Генератор иконки 1024×1024 (использован при создании репозитория)
Sources/
  Shared/                         Общий код приложения и расширения (компилируется в оба таргета)
    PortalConstants.swift         Bundle ID, App Group, имена файлов, URL-схема
    PortalConfigSupport.swift     Хелперы разбора/форматирования значений конфига
    PortalTunnelConfiguration.swift  Модель, парсер, валидатор и сериализатор AmneziaWG-конфига
    PortalProfileStore.swift      Хранилище профилей (profiles.json), активный конфиг, уведомления
    WARPPreset.swift              API и эндпоинты Cloudflare WARP, параметры обфускации, I1
    PortalRuntimeStats.swift      Статистика туннеля из UAPI
    PortalLog.swift               Общий журнал (App Group / Application Support)
  PortalWG/                       Приложение
    PortalWGApp.swift             Точка входа, обработка portalwg://
    AppViewModel.swift            Состояние, подключение, импорт/экспорт, WARP, диагностика
    Services/
      VPNController.swift         NETunnelProviderManager, старт/стоп, сообщения расширению
      WARPGenerator.swift         Регистрация в Cloudflare WARP API, сборка .conf
      QRCodeService.swift         Генерация и декодирование QR (лимит 2200 байт)
    Views/                        ContentView, ProfileEditorView, WARPGeneratorView,
                                  QRScannerView, QRCodeView, DiagnosticsView, ShareSheet,
                                  Components, Theme
    Assets.xcassets               AppIcon (1024×1024), AccentColor (#4F8CFF)
    Info.plist, PortalWG.entitlements
  PortalWGNetworkExtension/       Сетевое расширение (PacketTunnelProvider)
    PacketTunnelProvider.swift    Загрузка конфига, запуск WireGuardAdapter, handleAppMessage
    Info.plist, PortalWGNetworkExtension.entitlements,
    PortalWGNetworkExtension-Bridging-Header.h
Dependencies/                     Не хранится в git; создаётся scripts/bootstrap-deps.sh
build/                            Не хранится в git; архив, логи и артефакты сборки
```

---

## Как это работает

1. **Приложение (`com.custom.portalwg`)** управляет профилями и через
   `NETunnelProviderManager` создаёт VPN-конфигурацию с типом
   `packet-tunnel-provider`, указывая bundle id расширения
   `com.custom.portalwg.network-extension`.
2. Перед запуском туннеля приложение записывает выбранный конфиг в
   `active.conf` в контейнере App Group `group.com.custom.portalwg` и передаёт
   `WgQuickConfig` в `providerConfiguration`. Расширение читает `active.conf`
   (приоритет), а при его отсутствии — `providerConfiguration["WgQuickConfig"]`.
   Приложение пишет `active.conf` только в момент подключения и при явном
   «применить профиль».
3. **Расширение** компилирует `WireGuardKit` из `amneziawg-apple` v3.1.6
   (закреплённый коммит `7c170fde0c697adac3a12dfe8f6ebdddcd61f7c2`), включая
   штатный парсер `TunnelConfiguration(fromWgQuickConfig:)`, и линкуется со
   статической `libwg-go.a` (AmneziaWG + Xray), собранной скриптом
   `build-wireguard-go.sh`.
4. **Канал связи приложение ↔ расширение** — `handleAppMessage`:
   - `Data([0])` или `"stats"` — статистика туннеля (UAPI);
   - `"reload"` — перечитать конфигурацию и применить без перезапуска
     (`Data([0])` — успех, `Data([1])` — ошибка);
   - `"version"` — версия сетевого ядра;
   - `"ping"` — `"pong"` (проверка отзывчивости расширения).
5. **Генератор WARP** обращается к
   `https://api.cloudflareclient.com/v0i1909051800/reg` (запасная версия
   `v0a2158`), затем `PATCH .../reg/{id}` с `warp_enabled:true` и собирает
   готовый `.conf` для AmneziaWG.

### Параметры идентификаторов

| Что | Значение |
| --- | --- |
| Bundle ID приложения | `com.custom.portalwg` |
| Bundle ID расширения | `com.custom.portalwg.network-extension` |
| App Group | `group.com.custom.portalwg` |
| URL-схема | `portalwg://import?data=<base64 или текст>` |
| UTI для `.conf` | `com.custom.portalwg.conf` |
| Минимальная iOS | 15.0 |
| Архитектура | arm64 (устройство) |

Если App Group недоступна (например, при подписи без entitlements), приложение
и расширение используют резервные локальные каталоги; в таком случае передача
конфигурации возможна только через `providerConfiguration`.

---

## Требования

- **Для сборки в GitHub Actions**: только аккаунт GitHub. Раннер `macos-15-intel`
  (Xcode 16.4, iOS 18.5 SDK); workflow сам ставит XcodeGen и Go версии из
  `go.mod` upstream (сейчас Go 1.26). Перед сборкой `libwg-go.a` файлы
  `goruntime-*.diff` обнуляются (патчи upstream рассчитаны на Go 1.27.x), а
  `ldid` при необходимости устанавливается скриптом упаковки через Homebrew.
- **Для локальной сборки**: macOS с Xcode (Command Line Tools), Go 1.26+,
  `xcodegen`, `ldid`, `make`, `zip`/`unzip`, `git`.
- **Для установки**: iPhone с iOS 15.0+ и один из вариантов из раздела
  «Установка» (TrollStore или платный Apple Developer Account).

---

## Шаг 1. Загрузка проекта в GitHub

Репозиторий можно сделать **приватным** или публичным — workflow работает в
обоих случаях.

```bash
cd путь/к/папке/с/проектом        # здесь лежат project.yml, Sources/, scripts/, .github/

git init -b main
git add .
git commit -m "Portal WG: iOS-клиент AmneziaWG + генератор WARP"
git remote add origin https://github.com/<ваш-логин>/<имя-репозитория>.git
git push -u origin main
```

Если репозиторий уже создан на GitHub, просто скопируйте URL из его страницы.
Ничего из `Dependencies/`, `build/` и `*.xcodeproj` коммитить не нужно — они
исключены через `.gitignore` и создаются заново в CI.

> Workflow запускается на push в ветки `main` и `master`. Если вы используете
> другое имя ветки, добавьте его в `.github/workflows/build.yml`
> (`on.push.branches`) или запустите сборку вручную (см. шаг 2).

## Шаг 2. Запуск сборки в GitHub Actions

1. Откройте репозиторий на GitHub → вкладка **Actions**.
2. Если сборка не стартовала автоматически после `push`, выберите workflow
   **Build IPA** в левом списке → кнопка **Run workflow** → ветка `main` →
   **Run workflow**.
3. Дождитесь завершения job **«Неподписанный IPA (Portal WG)»**. Сборка занимает
   в среднем 15–30 минут: основное время уходит на сборку `libwg-go.a`
   (AmneziaWG + Xray), у job таймаут 120 минут.
4. Что происходит внутри:
   - checkout репозитория;
   - `scripts/bootstrap-deps.sh` — клонирование `amneziawg-apple` и переключение
     на коммит v3.1.6;
   - установка Go (версия из `go.mod`, сейчас 1.26) и XcodeGen;
   - `scripts/build-wireguard-go.sh` — сборка `libwg-go.a` под `iphoneos/arm64`
     (перед этим `goruntime-*.diff` обнуляются, чтобы Makefile не применял
     патчи, рассчитанные на Go 1.27.x);
   - `xcodegen generate --spec project.yml`;
   - `xcodebuild archive` без подписи (`CODE_SIGNING_ALLOWED=NO`);
   - `scripts/package-ipa.sh` — упаковка двух IPA и проверка содержимого.
5. При ошибке сборки к job прикрепляется артефакт
   **`build-logs-<номер_запуска>`** с логом `xcodebuild-archive.log` — по нему
   видно причину.

## Шаг 3. Скачивание готовых IPA

1. На странице завершённого запуска внизу находится блок **Artifacts**.
2. Скачайте архив **`PortalWG-iOS-<номер_запуска>`** (хранится 30 дней) и
   распакуйте его. Внутри два файла:

   | Файл | Что это | Для чего |
   | --- | --- | --- |
   | `PortalWG-iOS.ipa` | Fakesign через `ldid` с entitlements `networkextension` + `application-groups` у приложения и расширения | Установка через **TrollStore** |
   | `PortalWG-iOS-unsigned.ipa` | Полностью неподписанный IPA (`Payload/PortalWG.app` со встроенным `PlugIns/PortalWGNetworkExtension.appex`) | Ручная подпись своим сертификатом (Xcode / платный Apple Developer) |

   Скрипт упаковки перед сборкой IPA проверяет bundle id, `CFBundleExecutable`,
   `NSExtensionPointIdentifier = com.apple.networkextension.packet-tunnel`,
   `NSExtensionPrincipalClass`, наличие обоих исполняемых файлов и подписи
   `ldid -e` у обоих бинарников.

---

## Шаг 4. Установка на iPhone

### Вариант A. TrollStore — `PortalWG-iOS.ipa` (рекомендуется, без сертификата)

Подходит, если на устройстве установлен [TrollStore](https://github.com/opa334/TrollStore)
(поддерживаемые версии iOS зависят от его текущих релизов — сверяйтесь с
таблицей совместимости в репозитории TrollStore).

1. Скачайте `PortalWG-iOS.ipa` на iPhone (или перекиньте через AirDrop /
   iCloud Drive / «Файлы»).
2. Откройте файл через **TrollStore** («Share → TrollStore» либо
   TrollStore → «+» → выберите IPA).
3. Установите приложение **Portal WG**. Оно появится на домашнем экране.
4. Запустите приложение и разрешите добавление VPN-конфигурации, когда iOS
   покажет системный запрос.

TrollStore использует fakesign-подпись с нашими entitlements, поэтому
`Network Extension` и `App Groups` работают без Apple Developer Account.
Это единственный способ получить полностью рабочий туннель без платного
сертификата.

### Вариант B. Платный Apple Developer Account — `PortalWG-iOS-unsigned.ipa`

Понадобится Mac с Xcode (или сервис подписи, умеющий подписывать расширения с
отдельными профилями) и действующая подписка Apple Developer Program
(99 $/год).

**Что настроить в Apple Developer (Certificates, Identifiers & Profiles):**

1. **App Group**: создайте группу `group.com.custom.portalwg`.
2. **App ID приложения**: `com.custom.portalwg`. Включите в нём Capabilities
   **Network Extensions** и **App Groups** (привяжите группу
   `group.com.custom.portalwg`).
3. **App ID расширения**: `com.custom.portalwg.network-extension`. Включите
   **Network Extensions** (достаточно Packet Tunnel Provider) и **App Groups**
   (та же группа). Bundle ID расширения обязан быть дочерним от Bundle ID
   приложения — здесь это так.
4. Создайте профили подписания (Development или Ad Hoc) для обоих App ID:
   `PortalWG.mobileprovision` и `PortalWGNetworkExtension.mobileprovision`.
5. Убедитесь, что в профилях присутствуют оба entitlement:
   `com.apple.developer.networking.networkextension = [packet-tunnel-provider]`
   и `com.apple.security.application-groups = [group.com.custom.portalwg]`.

**Сборка и подпись через Xcode (проще всего):**

1. На Mac склонируйте репозиторий и выполните подготовку:
   ```bash
   bash scripts/bootstrap-deps.sh
   bash scripts/build-wireguard-go.sh
   # brew install xcodegen ldid  (если ещё не установлены)
   xcodegen generate --spec project.yml
   ```
2. Откройте `PortalWG.xcodeproj` в Xcode.
3. В настройках обоих таргетов (`PortalWG` и `PortalWGNetworkExtension`) на
   вкладке *Signing & Capabilities* выберите свою **Team**. Xcode сам применит
   entitlements из файлов `Sources/PortalWG/PortalWG.entitlements` и
   `Sources/PortalWGNetworkExtension/PortalWGNetworkExtension.entitlements`.
   При необходимости пересоздайте профили подписи в Xcode.
4. Подключите iPhone кабелем, выберите его как устройство запуска и нажмите
   **Run** (или *Product → Archive* → *Distribute App → Ad Hoc / Development*
   для получения подписанного IPA).
5. На iPhone при первой установке разрешите профилю разработчика:
   *Настройки → Основные → VPN и управление устройством → Разработчик*.
   Для бесплатных сертификатов срок жизни приложения 7 дней, для платных —
   1 год (Ad Hoc).

Entitlements уже прописаны в репозитории; `project.yml` намеренно не содержит
жёстко заданной команды и сертификатов, поэтому для CI-архива используется
`CODE_SIGNING_ALLOWED=NO`, а для ручной подписи достаточно выбрать Team в
Xcode. Если подписываете IPA вручную без Xcode, подписывать нужно **и
приложение, и вложенное расширение**, каждое своим профилем.

### Вариант C. Бесплатный Apple ID (Sideloadly, AltStore, Xcode Personal Team)

Технически `PortalWG-iOS-unsigned.ipa` можно подписать бесплатным Apple ID,
и приложение откроется — но:

- Personal Team **не выдаёт** entitlement
  `com.apple.developer.networking.networkextension` и зачастую не даёт
  зарегистрировать App Groups;
- без этих entitlements `NETunnelProviderManager` не запустит туннель, а
  расширение не получит доступ к общему контейнеру — VPN-подключение не
  заработает;
- срок жизни подписи 7 дней, одновременно активны не более 3 приложений, и
  каждые 7 дней требуется переподпись.

Поэтому бесплатный Apple ID годится только чтобы посмотреть интерфейс и
редактор конфигов. Для реального туннеля используйте TrollStore или платный
Apple Developer Account.

---

## Ограничения и нюансы

- **QR-коды и размер конфигурации.** `QRCodeService.maxPayloadBytes = 2200`
  байт — практический предел для надёжного сканирования камерой. WARP-профиль
  с включённой сигнатурой `I1` (2510 символов) занимает около 3 КБ и в QR **не
  помещается**: приложение покажет понятную ошибку и предложит поделиться
  файлом `.conf`. Варианты: сгенерировать WARP с выключенным тумблером
  «Сигнатура I1» (конфиг ~0,6 КБ и легко читается из QR) либо экспортировать
  профиль файлом. Сканер QR понимает как чистый текст конфига, так и base64 /
  base64url и ссылку `portalwg://import?data=...`.
- **WARP API — сторонний сервис.** Генератор обращается к неофициальному
  публичному API Cloudflare WARP (`api.cloudflareclient.com`). Доступность,
  версии `v0i1909051800`/`v0a2158` и лимиты (HTTP 429 — слишком много
  запросов) могут меняться со стороны Cloudflare. При ошибке генерации
  повторите позже или создайте профиль вручную. Приложение не аффилировано с
  Cloudflare.
- **WARP и обфускация.** Сервер WARP ожидает стандартные `H1..H4 = 1..4` и
  `S1 = S2 = 0`; их изменение сломает handshake. Junk-пакеты (`Jc/Jmin/Jmax`)
  и `I1` WARP игнорирует.
- **Полный туннель.** WARP-профиль направляет весь трафик (`0.0.0.0/0`, `::/0`)
  и использует DNS `1.1.1.1`, `1.0.0.1` и IPv6-адреса Cloudflare.
- **Один активный туннель.** iOS разрешает только одно активное VPN-подключение
  типа Packet Tunnel от приложения; переключение профиля применяется при
  следующем подключении (или кнопкой «Применить профиль» в диагностике без
  перезапуска).
- **arm64.** `libwg-go.a` в CI собирается под `iphoneos/arm64`; сборка под
  симулятор не входит в workflow (скрипт поддерживает `PLATFORM_NAME` и
  `ARCHS`, но Go-зависимости должны собираться под iPhone).
- **Данные только на устройстве.** Профили (`profiles.json`) и журнал хранятся
  в контейнере App Group (или в `Application Support/PortalWG`, если App Group
  недоступна). Приватные ключи никуда не отправляются, кроме регистрации
  публичного ключа в Cloudflare WARP при генерации.

---

## Локальная сборка на macOS

```bash
# 1. Зависимости (клонирует amneziawg-apple v3.1.6 в Dependencies/)
bash scripts/bootstrap-deps.sh

# 2. Инструменты (если ещё не установлены)
brew install xcodegen ldid go   # Go должен быть >= 1.26 (см. go.mod upstream)

# 3. Статическая библиотека ядра (может занять 10–20 минут).
# На Go 1.27.x применяются патчи goruntime-*.diff, на Go 1.26 они автоматически
# обнуляются (как в CI), чтобы Makefile не падал на patch.
bash scripts/build-wireguard-go.sh

# 4. Xcode-проект
xcodegen generate --spec project.yml

# 5. Неподписанный архив
xcodebuild archive \
  -project PortalWG.xcodeproj \
  -scheme PortalWG \
  -configuration Release \
  -sdk iphoneos \
  -destination 'generic/platform=iOS' \
  -archivePath build/PortalWG.xcarchive \
  -derivedDataPath build/DerivedData \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO \
  CODE_SIGN_IDENTITY="" DEVELOPMENT_TEAM=""

# 6. Два IPA в build/artifacts/
bash scripts/package-ipa.sh build/PortalWG.xcarchive build/artifacts
```

Открыть проект в Xcode: `open PortalWG.xcodeproj`.

---

## Устранение неполадок

| Симптом | Причина и решение |
| --- | --- |
| Сборка `libwg-go.a`: `patch` падает на `goruntime-*.diff` (`No file to patch… http2/transport.go`) | Патчи `amneziawg-apple` v3.1.6 рассчитаны на Go 1.27.x, а не на Go 1.26 из `go.mod`. `build-wireguard-go.sh` сам обнуляет `goruntime-*.diff` на Go вне 1.27.x (так же делает workflow). Если ошибка осталась — удалите кэш `Dependencies/amneziawg-apple/Sources/WireGuardKitGo/.tmp` и перезапустите сборку. |
| Ошибка `xcodegen: command not found` | Установите XcodeGen (`brew install xcodegen`) или используйте workflow. |
| `bootstrap-deps.sh`: не удалось найти коммит | Проверьте доступ к GitHub из сети; можно переопределить `AMNEZIAWG_APPLE_URL` / `AMNEZIAWG_APPLE_REF`. |
| `package-ipa.sh`: `ldid не найден` | Скрипт сам ставит `ldid` через Homebrew, если его нет в PATH (workflow отдельно ldid не устанавливает). Локально: `brew install ldid`. |
| Приложение установилось, но VPN не подключается | Скорее всего, у подписи нет entitlements `Network Extension` / `App Groups` (бесплатный Apple ID, неверный профиль). Проверьте подпись: `ldid -e Payload/PortalWG.app/PortalWG` и `ldid -e Payload/PortalWG.app/PlugIns/PortalWGNetworkExtension.appex/PortalWGNetworkExtension`; в обоих должны быть `packet-tunnel-provider` и `group.com.custom.portalwg`. |
| Ошибка QR «Конфигурация занимает … байт» | Конфиг больше 2200 байт (обычно из-за `I1` у WARP). Сгенерируйте WARP без I1 или поделитесь файлом `.conf`. |
| WARP: ошибка генерации / HTTP 429 | Временная недоступность или лимит запросов Cloudflare WARP API. Повторите позже. |
| Туннель поднялся, но сайты не открываются | Проверьте профиль в редакторе: корректные ключи, `Endpoint`, `AllowedIPs`, при необходимости — DNS; для WARP повторите генерацию (ключи и эндпоинт могли устареть). Смотрите журнал в «Диагностике». |

---

## Лицензии и благодарности

- [amneziawg-apple](https://github.com/amnezia-vpn/amneziawg-apple) (AmneziaWG /
  WireGuardKit для Apple, v3.1.6) — лицензия **MIT** (файл `COPYING` upstream:
  © 2018–2023 WireGuard LLC). Проект использует его исходники `WireGuardKit`,
  `WireGuardKitC` и ядро `WireGuardKitGo` (AmneziaWG + Xray) без изменений,
  подключая их во время сборки из закреплённого коммита.
- [Cloudflare WARP](https://1.1.1.1/) — бесплатный сервис; генератор использует
  публичный API Cloudflare и не связан с Cloudflare официально.
- Иконка приложения сгенерирована скриптом `scripts/generate-icon.py`.
