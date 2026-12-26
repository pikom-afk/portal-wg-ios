#!/usr/bin/env bash
#
# Собирает статическую библиотеку libwg-go.a (AmneziaWG + Xray) для iOS (arm64)
# штатным Makefile из amneziawg-apple. Запускать на macOS с установленным Xcode
# и Go 1.26+ (go.mod upstream требует `go 1.26`).
#
# Патчи goruntime-*.diff в amneziawg-apple v3.1.6 рассчитаны на Go 1.27.x.
# На Go 1.27.x они применяются как есть, а на других версиях (включая Go 1.26
# из CI) файлы патчей обнуляются — Makefile пропускает их применение и собирает
# libwg-go.a без модификации runtime.
#
# Переменные окружения (необязательно):
#   PLATFORM_NAME — iphoneos (по умолчанию) или iphonesimulator
#   ARCHS         — arm64 (по умолчанию)
#   WIREGUARD_GO_OUT_DIR — каталог для результата (по умолчанию .../WireGuardKitGo/out)
#
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
GO_DIR="$ROOT_DIR/Dependencies/amneziawg-apple/Sources/WireGuardKitGo"
OUT_DIR="${WIREGUARD_GO_OUT_DIR:-$GO_DIR/out}"
PLATFORM_NAME="${PLATFORM_NAME:-iphoneos}"
ARCHS="${ARCHS:-arm64}"
JOBS="${JOBS:-$(sysctl -n hw.ncpu 2>/dev/null || echo 4)}"

log() { printf '==> %s\n' "$*"; }
fail() { printf 'ОШИБКА: %s\n' "$*" >&2; exit 1; }

[ -f "$GO_DIR/Makefile" ] || fail "Не найден $GO_DIR/Makefile. Сначала выполните: bash scripts/bootstrap-deps.sh"
command -v go >/dev/null 2>&1 || fail "go не найден в PATH (нужен Go 1.26+)"
command -v xcrun >/dev/null 2>&1 || fail "xcrun не найден (нужен macOS с Xcode)"
command -v make >/dev/null 2>&1 || fail "make не найден в PATH"

GO_VERSION="$(go version)"
log "Go: $GO_VERSION"
GO_TOOLCHAIN_VERSION="$(go env GOVERSION 2>/dev/null || true)"
case "$GO_TOOLCHAIN_VERSION" in
    go1.27|go1.27.*)
        log "Go 1.27.x: патчи goruntime-*.diff будут применены"
        ;;
    *)
        log "Go ${GO_TOOLCHAIN_VERSION:-$GO_VERSION}: goruntime-*.diff рассчитаны на Go 1.27.x — обнуляю их, чтобы Makefile пропустил patch"
        find "$ROOT_DIR/Dependencies/amneziawg-apple" -name 'goruntime-*.diff' -exec sh -c ': > "$1"' _ {} \;
        ;;
esac
log "Xcode: $(xcodebuild -version 2>/dev/null | tr '\n' ' ' || echo 'неизвестно')"

case "$PLATFORM_NAME" in
    iphoneos|iphonesimulator) ;;
    *) fail "Неизвестный PLATFORM_NAME=$PLATFORM_NAME (ожидается iphoneos или iphonesimulator)" ;;
esac

SDK_PATH="$(xcrun --sdk "$PLATFORM_NAME" --show-sdk-path)"
[ -d "$SDK_PATH" ] || fail "Не удалось определить путь к SDK для $PLATFORM_NAME"
log "SDK ($PLATFORM_NAME): $SDK_PATH"
log "Архитектуры: $ARCHS"
log "Каталог результата: $OUT_DIR"

# Go-сборка тяжёлая (AmneziaWG + Xray core), поэтому используем все ядра.
export GOMAXPROCS="$JOBS"
# Не даём Go скачивать другой тулчейн: используем установленную версию (go.mod допускает Go 1.26+).
export GOTOOLCHAIN="${GOTOOLCHAIN:-local}"
export CGO_ENABLED=1

log "Сборка libwg-go.a (это может занять 10–20 минут)..."
make -C "$GO_DIR" build \
    PLATFORM_NAME="$PLATFORM_NAME" \
    ARCHS="$ARCHS" \
    SDKROOT="$SDK_PATH" \
    CONFIGURATION_BUILD_DIR="$OUT_DIR" \
    DESTDIR="$OUT_DIR"

[ -f "$OUT_DIR/libwg-go.a" ] || fail "Сборка завершилась без $OUT_DIR/libwg-go.a"
log "Готово:"
ls -lh "$OUT_DIR/libwg-go.a"
xcrun lipo -info "$OUT_DIR/libwg-go.a"
