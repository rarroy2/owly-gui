"""Gtk.Application entry point."""

from __future__ import annotations

import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gio, Gtk  # noqa: E402

from . import __version__  # noqa: E402
from .window import APP_ICON, APP_ID, OwlyWindow  # noqa: E402


class OwlyApplication(Adw.Application):
    def __init__(self, no_radio: bool = False) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self._no_radio = no_radio
        self._window: OwlyWindow | None = None

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        Gtk.Window.set_default_icon_name(APP_ICON)
        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", self._on_quit)
        self.add_action(quit_action)

    def _on_quit(self, _action, _parameter) -> None:
        # close() goes through OwlyWindow's close-request handler, so the
        # radio is released and Wi-Fi is restored before the app exits.
        if self._window is not None:
            self._window.close()

    def do_activate(self) -> None:
        if self._window is None:
            self._window = OwlyWindow(application=self, no_radio=self._no_radio)
        self._window.present()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    args = argv[1:]

    if "--version" in args:
        print(f"owly-gui {__version__}")
        return 0
    if "--help" in args or "-h" in args:
        print(
            "Uso: owly-gui [--no-radio]\n\n"
            "Abre la ventana de Owly. La radio se enciende al abrirla y se\n"
            "apaga al cerrarla.\n\n"
            "  --no-radio   No toca la radio; útil para probar la interfaz.\n"
            "  --version    Muestra la versión.\n"
        )
        return 0

    no_radio = "--no-radio" in args
    application = OwlyApplication(no_radio=no_radio)
    # Gtk.Application would reject our own --no-radio flag; it is parsed above.
    return application.run([argv[0] if argv else "owly-gui"])


if __name__ == "__main__":
    raise SystemExit(main())
