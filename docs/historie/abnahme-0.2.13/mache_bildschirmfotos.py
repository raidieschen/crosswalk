#!/usr/bin/env python3
"""Erzeugt die Bildschirmfotos der Abnahme 0.2.13 aus dem echten
Fenster und misst die Suchdauer (C10 + C11).

Aufruf aus dem Paketordner (wie die GUI-Tests, mit virtuellem
Bildschirm und Sitzungsbus):

    xvfb-run -a dbus-run-session -- \\
        python3 docs/abnahme-0.2.13/mache_bildschirmfotos.py

Bilder (werden neben dieses Skript geschrieben):

  status-ruhe.png             Statusseite in Ruhe, Knöpfe sichtbar
  status-uebertragung.png     Statusseite während einer Übertragung
                              (langer Weg, fünf Einträge,
                              Programmdaten-Zeile), Knöpfe sichtbar
  suche-laeuft.png            Wiederherstellung: Spinner „Suche läuft …"
  suche-treffer.png           Wiederherstellung: Trefferliste

Danach läuft die Pflichtmessung (Abschnitt 4.4 des Auftrags): Suche
auf einer Testsicherung mit 10.000 Dateien, erstes Mal (inkl. einmaligem
Einlesen des Bestands) und zweites Mal – belegt durch die DEBUG-Zeilen
„Suche …" aus dem Protokoll.

Hinweis zur Fenstergröße: Das Fenster öffnet hier ohne Fensterverwaltung
mit seiner Mindestgröße (rund 1049 px breit, die Standardhöhe 680 px
ist in window.py gesetzt und wird erreicht). Entscheidend für C10 ist
die sichtbare Höhe: Die Knöpfe liegen ohne Scrollen im Bild.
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
from gi.repository import Adw, GLib, Gtk  # noqa: E402

# Paketordner (Elternverzeichnis von docs/) importierbar machen.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from crosswalk.config import Config  # noqa: E402
from crosswalk.engine import EngineState, SyncEngine  # noqa: E402
from crosswalk.state import StateDB  # noqa: E402

ZIEL_ORDNER = Path(__file__).resolve().parent
# Sicherungskopien außerhalb des Arbeitslaufwerks (siehe _foto).
KOPIE_ORDNER = Path(tempfile.mkdtemp(prefix="crosswalk-foto-kopien-"))


def _pump(milliseconds: int = 100) -> None:
    """GTK-Hauptschleife kurz laufen lassen (idle_add abarbeiten)."""
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + milliseconds / 1000
    while time.monotonic() < deadline:
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.005)


def _fenster_geometrie(titel_pattern: str = r"Crosswalk [0-9.]+"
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


def _foto(widget, fenster, ziel: Path,
          titel_pattern: str = r"Crosswalk [0-9.]+") -> None:
    """Fotografiert den Ausschnitt des echten Fensters, den das Widget
    belegt, als PNG (Aufzeichnung des Bildschirms via ffmpeg).

    Der Versatz gehört NICHT in die ffmpeg-Optionen („-y" ist dort das
    Überschreiben-Flag) – darum wird der ganze Bildschirm aufgezeichnet
    und der Ausschnitt per crop-Filter geschnitten."""
    fx, fy, fbreite, fhoehe = _fenster_geometrie(titel_pattern)
    if widget is fenster:
        x, y, breite, hoehe = fx, fy, fbreite, fhoehe
    else:
        punkt = widget.translate_coordinates(fenster, 0, 0)
        if punkt is None:
            raise RuntimeError(f"Widget liegt nicht im Fenster: {ziel.name}")
        ox, oy = punkt
        x, y = fx + int(round(ox)), fy + int(round(oy))
        breite, hoehe = widget.get_width(), widget.get_height()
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
    # Nachweislich geschrieben? Auf diesem Arbeitslaufwerk ging während
    # der Abnahme vereinzelt eine frisch geschriebene Datei wieder
    # verloren – darum jede Aufnahme sofort prüfen, sonst wiederholen,
    # und zusätzlich eine Sicherungskopie außerhalb halten.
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
    """Testsicherung mit 10.000 Dateien (100 Ordner à 100 Dateien) plus
    einigen gezielt suchbaren Dateien – Grundlage für die Fotos UND
    die Pflichtmessung der Suchdauer (Abschnitt 4.4)."""
    src = wurzel / "quelle"
    dst = wurzel / "ziel"
    src.mkdir()
    dst.mkdir()
    for o in range(100):
        ordner = dst / f"archiv/ordner-{o:03d}"
        ordner.mkdir(parents=True)
        for d in range(100):
            (ordner / f"datei-{d:03d}.txt").write_text("x", "utf-8")
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "keepass-notiz.odt").write_text("geheim", "utf-8")
    for name in ("bericht-2023.odt", "bericht-2024.odt",
                 "bericht-2025.odt", "bericht-entwurf.odt"):
        (dst / "Dokumente" / name).write_text("fassung", "utf-8")

    config = Config(wurzel / "config.json")
    config.set("source", str(src))
    config.set("target", str(dst))
    config.set("presets_enabled", [])
    log = logging.getLogger("crosswalk-abnahme-fotos")
    engine = SyncEngine(config, StateDB(wurzel / "state.db"), log)
    return engine


def _warte_auf_treffer(seite, timeout_s: float = 60.0) -> None:
    """Pumpen, bis die laufende Suche ihr Ergebnis zeigt (kein
    Spinner mehr in der ersten Zeile)."""
    ende = time.monotonic() + timeout_s
    while time.monotonic() < ende:
        _pump(100)
        row = seite.search_list.get_first_child()
        if row is not None and not _hat_spinner(row.get_child()):
            return
    raise TimeoutError("Suche blieb über die Wartezeit ohne Ergebnis")


def _hat_spinner(widget) -> bool:
    while widget is not None:
        if isinstance(widget, Gtk.Spinner):
            return True
        kind = widget.get_first_child()
        if kind is not None and _hat_spinner(kind):
            return True
        widget = widget.get_next_sibling()
    return False


def main() -> int:
    Adw.init()
    # Unter Xvfb ohne Fensterverwalter können Stapel-Übergänge den
    # Ereigniskreis dauerhaft blockieren (bekannt aus dem
    # Oberflächentest) – für dieses Skript abschalten.
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    arbeitsordner = Path(tempfile.mkdtemp(prefix="crosswalk-fotos-"))
    engine = _welt(arbeitsordner)

    # DEBUG-Zeilen der Suche (pages.py, Logger „crosswalk.gui")
    # mitschneiden – Grundlage der Messung im Protokoll.
    aufzeichnung: list[str] = []

    class Sammeln(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            aufzeichnung.append(record.getMessage())

    gui_log = logging.getLogger("crosswalk.gui")
    gui_log.setLevel(logging.DEBUG)
    gui_log.addHandler(Sammeln())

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
    seite = fenster.pages["zeitleiste"]

    # -------------------- Messung (C11, Abschnitt 4.4) --------------
    # Vor jedem Baum-Laden: die erste Suche löst das einmalige
    # Einlesen des Bestands aus (10.000 Dateien), die zweite läuft auf
    # dem aufgebauten Bestand.
    print("Messung (10.000 Dateien):")
    seite._suche_starten("keepass")
    _warte_auf_treffer(seite)
    seite._suche_starten("notiz")
    _warte_auf_treffer(seite)
    such_zeilen = [z for z in aufzeichnung if z.startswith("Suche „")]
    for zeile in such_zeilen:
        print("  DEBUG-Protokoll:", zeile)
    if len(such_zeilen) < 2:
        raise RuntimeError("Zwei Such-Messzeilen erwartet")

    # -------------------- Status-Fotos (C10) ------------------------
    print("Status (ganzes Fenster):")
    fenster.show_tab("status")
    status = fenster.pages["status"]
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
    _foto(fenster, fenster, ZIEL_ORDNER / "status-ruhe.png")

    langer_weg = ("Dokumente/" + "Sehr-langer-Ordnername/" * 11
                  + "Abschlussbericht-Endfassung-final.odt")
    aktiv = dict(basis)
    aktiv["state"] = EngineState.SYNCING
    aktiv["current_operation"] = f"Übertrage: {langer_weg}"
    aktiv["throughput"] = {"files_per_min": 84, "mb_per_s": 12.4}
    aktiv["recent_actions"] = [
        (f"12:3{i}:05", "gesichert", f"Dokumente/datei-{i}.odt",
         100_000 + i * 1000)
        for i in range(5)
    ]
    aktiv["preset_next_sync"] = "18:30"
    fenster.update_status(aktiv)
    _pump(400)
    _foto(fenster, fenster, ZIEL_ORDNER / "status-uebertragung.png")

    # -------------------- Wiederherstellung (C11) -------------------
    print("Wiederherstellung (ganzes Fenster):")
    fenster.show_tab("zeitleiste")
    seite.refresh()
    for _ in range(100):
        _pump(100)
        if seite.zustand_stack.get_visible_child_name() in (
                "inhalt", "leer"):
            break

    # Spinner-Foto: Suche künstlich verlangsamt (Attrappe), damit der
    # Ladezustand auf dem Bild sichtbar wird. Ausgelöst wird sie über
    # das echte Suchfeld (Tipp-Pause 300 ms), damit das Foto den
    # echten Weg zeigt.
    original = engine.wiederherstellung_suche

    def langsam(begriff, grenze=200):
        time.sleep(4)
        return original(begriff, grenze)

    engine.wiederherstellung_suche = langsam
    seite.search.set_text("bericht")
    _pump(700)
    _foto(fenster, fenster, ZIEL_ORDNER / "suche-laeuft.png")
    _warte_auf_treffer(seite)

    # Treffer-Foto: echte Suche, echte Treffer (Suchbegriff steht noch
    # im Feld).
    engine.wiederherstellung_suche = original
    seite._suche_starten("bericht")
    _warte_auf_treffer(seite)
    _pump(200)
    _foto(fenster, fenster, ZIEL_ORDNER / "suche-treffer.png")

    engine.state_db.close()
    # Abschlusskontrolle: alle vier Bilder müssen vorhanden sein;
    # verloren gegangene werden aus der Sicherungskopie erneuert.
    erwartet = ["status-ruhe.png", "status-uebertragung.png",
                "suche-laeuft.png", "suche-treffer.png"]
    for name in erwartet:
        ziel = ZIEL_ORDNER / name
        kopie = KOPIE_ORDNER / name
        if not ziel.exists() or ziel.stat().st_size == 0:
            print(f"  Hinweis: {name} war verloren gegangen –"
                  " aus Sicherungskopie erneuert")
            shutil.copy2(kopie, ziel)
        if not ziel.exists() or ziel.stat().st_size == 0:
            raise RuntimeError(f"Bild fehlt endgültig: {name}")
    print("Fertig – Bilder liegen in", ZIEL_ORDNER)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
