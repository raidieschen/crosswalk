#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Erzeugt die Bildschirmfotos der Abnahme 0.3.2 aus dem echten
Fenster – Pflichtfotos zu „sichern", Sprachformat der Zahlen und
KI-Hinweis (Auftrag 0.3.2, Abschnitt 6).

Aufruf aus dem Paketordner (wie die GUI-Tests, mit virtuellem
Bildschirm und Sitzungsbus), ein Durchlauf je Sprache:

    xvfb-run -a dbus-run-session -- \\
        python3 docs/abnahme-0.3.2/mache_bildschirmfotos.py de

Bilder je Durchlauf:

  de: status-uebertragung-de.png  Status während einer Übertragung:
                                  Knopf „Jetzt sichern", Zustand
                                  „Sicherung läuft", „9.253 von 12.345
                                  Dateien", „4,6 von 8,9 GB", Größen in
                                  „Gerade eben" („957,1 MB")
      ueber-details-de.png        „Über Crosswalk", Unterseite
                                  „Details" (KI-Hinweis ohne Zusatz)
  en: status-uebertragung-en.png  Dasselbe auf Englisch: „Back up now",
                                  „Backup in progress", „9,253 of
                                  12,345 files", „4.6 of 8.9 GB",
                                  „957.1 MB"
  fr: auswahl-fr.png              Reiter „Sélection": Größen der
                                  Ordner mit Komma („1,2 MB",
                                  „146,2 KB")

Die Texte kommen aus dem echten Codepfad (pages.py via anzeige.py);
lediglich der Übertragungsstand (Snapshot) und die Ordnergrößen der
Testwelt werden wie in früheren Abnahmen präpariert.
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
    """Testwelt: Quelle mit zwei Ordnern exakt bemessener Größe
    (1_234_567 bzw. 146_200 Byte → „1,2 MB" und „146,2 KB"), damit
    der Reiter Auswahl Größen mit Dezimalkomma zeigt."""
    src = wurzel / "quelle"
    dst = wurzel / "ziel"
    for ordner, bytes_gesamt in (("Dokumente", 1_234_567),
                                 ("Bilder", 146_200)):
        ziel = src / ordner / "datei.bin"
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_bytes(b"\0" * bytes_gesamt)
    dst.mkdir(parents=True, exist_ok=True)

    config = Config(wurzel / "config.json")
    config.set("source", str(src))
    config.set("target", str(dst))
    config.set("version_days", 0)
    config.set("presets_enabled", [])
    log = logging.getLogger("crosswalk-abnahme-fotos")
    engine = SyncEngine(config, StateDB(wurzel / "state.db"), log)
    engine.run_maintenance()
    return engine


def _snapshot_uebertragung(engine: SyncEngine) -> dict:
    """Präparierter Stand mitten in der Übertragung (wie 0.3.1: nur
    der Zustand ist gestellt, die Anzeige ist der echte Codepfad)."""
    basis = engine.snapshot()
    basis.update({
        "state": EngineState.SYNCING,
        "watch_status": "ok",
        "problemdateien": [],
        "new_folder_notice": None,
        "fortschritt": {
            "phase": "abgleich",
            "bytes_erledigt": 4_560_000_000,
            "bytes_gesamt": 8_900_000_000,
            "dateien_erledigt": 9253,
            "dateien_gesamt": 12345,
        },
        "throughput": {"mb_per_s": 12.43, "files_per_min": 137},
        "current_operation": "Übertrage: Berichte/Quartal 2026.xlsx",
        "recent_actions": [
            ("14:03:22", "gesichert", "Berichte/Quartal 2026.xlsx",
             957_100_000),
            ("14:03:19", "gesichert", "Notizen/Einkauf.md", 146_200),
            ("14:02:58", "gesichert", "Bilder/Urlaub/Strand.jpg",
             1_234_567),
        ],
        "pending": 2092,
        "synced_total": 9253,
        "last_sync": "2026-11-26T14:03:22",
        "last_error": "",
    })
    return basis


def _finde_ueber_fenster() -> Adw.AboutWindow | None:
    gefunden = None
    for fenster in Gtk.Window.get_toplevels():
        if isinstance(fenster, Adw.AboutWindow):
            gefunden = fenster
    return gefunden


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

    gemacht = []

    if aktiv in ("de", "en"):
        # ---------- Status während der Übertragung (DE + EN) --------
        print(f"Status während Übertragung ({aktiv}):")
        fenster.show_tab("status")
        fenster.update_status(_snapshot_uebertragung(engine))
        _pump(500)
        fx, fy, fb, fh = _fenster_geometrie()
        name = f"status-uebertragung-{aktiv}.png"
        _bildschirm_foto(ZIEL_ORDNER / name, fx, fy, fb, fh)
        gemacht.append(name)

    if aktiv == "de":
        # ---------- Über-Fenster, Unterseite „Details" (DE) ---------
        print("Über Crosswalk (DE, Unterseite „Details“):")
        fenster.show_about()
        _pump(500)
        about = _finde_ueber_fenster()
        if about is None:
            raise RuntimeError("Über-Fenster nicht gefunden")
        about.activate_action("about.subpage",
                              GLib.Variant("s", "details"))
        _pump(500)
        lage = _dialog_geometrie()
        if lage is None:
            raise RuntimeError("Über-Fenster nicht im Bildschirm gefunden")
        _bildschirm_foto(ZIEL_ORDNER / "ueber-details-de.png", *lage)
        gemacht.append("ueber-details-de.png")
        about.destroy()
        _pump(200)

    if aktiv == "fr":
        # ---------- Auswahl: Ordnergrößen mit Komma (FR) ------------
        print("Auswahl (FR, Größen mit Komma):")
        fenster.show_tab("auswahl")
        # Größen werden asynchron nachgeladen – warten, bis die erste
        # Zeile einen Untertitel trägt.
        seite = fenster.pages["auswahl"]
        for _ in range(50):
            _pump(100)
            zeilen = getattr(seite, "_rows_ordner", []) or []
            if zeilen and any(r.get_subtitle() for r in zeilen):
                break
        _pump(300)
        fx, fy, fb, fh = _fenster_geometrie()
        _bildschirm_foto(ZIEL_ORDNER / "auswahl-fr.png", fx, fy, fb, fh)
        gemacht.append("auswahl-fr.png")

    engine.state_db.close()
    # Abschlusskontrolle mit Sicherungskopien (erprobtes Vorgehen).
    for name in gemacht:
        ziel = ZIEL_ORDNER / name
        kopie = KOPIE_ORDNER / name
        if (not ziel.exists() or ziel.stat().st_size == 0) \
                and kopie.exists():
            print(f"  Hinweis: {name} war verloren gegangen –"
                  " aus Sicherungskopie erneuert")
            shutil.copy2(kopie, ziel)
        if not ziel.exists() or ziel.stat().st_size == 0:
            raise RuntimeError(f"Bild fehlt endgültig: {name}")
    print(f"Fertig ({aktiv}) – Bilder liegen in", ZIEL_ORDNER)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
