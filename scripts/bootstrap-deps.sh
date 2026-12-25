#!/usr/bin/env bash
#
# Клонирует amneziawg-apple (AmneziaWG for Apple, v3.1.6) в Dependencies/amneziawg-apple
# и переключает его на закреплённый коммит. Каталог Dependencies/ не хранится в git.
#
# Переменные окружения (необязательно):
#   AMNEZIAWG_APPLE_URL — URL репозитория (по умолчанию GitHub amnezia-vpn/amneziawg-apple)
#   AMNEZIAWG_APPLE_REF — коммит/тег/ветка (по умолчанию 7c170fde0c697adac3a12dfe8f6ebdddcd61f7c2)
#
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UPSTREAM_URL="${AMNEZIAWG_APPLE_URL:-https://github.com/amnezia-vpn/amneziawg-apple.git}"
UPSTREAM_REF="${AMNEZIAWG_APPLE_REF:-7c170fde0c697adac3a12dfe8f6ebdddcd61f7c2}"
DEPS_DIR="$ROOT_DIR/Dependencies"
TARGET_DIR="$DEPS_DIR/amneziawg-apple"

log() { printf '==> %s\n' "$*"; }
fail() { printf 'ОШИБКА: %s\n' "$*" >&2; exit 1; }

command -v git >/dev/null 2>&1 || fail "git не найден в PATH"

mkdir -p "$DEPS_DIR"

if [ ! -d "$TARGET_DIR/.git" ]; then
    log "Клонирование amneziawg-apple в $TARGET_DIR"
    rm -rf "$TARGET_DIR"
    git init -q "$TARGET_DIR"
fi

if ! git -C "$TARGET_DIR" remote get-url origin >/dev/null 2>&1; then
    git -C "$TARGET_DIR" remote add origin "$UPSTREAM_URL"
else
    git -C "$TARGET_DIR" remote set-url origin "$UPSTREAM_URL"
fi

if ! git -C "$TARGET_DIR" cat-file -e "${UPSTREAM_REF}^{commit}" 2>/dev/null; then
    log "Загрузка $UPSTREAM_REF из $UPSTREAM_URL"
    if ! git -C "$TARGET_DIR" fetch --depth 1 origin "$UPSTREAM_REF" 2>/dev/null; then
        log "Точечная загрузка не удалась, загружаем все теги и ветки"
        git -C "$TARGET_DIR" fetch origin --tags --force
        if ! git -C "$TARGET_DIR" cat-file -e "${UPSTREAM_REF}^{commit}" 2>/dev/null; then
            git -C "$TARGET_DIR" fetch origin "$UPSTREAM_REF"
        fi
    fi
fi

git -C "$TARGET_DIR" cat-file -e "${UPSTREAM_REF}^{commit}" 2>/dev/null \
    || fail "Не удалось найти коммит $UPSTREAM_REF в репозитории amneziawg-apple"

log "Переключение на $UPSTREAM_REF"
git -C "$TARGET_DIR" checkout -q --force --detach "$UPSTREAM_REF"
git -C "$TARGET_DIR" submodule update --init --recursive -q 2>/dev/null || true

REQUIRED_FILES=(
    "Sources/WireGuardKitGo/Makefile"
    "Sources/WireGuardKitGo/go.mod"
    "Sources/WireGuardKitGo/go.sum"
    "Sources/WireGuardKitGo/module.modulemap"
    "Sources/WireGuardKitGo/wireguard.h"
    "Sources/WireGuardKit/WireGuardAdapter.swift"
    "Sources/WireGuardKit/TunnelConfiguration.swift"
    "Sources/WireGuardKit/InterfaceConfiguration.swift"
    "Sources/WireGuardKit/PeerConfiguration.swift"
    "Sources/WireGuardKitC/WireGuardKitC.h"
    "Sources/WireGuardKitC/module.modulemap"
    "Sources/WireGuardKitC/key.c"
    "Sources/WireGuardKitC/x25519.c"
)

for rel in "${REQUIRED_FILES[@]}"; do
    [ -f "$TARGET_DIR/$rel" ] || fail "В amneziawg-apple отсутствует ожидаемый файл: $rel"
done

log "amneziawg-apple готов: $(git -C "$TARGET_DIR" rev-parse HEAD)"
