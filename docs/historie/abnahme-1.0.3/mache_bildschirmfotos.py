#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Erzeugt die Bildschirmfotos der Abnahme 1.0.3: Reiter „Protokoll"
nach einem kurzen echten Lauf (Erstsicherung, ein verworfener
Löschauftrag, eine Löschung in den Papierkorb, Pflegelauf) – je ein
Durchlauf pro Sprache. Neben dem Foto landen die echten
Protokollzeilen als Textdatei im Ordner (Praxisnachweis §6).

Aufruf aus dem Paketordner (wie die GUI-Tests, mit virtuellem
Bildschirm und Sitzungsbus), einmal je Sprache:

    xvfb-run -a dbus-run-session -- \\
        python3 docs/abnahme-1.0.3/mache_bildschirmfotos.py en

Bilder und Texte je Durchlauf (<sprache> = en/fr/de):

  protokoll-<sprache>.png   Reiter „Protokoll" nach dem echten Lauf
  protokoll-<sprache>.txt   die echten Protokollzeilen dieses Laufs

Hinweis zur Fenstergröße: Wie bei den früheren Abnahmen öffnet das
Fenster unter Xvfb ohne Fensterverwaltung mit 980×680.
"""
from __future__ import annotations

import logging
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
from crosswalk.logger import _DATEFMT, _FORMAT, ring_handler  # noqa: E402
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


def _warte_bis_ruhe(e, frist: float = 120) -> None:
    """Wartet, bis die Engine im Leerlauf ist (wie die Abnahmetests)."""
    ende = time.time() + frist
    while time.time() < ende:
        s = e.snapshot()
        if s["state"] == EngineState.IDLE and s["pending"] == 0:
            return
        time.sleep(0.3)
    raise RuntimeError(f"Engine nicht zur Ruhe gekommen: {e.snapshot()}")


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
    import os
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
    import os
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


def _kurzer_lauf(wurzel: Path) -> SyncEngine:
    """Echter kurzer Lauf wie im Abnahmetest der Protokollsprache:
    Erstsicherung von fünf Dateien, ein verworfener Löschauftrag,
    eine Löschung in den Papierkorb, danach ein Pflegelauf."""
    home, ziel = wurzel / "home", wurzel / "ziel"
    (home / "Dokumente").mkdir(parents=True)
    ziel.mkdir()
    for i in range(5):
        (home / "Dokumente" / f"brief{i}.odt").write_text(f"Brief {i}")
    cfg = Config(path=wurzel / "cfg.json")
    cfg.update({"source": str(home), "target": str(ziel),
                "selection_mode": "home_smart", "excluded_toplevel": [],
                "presets_enabled": [], "expected_mount": "",
                "settle_seconds": 0.5, "poll_seconds": 0.5,
                "delete_mode": "trash", "version_days": 14,
                "trash_days": 30})
    db = StateDB(wurzel / "state.db")
    log = logging.getLogger("crosswalk-fotos-103")
    log.setLevel(logging.DEBUG)
    ring_handler.setFormatter(logging.Formatter(_FORMAT, datefmt=_DATEFMT))
    log.addHandler(ring_handler)
    e = SyncEngine(cfg, db, log)
    e.start()
    try:
        _warte_bis_ruhe(e)
        db.enqueue("Dokumente/brief0.odt", "delete")      # verworfen
        (home / "Dokumente" / "brief1.odt").unlink()       # Papierkorb
        time.sleep(1.5)
        _warte_bis_ruhe(e)
    finally:
        e.stop()
    e.run_maintenance()
    return e


def main() -> int:
    code = sys.argv[1] if len(sys.argv) > 1 else "en"
    aktiv = i18n.aktivieren(code)
    print(f"Sprache aktiv: {aktiv}")

    Adw.init()
    # Unter Xvfb ohne Fensterverwalter können Stapel-Übergänge den
    # Ereigniskreis dauerhaft blockieren (bekannt aus dem
    # Oberflächentest) – für dieses Skript abschalten.
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    # Dem Symbolthema den Paketbestand bekannt geben (install.sh richtet
    # das Symbol auf dem Zielsystem ein).
    wurzel = Path(__file__).resolve().parents[2]
    Gtk.IconTheme.get_for_display(
        Gdk.Display.get_default()).add_search_path(str(wurzel / "icons"))
    arbeitsordner = Path(tempfile.mkdtemp(prefix="crosswalk-fotos-"))
    engine = _kurzer_lauf(arbeitsordner)

    from crosswalk.gui.app import CrosswalkApp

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

    # -------------------- Reiter „Protokoll" -----------------------
    print(f"Protokoll nach echtem Lauf ({aktiv}, ganzes Fenster):")
    fenster.show_tab("log")
    seite = fenster.pages["log"]
    seite.redraw()
    _pump(500)
    _foto(fenster, fenster, ZIEL_ORDNER / f"protokoll-{aktiv}.png")

    # Textnachweis: die echten Zeilen dieses Laufs (Praxisnachweis §6).
    zeilen = ring_handler.lines()
    (ZIEL_ORDNER / f"protokoll-{aktiv}.txt").write_text(
        "\n".join(zeilen) + "\n", "utf-8")
    print(f"  {len(zeilen)} echte Protokollzeilen gesichert")

    engine.state_db.close()
    # Abschlusskontrolle: Foto und Text müssen vorhanden sein; ein
    # verloren gegangenes Foto wird aus der Sicherungskopie erneuert.
    for name in (f"protokoll-{aktiv}.png", f"protokoll-{aktiv}.txt"):
        ziel = ZIEL_ORDNER / name
        kopie = KOPIE_ORDNER / name
        if (not ziel.exists() or ziel.stat().st_size == 0) and kopie.exists():
            print(f"  Hinweis: {name} war verloren gegangen –"
                  " aus Sicherungskopie erneuert")
            shutil.copy2(kopie, ziel)
        if not ziel.exists() or ziel.stat().st_size == 0:
            raise RuntimeError(f"Nachweis fehlt endgültig: {name}")
    print(f"Fertig ({aktiv}) – Nachweise liegen in", ZIEL_ORDNER)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
