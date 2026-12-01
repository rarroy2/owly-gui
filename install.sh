#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Raúl Arroyo (rarroy2)
#
# Instala Owly-GUI para el usuario actual (por defecto en ~/.local).
# Con --system instala en /usr y hay que ejecutarlo con sudo.

set -euo pipefail

readonly EXT_UUID='owly-gui@rarroy2.github.io'
readonly APP_ID='io.github.rarroy2.OwlyGui'
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
readonly SCRIPT_DIR

PREFIX="${PREFIX:-$HOME/.local}"
SYSTEM=0

for arg in "$@"; do
    case "$arg" in
        --system) SYSTEM=1 ;;
        --prefix=*) PREFIX="${arg#--prefix=}" ;;
        -h|--help)
            cat <<'EOF'
Uso: ./install.sh [--system] [--prefix=RUTA]

  --system        Instala en /usr (ejecutar con sudo).
  --prefix=RUTA   Instala bajo RUTA (por defecto ~/.local).
EOF
            exit 0
            ;;
        *) echo "install: opción desconocida: $arg" >&2; exit 2 ;;
    esac
done

if [[ $SYSTEM -eq 1 ]]; then
    PREFIX=/usr
fi
if [[ "$PREFIX" == /usr && $EUID -ne 0 ]]; then
    echo "install: para instalar en /usr ejecuta: sudo ./install.sh --system" >&2
    exit 1
fi

say() { printf '%s\n' "$*"; }
warn() { printf 'aviso: %s\n' "$*" >&2; }
die() { printf 'install: %s\n' "$*" >&2; exit 1; }

command -v python3 >/dev/null 2>&1 || die "falta python3"
python3 - <<'PY' || die "faltan PyGObject, GTK4 o libadwaita (sudo dnf install python3-gobject gtk4 libadwaita)"
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, Adw  # noqa: F401
PY

if ! command -v owly >/dev/null 2>&1; then
    warn "no se encontró 'owly' en PATH. Instálalo antes de usar la aplicación."
fi

APP_DIR="$PREFIX/share/owly-gui"
BIN_DIR="$PREFIX/bin"
DATA_DIR="$PREFIX/share"
EXT_DIR="$DATA_DIR/gnome-shell/extensions/$EXT_UUID"

install -d "$APP_DIR" "$BIN_DIR"
rm -rf "$APP_DIR/owly_gui"
cp -a "$SCRIPT_DIR/owly_gui" "$APP_DIR/"
find "$APP_DIR/owly_gui" -type d -name __pycache__ -prune -exec rm -rf {} +

cat > "$BIN_DIR/owly-gui" <<EOF
#!/usr/bin/python3
import sys
sys.path.insert(0, "$APP_DIR")
from owly_gui.app import main
sys.exit(main())
EOF
chmod 0755 "$BIN_DIR/owly-gui"

install -d "$DATA_DIR/applications" "$DATA_DIR/metainfo"
sed "s|^Exec=owly-gui|Exec=$BIN_DIR/owly-gui|" \
    "$SCRIPT_DIR/data/$APP_ID.desktop" > "$DATA_DIR/applications/$APP_ID.desktop"
install -Dpm0644 "$SCRIPT_DIR/data/$APP_ID.metainfo.xml" \
    "$DATA_DIR/metainfo/$APP_ID.metainfo.xml"

install -Dpm0644 "$SCRIPT_DIR/data/icons/hicolor/scalable/apps/$APP_ID.svg" \
    "$DATA_DIR/icons/hicolor/scalable/apps/$APP_ID.svg"
install -Dpm0644 "$SCRIPT_DIR/data/icons/hicolor/scalable/actions/owly-symbolic.svg" \
    "$DATA_DIR/icons/hicolor/scalable/actions/owly-symbolic.svg"

install -d "$EXT_DIR"
cp -a "$SCRIPT_DIR/extension/." "$EXT_DIR/"

if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f "$DATA_DIR/icons/hicolor" 2>/dev/null || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DATA_DIR/applications" 2>/dev/null || true
fi
if [[ $SYSTEM -eq 0 ]] && command -v gsettings >/dev/null 2>&1; then
    # The current shell does not know a newly installed extension yet, so
    # gnome-extensions enable would fail.  Add it to the persisted list; it
    # will load on the next login.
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
if uuid not in items:
    items.append(uuid)
    value = "[" + ", ".join(repr(item) for item in items) + "]"
    subprocess.run(
        ["gsettings", "set", "org.gnome.shell", "enabled-extensions", value],
        check=False,
    )
PY
fi

say "Owly-GUI instalado en $PREFIX"
say "Lanzador: $BIN_DIR/owly-gui"
say "Extensión: $EXT_DIR"
say ""
say "Cierra sesión y vuelve a entrar para que GNOME cargue la extensión."
say "Después busca «Owly» en Quick Settings o ejecuta: $BIN_DIR/owly-gui"
