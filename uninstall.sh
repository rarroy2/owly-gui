#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Raúl Arroyo (rarroy2)

set -euo pipefail

readonly EXT_UUID='owly-gui@rarroy2.github.io'
readonly APP_ID='io.github.rarroy2.OwlyGui'

PREFIX="${PREFIX:-$HOME/.local}"
SYSTEM=0
for arg in "$@"; do
    case "$arg" in
        --system) SYSTEM=1 ;;
        --prefix=*) PREFIX="${arg#--prefix=}" ;;
        -h|--help)
            echo "Uso: ./uninstall.sh [--system] [--prefix=RUTA]"
            exit 0
            ;;
        *) echo "uninstall: opción desconocida: $arg" >&2; exit 2 ;;
    esac
done
if [[ $SYSTEM -eq 1 ]]; then
    PREFIX=/usr
fi
if [[ "$PREFIX" == /usr && $EUID -ne 0 ]]; then
    echo "uninstall: para desinstalar de /usr ejecuta: sudo ./uninstall.sh --system" >&2
    exit 1
fi

DATA_DIR="$PREFIX/share"
EXT_DIR="$DATA_DIR/gnome-shell/extensions/$EXT_UUID"

if command -v gnome-extensions >/dev/null 2>&1; then
    gnome-extensions disable "$EXT_UUID" 2>/dev/null || true
fi

if [[ $SYSTEM -eq 0 ]] && command -v gsettings >/dev/null 2>&1; then
    python3 - "$EXT_UUID" <<'PY' || true
import ast
import subprocess
import sys

uuid = sys.argv[1]
try:
    current = subprocess.check_output(
        ["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
        text=True,
    ).strip()
    items = ast.literal_eval(current)
except Exception:
    items = []
if uuid in items:
    items.remove(uuid)
    value = "[" + ", ".join(repr(item) for item in items) + "]"
    subprocess.run(
        ["gsettings", "set", "org.gnome.shell", "enabled-extensions", value],
        check=False,
    )
PY
fi

rm -rf "$PREFIX/share/owly-gui"
rm -f "$PREFIX/bin/owly-gui"
rm -f "$DATA_DIR/applications/$APP_ID.desktop"
rm -f "$DATA_DIR/metainfo/$APP_ID.metainfo.xml"
rm -f "$DATA_DIR/icons/hicolor/scalable/apps/$APP_ID.svg"
rm -f "$DATA_DIR/icons/hicolor/scalable/actions/owly-symbolic.svg"
rm -rf "$EXT_DIR"

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f "$DATA_DIR/icons/hicolor" 2>/dev/null || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DATA_DIR/applications" 2>/dev/null || true
fi

echo "Owly-GUI desinstalado de $PREFIX"
echo "La configuración se conserva en ~/.config/owly-gui/config.json"
