#!/usr/bin/env python3
"""Erzeugt die Bildschirmfotos der Abnahme 0.2.11 aus dem echten Fenster.

Aufruf aus dem Paketordner (wie die GUI-Tests, mit virtuellem
Bildschirm und Sitzungsbus):

    xvfb-run -a dbus-run-session -- \\
        python3 docs/abnahme-0.2.11/mache_bildschirmfotos.py

Bilder (werden neben dieses Skript geschrieben):

  status-a-ruhe.png                  „Gerade eben" im Ruhezustand ohne
                                     Einträge
  status-b-kurzer-pfad.png           laufende Übertragung, kurzer Weg
  status-c-langer-pfad.png           laufende Übertragung, 300-Zeichen-
                                     Weg (in der Mitte gekürzt)
  status-d-voll.png                  acht Einträge + Programmdaten-Zeile
  status-e-langer-pfad-schmal.png    wie c, aber in einem eigenen
                                     schmalen Fenster (halbe Breite –
                                     das Hauptfenster lässt sich unter
                                     seine Mindestbreite nicht
                                     verkleinern)
  wiederherstellung-geloescht.png    gelöschte Datei: „Letzter Stand vor
                                     dem Löschen" ist vorgewählt (C5)
  wiederherstellung-vorhanden.png    vorhandene Datei: unverändert der
                                     neueste ältere Stand vorgewählt

Die fünf Status-Bilder zeigen exakt denselben Ausschnitt (nur die
Karte „Gerade eben") – die Höhe der Karte ist in allen Zuständen
gleich (C6). Die Wiederherstellungs-Bilder zeigen das ganze Fenster.
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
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

    Achtung: Der Versatz gehört NICHT in die ffmpeg-Optionen
    (``-y`` ist dort das Überschreiben-Flag, ein „+x,y“-Suffix am
    Display-Namen wird vom xcbgrab-Backend ignoriert) – darum wird der
    ganze Bildschirm aufgezeichnet und der Ausschnitt per crop-Filter
    geschnitten."""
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
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-f", "x11grab", "-video_size", f"{sb}x{sh}", "-i", display,
         "-draw_mouse", "0", "-frames:v", "1",
         "-vf", f"crop={breite}:{hoehe}:{x}:{y}", str(ziel)],
        check=True)
    print(f"  {ziel.name}: {breite}×{hoehe} bei +{x}+{y}")


def _zeiger_aus_dem_bild() -> None:
    """Mauszeiger in die untere rechte Bildschirmecke schieben.

    Der virtuelle Bildschirm zeichnet den Zeiger fest ins Bild
    (Software-Cursor, ffmpeg-Option „draw_mouse" wirkungslos); die
    Ecke (1279, 1023) liegt außerhalb aller fotografierten
    Ausschnitte."""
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


def _welt_und_engine(wurzel: Path) -> SyncEngine:
    """Kleine Sicherungswelt: eine vorhandene Datei mit älterem Stand,
    eine gelöschte Datei mit zwei Ständen und Papierkorb-Eintrag
    (Papierkorb 15:04 = letzter Inhalt vor dem Löschen, Stände
    15:02/15:01 davor – der Praxistest-Fall aus Befund C5)."""
    src = wurzel / "quelle"
    dst = wurzel / "ziel"
    (src / "Dokumente").mkdir(parents=True)
    (dst / "Dokumente").mkdir(parents=True)
    for seite in (src, dst):
        (seite / "Dokumente" / "brief.odt").write_text("neu", "utf-8")
    staende = [
        ("versionen", "brief.odt", "v", datetime(2026, 11, 24, 14, 0),
         "alt"),
        ("versionen", "weg.odt", "v", datetime(2026, 11, 24, 15, 1),
         "fassung-1"),
        ("versionen", "weg.odt", "v", datetime(2026, 11, 24, 15, 2),
         "fassung-2"),
        ("papierkorb", "weg.odt", "d", datetime(2026, 11, 24, 15, 4),
         "fassung-3-letzte"),
    ]
    for art_ordner, name, zeichen, zeitpunkt, inhalt in staende:
        ablage = dst / ".crosswalk" / art_ordner / (
            f"Dokumente/{name}.{zeichen}{zeitpunkt:%Y%m%d-%H%M%S}")
        ablage.parent.mkdir(parents=True, exist_ok=True)
        ablage.write_text(inhalt, "utf-8")

    config = Config(wurzel / "config.json")
    config.set("source", str(src))
    config.set("target", str(dst))
    config.set("version_days", 0)
    config.set("presets_enabled", [])
    log = logging.getLogger("crosswalk-abnahme-fotos")
    engine = SyncEngine(config, StateDB(wurzel / "state.db"), log)
    engine.run_maintenance()
    return engine


def main() -> int:
    Adw.init()
    arbeitsordner = Path(tempfile.mkdtemp(prefix="crosswalk-fotos-"))
    engine = _welt_und_engine(arbeitsordner)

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
    fenster.show_tab("status")
    status = fenster.pages["status"]

    basis = engine.snapshot()
    basis["state"] = EngineState.IDLE
    basis["watch_status"] = "ok"
    basis["current_operation"] = ""
    basis["recent_actions"] = []
    basis["preset_next_sync"] = ""

    langer_weg = ("Dokumente/" + "Sehr-langer-Ordnername/" * 11
                  + "Abschlussbericht-Endfassung-final.odt")
    assert len(langer_weg) >= 300

    aktionen8 = [
        (f"12:3{i}:05", "gesichert", f"Dokumente/datei-{i}.odt",
         100_000 + i * 1000)
        for i in range(8)
    ]
    aktionen8[0] = ("12:39:05", "gesichert", langer_weg, 2_200_000)

    def snap_fuer(**extra):
        snap = dict(basis)
        snap.update(extra)
        return snap

    zustaende = [
        ("status-a-ruhe.png", snap_fuer()),
        ("status-b-kurzer-pfad.png", snap_fuer(
            state=EngineState.SYNCING,
            current_operation="Übertrage: Dokumente/Notiz.odt",
            throughput={"files_per_min": 84, "mb_per_s": 12.4})),
        ("status-c-langer-pfad.png", snap_fuer(
            state=EngineState.SYNCING,
            current_operation=f"Übertrage: {langer_weg}",
            throughput={"files_per_min": 84, "mb_per_s": 12.4})),
        ("status-d-voll.png", snap_fuer(
            recent_actions=aktionen8, preset_next_sync="18:30")),
    ]

    print("Status („Gerade eben“, gleicher Ausschnitt):")
    for dateiname, snap in zustaende:
        fenster.update_status(snap)
        _pump(300)
        _foto(status.activity_card, fenster, ZIEL_ORDNER / dateiname)

    # Zustand e: wie c, aber in einem schmalen Fenster – die Zeilen
    # kürzen stärker, die Höhe der Karte bleibt. Das Hauptfenster lässt
    # sich nicht verkleinern (die gesamte Ansicht hat eine Mindestbreite
    # von rund 1040 px, die auch das Verkleinern nach dem Öffnen
    # verhindert); darum bekommt Zustand e ein eigenes schmales Fenster
    # mit einer frischen, echten StatusPage desselben Laufs. Die Seite
    # hat selbst eine Mindestbreite (~590 px, Knopfleiste) – das Fenster
    # wird also so schmal wie möglich, gut die halbe Breite des
    # Hauptfensters.
    from crosswalk.gui.pages import StatusPage

    schmal = Gtk.ApplicationWindow(application=app,
                                   title="Crosswalk-Schmal")
    status_schmal = StatusPage(engine, schmal)
    schmal.set_child(status_schmal.widget)
    schmal.set_default_size(490, 680)
    schmal.present()
    _pump(600)
    status_schmal.update_status(zustaende[2][1])
    _pump(300)
    _foto(status_schmal.activity_card, schmal,
          ZIEL_ORDNER / "status-e-langer-pfad-schmal.png",
          titel_pattern=r"Crosswalk-Schmal")
    schmal.destroy()
    _pump(300)

    # ------------------------------------------------ Wiederherstellung
    print("Wiederherstellung (ganzes Fenster):")
    seite = fenster.pages["zeitleiste"]
    fenster.show_tab("zeitleiste")
    seite.refresh()
    _pump(800)
    dok = next(z for z in seite._wurzeln if z.eintrag.name == "Dokumente")
    seite._on_umschalten(None, dok)
    _pump(500)

    weg = next(z for z in dok.kinder if z.eintrag.name == "weg.odt")
    seite._zeige_auswahl(weg.eintrag)
    _pump(500)
    _foto(fenster, fenster, ZIEL_ORDNER / "wiederherstellung-geloescht.png")

    brief = next(z for z in dok.kinder if z.eintrag.name == "brief.odt")
    seite._zeige_auswahl(brief.eintrag)
    _pump(500)
    _foto(fenster, fenster, ZIEL_ORDNER / "wiederherstellung-vorhanden.png")

    engine.state_db.close()
    print("Fertig – Bilder liegen in", ZIEL_ORDNER)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
