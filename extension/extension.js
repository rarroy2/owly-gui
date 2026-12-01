// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Raúl Arroyo (rarroy2)
//
// Owly-GUI - GNOME Shell extension
//
// Adds an "Owly" button to the Quick Settings grid. Clicking it opens (or
// focuses) the owly-gui window. The radio itself is controlled by that
// window: opening it brings the radio up, closing it releases the radio.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as QuickSettings from 'resource:///org/gnome/shell/ui/quickSettings.js';

const APP_ID = 'io.github.rarroy2.OwlyGui';
const DESKTOP = `${APP_ID}.desktop`;
const SYMBOLIC_ICON = 'owly-symbolic';
const FALLBACK_ICON = 'phone-apple-iphone-symbolic';

export default class OwlyExtension extends Extension {
    enable() {
        this._icon = this._resolveIcon();

        this._toggle = new QuickSettings.QuickToggle({
            title: 'Owly',
            subtitle: 'AirDrop para Linux',
            ...this._icon,
            // This is an action, not a switch.
            toggleMode: false,
        });
        this._toggle.connectObject('clicked', () => this._open(), this);

        this._indicator = new QuickSettings.SystemIndicator();
        this._indicator.quickSettingsItems.push(this._toggle);
        Main.panel.statusArea.quickSettings.addExternalIndicator(this._indicator);
    }

    disable() {
        this._toggle?.disconnectObject(this);
        this._toggle = null;

        if (this._indicator) {
            for (const item of this._indicator.quickSettingsItems)
                item.destroy();
            this._indicator.destroy();
            this._indicator = null;
        }
    }

    _resolveIcon() {
        try {
            const theme = new St.IconTheme();
            if (theme.has_icon(SYMBOLIC_ICON))
                return {iconName: SYMBOLIC_ICON};
        } catch (e) {
            console.debug(`owly-gui: icon theme lookup failed: ${e}`);
        }

        try {
            const path = `${this.path}/icons/owly-symbolic.svg`;
            if (Gio.File.new_for_path(path).query_exists(null))
                return {gicon: Gio.icon_new_for_string(path)};
        } catch (e) {
            console.debug(`owly-gui: could not load the bundled icon: ${e}`);
        }

        return {iconName: FALLBACK_ICON};
    }

    _open() {
        if (Main.panel.closeQuickSettings)
            Main.panel.closeQuickSettings();

        const app = Shell.AppSystem.get_default().lookup_app(DESKTOP);
        if (app) {
            app.activate();
            return;
        }

        const home = GLib.get_home_dir();
        const candidates = [
            '/usr/bin/owly-gui',
            '/usr/local/bin/owly-gui',
            `${home}/.local/bin/owly-gui`,
        ];
        for (const path of candidates) {
            if (!Gio.File.new_for_path(path).query_exists(null))
                continue;
            try {
                Gio.Subprocess.new([path], Gio.SubprocessFlags.NONE);
                return;
            } catch (e) {
                console.debug(`owly-gui: could not launch ${path}: ${e}`);
            }
        }

        Main.notify('Owly', 'No se encontró owly-gui. Instala el paquete owly-gui.');
    }
}
