#!/usr/bin/env python3
"""Erzeugt die Bildschirmfotos fuer docs/abnahme-0.2.7/ – alle im
echten MainWindow der Anwendung (Arbeitsauftrag 0.2.7, Abnahme Punkt 5:
Bildschirmfotos fuer C1 und C2).

Aufruf (aus dem Wurzelverzeichnis des Pakets):

    xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- \
        python3 docs/abnahme-0.2.7/bilder_erzeugen.py [ZIELORDNER]

ZIELORDNER ist der Ablageort der PNG-Dateien (Vorgabe: der Ordner
dieses Skripts). Die Welt (Quelle mit Signal-Flatpak samt
.desktop-Datei, Sicherungsordner) baut das Skript in einem temporaeren
Verzeichnis selbst auf.

Aufbau: Der Hauptprozess startet die Anwendung mit echtem Fenster.
Ein Waechter-Kindprozess (--waechter) wartet auf Markerdateien und
zieht die Fensterbilder mit ffmpeg aus dem X-Server – so bleibt die
GTK-Hauptschleife ungestoert.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WAECHTER_ARG = "--waechter"


def waechter(anzeige: str, marker_dir: Path, ziel: Path) -> None:
    """Kindprozess: wartet auf <name>.ready (Inhalt: „W H"), zieht das
    Fensterbild und quittiert mit <name>.done."""
    while True:
        for ready in sorted(marker_dir.glob("*.ready")):
            try:
                w, h = ready.read_text("utf-8").split()[:2]
                out = ziel / f"{ready.stem}.png"
                subprocess.run(  # noqa: S603 – fester Aufruf
                    ["ffmpeg", "-nostdin", "-hide_banner",
                     "-loglevel", "error", "-f", "x11grab",
                     "-draw_mouse", "0",  # X-Root-Cursor ausblenden
                     "-video_size", f"{w}x{h}", "-i", f"{anzeige}+0,0",
                     "-frames:v", "1", "-y", str(out)],
                    stdin=subprocess.DEVNULL, check=False,
                )
                ready.unlink()
                (marker_dir / f"{ready.stem}.done").write_text("ok", "utf-8")
            except Exception:  # noqa: BLE001 – naechster Versuch
                time.sleep(0.2)
        time.sleep(0.1)


if WAECHTER_ARG in sys.argv:
    i = sys.argv.index(WAECHTER_ARG)
    waechter(sys.argv[i + 1], Path(sys.argv[i + 2]), Path(sys.argv[i + 3]))
    raise SystemExit(0)

# ---------------------------------------------------------------- Haupt
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import GLib, Gtk  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from crosswalk.config import Config  # noqa: E402
from crosswalk.engine import SyncEngine  # noqa: E402
from crosswalk.logger import ring_handler  # noqa: E402
from crosswalk.state import StateDB  # noqa: E402

import logging  # noqa: E402

ZIEL = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).parent
ZIEL.mkdir(parents=True, exist_ok=True)
MARKER = Path(tempfile.mkdtemp(prefix="wh-marker-"))
WELT = Path(tempfile.mkdtemp(prefix="wh-welt-"))


def pump(ms: int = 100) -> None:
    """Hauptschleife kurz laufen lassen; das Cap im inneren while
    verhindert, dass ein sichtbarer Spinner den Frame-Takt flutet."""
    ctx = GLib.MainContext.default()
    ende = time.monotonic() + ms / 1000
    while time.monotonic() < ende:
        n = 0
        while ctx.pending() and n < 100:
            ctx.iteration(False)
            n += 1
        time.sleep(0.005)


def warte_bis(bedingung, ms: int = 15000) -> None:
    ende = time.monotonic() + ms / 1000
    while time.monotonic() < ende:
        pump(60)
        if bedingung():
            return
    raise RuntimeError("Zeitüberschreitung beim Warten auf die Ansicht")


def baue_welt() -> tuple[Path, Path]:
    """Quelle + Sicherungsordner. Die Programm-Datenbank liegt unter
    .var/app/org.signal.Signal (Flatpak) – dazu gibt es die
    .desktop-Datei des Flatpaks im gesicherten Home, damit C2 den
    lesbaren Namen („Signal" statt „org.signal.Signal") zeigen kann."""
    src, dst = WELT / "quelle", WELT / "ziel"
    (src / "Dokumente").mkdir(parents=True)
    (dst / "Dokumente").mkdir(parents=True)
    for seite in (src, dst):
        (seite / "Dokumente" / "brief.odt").write_text("neu", "utf-8")
        (seite / "Dokumente" / "rechnung.odt").write_text("x", "utf-8")
        (seite / ".bashrc").write_text("alias x=1", "utf-8")
        dbdir = seite / ".var" / "app" / "org.signal.Signal" / "sql"
        dbdir.mkdir(parents=True, exist_ok=True)
        (dbdir / "db.sqlite").write_text("db", "utf-8")
        (dbdir / "db.sqlite-wal").write_text("wal", "utf-8")
        (dbdir / "db.sqlite-shm").write_text("shm", "utf-8")
    # C2: Export-Ort der Nutzer-Flatpak-Installation (mit deutscher
    # Uebersetzung, die bevorzugt wird).
    desktop_ordner = (src / ".local" / "share" / "flatpak" / "exports"
                      / "share" / "applications")
    desktop_ordner.mkdir(parents=True)
    (desktop_ordner / "org.signal.Signal.desktop").write_text(
        "[Desktop Entry]\nType=Application\n"
        "Name=Signal Private Messenger\nName[de]=Signal\n"
        "Exec=/usr/bin/flatpak run org.signal.Signal\n", "utf-8")
    return src, dst


src, dst = baue_welt()
config = Config(WELT / "config.json")
config.set("source", str(src))
config.set("target", str(dst))
config.set("version_days", 0)
config.set("presets_enabled", [])
engine = SyncEngine(config, StateDB(WELT / "state.db"),
                    logging.getLogger("bilder"))
engine.run_maintenance()

from crosswalk.gui.app import CrosswalkApp  # noqa: E402

app = CrosswalkApp(engine, ring_handler, start_hidden=False)
if not app.register(None):
    raise SystemExit("Kein Session-Bus – mit dbus-run-session starten")

waechter_proc = subprocess.Popen(  # noqa: S603
    [sys.executable, os.path.abspath(__file__), WAECHTER_ARG,
     os.environ["DISPLAY"], str(MARKER), str(ZIEL)],
    stdin=subprocess.DEVNULL,
)

SEITE = None


def foto(name: str, beschreibung: str) -> None:
    """Marker legen, auf den Wächter warten, Meldung ausgeben."""
    pump(150)
    win = app.window
    (MARKER / f"{name}.ready").write_text(
        f"{win.get_width()} {win.get_height()}", "utf-8")
    ende = time.monotonic() + 20
    while time.monotonic() < ende:
        pump(60)
        if (MARKER / f"{name}.done").exists():
            print(f"Foto: {name}.png – {beschreibung}", flush=True)
            return
    raise RuntimeError(f"Wächter lieferte {name}.png nicht")


def suche(text: str) -> None:
    SEITE.search.set_text(text)


def aktiviere(_app) -> None:
    global SEITE
    # WICHTIG: kein set_default_size() – unter Xvfb bricht es die
    # Auslieferung von GLib.idle_add aus Threads (0.2.6 bestätigt:
    # Zustand bleibt „laden").
    app.do_activate()  # Fenster bauen (idempotent)
    warte_bis(lambda: app.window is not None)
    pump(300)
    # Reiter „Wiederherstellung" zeigen und laden lassen.
    win = app.window
    win.stack.set_visible_child_name("zeitleiste")
    SEITE = win.pages["zeitleiste"]
    SEITE.refresh()
    warte_bis(lambda: SEITE.zustand_stack.get_visible_child_name()
              == "inhalt")
    pump(200)

    # -------------------------------- Szene 1: C2 – lesbarer Name im
    # Hinweis (und Ausgangszustand für C1: rechte Seite gefüllt)
    # C3: Das Suchfeld wartet von sich aus 300 ms (search-delay) – auf
    # Zwischenstände darf nicht gewartet werden.
    suche("db.sqlite")
    warte_bis(lambda: len(SEITE._such_eintraege) == 1)
    SEITE.search_list.select_row(SEITE.search_list.get_row_at_index(0))
    warte_bis(lambda: SEITE.satz_hinweis.get_visible())
    warte_bis(lambda: SEITE._selected_stand()[0])
    pump(200)
    assert "Signal" in SEITE.satz_text.get_label(), (
        "C2: Hinweis nennt nicht den lesbaren Namen")
    foto("01-c2-hinweis-lesbarer-name",
         "Satz-Hinweis nennt „Signal“ statt org.signal.Signal (C2)")

    # -------------------------------- Szene 2: C2 – Dialog nennt Signal
    SEITE._on_restore(None)
    pump(300)
    dialog = next((w for w in Gtk.Window.list_toplevels()
                   if w is not app.window and w.get_visible()), None)
    assert dialog is not None, "Bestätigungsdialog nicht sichtbar"
    pump(200)
    foto("02-c2-dialog-programmname",
         "Wiederherstellungs-Dialog nennt „Signal“")
    dialog.close()  # entspricht „Abbrechen"
    pump(200)

    # -------------------------------- Szene 3: C1 – Wechsel zum Baum
    # setzt die rechte Seite zurück (in 0.2.6 blieb hier db.sqlite
    # samt aktivem Knopf stehen).
    suche("")

    def reset_fertig() -> bool:
        if SEITE.links_stack.get_visible_child_name() != "baum":
            return False
        row = SEITE.version_list.get_row_at_index(0)
        kind = row.get_child() if row else None
        return (SEITE._auswahl is None
                and isinstance(kind, Gtk.Label)
                and "Wähle links" in kind.get_label())

    warte_bis(reset_fertig)
    pump(200)
    assert not SEITE.btn_restore.get_sensitive(), (
        "C1: Knopf darf nach dem Wechsel nicht mehr aktiv sein")
    foto("03-c1-wechsel-zum-baum",
         "Nach dem Wechsel zum Baum zeigt rechts wieder die "
         "Aufforderung (C1)")

    waechter_proc.terminate()
    engine.state_db.close()
    GLib.idle_add(lambda: app.quit())


app.connect("activate", aktiviere)
GLib.timeout_add(120000, lambda: (print("ZEITÜBERSCHREITUNG", flush=True),
                                  waechter_proc.terminate(), app.quit()))
app.run([])
