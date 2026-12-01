"""The small floating Owly window."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections import deque
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk  # noqa: E402

from . import __version__, config, doctor, parse  # noqa: E402
from .browse import Browser  # noqa: E402
from .radio import RadioManager  # noqa: E402
from .receive import Receiver  # noqa: E402
from .send import Sender  # noqa: E402

APP_ID = "io.github.rarroy2.OwlyGui"
APP_ICON = "io.github.rarroy2.OwlyGui"
OFFER_TIMEOUT_SECONDS = 14


def format_size(size: Optional[int]) -> str:
    if size is None:
        return "tamaño desconocido"
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def device_icon(name: str) -> str:
    lowered = name.lower()
    if "ipad" in lowered or "tablet" in lowered:
        return "tablet-symbolic"
    if "mac" in lowered or "book" in lowered:
        return "computer-symbolic"
    return "phone-apple-iphone-symbolic"


class OwlyWindow(Adw.ApplicationWindow):
    def __init__(self, application: Adw.Application, no_radio: bool = False) -> None:
        super().__init__(application=application, title="Owly")
        self._no_radio = no_radio
        self._owly = shutil.which("owly") or "owly"

        self._config = config.Config.load()
        self.set_default_size(self._config.window_width, self._config.window_height)
        self.set_size_request(420, 520)

        self._devices: dict[str, parse.BrowseDevice] = {}
        self._device_rows: dict[str, Adw.ActionRow] = {}
        self._device_checks: dict[str, Gtk.Image] = {}
        self._selected_device: Optional[str] = None
        self._files: list[str] = []
        self._file_rows: dict[str, Adw.ActionRow] = {}
        self._received_paths: list[str] = []
        self._urls: list[str] = []
        self._logs: deque[str] = deque(maxlen=250)
        self._doctor_report: Optional[dict] = None
        self._radio_up = False
        self._closing = False
        self._allow_close = False
        self._destroyed = False
        self._transfer_active = False
        self._browser_restart_pending = False

        self._file_dialog = None
        self._folder_dialog = None
        self._offer_dialog: Optional[Adw.MessageDialog] = None
        self._offer_queue: list[parse.Offer] = []
        self._offer_timer_id = 0
        self._offer_countdown_seconds = 0
        self._offer_countdown_label: Optional[Gtk.Label] = None
        self._active_offer: Optional[parse.Offer] = None

        self._radio = RadioManager(self._owly)
        self._browser = Browser(self._owly)
        self._sender = Sender(self._owly)
        self._receiver = Receiver(self._owly)

        self._build_ui()
        self._connect_managers()

        self.connect("close-request", self._on_close_request)
        self.connect("destroy", self._on_destroy)
        GLib.idle_add(self._start)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        header = Adw.HeaderBar()

        self._stack = Adw.ViewStack()
        self._stack.set_sensitive(False)
        self._switcher = Adw.ViewSwitcher(
            stack=self._stack, policy=Adw.ViewSwitcherPolicy.WIDE
        )
        header.set_title_widget(self._switcher)

        self._diagnostics_button = Gtk.Button(
            icon_name="preferences-system-symbolic", tooltip_text="Diagnóstico"
        )
        self._diagnostics_button.add_css_class("flat")
        self._diagnostics_button.connect("clicked", lambda _button: self._show_diagnostics())
        header.pack_end(self._diagnostics_button)

        self._about_button = Gtk.Button(
            icon_name="dialog-information-symbolic", tooltip_text="Acerca de Owly"
        )
        self._about_button.add_css_class("flat")
        self._about_button.connect("clicked", lambda _button: self._show_about())
        header.pack_end(self._about_button)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.set_margin_top(0)

        self._banner = Adw.Banner()
        self._banner.set_revealed(False)
        root.append(self._banner)

        radio_group = Adw.PreferencesGroup()
        self._radio_row = Adw.ActionRow(title="Radio AirDrop", subtitle="Apagada")
        self._radio_row.set_activatable(False)
        self._radio_row.add_prefix(Gtk.Image.new_from_icon_name("network-wireless-symbolic"))
        radio_suffix = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._radio_spinner = Gtk.Spinner()
        self._radio_spinner.set_visible(False)
        radio_suffix.append(self._radio_spinner)
        self._retry_radio_button = Gtk.Button(label="Reintentar")
        self._retry_radio_button.add_css_class("flat")
        self._retry_radio_button.set_visible(False)
        self._retry_radio_button.connect("clicked", lambda _button: self._retry_radio())
        radio_suffix.append(self._retry_radio_button)
        self._radio_row.add_suffix(radio_suffix)
        radio_group.add(self._radio_row)
        root.append(radio_group)

        send_page = self._build_send_page()
        receive_page = self._build_receive_page()
        self._stack.add_titled_with_icon(
            send_page, "send", "Enviar", "document-send-symbolic"
        )
        self._stack.add_titled_with_icon(
            receive_page, "receive", "Recibir", "folder-download-symbolic"
        )
        root.append(self._stack)

        self._toast_overlay = Adw.ToastOverlay(child=root)
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(self._toast_overlay)
        self.set_content(toolbar)

    def _build_send_page(self) -> Gtk.Widget:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        outer.set_margin_top(6)
        outer.set_margin_bottom(12)
        outer.set_margin_start(12)
        outer.set_margin_end(12)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        add_button = Gtk.Button(label="Añadir archivos")
        add_button.add_css_class("suggested-action")
        add_button.connect("clicked", lambda _button: self._choose_files())
        content.append(add_button)

        self._files_group = Adw.PreferencesGroup(title="Archivos")
        self._files_placeholder = Adw.ActionRow(
            title="Ningún archivo seleccionado",
            subtitle="Añade uno o varios archivos para enviarlos",
        )
        self._files_placeholder.set_activatable(False)
        self._files_group.add(self._files_placeholder)
        content.append(self._files_group)

        self._devices_group = Adw.PreferencesGroup(title="Dispositivos cercanos")
        refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Buscar de nuevo")
        refresh.add_css_class("flat")
        refresh.connect("clicked", lambda _button: self._refresh_devices())
        self._devices_group.set_header_suffix(refresh)

        self._devices_placeholder = Adw.ActionRow(
            title="Buscando dispositivos…",
            subtitle="El iPhone debe estar desbloqueado y con AirDrop en «Todos durante 10 minutos»",
        )
        self._devices_placeholder.set_activatable(False)
        devices_spinner = Gtk.Spinner()
        devices_spinner.start()
        self._devices_placeholder.add_prefix(devices_spinner)
        self._devices_group.add(self._devices_placeholder)
        content.append(self._devices_group)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        scroller.set_child(content)
        outer.append(scroller)

        bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        bottom.append(Gtk.Separator())

        self._send_status = Gtk.Label(label="", xalign=0)
        self._send_status.set_wrap(True)
        self._send_status.add_css_class("dim-label")
        self._send_status.set_visible(False)
        bottom.append(self._send_status)

        self._send_progress = Gtk.ProgressBar()
        self._send_progress.set_show_text(True)
        self._send_progress.set_visible(False)
        bottom.append(self._send_progress)

        self._send_button = Gtk.Button(label="Enviar")
        self._send_button.add_css_class("suggested-action")
        self._send_button.set_sensitive(False)
        self._send_button.connect("clicked", lambda _button: self._send())
        bottom.append(self._send_button)
        outer.append(bottom)

        return outer

    def _build_receive_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.set_margin_top(6)
        page.set_margin_bottom(12)
        page.set_margin_start(12)
        page.set_margin_end(12)

        self._destination_group = Adw.PreferencesGroup(title="Recepción")
        self._destination_row = Adw.ActionRow(
            title="Carpeta de destino", subtitle=self._config.download_dir
        )
        self._destination_row.set_activatable(False)
        change_folder = Gtk.Button(label="Cambiar")
        change_folder.add_css_class("flat")
        change_folder.connect("clicked", lambda _button: self._choose_folder())
        self._destination_row.add_suffix(change_folder)
        self._destination_group.add(self._destination_row)

        self._receive_status_row = Adw.ActionRow(
            title="Estado", subtitle="Esperando a que arranque la radio…"
        )
        self._receive_status_row.set_activatable(False)
        self._receive_status_row.add_prefix(
            Gtk.Image.new_from_icon_name("folder-download-symbolic")
        )
        self._receive_retry_button = Gtk.Button(label="Reintentar")
        self._receive_retry_button.add_css_class("flat")
        self._receive_retry_button.set_visible(False)
        self._receive_retry_button.connect("clicked", lambda _button: self._start_receiver())
        self._receive_status_row.add_suffix(self._receive_retry_button)
        self._destination_group.add(self._receive_status_row)
        page.append(self._destination_group)

        self._received_group = Adw.PreferencesGroup(title="Archivos recibidos")
        open_folder = Gtk.Button(label="Abrir carpeta")
        open_folder.add_css_class("flat")
        open_folder.connect("clicked", lambda _button: self._open_downloads())
        self._received_group.set_header_suffix(open_folder)
        self._received_placeholder = Adw.ActionRow(title="Todavía no has recibido nada")
        self._received_placeholder.set_activatable(False)
        self._received_group.add(self._received_placeholder)
        page.append(self._received_group)

        self._urls_group = Adw.PreferencesGroup(title="Enlaces recibidos")
        self._urls_placeholder = Adw.ActionRow(title="Todavía no has recibido enlaces")
        self._urls_placeholder.set_activatable(False)
        self._urls_group.add(self._urls_placeholder)
        page.append(self._urls_group)

        page_scroller = Gtk.ScrolledWindow()
        page_scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        page_scroller.set_vexpand(True)
        page_scroller.set_child(page)
        return page_scroller

    def _connect_managers(self) -> None:
        self._radio.connect("state-changed", self._on_radio_state)
        self._radio.connect("log", self._on_log)

        self._browser.connect("device", self._on_device)
        self._browser.connect("warning", self._on_warning)
        self._browser.connect("log", self._on_log)
        self._browser.connect("exited", self._on_browser_exited)

        self._sender.connect("progress", self._on_send_progress)
        self._sender.connect("accepted", self._on_send_accepted)
        self._sender.connect("status", self._on_send_status)
        self._sender.connect("warning", self._on_warning)
        self._sender.connect("log", self._on_log)
        self._sender.connect("finished", self._on_send_finished)

        self._receiver.connect("status", self._on_receive_status)
        self._receiver.connect("offer", self._on_offer)
        self._receiver.connect("offer-closed", self._on_offer_closed)
        self._receiver.connect("received", self._on_received)
        self._receiver.connect("urls", self._on_urls)
        self._receiver.connect("failed", self._on_receive_failed)
        self._receiver.connect("warning", self._on_warning)
        self._receiver.connect("log", self._on_log)
        self._receiver.connect("exited", self._on_receiver_exited)

    # ------------------------------------------------------------------
    # Startup and radio state
    # ------------------------------------------------------------------

    def _start(self) -> bool:
        if self._no_radio:
            self._radio_row.set_subtitle("Radio no iniciada (modo de desarrollo)")
            self._stack.set_sensitive(True)
            self._receive_status_row.set_subtitle("Recepción no iniciada")
            return False

        doctor.run_async(self._owly, self._on_doctor)
        self._radio.start()
        return False

    def _on_doctor(self, report: Optional[dict]) -> bool:
        if self._destroyed:
            return False
        self._doctor_report = report
        mode, issues, exclusive = doctor.summary(report)
        if not report:
            self._append_log("No se pudo leer owly doctor --json")
            return False
        if exclusive:
            text = "La Wi-Fi se desconectará mientras la radio esté activa."
            if issues:
                text += " " + issues[0]
            self._banner.set_title(text)
            self._banner.set_revealed(True)
        elif issues:
            self._banner.set_title(issues[0])
            self._banner.set_revealed(True)
        return False

    def _retry_radio(self) -> None:
        self._retry_radio_button.set_visible(False)
        self._banner.set_revealed(False)
        self._radio.start()

    def _on_radio_state(self, _radio: RadioManager, state: str, detail: str) -> None:
        if self._destroyed:
            return
        self._radio_up = state == "up"

        if state == "starting":
            self._radio_spinner.set_visible(True)
            self._radio_spinner.start()
            self._radio_row.set_subtitle("Encendiendo radio…")
            self._stack.set_sensitive(False)
            self._retry_radio_button.set_visible(False)
        elif state == "up":
            self._radio_spinner.stop()
            self._radio_spinner.set_visible(False)
            self._radio_row.set_subtitle("Activa" + self._link_suffix(detail))
            self._stack.set_sensitive(True)
            self._retry_radio_button.set_visible(False)
            self._start_helpers()
        elif state == "stopping":
            self._radio_spinner.set_visible(True)
            self._radio_spinner.start()
            self._radio_row.set_subtitle(detail or "Apagando radio…")
            self._stack.set_sensitive(False)
            self._radio_up = False
            self._stop_helpers()
        elif state == "off":
            self._radio_spinner.stop()
            self._radio_spinner.set_visible(False)
            self._radio_row.set_subtitle("Apagada")
            self._stack.set_sensitive(False)
            self._radio_up = False
            self._stop_helpers()
            if self._closing:
                self._finish_close()
        elif state == "error":
            self._radio_spinner.stop()
            self._radio_spinner.set_visible(False)
            self._radio_row.set_subtitle(detail or "Error al encender la radio")
            self._stack.set_sensitive(False)
            self._radio_up = False
            self._retry_radio_button.set_visible(True)
            self._banner.set_title(detail or "No se pudo encender la radio")
            self._banner.set_revealed(True)
            self._stop_helpers()
            if self._closing:
                self._finish_close()

        self._update_send_button()

    def _link_suffix(self, detail: str) -> str:
        if " is up: " not in detail:
            return ""
        mode = (self._doctor_report or {}).get("mode")
        if mode in ("exclusive", "active_monitor"):
            return " · Wi-Fi desconectada"
        if mode:
            return " · Wi-Fi compartida"
        return ""

    def _start_helpers(self) -> None:
        self._browser.start()
        self._start_receiver()
        self._update_send_button()

    def _start_receiver(self) -> None:
        if not self._radio_up or self._no_radio:
            return
        self._receive_retry_button.set_visible(False)
        self._receive_status_row.set_subtitle("Iniciando recepción…")
        self._receiver.start(self._config.download_dir)

    def _stop_helpers(self) -> None:
        self._browser.stop()
        self._sender.cancel()
        self._receiver.stop()
        self._transfer_active = False
        self._update_send_button()

    # ------------------------------------------------------------------
    # Browse / devices
    # ------------------------------------------------------------------

    def _on_device(self, _browser: Browser, device: parse.BrowseDevice) -> None:
        if self._destroyed:
            return
        first = not self._devices
        self._devices[device.name] = device
        row = self._device_rows.get(device.name)
        if row is None:
            row = Adw.ActionRow(title=device.name, subtitle=device.address)
            row.set_activatable(True)
            row.add_prefix(Gtk.Image.new_from_icon_name(device_icon(device.name)))
            check = Gtk.Image.new_from_icon_name("object-select-symbolic")
            check.set_visible(False)
            row.add_suffix(check)
            self._device_checks[device.name] = check
            row.connect("activated", lambda _row, name=device.name: self._select_device(name))
            self._device_rows[device.name] = row
            self._devices_group.add(row)
            if first and self._devices_placeholder is not None:
                self._devices_group.remove(self._devices_placeholder)
                self._devices_placeholder = None
            if self._selected_device is None:
                self._select_device(device.name)
        else:
            row.set_subtitle(device.address)
        self._update_send_button()

    def _select_device(self, name: str) -> None:
        if name not in self._devices:
            return
        self._selected_device = name
        for device_name, check in self._device_checks.items():
            check.set_visible(device_name == name)
        self._update_send_button()

    def _refresh_devices(self) -> None:
        self._browser.stop()
        self._devices.clear()
        self._selected_device = None
        for row in self._device_rows.values():
            self._devices_group.remove(row)
        self._device_rows.clear()
        self._device_checks.clear()
        if self._devices_placeholder is None:
            self._devices_placeholder = Adw.ActionRow(
                title="Buscando dispositivos…",
                subtitle="El iPhone debe estar desbloqueado y con AirDrop en «Todos durante 10 minutos»",
            )
            self._devices_placeholder.set_activatable(False)
            spinner = Gtk.Spinner()
            spinner.start()
            self._devices_placeholder.add_prefix(spinner)
            self._devices_group.add(self._devices_placeholder)
        if self._radio_up:
            self._browser.start()
        self._update_send_button()

    def _on_browser_exited(self, _browser: Browser, code: int, reason: str) -> None:
        if self._destroyed or self._closing:
            return
        if code == 0 and self._radio_up and not self._browser_restart_pending:
            self._browser_restart_pending = True
            GLib.timeout_add_seconds(2, self._restart_browser)
        elif code != 0:
            self._on_warning(_browser, reason or "El descubrimiento se detuvo")

    def _restart_browser(self) -> bool:
        self._browser_restart_pending = False
        if self._radio_up and not self._closing:
            self._browser.start()
        return False

    # ------------------------------------------------------------------
    # Files and sending
    # ------------------------------------------------------------------

    def _choose_files(self) -> None:
        dialog = Gtk.FileDialog(title="Añadir archivos")
        self._file_dialog = dialog

        def on_done(source: Gtk.FileDialog, result) -> None:
            self._file_dialog = None
            try:
                files = source.open_multiple_finish(result)
            except GLib.Error:
                return
            for index in range(files.get_n_items()):
                file = files.get_item(index)
                path = file.get_path()
                if path:
                    self._add_file(path)

        dialog.open_multiple(self, None, on_done)

    def _add_file(self, path: str) -> None:
        path = os.path.abspath(path)
        if path in self._files:
            return
        self._files.append(path)
        if self._files_placeholder is not None:
            self._files_group.remove(self._files_placeholder)
            self._files_placeholder = None

        row = Adw.ActionRow(
            title=os.path.basename(path) or path,
            subtitle=f"{format_size(self._safe_size(path))} · {path}",
        )
        row.add_prefix(Gtk.Image.new_from_icon_name("text-x-generic-symbolic"))
        remove = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text="Quitar")
        remove.add_css_class("flat")
        remove.connect("clicked", lambda _button, p=path: self._remove_file(p))
        row.add_suffix(remove)
        self._files_group.add(row)
        self._file_rows[path] = row
        self._update_send_button()

    def _remove_file(self, path: str) -> None:
        if path in self._files:
            self._files.remove(path)
        row = self._file_rows.pop(path, None)
        if row is not None:
            self._files_group.remove(row)
        if not self._files and self._files_placeholder is None:
            self._files_placeholder = Adw.ActionRow(
                title="Ningún archivo seleccionado",
                subtitle="Añade uno o varios archivos para enviarlos",
            )
            self._files_placeholder.set_activatable(False)
            self._files_group.add(self._files_placeholder)
        self._update_send_button()

    @staticmethod
    def _safe_size(path: str) -> Optional[int]:
        try:
            return os.path.getsize(path)
        except OSError:
            return None

    def _update_send_button(self) -> None:
        if not hasattr(self, "_send_button"):
            return
        self._send_button.set_sensitive(
            bool(
                self._radio_up
                and self._files
                and self._selected_device
                and not self._sender.active
            )
        )

    def _send(self) -> None:
        if not self._radio_up or not self._files or not self._selected_device:
            return
        if self._sender.active:
            return
        self._send_button.set_sensitive(False)
        self._send_progress.set_fraction(0)
        self._send_progress.set_text("0 %")
        self._send_progress.set_visible(True)
        self._send_status.set_text("Buscando el dispositivo…")
        self._send_status.set_visible(True)
        self._sender.start(list(self._files), self._selected_device)

    def _on_send_progress(self, _sender: Sender, sent: int, total: int) -> None:
        progress = parse.SendProgress(sent, total)
        self._send_progress.set_fraction(progress.fraction)
        self._send_progress.set_text(f"{int(progress.fraction * 100)} %")
        self._send_status.set_text(f"{sent} / {total} bytes")
        self._send_status.set_visible(True)

    def _on_send_accepted(self, _sender: Sender) -> None:
        self._send_status.set_text("Aceptado, enviando…")
        self._send_status.set_visible(True)

    def _on_send_status(self, _sender: Sender, message: str) -> None:
        self._send_status.set_text(message)
        self._send_status.set_visible(True)

    def _on_send_finished(self, _sender: Sender, outcome: str, message: str) -> None:
        self._send_progress.set_visible(False)
        self._send_status.set_text(message)
        self._send_status.set_visible(True)
        self._update_send_button()
        if outcome == "delivered":
            self._toast("Enviado")
            self._send_progress.set_fraction(1.0)
        elif outcome == "declined":
            self._toast("El dispositivo rechazó el envío")
        elif outcome == "failed":
            self._toast(f"No se pudo enviar: {message}")
        elif outcome == "cancelled":
            self._toast("Envío cancelado")

    # ------------------------------------------------------------------
    # Receiving
    # ------------------------------------------------------------------

    def _on_receive_status(self, _receiver: Receiver, message: str) -> None:
        if self._destroyed:
            return
        self._receive_status_row.set_subtitle(message)
        self._receive_retry_button.set_visible(False)

    def _on_receive_failed(self, _receiver: Receiver, message: str) -> None:
        self._on_warning(_receiver, message)
        self._transfer_active = False
        self._receive_retry_button.set_visible(True)

    def _on_receiver_exited(self, _receiver: Receiver, code: int, reason: str) -> None:
        if self._destroyed or self._closing:
            return
        self._transfer_active = False
        if self._radio_up:
            self._receive_status_row.set_subtitle(reason or "La recepción se detuvo")
            self._receive_retry_button.set_visible(True)

    def _on_offer(self, _receiver: Receiver, offer: parse.Offer) -> None:
        if self._destroyed or self._closing:
            self._receiver.decline()
            return
        self.present()
        if self._offer_dialog is not None:
            self._offer_queue.append(offer)
            return
        self._show_offer(offer)

    def _show_offer(self, offer: parse.Offer) -> None:
        self._active_offer = offer
        heading = f"{offer.sender} quiere enviarte algo"
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading=heading,
            body=f"Modelo: {offer.model}" if offer.model else "",
        )
        dialog.add_response("decline", "Rechazar")
        dialog.add_response("accept", "Aceptar")
        dialog.set_response_appearance("accept", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("decline")
        dialog.set_close_response("decline")

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._offer_countdown_label = Gtk.Label(xalign=0)
        self._offer_countdown_label.add_css_class("dim-label")
        content.append(self._offer_countdown_label)

        items = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for file in offer.files:
            label = Gtk.Label(
                label=f"• {file.name} · {format_size(file.size)}", xalign=0
            )
            label.set_wrap(True)
            items.append(label)
        for url in offer.urls:
            label = Gtk.Label(label=f"• {url}", xalign=0)
            label.set_wrap(True)
            label.set_selectable(True)
            items.append(label)
        if not offer.files and not offer.urls:
            items.append(Gtk.Label(label="Contenido no especificado", xalign=0))

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_max_content_height(220)
        scroller.set_propagate_natural_height(True)
        scroller.set_child(items)
        content.append(scroller)
        dialog.set_extra_child(content)

        self._offer_dialog = dialog
        self._offer_countdown_seconds = OFFER_TIMEOUT_SECONDS
        if self._offer_countdown_label is not None:
            self._offer_countdown_label.set_text(
                f"Tiempo restante: {self._offer_countdown_seconds} s"
            )
        self._offer_timer_id = GLib.timeout_add_seconds(1, self._tick_offer)
        dialog.connect("response", self._on_offer_response)
        dialog.present()

    def _tick_offer(self) -> bool:
        if self._offer_dialog is None:
            self._offer_timer_id = 0
            return False
        self._offer_countdown_seconds -= 1
        if self._offer_countdown_seconds <= 0:
            if self._offer_countdown_label is not None:
                self._offer_countdown_label.set_text("Tiempo agotado")
            self._offer_timer_id = 0
            self._offer_dialog.response("timeout")
            return False
        if self._offer_countdown_label is not None:
            self._offer_countdown_label.set_text(
                f"Tiempo restante: {self._offer_countdown_seconds} s"
            )
        return True

    def _on_offer_response(self, dialog: Adw.MessageDialog, response: str) -> None:
        if self._offer_timer_id:
            GLib.source_remove(self._offer_timer_id)
            self._offer_timer_id = 0
        if self._closing:
            self._offer_dialog = None
            self._active_offer = None
            self._offer_countdown_label = None
            dialog.close()
            return
        if response == "accept":
            self._receiver.accept()
            self._transfer_active = True
            self._receive_status_row.set_subtitle("Recibiendo archivos…")
        else:
            self._receiver.decline()
            if response == "timeout":
                self._toast("La petición caducó")
        self._offer_dialog = None
        self._active_offer = None
        self._offer_countdown_label = None
        dialog.close()
        if self._offer_queue:
            next_offer = self._offer_queue.pop(0)
            GLib.idle_add(self._show_offer, next_offer)

    def _on_offer_closed(self, _receiver: Receiver, reason: str) -> None:
        self._transfer_active = False
        if self._offer_dialog is not None:
            if self._offer_timer_id:
                GLib.source_remove(self._offer_timer_id)
                self._offer_timer_id = 0
            dialog = self._offer_dialog
            self._offer_dialog = None
            self._active_offer = None
            self._offer_countdown_label = None
            dialog.close()
        if reason == "withdrawn":
            self._toast("El remitente retiró la petición")
        elif reason == "timeout":
            self._toast("La petición caducó")

    def _on_received(self, _receiver: Receiver, paths: list[str]) -> None:
        if self._destroyed:
            return
        self._transfer_active = False
        if self._received_placeholder is not None:
            self._received_group.remove(self._received_placeholder)
            self._received_placeholder = None
        for path in paths:
            if path in self._received_paths:
                continue
            self._received_paths.append(path)
            row = Adw.ActionRow(
                title=os.path.basename(path.rstrip("/")) or path,
                subtitle=path,
            )
            row.add_prefix(Gtk.Image.new_from_icon_name("text-x-generic-symbolic"))
            open_button = Gtk.Button(label="Abrir")
            open_button.add_css_class("flat")
            open_button.connect("clicked", lambda _button, p=path: self._open_path(p))
            row.add_suffix(open_button)
            self._received_group.add(row)

        name = os.path.basename(paths[0]) if paths else "archivo"
        self._toast(f"Recibido: {name}")
        self._notify("Archivos recibidos", f"{len(paths)} archivo(s) en {self._config.download_dir}")

    def _on_urls(self, _receiver: Receiver, urls: list[str]) -> None:
        if self._destroyed:
            return
        self._transfer_active = False
        if self._urls_placeholder is not None:
            self._urls_group.remove(self._urls_placeholder)
            self._urls_placeholder = None
        for url in urls:
            if url in self._urls:
                continue
            self._urls.append(url)
            row = Adw.ActionRow(title=url, subtitle="Enlace recibido")
            row.add_prefix(Gtk.Image.new_from_icon_name("web-browser-symbolic"))
            copy = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text="Copiar enlace")
            copy.add_css_class("flat")
            copy.connect("clicked", lambda _button, u=url: self._copy_url(u))
            row.add_suffix(copy)
            self._urls_group.add(row)

    def _copy_url(self, url: str) -> None:
        try:
            clipboard = Gdk.Display.get_default().get_clipboard()
            value = GObject.Value(str, url)
            clipboard.set(value)
            self._toast("Enlace copiado")
        except Exception as error:
            self._toast(f"No se pudo copiar: {error}")

    def _open_path(self, path: str) -> None:
        try:
            Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(), None)
        except Exception:
            subprocess.Popen(["xdg-open", path], stdin=subprocess.DEVNULL)

    def _open_downloads(self) -> None:
        directory = self._config.download_dir
        try:
            Gio.AppInfo.launch_default_for_uri(
                Gio.File.new_for_path(directory).get_uri(), None
            )
        except Exception:
            subprocess.Popen(["xdg-open", directory], stdin=subprocess.DEVNULL)

    def _choose_folder(self) -> None:
        dialog = Gtk.FileDialog(title="Elegir carpeta de destino")
        self._folder_dialog = dialog

        def on_done(source: Gtk.FileDialog, result) -> None:
            self._folder_dialog = None
            try:
                folder = source.select_folder_finish(result)
            except GLib.Error:
                return
            path = folder.get_path()
            if not path:
                return
            self._config.download_dir = path
            self._config.save()
            self._destination_row.set_subtitle(path)
            if self._radio_up:
                self._receiver.stop()
                self._start_receiver()

        dialog.select_folder(self, None, on_done)

    # ------------------------------------------------------------------
    # Diagnostics, toasts, notifications
    # ------------------------------------------------------------------

    def _on_warning(self, _object, message: str) -> None:
        if self._destroyed:
            return
        self._append_log(f"warning: {message}")
        self._toast(message)

    def _on_log(self, _object, line: str) -> None:
        self._append_log(line)

    def _append_log(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        self._logs.append(line)

    def _toast(self, message: str) -> None:
        if self._destroyed:
            return
        toast = Adw.Toast(title=message)
        toast.set_timeout(4)
        self._toast_overlay.add_toast(toast)

    def _notify(self, title: str, body: str) -> None:
        try:
            notification = Gio.Notification.new(title)
            notification.set_body(body)
            self.get_application().send_notification(None, notification)
        except Exception:
            pass

    def _show_diagnostics(self) -> None:
        lines: list[str] = []
        report = self._doctor_report
        if report:
            lines.append(f"Modo: {report.get('mode', '?')}")
            lines.append(f"Estado: {report.get('status', '?')}")
            lines.append(f"Estación: {report.get('station', '?')}")
            lines.append(f"Driver: {report.get('driver', '?')} ({report.get('device', '?')})")
            for issue in report.get("issues", []) or []:
                lines.append(f"Aviso: {issue}")
            for missing in report.get("missing", []) or []:
                lines.append(f"Falta: {missing}")
        else:
            lines.append("No hay informe de owly doctor.")
        lines.append("")
        lines.append("Últimas líneas:")
        lines.extend(self._logs)

        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="Diagnóstico",
            body="",
        )
        dialog.add_response("close", "Cerrar")
        text = Gtk.TextView()
        text.set_editable(False)
        text.set_monospace(True)
        text.get_buffer().set_text("\n".join(lines))
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.set_min_content_height(260)
        scroller.set_min_content_width(420)
        scroller.set_child(text)
        dialog.set_extra_child(scroller)
        dialog.present()

    def _show_about(self) -> None:
        about = Adw.AboutDialog(
            application_name="Owly",
            application_icon=APP_ICON,
            developer_name="Raúl Arroyo",
            version=__version__,
            comments="AirDrop para Linux, con una ventana pequeña para enviar y recibir archivos.",
            website="https://github.com/rarroy2/owly-gui",
        )
        about.present(self)

    # ------------------------------------------------------------------
    # Closing
    # ------------------------------------------------------------------

    def _on_close_request(self, _window: Gtk.Window) -> bool:
        if self._allow_close:
            return False
        if self._closing:
            return True

        if self._sender.active or self._transfer_active or self._offer_dialog is not None:
            dialog = Adw.MessageDialog(
                transient_for=self,
                heading="Hay una transferencia en curso",
                body="Si cierras la ventana se cancelará y la radio se apagará.",
            )
            dialog.add_response("cancel", "Seguir")
            dialog.add_response("close", "Cerrar y apagar")
            dialog.set_response_appearance("close", Adw.ResponseAppearance.DESTRUCTIVE)
            dialog.set_default_response("cancel")
            dialog.set_close_response("cancel")
            dialog.connect(
                "response",
                lambda source, response: (
                    source.close(),
                    self._shutdown_and_close() if response == "close" else None,
                ),
            )
            dialog.present()
            return True

        self._shutdown_and_close()
        return True

    def _shutdown_and_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._stack.set_sensitive(False)
        self._radio_row.set_subtitle("Apagando radio y restaurando Wi-Fi…")
        self._radio_spinner.set_visible(True)
        self._radio_spinner.start()

        if self._offer_dialog is not None:
            self._receiver.decline()
            self._offer_dialog.close()
            self._offer_dialog = None
        self._sender.cancel()
        self._browser.stop()
        self._receiver.stop()

        if self._no_radio or self._radio.state in ("off", "error"):
            self._finish_close()
        else:
            GLib.timeout_add_seconds(15, self._force_finish_close)
            self._radio.stop(on_done=self._finish_close)

    def _force_finish_close(self) -> bool:
        self._radio.force_kill()
        self._finish_close()
        return False

    def _finish_close(self) -> None:
        if self._allow_close:
            return
        self._allow_close = True
        try:
            self._config.window_width = max(420, self.get_width())
            self._config.window_height = max(520, self.get_height())
            self._config.save()
        except Exception:
            pass
        self.destroy()

    def _on_destroy(self, _window: Gtk.Window) -> None:
        self._destroyed = True
        # Leave the radio child to its PDEATHSIG handler: it receives SIGTERM
        # when this process exits and can still restore Wi-Fi.  Force-killing
        # it here would skip that.
        self._browser.stop()
        self._sender.cancel()
        self._receiver.stop()
