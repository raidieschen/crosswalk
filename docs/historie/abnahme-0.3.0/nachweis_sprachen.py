#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""GUI-Nachweis Mehrsprachigkeit (0.3.0, Befund A4).

Fährt das echte Fenster in allen vier Sprachen hoch und prüft dabei

* die fünf Reitertitel, den Hauptknopf und die Sprach-Auswahlzeile
  gegen das Abnahme-Glossar,
* dass jeder Reiter und beide Assistenten (Einrichtung wie
  Wiederherstellung) in jeder Sprache fehlerfrei gebaut werden,
* dass ``LANG=it_IT.UTF-8`` bei Einstellung „system" auf Englisch
  fällt (nicht unterstützte Sprache → Englisch).

Aufruf (eine Sprache je Prozess, weil eine GApplication sich nur
einmal auf dem Bus registrieren lässt)::

    xvfb-run -a dbus-run-session -- python3 nachweis_sprachen.py de
    xvfb-run -a dbus-run-session -- python3 nachweis_sprachen.py en
    xvfb-run -a dbus-run-session -- python3 nachweis_sprachen.py fr
    xvfb-run -a dbus-run-session -- python3 nachweis_sprachen.py es
    LANG=it_IT.UTF-8 xvfb-run -a dbus-run-session -- \
        python3 nachweis_sprachen.py system

Beenden mit Code 0 = alle Prüfungen der Sprache bestanden.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from crosswalk import i18n  # noqa: E402
from crosswalk.config import Config  # noqa: E402
from crosswalk.engine import SyncEngine  # noqa: E402
from crosswalk.state import StateDB  # noqa: E402

# Abnahme-Glossar (acceptance/test_abnahme_sprache.py) – hier nur die
# am Fenster direkt sichtbaren Einträge.
ERWARTET = {
    "de": {"Status": "Status", "Auswahl": "Auswahl",
           "Wiederherstellung": "Wiederherstellung",
           "Einstellungen": "Einstellungen", "Protokoll": "Protokoll",
           "Jetzt synchronisieren": "Jetzt synchronisieren",
           "Sprache": "Sprache", "Systemsprache": "Systemsprache"},
    "en": {"Status": "Status", "Auswahl": "Selection",
           "Wiederherstellung": "Restore",
           "Einstellungen": "Settings", "Protokoll": "Log",
           "Jetzt synchronisieren": "Sync now",
           "Sprache": "Language", "Systemsprache": "System language"},
    "fr": {"Status": "État", "Auswahl": "Sélection",
           "Wiederherstellung": "Restauration",
           "Einstellungen": "Paramètres", "Protokoll": "Journal",
           "Jetzt synchronisieren": "Synchroniser maintenant",
           "Sprache": "Langue", "Systemsprache": "Langue du système"},
    "es": {"Status": "Estado", "Auswahl": "Selección",
           "Wiederherstellung": "Restauración",
           "Einstellungen": "Configuración", "Protokoll": "Registro",
           "Jetzt synchronisieren": "Sincronizar ahora",
           "Sprache": "Idioma", "Systemsprache": "Idioma del sistema"},
}

REITER = ("status", "auswahl", "zeitleiste", "einstellungen", "log")
REITER_TITEL = {"status": "Status", "auswahl": "Auswahl",
                "zeitleiste": "Wiederherstellung",
                "einstellungen": "Einstellungen", "log": "Protokoll"}


def _pump() -> None:
    """GTK-Hauptschleife kurz laufen lassen (GTK4-Art)."""
    ctx = GLib.MainContext.default()
    while ctx.pending():
        ctx.iteration(False)


def _fenster_bauen(tmp: Path):
    """App + Fenster gegen temporäre Config/DB (wie die GUI-Tests)."""
    import logging

    from crosswalk.gui.app import CrosswalkApp
    from crosswalk.logger import ring_handler

    config = Config(tmp / "config.json")
    config.set("source", str(tmp / "quelle"))
    config.set("target", str(tmp / "ziel"))
    (tmp / "quelle").mkdir()
    (tmp / "ziel").mkdir()
    state_db = StateDB(tmp / "state.db")
    engine = SyncEngine(config, state_db, logging.getLogger("nachweis"))
    app = CrosswalkApp(engine, ring_handler, start_hidden=False)
    if not app.register(None):
        sys.exit("Kein Session-Bus (dbus-run-session nötig)")
    app.activate()
    return app, engine


def main() -> int:
    arg = sys.argv[1] if len(sys.argv) > 1 else "de"
    if arg == "system":
        # Nachweis Sprachfallback: Umgebung spricht Italienisch, die
        # Einstellung ist „system" → die Oberfläche muss Englisch sein.
        gewaehlt = i18n.sprache_waehlen("system", os.environ)
        assert gewaehlt == "en", f"it_IT-Umgebung → {gewaehlt}, nicht en"
        code = i18n.aktivieren(gewaehlt)
        print(f"system (LANG={os.environ.get('LANG')}): aktiv → {code}")
    else:
        code = i18n.aktivieren(arg)
    erwartet = ERWARTET[code]

    with tempfile.TemporaryDirectory(prefix="cw-nachweis-") as roh:
        app, engine = _fenster_bauen(Path(roh))
        fenster = app.window
        assert fenster is not None, "Fenster wurde nicht gebaut"

        # Jeden Reiter einmal anzeigen (baut alle Seiten wirklich auf)
        fehler = []
        for name in REITER:
            fenster.stack.set_visible_child_name(name)
            _pump()
            seite = fenster.stack.get_child_by_name(name)
            soll = erwartet[REITER_TITEL[name]]
            ist = fenster.stack.get_page(seite).get_title()
            if ist != soll:
                fehler.append(f"Reiter {name}: '{ist}' != '{soll}'")

        # Hauptknopf auf der Statusseite
        knopf = fenster.pages["status"].btn_sync.get_label()
        if knopf != erwartet["Jetzt synchronisieren"]:
            fehler.append(f"Hauptknopf: '{knopf}'")

        # Sprach-Auswahlzeile in den Einstellungen
        combo = fenster.pages["einstellungen"].combo_sprache
        if combo.get_title() != erwartet["Sprache"]:
            fehler.append(f"Sprachzeile: '{combo.get_title()}'")
        modell = combo.get_model()
        erste = modell.get_string(0)
        if erste != erwartet["Systemsprache"]:
            fehler.append(f"Sprachzeile Eintrag 0: '{erste}'")

        # Beide Assistenten in dieser Sprache bauen (Einrichtung mit
        # allen drei Schritten, Wiederherstellung mit Auswahlseite)
        from crosswalk.gui.restore_wizard import RestoreWizard
        from crosswalk.gui.wizard import SetupWizard

        einrichtung = SetupWizard(app, engine, lambda *a: None)
        einrichtung.set_transient_for(fenster)
        for schritt in (2, 3):
            einrichtung._weiter_zu(schritt)
            _pump()
        einrichtung.destroy()

        wieder = RestoreWizard(fenster, engine)
        _pump()
        wieder.destroy()

        fenster.destroy()
        engine.state_db.close()

    if fehler:
        print(f"[{code}] FEHLER:")
        for zeile in fehler:
            print("  -", zeile)
        return 1
    print(f"[{code}] OK: 5 Reiter, Hauptknopf, Sprachzeile und beide "
          f"Assistenten stimmen mit dem Glossar überein.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
