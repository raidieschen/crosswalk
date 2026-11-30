# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Tray-Symbol von Crosswalk – eigener Prozess (GTK3 + AyatanaAppIndicator3).

GTK3 und GTK4 dürfen niemals im selben Prozess geladen werden. Daher
läuft dieses Modul als Subprozess (``python -m crosswalk.gui.tray``) und
spricht mit der Haupt-App über D-Bus:

- Aktionen: de.f43.Crosswalk (GApplication-Aktionen, z. B.
  „show“, „sync-now“, „toggle-pause“, „quit“, „show-tab“ mit String)
- Status: Signal „Changed“ auf Interface de.f43.Crosswalk.Status
  (am Objektpfad der App), Nutzlast (ssibs):
  Status-Text, Farbe, ausstehende Übertragungen, pausiert, Fehler
"""
from __future__ import annotations

import logging
import os
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
from gi.repository import AyatanaAppIndicator3 as AppIndicator
from gi.repository import Gio, GLib, Gtk

from ..i18n import _, N_, aktivieren, sprache_waehlen
from .. import APP_NAME
from ..anzeige import leisten_statuszeile
from ..config import Config
from .icons import status_icon_path

log = logging.getLogger("crosswalk")

APP_ID = "de.f43.Crosswalk"
OBJECT_PATH = "/de/f43/Crosswalk"
STATUS_IFACE = "de.f43.Crosswalk.Status"
ICON_OFF = "#8a8f98"


class CrosswalkTray:
    """AppIndicator-Menü, spiegelt die Qt-Version des Tray-Menüs."""

    def __init__(self) -> None:
        self.actions: Gio.DBusActionGroup | None = None
        # bus_watch_name ruft „vanished" sofort, wenn die App (noch) nicht
        # am Bus ist – dann warten wir weiter und beenden uns nicht.
        self._seen_app = False
        self.indicator = AppIndicator.Indicator.new(
            APP_ID,
            str(status_icon_path(ICON_OFF)),
            AppIndicator.IndicatorCategory.APPLICATION_STATUS,
        )
        self.indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
        self.indicator.set_title(APP_NAME)
        self.menu = Gtk.Menu()

        self.item_status = Gtk.MenuItem(
            label=_("{name}: Starte …").format(name=APP_NAME))
        self.item_status.set_sensitive(False)
        self.menu.append(self.item_status)
        self.menu.append(Gtk.SeparatorMenuItem())
        self._add(_("Crosswalk öffnen"), "show")
        self._add(_("Wiederherstellung öffnen"), "show-tab", "zeitleiste")
        self._add(_("Protokoll anzeigen"), "show-tab", "log")
        self.menu.append(Gtk.SeparatorMenuItem())
        self._add(_("Jetzt sichern"), "sync-now")
        self.item_pause = self._add(_("Pausieren"), "toggle-pause")
        self.menu.append(Gtk.SeparatorMenuItem())

        help_menu = Gtk.Menu()
        self.item_help = Gtk.MenuItem(label=_("Hilfe"))
        self.item_help.set_submenu(help_menu)
        self._add(_("Dokumentation öffnen"), "show-docs", menu=help_menu)
        self._add(_("Änderungsprotokoll"), "show-changelog", menu=help_menu)
        self._add(_("Über Crosswalk"), "about", menu=help_menu)
        self.menu.append(self.item_help)
        self.menu.append(Gtk.SeparatorMenuItem())
        self._add(_("Beenden"), "quit")
        self.menu.show_all()
        self.indicator.set_menu(self.menu)

    # ------------------------------------------------------------ Helfer
    def _add(self, label: str, action: str, param: str | None = None,
             menu: Gtk.Menu | None = None) -> Gtk.MenuItem:
        item = Gtk.MenuItem(label=label)
        item.connect(
            "activate",
            lambda _i, a=action, p=param: self._activate(a, p),
        )
        (menu or self.menu).append(item)
        return item

    def _activate(self, action: str, param: str | None) -> None:
        if self.actions is None:
            log.warning(_("Aktion %s verworfen – App nicht am Bus."), action)
            return
        variant = GLib.Variant("s", param) if param is not None else None
        self.actions.activate_action(action, variant)

    # ------------------------------------------------------------ D-Bus
    def connect_bus(self) -> None:
        Gio.bus_watch_name(
            Gio.BusType.SESSION,
            APP_ID,
            Gio.BusNameWatcherFlags.NONE,
            self._on_app_appeared,
            self._on_app_vanished,
        )

    def _on_app_appeared(self, conn, _name, _owner) -> None:
        self._seen_app = True
        self.actions = Gio.DBusActionGroup.get(conn, APP_ID, OBJECT_PATH)
        conn.signal_subscribe(
            APP_ID,
            STATUS_IFACE,
            "Changed",
            OBJECT_PATH,
            None,
            Gio.DBusSignalFlags.NONE,
            self._on_status_changed,
        )
        log.info(_("App am Bus gefunden – Tray aktiv."))

    def _on_app_vanished(self, _conn, _name) -> None:
        if not self._seen_app:
            log.info(_("App noch nicht am Bus – Tray wartet weiter."))
            return
        log.info(_("App vom Bus verschwunden – Tray beendet sich."))
        Gtk.main_quit()

    # ------------------------------------------------------------ Status
    def _on_status_changed(self, _conn, _sender, _path, _iface, _signal,
                           params) -> None:
        try:
            state_text, color, pending, paused, _error = params.unpack()
        except (TypeError, ValueError) as exc:
            log.debug(_("Status-Signal unlesbar: %s"), exc)
            return
        # Tooltip und Statuszeile kommen übersetzt aus anzeige.py –
        # die Engine-Schlüssel bleiben deutsch, die Übersetzung
        # passiert hier (P1, 0.3.1).
        self.indicator.set_icon_full(str(status_icon_path(color)),
                                     _(state_text))
        self.item_status.set_label(leisten_statuszeile(state_text, pending))
        self.item_pause.set_label(_("Fortsetzen") if paused else _("Pausieren"))


def main() -> int:
    logging.basicConfig(level=logging.INFO)
    # P1 (0.3.1): Der Leisten-Prozess läuft getrennt von der App und
    # muss die Sprache selbst aktivieren – sonst bleiben Menü und
    # Statuszeile deutsch, egal was eingestellt ist.
    aktivieren(sprache_waehlen(Config().get("sprache"), os.environ))
    if os.environ.get("XDG_CURRENT_DESKTOP", "").upper() in {"KDE", "LXQT"}:
        log.info(_("Hinweis: Bei KDE/LXQT kann ein SNI-Öffner nötig sein."))
    tray = CrosswalkTray()
    tray.connect_bus()
    try:
        Gtk.main()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
