#!/usr/bin/env python3
# Treiber für den Leisten-Nachweis 0.3.2 – fährt das ECHTE tray.main()
# (mit Sprachaktivierung) unter Xvfb + D-Bus. AyatanaAppIndicator3 ist
# in der Prüfumgebung nicht installiert; der Anzeige-Host ist eine
# Attrappe, die Icon-Pfad und Tooltip mitschreibt. Menü, Beschriftungen,
# Statuszeile und Tooltip kommen aus dem echten Code.
import sys
import types

import gi

# --- AyatanaAppIndicator3-Attrappe (Typelib fehlt in der Sandbox) ---
_mod = types.ModuleType("gi.repository.AyatanaAppIndicator3")


class _Indikator:
    letzte = None

    def __init__(self, *args):
        self.tooltip = ""
        self.icon = ""
        _Indikator.letzte = self

    @staticmethod
    def new(*args):
        return _Indikator()

    def set_status(self, *args):
        pass

    def set_title(self, *args):
        pass

    def set_icon_full(self, pfad, tooltip):
        self.icon = pfad
        self.tooltip = tooltip

    def set_menu(self, menu):
        self.menu = menu


_mod.Indicator = _Indikator
_mod.IndicatorCategory = types.SimpleNamespace(APPLICATION_STATUS=0)
_mod.IndicatorStatus = types.SimpleNamespace(ACTIVE=0)

import gi.repository  # noqa: E402

gi.repository.AyatanaAppIndicator3 = _mod
sys.modules["gi.repository.AyatanaAppIndicator3"] = _mod
_orig_require = gi.require_version


def _require(name, ver):
    if name == "AyatanaAppIndicator3":
        return
    return _orig_require(name, ver)


gi.require_version = _require

from gi.repository import GLib, Gtk  # noqa: E402

from crosswalk.gui import tray as tray_mod  # noqa: E402
from crosswalk.gui.icons import COLOR_OK, COLOR_OFF  # noqa: E402

_griff = {}
_orig_init = tray_mod.CrosswalkTray.__init__


def _wrapped_init(self):
    _orig_init(self)
    _griff["tray"] = self
    GLib.timeout_add(800, _schritt_menue)


tray_mod.CrosswalkTray.__init__ = _wrapped_init


def _menue_labels(menu, tiefe=0):
    zeilen = []
    for kind in menu.get_children():
        if isinstance(kind, Gtk.SeparatorMenuItem):
            continue
        zeilen.append("    " * tiefe + kind.get_label())
        unter = kind.get_submenu()
        if unter is not None:
            zeilen.extend(_menue_labels(unter, tiefe + 1))
    return zeilen


def _status(zustand, ausstehend, pausiert):
    t = _griff["tray"]
    t._on_status_changed(
        None, None, None, None, None,
        GLib.Variant("(ssibs)",
                     (zustand, COLOR_OK if not pausiert else COLOR_OFF,
                      ausstehend, pausiert, "")))
    while Gtk.events_pending():
        Gtk.main_iteration(False)
    ind = _Indikator.letzte
    print(f"== STATUS zustand={zustand!r} ausstehend={ausstehend} "
          f"pausiert={pausiert} ==")
    print("zeile:  ", t.item_status.get_label())
    print("tooltip:", ind.tooltip)
    print("pause:  ", t.item_pause.get_label())


def _schritt_menue():
    t = _griff["tray"]
    print("== MENUE ==")
    for zeile in _menue_labels(t.menu):
        print(zeile)
    _status("Alles aktuell", 0, False)
    _status("Sicherung läuft", 0, False)
    _status("Sicherung läuft", 3, False)
    _status("Sicherung läuft", 1, True)
    _status("Die Sicherung ist pausiert.", 0, True)
    GLib.timeout_add(300, _ende)
    return False


def _ende():
    Gtk.main_quit()
    return False


sys.exit(tray_mod.main())
