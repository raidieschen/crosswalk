#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Erzeugt die Bildschirmfotos der Abnahme 0.3.1 aus dem echten
Fenster – Pflichtfotos zu P1/P2/P3 (Befunde aus der 0.3.0-Prüfung).

Aufruf aus dem Paketordner (wie die GUI-Tests, mit virtuellem
Bildschirm und Sitzungsbus), ein Durchlauf je Sprache:

    xvfb-run -a dbus-run-session -- \\
        python3 docs/abnahme-0.3.1/mache_bildschirmfotos.py de

Bilder je Durchlauf:

  de: ueber-de.png                Fenster „Über Crosswalk", Hauptseite
                                  (fehlte in der 0.3.0-Ablage)
  en: ueberwachung-en.png         Dialog „Warum ist die Überwachung
                                  eingeschränkt?" (P2, englisch)
  fr: datenbank-hinweis-fr.png    Wiederherstellung: Datenbank-Hinweis
                                  von „Thunderbird" (P2, französisch)
      gesichert-werden-fr.png     Statuszeile „Sont sauvegardés : 1
                                  dossier et 1 bloc …" (P3, Einzahl)

Die Dialogtexte kommen aus dem echten Codepfad (anzeige.py via
pages.py); lediglich der Zustand der Testwelt (Überwachung
„ausgefallen", Auswahl 1 Ordner + 1 Baustein, Thunderbird-Datei mit
Begleitdatei) wird wie in früheren Abnahmen präpariert.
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
    """Testwelt: Thunderbird-Datenbank mit Begleitdatei (-wal → Satz)
    in einem Flatpak-Layout, damit der Hinweis den lesbaren
    Programmnamen „Thunderbird" aus der .desktop-Datei bekommt."""
    from datetime import datetime

    src = wurzel / "quelle"
    dst = wurzel / "ziel"
    rel = (".var/app/org.mozilla.thunderbird/.thunderbird/"
           "abcd1234.default-release/places.sqlite")
    for seite in (src, dst):
        ziel = seite / rel
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text("datenbank-neu", "utf-8")
        (ziel.parent / (ziel.name + "-wal")).write_text("wal", "utf-8")
    vb = datetime(2026, 11, 24, 14, 0)
    for endung, inhalt in (("", "datenbank-alt"), ("-wal", "wal-alt")):
        stand = dst / ".crosswalk" / "versionen" / (
            f"{rel}{endung}.v{vb:%Y%m%d-%H%M%S}")
        stand.parent.mkdir(parents=True, exist_ok=True)
        stand.write_text(inhalt, "utf-8")
    # Lesbarer Programmname (C2) aus der .desktop-Datei des Flatpaks.
    desk = (src / ".local/share/flatpak/exports/share/applications"
            / "org.mozilla.thunderbird.desktop")
    desk.parent.mkdir(parents=True, exist_ok=True)
    desk.write_text("[Desktop Entry]\nName=Thunderbird\n", "utf-8")

    config = Config(wurzel / "config.json")
    config.set("source", str(src))
    config.set("target", str(dst))
    config.set("version_days", 0)
    config.set("presets_enabled", [])
    log = logging.getLogger("crosswalk-abnahme-fotos")
    engine = SyncEngine(config, StateDB(wurzel / "state.db"), log)
    engine.run_maintenance()
    return engine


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

    if aktiv == "en":
        # ---------------- P2: Überwachungs-Dialog (EN) --------------
        print("Überwachungs-Dialog (EN, Zustand „ausgefallen“):")
        fenster.show_tab("status")
        seite = fenster.pages["status"]
        echtes_snapshot = engine.snapshot

        def snapshot_ausgefallen():
            snap = echtes_snapshot()
            snap["watch_status"] = "ausgefallen"
            return snap

        engine.snapshot = snapshot_ausgefallen
        basis = snapshot_ausgefallen()
        basis["state"] = EngineState.IDLE
        basis["current_operation"] = ""
        fenster.update_status(basis)
        _pump(400)
        seite._on_watch_more(None)
        _pump(600)
        lage = _dialog_geometrie()
        if lage is None:
            raise RuntimeError(
                "Überwachungs-Dialog nicht im Bildschirm gefunden")
        _bildschirm_foto(ZIEL_ORDNER / "ueberwachung-en.png", *lage)
        gemacht.append("ueberwachung-en.png")
        engine.snapshot = echtes_snapshot

    if aktiv == "fr":
        # ---------------- P3: Einzahl in der Statuszeile (FR) -------
        print("Statusseite (FR, „Sont sauvegardés : 1 dossier et 1 "
              "bloc …“):")
        fenster.show_tab("status")
        basis = engine.snapshot()
        basis["state"] = EngineState.IDLE
        basis["watch_status"] = "ok"
        basis["current_operation"] = ""
        basis["selection_mode"] = "home_smart"
        basis["selection_summary"] = (1, 1)
        fenster.update_status(basis)
        _pump(400)
        fx, fy, fb, fh = _fenster_geometrie()
        _bildschirm_foto(ZIEL_ORDNER / "gesichert-werden-fr.png",
                         fx, fy, fb, fh)
        gemacht.append("gesichert-werden-fr.png")

        # ---------------- P2: Datenbank-Hinweis (FR) ----------------
        print("Wiederherstellung (FR, Datenbank-Hinweis „Thunderbird“):")
        for fenster_alt in Gtk.Window.get_toplevels():
            if isinstance(fenster_alt, Adw.AboutWindow):
                fenster_alt.destroy()
        fenster.show_tab("zeitleiste")
        seite = fenster.pages["zeitleiste"]
        seite.refresh()
        for _ in range(100):
            _pump(100)
            if seite.zustand_stack.get_visible_child_name() in (
                    "inhalt", "leer"):
                break
        def aufklappen(z):
            seite._on_umschalten(None, z)
            for _ in range(50):
                _pump(100)
                if z.kinder:
                    break

        knoten = next(z for z in seite._wurzeln
                      if z.eintrag.typ == "programmdaten")
        aufklappen(knoten)
        for name in (".var", "app", "org.mozilla.thunderbird",
                     ".thunderbird", "abcd1234.default-release"):
            knoten = next(z for z in knoten.kinder
                          if z.eintrag is not None
                          and z.eintrag.name == name)
            aufklappen(knoten)
        datei = next(z for z in knoten.kinder
                     if z.eintrag is not None
                     and z.eintrag.name == "places.sqlite")
        seite._zeige_auswahl(datei.eintrag)
        _pump(400)
        fx, fy, fb, fh = _fenster_geometrie()
        _bildschirm_foto(ZIEL_ORDNER / "datenbank-hinweis-fr.png",
                         fx, fy, fb, fh)
        gemacht.append("datenbank-hinweis-fr.png")

    if aktiv == "de":
        # ---------------- Über-Fenster, Hauptseite (DE) -------------
        print("Über Crosswalk (DE, Hauptseite – fehlte in 0.3.0):")
        fenster.show_about()
        _pump(500)
        about = _finde_ueber_fenster()
        if about is None:
            raise RuntimeError("Über-Fenster nicht gefunden")
        _pump(300)
        lage = _dialog_geometrie()
        if lage is None:
            raise RuntimeError("Über-Fenster nicht im Bildschirm gefunden")
        _bildschirm_foto(ZIEL_ORDNER / "ueber-de.png", *lage)
        gemacht.append("ueber-de.png")
        about.destroy()
        _pump(200)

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
