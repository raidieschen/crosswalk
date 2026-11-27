#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Erzeugt die Bildschirmfotos der Abnahme 0.3.3 aus dem echten
Fenster – das Über-Fenster auf einer Seite in allen vier Sprachen
(Pflichtfotos, Auftrag 0.3.3 Abschnitt 6).

Aufruf aus dem Paketordner (wie die GUI-Tests, mit virtuellem
Bildschirm und Sitzungsbus), ein Durchlauf je Sprache:

    xvfb-run -a dbus-run-session -- \\
        python3 docs/abnahme-0.3.3/mache_bildschirmfotos.py de

Bild je Durchlauf: ueber-<sprache>.png – das komplette Über-Fenster
(480 px breit; der Inhalt passt bei dieser Höhe ohne Scrollen auf
das Bild, sonst legt der Lauf zwei Teilbilder oben/unten an).

Die Texte kommen aus dem echten Codepfad (ueber.py via window.py);
lediglich die Fensterhöhe wird für die Aufnahme angehoben.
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
from crosswalk.engine import SyncEngine  # noqa: E402
from crosswalk.state import StateDB  # noqa: E402

ZIEL_ORDNER = Path(__file__).resolve().parent
KOPIE_ORDNER = Path(tempfile.mkdtemp(prefix="crosswalk-foto-kopien-"))

HAUPTFENSTER = r"Crosswalk [0-9.]+"
FOTO_BREITE = 480
FOTO_HOEHE = 980


def _pump(milliseconds: int = 100) -> None:
    """GTK-Hauptschleife kurz laufen lassen (idle_add abarbeiten)."""
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + milliseconds / 1000
    while time.monotonic() < deadline:
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.005)


def _dialog_geometrie() -> tuple[int, int, int, int] | None:
    """Oberstes Fenster, das nicht das Hauptfenster ist (Dialoge
    tragen unter Xvfb oft keinen eigenen Titel)."""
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
            continue
        if breite >= 250 and hoehe >= 200:
            kandidaten.append((x, y, breite, hoehe, titel))
    if not kandidaten:
        return None
    x, y, breite, hoehe, _titel = kandidaten[-1]
    return x, y, breite, hoehe


def _bildschirm_foto(ziel: Path, x: int, y: int,
                     breite: int, hoehe: int) -> None:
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


def _zeiger_aus_dem_bild() -> None:
    import ctypes
    display = os.environ.get("DISPLAY", ":0")
    x11 = ctypes.CDLL("libX11.so.6")
    x11.XOpenDisplay.restype = ctypes.c_void_p
    dpy = x11.XOpenDisplay(display.encode())
    if not dpy:
        return
    x11.XWarpPointer.argtypes = [ctypes.c_void_p] * 3 + [ctypes.c_int] * 6
    x11.XWarpPointer(dpy, 0, 0, 0, 0, 0, 0, 1279, 1023)
    x11.XFlush(ctypes.c_void_p(dpy))
    x11.XCloseDisplay(ctypes.c_void_p(dpy))


def _welt(wurzel: Path) -> SyncEngine:
    src = wurzel / "quelle"
    dst = wurzel / "ziel"
    src.mkdir(parents=True)
    dst.mkdir(parents=True)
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
    code = sys.argv[1] if len(sys.argv) > 1 else "de"
    aktiv = i18n.aktivieren(code)
    print(f"Sprache aktiv: {aktiv}")

    Adw.init()
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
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

    print(f"Über-Fenster ({aktiv}):")
    fenster.show_about()
    _pump(600)
    ueber = None
    for w in Gtk.Window.get_toplevels():
        if isinstance(w, Adw.Window) and w is not fenster:
            ueber = w
    if ueber is None:
        raise RuntimeError("Über-Fenster nicht gefunden")
    ueber.set_default_size(FOTO_BREITE, FOTO_HOEHE)
    _pump(500)
    _zeiger_aus_dem_bild()
    lage = _dialog_geometrie()
    if lage is None:
        raise RuntimeError("Über-Fenster nicht im Bildschirm gefunden")
    name = f"ueber-{aktiv}.png"
    _bildschirm_foto(ZIEL_ORDNER / name, *lage)
    ueber.destroy()
    _pump(200)

    engine.state_db.close()
    ziel = ZIEL_ORDNER / name
    kopie = KOPIE_ORDNER / name
    if (not ziel.exists() or ziel.stat().st_size == 0) and kopie.exists():
        print(f"  Hinweis: {name} war verloren gegangen –"
              " aus Sicherungskopie erneuert")
        shutil.copy2(kopie, ziel)
    if not ziel.exists() or ziel.stat().st_size == 0:
        raise RuntimeError(f"Bild fehlt endgültig: {name}")
    print(f"Fertig ({aktiv}) – Bild liegt in", ZIEL_ORDNER)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
