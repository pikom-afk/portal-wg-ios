#!/usr/bin/env bash
#
# Упаковывает PortalWG.xcarchive в два .ipa:
#   PortalWG-iOS-unsigned.ipa — без подписи (Payload/PortalWG.app + встроенный appex)
#   PortalWG-iOS.ipa          — fakesign через ldid с entitlements (для TrollStore)
#
# Использование:
#   bash scripts/package-ipa.sh [путь-к-.xcarchive] [каталог-для-ipa]
# По умолчанию:
#   build/PortalWG.xcarchive  ->  build/artifacts
#
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ARCHIVE_PATH="${1:-$ROOT_DIR/build/PortalWG.xcarchive}"
OUTPUT_DIR="${2:-$ROOT_DIR/build/artifacts}"

APP_NAME="PortalWG"
EXT_NAME="PortalWGNetworkExtension"
APP_BUNDLE_ID="com.custom.portalwg"
EXT_BUNDLE_ID="com.custom.portalwg.network-extension"
UNSIGNED_NAME="PortalWG-iOS-unsigned.ipa"
FAKESIGN_NAME="PortalWG-iOS.ipa"

APP_ENTITLEMENTS="$ROOT_DIR/Sources/PortalWG/PortalWG.entitlements"
EXT_ENTITLEMENTS="$ROOT_DIR/Sources/PortalWGNetworkExtension/PortalWGNetworkExtension.entitlements"

log() { printf '==> %s\n' "$*"; }
fail() { printf 'ОШИБКА: %s\n' "$*" >&2; exit 1; }

# --- проверки входных данных -------------------------------------------------
[ -d "$ARCHIVE_PATH" ] || fail "Архив не найден: $ARCHIVE_PATH"
[ -f "$APP_ENTITLEMENTS" ] || fail "Не найден файл entitlements: $APP_ENTITLEMENTS"
[ -f "$EXT_ENTITLEMENTS" ] || fail "Не найден файл entitlements: $EXT_ENTITLEMENTS"
command -v zip >/dev/null 2>&1 || fail "zip не найден в PATH"
command -v unzip >/dev/null 2>&1 || fail "unzip не найден в PATH"
# В workflow ldid не устанавливается отдельным шагом, а на macOS-раннерах его нет,
# поэтому при отсутствии ставим через Homebrew (если он доступен).
if ! command -v ldid >/dev/null 2>&1; then
    if command -v brew >/dev/null 2>&1; then
        log "ldid не найден — устанавливаю через Homebrew (brew install ldid)..."
        brew install ldid || true
    fi
fi
command -v ldid >/dev/null 2>&1 || fail "ldid не найден в PATH (установите: brew install ldid)"

SOURCE_APP="$ARCHIVE_PATH/Products/Applications/$APP_NAME.app"
if [ ! -d "$SOURCE_APP" ]; then
    log "Содержимое $ARCHIVE_PATH/Products:"
    find "$ARCHIVE_PATH/Products" -maxdepth 3 -print 2>/dev/null || true
    fail "В архиве нет $SOURCE_APP (проверьте, что архив собран с SKIP_INSTALL=NO)"
fi

SOURCE_EXT="$SOURCE_APP/PlugIns/$EXT_NAME.appex"
[ -d "$SOURCE_EXT" ] || fail "В приложении нет встроенного расширения: $SOURCE_EXT"
[ -f "$SOURCE_APP/$APP_NAME" ] || fail "Не найден исполняемый файл приложения: $SOURCE_APP/$APP_NAME"
[ -f "$SOURCE_EXT/$EXT_NAME" ] || fail "Не найден исполняемый файл расширения: $SOURCE_EXT/$EXT_NAME"

# --- проверка Info.plist ------------------------------------------------------
if command -v plutil >/dev/null 2>&1; then
    plist_value() {
        plutil -extract "$2" raw -o - "$1" 2>/dev/null || true
    }
    APP_ID="$(plist_value "$SOURCE_APP/Info.plist" CFBundleIdentifier)"
    EXT_ID="$(plist_value "$SOURCE_EXT/Info.plist" CFBundleIdentifier)"
    APP_EXEC="$(plist_value "$SOURCE_APP/Info.plist" CFBundleExecutable)"
    EXT_EXEC="$(plist_value "$SOURCE_EXT/Info.plist" CFBundleExecutable)"
    EXT_POINT="$(plist_value "$SOURCE_EXT/Info.plist" NSExtension.NSExtensionPointIdentifier)"
    EXT_CLASS="$(plist_value "$SOURCE_EXT/Info.plist" NSExtension.NSExtensionPrincipalClass)"

    [ "$APP_ID" = "$APP_BUNDLE_ID" ] || fail "CFBundleIdentifier приложения: '$APP_ID', ожидался '$APP_BUNDLE_ID'"
    [ "$EXT_ID" = "$EXT_BUNDLE_ID" ] || fail "CFBundleIdentifier расширения: '$EXT_ID', ожидался '$EXT_BUNDLE_ID'"
    [ "$APP_EXEC" = "$APP_NAME" ] || fail "CFBundleExecutable приложения: '$APP_EXEC', ожидался '$APP_NAME'"
    [ "$EXT_EXEC" = "$EXT_NAME" ] || fail "CFBundleExecutable расширения: '$EXT_EXEC', ожидался '$EXT_NAME'"
    [ "$EXT_POINT" = "com.apple.networkextension.packet-tunnel" ] || fail "NSExtensionPointIdentifier расширения: '$EXT_POINT'"
    case "$EXT_CLASS" in
        *".PacketTunnelProvider") ;;
        *) fail "NSExtensionPrincipalClass расширения: '$EXT_CLASS'" ;;
    esac

    # Проверяем, что расширение действительно встроено в приложение (CFBundleIdentifier плагина).
    PLUGIN_ID="$(plist_value "$SOURCE_APP/PlugIns/$EXT_NAME.appex/Info.plist" CFBundleIdentifier)"
    [ "$PLUGIN_ID" = "$EXT_BUNDLE_ID" ] || fail "PlugIns/$EXT_NAME.appex имеет неожиданный идентификатор: '$PLUGIN_ID'"
fi

mkdir -p "$OUTPUT_DIR"
OUTPUT_DIR_ABS="$(cd "$OUTPUT_DIR" && pwd)"

STAGE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/portalwg-ipa.XXXXXX")"
cleanup() { rm -rf "$STAGE_DIR"; }
trap cleanup EXIT

# Убираем возможные следы подписи (архив собирается с CODE_SIGNING_ALLOWED=NO,
# но на всякий случай чистим оба варианта).
strip_signature_artifacts() {
    local app="$1"
    find "$app" -type d -name "_CodeSignature" -prune -exec rm -rf {} + 2>/dev/null || true
    find "$app" -type f -name "embedded.mobileprovision" -delete 2>/dev/null || true
    find "$app" -type f -name "CodeResources" -delete 2>/dev/null || true
}

# --- 1. Неподписанный IPA ------------------------------------------------------
log "Подготовка неподписанного IPA"
UNSIGNED_STAGE="$STAGE_DIR/unsigned"
mkdir -p "$UNSIGNED_STAGE/Payload"
cp -R "$SOURCE_APP" "$UNSIGNED_STAGE/Payload/$APP_NAME.app"
strip_signature_artifacts "$UNSIGNED_STAGE/Payload/$APP_NAME.app"

UNSIGNED_IPA="$OUTPUT_DIR_ABS/$UNSIGNED_NAME"
rm -f "$UNSIGNED_IPA"
(cd "$UNSIGNED_STAGE" && zip -qry -X "$UNSIGNED_IPA" Payload)
log "Создан $UNSIGNED_IPA ($(du -h "$UNSIGNED_IPA" | awk '{print $1}'))"

# --- 2. Fakesign IPA для TrollStore --------------------------------------------
log "Fakesign через ldid (entitlements: networkextension + application-groups)"
SIGNED_STAGE="$STAGE_DIR/signed"
mkdir -p "$SIGNED_STAGE/Payload"
cp -R "$UNSIGNED_STAGE/Payload/$APP_NAME.app" "$SIGNED_STAGE/Payload/$APP_NAME.app"

SIGNED_APP="$SIGNED_STAGE/Payload/$APP_NAME.app"
SIGNED_EXT="$SIGNED_APP/PlugIns/$EXT_NAME.appex"

ldid -S"$APP_ENTITLEMENTS" "$SIGNED_APP/$APP_NAME"
ldid -S"$EXT_ENTITLEMENTS" "$SIGNED_EXT/$EXT_NAME"

verify_entitlements() {
    local binary="$1" label="$2" dumped
    dumped="$(ldid -e "$binary")" || fail "ldid -e не смог прочитать подпись: $label"
    for needle in \
        "com.apple.developer.networking.networkextension" \
        "packet-tunnel-provider" \
        "com.apple.security.application-groups" \
        "group.com.custom.portalwg"; do
        printf '%s' "$dumped" | grep -q "$needle" \
            || fail "В подписи $label нет '$needle'. Вывод ldid -e: $dumped"
    done
    log "Подпись $label: entitlements на месте"
}

verify_entitlements "$SIGNED_APP/$APP_NAME" "PortalWG"
verify_entitlements "$SIGNED_EXT/$EXT_NAME" "PortalWGNetworkExtension"

# Дополнительно: расширение должно требовать packet-tunnel-provider, а приложение — app group.
printf '%s' "$(ldid -e "$SIGNED_EXT/$EXT_NAME")" | grep -q "com.apple.developer.networking.networkextension" \
    || fail "Расширение не содержит entitlement networkextension"
printf '%s' "$(ldid -e "$SIGNED_APP/$APP_NAME")" | grep -q "group.com.custom.portalwg" \
    || fail "Приложение не содержит entitlement application-groups"

FAKESIGN_IPA="$OUTPUT_DIR_ABS/$FAKESIGN_NAME"
rm -f "$FAKESIGN_IPA"
(cd "$SIGNED_STAGE" && zip -qry -X "$FAKESIGN_IPA" Payload)
log "Создан $FAKESIGN_IPA ($(du -h "$FAKESIGN_IPA" | awk '{print $1}'))"

# --- 3. Финальная проверка содержимого обоих IPA --------------------------------
check_ipa() {
    local ipa="$1" listing
    listing="$(unzip -Z1 "$ipa")" || fail "Не удалось прочитать $ipa"
    printf '%s\n' "$listing" | grep -qx "Payload/$APP_NAME.app/$APP_NAME" \
        || fail "В $ipa нет исполняемого файла приложения"
    printf '%s\n' "$listing" | grep -qx "Payload/$APP_NAME.app/PlugIns/$EXT_NAME.appex/$EXT_NAME" \
        || fail "В $ipa нет исполняемого файла расширения"
    printf '%s\n' "$listing" | grep -qx "Payload/$APP_NAME.app/PlugIns/$EXT_NAME.appex/Info.plist" \
        || fail "В $ipa нет Info.plist расширения"
}

check_ipa "$UNSIGNED_IPA"
check_ipa "$FAKESIGN_IPA"

log "Готово. Артефакты:"
ls -lh "$UNSIGNED_IPA" "$FAKESIGN_IPA"
log "$FAKESIGN_NAME — для TrollStore (fakesign с entitlements)"
log "$UNSIGNED_NAME — неподписанный (для ручной подписи / отладки)"
