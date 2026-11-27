#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Erzeugt die Bildschirmfotos der Abnahme 0.3.0 aus dem echten
Fenster – je ein Durchlauf pro Sprache (Befund A4, Pflichtfotos).

Aufruf aus dem Paketordner (wie die GUI-Tests, mit virtuellem
Bildschirm und Sitzungsbus), einmal je Sprache:

    xvfb-run -a dbus-run-session -- \\
        python3 docs/abnahme-0.3.0/mache_bildschirmfotos.py de

Bilder je Durchlauf (<sprache> = de/en/fr/es):

  status-<sprache>.png                Statusseite mit Verlaufszeilen
  einstellungen-sprache-<sprache>.png Einstellungen, Zeile „Sprache"
                                      im Blick (dorthin gerollt)
  wiederherstellung-<sprache>.png     Wiederherstellung: Ständeliste
                                      einer gelöschten Datei
  ueber-<sprache>.png                 Fenster „Über Crosswalk"
                                      (GPL-Lizenz, Befund A5)

Hinweis zur Fenstergröße: Wie bei den früheren Abnahmen öffnet das
Fenster unter Xvfb ohne Fensterverwaltung mit 980×680.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

# Paketordner (Elternverzeichnis von docs/) importierbar machen.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from crosswalk import i18n  # noqa: E402
from crosswalk.config import Config  # noqa: E402
from crosswalk.engine import EngineState, SyncEngine  # noqa: E402
from crosswalk.state import StateDB  # noqa: E402

ZIEL_ORDNER = Path(__file__).resolve().parent
# Sicherungskopien außerhalb des Arbeitslaufwerks (siehe _foto).
KOPIE_ORDNER = Path(tempfile.mkdtemp(prefix="crosswalk-foto-kopien-"))

HAUPTFENSTER = r"Crosswalk [0-9.]+"


def _pump(milliseconds: int = 100) -> None:
    """GTK-Hauptschleife kurz laufen lassen (idle_add abarbeiten)."""
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + milliseconds / 1000
    while time.monotonic() < deadline:
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.005)


def _fenster_geometrie(titel_pattern: str = HAUPTFENSTER
                       ) -> tuple[int, int, int, int]:
    """Absolute Lage und Größe des echten Fensters im Bildschirm
    (via xwininfo; der Fenstertitel ist „Crosswalk <Version>")."""
    ausgabe = subprocess.run(
        ["xwininfo", "-root", "-tree"],
        capture_output=True, text=True, check=True).stdout
    treffer = re.search(
        rf'"{titel_pattern}":.*?\s(\d+)x(\d+)\+\d+\+\d+\s+'
        r"\+(-?\d+)\+(-?\d+)", ausgabe)
    if not treffer:
        raise RuntimeError(
            f"Fenster „{titel_pattern}“ nicht im Bildschirm gefunden")
    breite, hoehe, x, y = (int(g) for g in treffer.groups())
    return x, y, breite, hoehe


def _dialog_geometrie() -> tuple[int, int, int, int] | None:
    """Lage und Größe des obersten weiteren Fensters (das Über-Fenster
    trägt keinen eigenen Titel; gesucht wird das Fenster, das nicht
    das Hauptfenster ist). xwininfo listet von unten nach oben."""
    ausgabe = subprocess.run(
        ["xwininfo", "-root", "-tree"],
        capture_output=True, text=True, check=True).stdout
    kandidaten = []
    for zeile in ausgabe.splitlines():
        treffer = re.search(
            r'^\s+0x[0-9a-f]+\s+"([^"]*)".*?\s(\d+)x(\d+)'
            r"\+\d+\+\d+\s+\+(-?\d+)\+(-?\d+)", zeile)
        if not treffer:
            continue
        titel, breite, hoehe, x, y = treffer.groups()
        breite, hoehe, x, y = int(breite), int(hoehe), int(x), int(y)
        if re.fullmatch(HAUPTFENSTER, titel):
            continue  # das Hauptfenster selbst
        if breite >= 250 and hoehe >= 250:
            kandidaten.append((x, y, breite, hoehe, titel))
    if not kandidaten:
        return None
    x, y, breite, hoehe, _titel = kandidaten[-1]
    return x, y, breite, hoehe


def _bildschirm_foto(ziel: Path, x: int, y: int,
                     breite: int, hoehe: int) -> None:
    """Fotografiert einen Bildschirmausschnitt als PNG (ffmpeg;
    Nachschreiben prüfen, Sicherungskopie halten – erprobtes Vorgehen
    aus der 0.2.13-Abnahme)."""
    wurzel = subprocess.run(
        ["xwininfo", "-root"], capture_output=True, text=True,
        check=True).stdout
    sb = int(re.search(r"Width:\s+(\d+)", wurzel).group(1))
    sh = int(re.search(r"Height:\s+(\d+)", wurzel).group(1))
    display = os.environ.get("DISPLAY", ":0")
    kommando = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "x11grab", "-video_size", f"{sb}x{sh}", "-i", display,
        "-draw_mouse", "0", "-frames:v", "1",
        "-vf", f"crop={breite}:{hoehe}:{x}:{y}", str(ziel)]
    for versuch in range(3):
        subprocess.run(kommando, check=True)
        if (ziel.exists() and ziel.stat().st_size > 0
                and ziel.read_bytes()[:8]
                == b"\x89PNG\r\n\x1a\n"):
            break
        print(f"  Warnung: {ziel.name} nach Aufnahme nicht lesbar –"
              f" Wiederholung {versuch + 1}/3")
        time.sleep(1)
    else:
        raise RuntimeError(f"Aufnahme nicht gesichert: {ziel}")
    shutil.copy2(ziel, KOPIE_ORDNER / ziel.name)
    print(f"  {ziel.name}: {breite}×{hoehe} bei +{x}+{y}")


def _foto(widget, fenster, ziel: Path) -> None:
    """Fotografiert den Ausschnitt des Hauptfensters, den das Widget
    belegt (ganzes Fenster, wenn widget is fenster)."""
    fx, fy, fbreite, fhoehe = _fenster_geometrie()
    if widget is fenster:
        x, y, breite, hoehe = fx, fy, fbreite, fhoehe
    else:
        punkt = widget.translate_coordinates(fenster, 0, 0)
        if punkt is None:
            raise RuntimeError(f"Widget liegt nicht im Fenster: {ziel.name}")
        ox, oy = punkt
        x, y = fx + int(round(ox)), fy + int(round(oy))
        breite, hoehe = widget.get_width(), widget.get_height()
    _bildschirm_foto(ziel, x, y, breite, hoehe)


def _zeiger_aus_dem_bild() -> None:
    """Mauszeiger in die untere rechte Bildschirmecke schieben – der
    virtuelle Bildschirm zeichnet den Zeiger fest ins Bild."""
    import ctypes
    display = os.environ.get("DISPLAY", ":0")
    x11 = ctypes.CDLL("libX11.so.6")
    x11.XOpenDisplay.restype = ctypes.c_void_p
    dpy = x11.XOpenDisplay(display.encode())
    if not dpy:
        return
    x11.XWarpPointer.argtypes = [ctypes.c_void_p] * 3 + [
        ctypes.c_int] * 6
    x11.XWarpPointer(dpy, 0, 0, 0, 0, 0, 0, 1279, 1023)
    x11.XFlush(ctypes.c_void_p(dpy))
    x11.XCloseDisplay(ctypes.c_void_p(dpy))


def _welt(wurzel: Path) -> SyncEngine:
    """Testwelt mit einer gelöschten Datei (zwei ältere Stände plus
    Papierkorb-Eintrag) und einer vorhandenen Datei mit einem älteren
    Stand – Aufbau wie im Pflicht-GUI-Test der 0.2.11 (C5)."""
    from datetime import datetime

    src = wurzel / "quelle"
    dst = wurzel / "ziel"
    (src / "Dokumente").mkdir(parents=True)
    (dst / "Dokumente").mkdir(parents=True)
    for seite in (src, dst):
        (seite / "Dokumente" / "brief.odt").write_text("neu", "utf-8")
    vb = datetime(2026, 11, 24, 14, 0)
    stand = dst / ".crosswalk" / "versionen" / (
        f"Dokumente/brief.odt.v{vb:%Y%m%d-%H%M%S}")
    stand.parent.mkdir(parents=True, exist_ok=True)
    stand.write_text("alt", "utf-8")
    v1 = datetime(2026, 11, 24, 15, 1)
    v2 = datetime(2026, 11, 24, 15, 2)
    pk = datetime(2026, 11, 24, 15, 4)
    for zeitpunkt, inhalt in ((v1, "fassung-1"), (v2, "fassung-2")):
        st = dst / ".crosswalk" / "versionen" / (
            f"Dokumente/weg.odt.v{zeitpunkt:%Y%m%d-%H%M%S}")
        st.parent.mkdir(parents=True, exist_ok=True)
        st.write_text(inhalt, "utf-8")
    papier = dst / ".crosswalk" / "papierkorb" / (
        f"Dokumente/weg.odt.d{pk:%Y%m%d-%H%M%S}")
    papier.parent.mkdir(parents=True, exist_ok=True)
    papier.write_text("fassung-3-letzte", "utf-8")

    config = Config(wurzel / "config.json")
    config.set("source", str(src))
    config.set("target", str(dst))
    config.set("version_days", 0)
    config.set("presets_enabled", [])
    log = logging.getLogger("crosswalk-abnahme-fotos")
    engine = SyncEngine(config, StateDB(wurzel / "state.db"), log)
    engine.run_maintenance()
    return engine


def _scrolled(widget) -> Gtk.ScrolledWindow | None:
    """Erstes Gtk.ScrolledWindow unterhalb von widget."""
    kind = widget.get_first_child()
    while kind is not None:
        if isinstance(kind, Gtk.ScrolledWindow):
            return kind
        gefunden = _scrolled(kind)
        if gefunden is not None:
            return gefunden
        kind = kind.get_next_sibling()
    return None


def _rolle_zu(seiten_widget, ziel_widget) -> None:
    """Rollt die Einstellungsseite, bis das Ziel-Widget im sichtbaren
    Bereich liegt (mit etwas Abstand zum oberen Rand)."""
    scrolled = _scrolled(seiten_widget)
    if scrolled is None:
        return
    inhalt = scrolled.get_child()
    punkt = ziel_widget.translate_coordinates(inhalt, 0, 0)
    if punkt is None:
        return
    _ox, oy = punkt
    adj = scrolled.get_vadjustment()
    adj.set_value(max(0.0, oy - 40.0))
    _pump(250)


def _finde_ueber_fenster() -> Adw.AboutWindow | None:
    """Das zuletzt geöffnete Über-Fenster unter den Toplevels."""
    gefunden = None
    for fenster in Gtk.Window.get_toplevels():
        if isinstance(fenster, Adw.AboutWindow):
            gefunden = fenster
    return gefunden


def _oeffne_details(about: Adw.AboutWindow) -> None:
    """Öffnet im Über-Fenster die Unterseite „Details" – dort zeigt
    libadwaita 1.2 den Kommentar und den KI-Hinweis (übersetzt). Die
    Unterseiten hängen an der Fenster-Aktion ``about.subpage``."""
    if not about.activate_action(
            "about.subpage", GLib.Variant("s", "details")):
        raise RuntimeError(
            "Aktion „about.subpage“ („details“) im Über-Fenster"
            " nicht gefunden")


def main() -> int:
    code = sys.argv[1] if len(sys.argv) > 1 else "de"
    aktiv = i18n.aktivieren(code)
    print(f"Sprache aktiv: {aktiv}")

    Adw.init()
    # Unter Xvfb ohne Fensterverwalter können Stapel-Übergänge den
    # Ereigniskreis dauerhaft blockieren (bekannt aus dem
    # Oberflächentest) – für dieses Skript abschalten.
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    # Das Crosswalk-Symbol ist in der Sandbox nicht installiert – dem
    # Symbolthema den Paketbestand bekannt geben, damit das Über-Fenster
    # das echte Symbol zeigt (auf dem Zielsystem installiert es
    # install.sh ohnehin).
    wurzel = Path(__file__).resolve().parents[2]
    anzeige = Gdk.Display.get_default()
    Gtk.IconTheme.get_for_display(anzeige).add_search_path(
        str(wurzel / "icons"))
    arbeitsordner = Path(tempfile.mkdtemp(prefix="crosswalk-fotos-"))
    engine = _welt(arbeitsordner)

    from crosswalk.gui.app import CrosswalkApp
    from crosswalk.logger import ring_handler

    app = CrosswalkApp(engine, ring_handler, start_hidden=False)
    if not app.register(None):
        print("Kein Sitzungsbus – bitte unter dbus-run-session starten.",
              file=sys.stderr)
        return 2
    app.do_activate()
    _pump(600)
    _zeiger_aus_dem_bild()
    fenster = app.window
    fenster.set_default_size(980, 680)
    _pump(300)

    # -------------------- Status ------------------------------------
    print("Status (ganzes Fenster):")
    fenster.show_tab("status")
    basis = engine.snapshot()
    basis["state"] = EngineState.IDLE
    basis["watch_status"] = "ok"
    basis["current_operation"] = ""
    basis["recent_actions"] = [
        ("12:31:05", "gesichert", "Dokumente/bericht-2025.odt", 8_192),
        ("12:31:02", "gesichert", "archiv/ordner-007/datei-042.txt", 1),
        ("12:30:58", "in den Papierkorb", "Bilder/alt.jpg", 0),
    ]
    basis["preset_next_sync"] = ""
    fenster.update_status(basis)
    _pump(400)
    _foto(fenster, fenster, ZIEL_ORDNER / f"status-{aktiv}.png")

    # -------------------- Einstellungen: Zeile „Sprache" ------------
    print("Einstellungen (ganzes Fenster, Sprachzeile im Blick):")
    fenster.show_tab("einstellungen")
    einstellungen = fenster.pages["einstellungen"]
    einstellungen.refresh()
    _pump(400)
    _rolle_zu(einstellungen.widget, einstellungen.combo_sprache)
    _pump(250)
    _foto(fenster, fenster,
          ZIEL_ORDNER / f"einstellungen-sprache-{aktiv}.png")

    # -------------------- Wiederherstellung: Ständeliste ------------
    print("Wiederherstellung (Ständeliste einer gelöschten Datei):")
    fenster.show_tab("zeitleiste")
    seite = fenster.pages["zeitleiste"]
    seite.refresh()
    for _ in range(100):
        _pump(100)
        if seite.zustand_stack.get_visible_child_name() in (
                "inhalt", "leer"):
            break
    dok = next(z for z in seite._wurzeln
               if z.eintrag.name == "Dokumente")
    seite._on_umschalten(None, dok)
    _pump(400)
    weg = next(z for z in dok.kinder if z.eintrag.name == "weg.odt")
    seite._zeige_auswahl(weg.eintrag)
    _pump(400)
    _foto(fenster, fenster,
          ZIEL_ORDNER / f"wiederherstellung-{aktiv}.png")

    # -------------------- Über Crosswalk ----------------------------
    print("Über Crosswalk (eigenes Fenster, Unterseite „Details“):")
    fenster.show_about()
    _pump(500)
    about = _finde_ueber_fenster()
    if about is None:
        raise RuntimeError("Über-Fenster nicht gefunden")
    _oeffne_details(about)
    _pump(500)
    lage = _dialog_geometrie()
    if lage is None:
        raise RuntimeError("Über-Fenster nicht im Bildschirm gefunden")
    x, y, breite, hoehe = lage
    _bildschirm_foto(ZIEL_ORDNER / f"ueber-{aktiv}.png",
                     x, y, breite, hoehe)
    about.destroy()
    _pump(200)

    engine.state_db.close()
    # Abschlusskontrolle: alle vier Bilder müssen vorhanden sein;
    # verloren gegangene werden aus der Sicherungskopie erneuert.
    erwartet = [f"status-{aktiv}.png",
                f"einstellungen-sprache-{aktiv}.png",
                f"wiederherstellung-{aktiv}.png",
                f"ueber-{aktiv}.png"]
    for name in erwartet:
        ziel = ZIEL_ORDNER / name
        kopie = KOPIE_ORDNER / name
        if not ziel.exists() or ziel.stat().st_size == 0:
            print(f"  Hinweis: {name} war verloren gegangen –"
                  " aus Sicherungskopie erneuert")
            shutil.copy2(kopie, ziel)
        if not ziel.exists() or ziel.stat().st_size == 0:
            raise RuntimeError(f"Bild fehlt endgültig: {name}")
    print(f"Fertig ({aktiv}) – Bilder liegen in", ZIEL_ORDNER)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
