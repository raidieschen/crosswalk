#!/usr/bin/env python3
"""Erzeugt die Bildschirmfotos fuer docs/abnahme-0.2.6/ – alle im
echten MainWindow der Anwendung (Arbeitsauftrag 0.2.6, Abschnitt 3b).

Aufruf (aus dem Wurzelverzeichnis des Pakets):

    xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- \
        python3 docs/abnahme-0.2.6/bilder_erzeugen.py [ZIELORDNER]

ZIELORDNER ist der Ablageort der PNG-Dateien (Vorgabe: der Ordner
dieses Skripts). Die Welt (Quelle, Sicherungsordner, Staende) baut das
Skript in einem temporaeren Verzeichnis selbst auf.

Aufbau: Der Hauptprozess startet die Anwendung mit echtem Fenster.
Ein Wächter-Kindprozess (--waechter) wartet auf Markerdateien und
zieht die Fensterbilder mit ffmpeg aus dem X-Server – so bleibt die
GTK-Hauptschleife ungestoert. Die Messwerte aus Abschnitt 1b schreibt
das Skript als MESSWERT-Zeilen auf stdout.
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
    """Quelle + Sicherungsordner mit Staenden, Papierkorb, Satz-
    Datenbank und 220 gleichnamigen Dateien (Treffer-Flut)."""
    from datetime import datetime, timedelta

    src, dst = WELT / "quelle", WELT / "ziel"
    (src / "Dokumente").mkdir(parents=True)
    (dst / "Dokumente").mkdir(parents=True)
    for seite in (src, dst):
        (seite / "Alt").mkdir(exist_ok=True)
        (seite / "Alt" / "notiz.txt").write_text("alt", "utf-8")
        (seite / "Bilder").mkdir(exist_ok=True)
        (seite / "Bilder" / "urlaub.jpg").write_text("jpg", "utf-8")
        (seite / "Dokumente" / "brief.odt").write_text("neu", "utf-8")
        (seite / ".bashrc").write_text("alias x=1", "utf-8")
        for i in range(220):
            (seite / "Dokumente" / f"rechnung-{i:03d}.odt").write_text(
                "x", "utf-8")
        dbdir = seite / ".var" / "app" / "org.beispiel.App" / "sql"
        dbdir.mkdir(parents=True, exist_ok=True)
        (dbdir / "db.sqlite").write_text("db", "utf-8")
        (dbdir / "db.sqlite-wal").write_text("wal", "utf-8")
        (dbdir / "db.sqlite-shm").write_text("shm", "utf-8")
    jetzt = datetime.now().replace(microsecond=0)
    for tag, inhalt in ((2, "aelter"), (1, "alt")):
        zeit = jetzt - timedelta(days=tag)
        stand = dst / ".crosswalk" / "versionen" / (
            f"Dokumente/brief.odt.v{zeit:%Y%m%d-%H%M%S}")
        stand.parent.mkdir(parents=True, exist_ok=True)
        stand.write_text(inhalt, "utf-8")
    zeit = jetzt - timedelta(hours=5)
    papier = dst / ".crosswalk" / "papierkorb" / (
        f"Dokumente/weg.odt.d{zeit:%Y%m%d-%H%M%S}")
    papier.parent.mkdir(parents=True, exist_ok=True)
    papier.write_text("weg", "utf-8")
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
MESSWERTE: list[str] = []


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
    # Auslieferung von GLib.idle_add aus Threads (vor UND nach present,
    # hier mit der echten Welt 0.2.6 bestätigt: Zustand bleibt „laden").
    app.do_activate()  # Fenster bauen (idempotent)
    warte_bis(lambda: app.window is not None)
    win = app.window
    pump(300)
    # Reiter „Wiederherstellung" zeigen und laden lassen.
    win.stack.set_visible_child_name("zeitleiste")
    SEITE = win.pages["zeitleiste"]
    SEITE.refresh()
    warte_bis(lambda: SEITE.zustand_stack.get_visible_child_name()
              == "inhalt")
    pump(200)

    # ------------------------------------------------ Szene 1: >200
    t0 = time.perf_counter()
    probe = engine.wiederherstellung_suche("rechnung", grenze=201)
    t_engine = (time.perf_counter() - t0) * 1000
    t_start = time.monotonic()
    suche("rechnung")
    warte_bis(lambda: len(SEITE._such_eintraege) == 200)
    t_gesamt = (time.monotonic() - t_start) * 1000
    # Zeilenaufbau allein (Konstruktion + Anhaengen, Wegwerf-Liste):
    probe_liste = Gtk.ListBox()
    t0 = time.perf_counter()
    for eintrag in probe[:200]:
        probe_liste.append(SEITE._such_zeile(eintrag))
    t_zeilen = (time.perf_counter() - t0) * 1000
    MESSWERTE.append(
        f"MESSWERT engine={t_engine:.1f} ms; zeilenaufbau_200="
        f"{t_zeilen:.1f} ms; eingabe_bis_darstellung={t_gesamt:.0f} ms "
        f"(inkl. 300 ms Tipp-Pause, 220 Treffer-Dateien)")
    # Ans Ende scrollen, damit die Hinweiszeile im Bild steht.
    such_scroller = SEITE.search_list.get_parent()
    pump(300)  # Zeilen vollständig layouten lassen

    def ganz_unten() -> bool:
        v = such_scroller.get_vadjustment()
        zielwert = v.get_upper() - v.get_page_size()
        v.set_value(zielwert)
        return zielwert <= 0 or abs(v.get_value() - zielwert) < 2

    warte_bis(ganz_unten)
    pump(200)
    foto("01-suche-mehr-als-200", "Suche mit Hinweis „Mehr als 200 Treffer“")

    # ------------------------------------------------ Szene 2: 1 Zeichen
    # Hintergrund: Gtk.SearchEntry feuert „search-changed" einmal sofort
    # mit dem alten Stand und erst nach seinem eigenen Delay (~150 ms)
    # mit dem neuen Text – auf Zwischenstände darf nicht gewartet werden.
    suche("r")

    def mindest_hinweis_da() -> bool:
        if SEITE.links_stack.get_visible_child_name() != "suche":
            return False
        row = SEITE.search_list.get_row_at_index(0)
        kind = row.get_child() if row else None
        return (isinstance(kind, Gtk.Label)
                and "Mindestens" in kind.get_label())

    warte_bis(mindest_hinweis_da)
    pump(150)
    foto("02-suche-ein-zeichen", "Suche mit einem Zeichen")

    # ------------------------------------------ Szene 3+4: Datenbank
    suche("db.sqlite")
    warte_bis(lambda: len(SEITE._such_eintraege) == 1)
    SEITE.search_list.select_row(SEITE.search_list.get_row_at_index(0))
    warte_bis(lambda: SEITE.satz_hinweis.get_visible())
    pump(200)
    foto("03-datenbank-ueber-suche", "Datenbank per Suche, Satz-Hinweis")
    SEITE._on_restore(None)
    pump(300)
    dialog = next((w for w in Gtk.Window.list_toplevels()
                   if w is not app.window and w.get_visible()), None)
    assert dialog is not None, "Bestätigungsdialog nicht sichtbar"
    pump(200)
    foto("04-dialog-programmname", "Dialog mit Programmname")
    dialog.close()  # entspricht „Abbrechen"
    pump(200)

    # ------------------------------------------ Szene 5: Ordnerzeilen
    suche("")
    pump(200)
    dok = next(z for z in SEITE._wurzeln if z.eintrag.name == "Dokumente")
    SEITE._on_umschalten(None, dok)
    warte_bis(lambda: dok.geladen)
    pump(200)
    foto("05-ordnerzeilen", "Ordnerzeilen bündig (4a)")

    # -------------------------------- Szene 6: rechte Seite ohne Wahl
    SEITE.refresh()
    warte_bis(lambda: SEITE.zustand_stack.get_visible_child_name()
              == "inhalt")
    pump(200)
    foto("06-rechts-ohne-auswahl", "Hinweis rechts ohne Auswahl (4b)")

    # ------------------------------------------ Szene 7: Vorauswahl
    dok = next(z for z in SEITE._wurzeln if z.eintrag.name == "Dokumente")
    SEITE._on_umschalten(None, dok)
    warte_bis(lambda: dok.geladen)
    brief = next(z for z in dok.kinder if z.eintrag.name == "brief.odt")
    SEITE.file_list.select_row(brief.row)
    warte_bis(lambda: SEITE._selected_stand()[0])
    pump(200)
    foto("07-vorauswahl", "Neuester älterer Stand vorgewählt (4c)")

    # ------------------------------------------ Szene 8: nicht da
    # Der Fehlerzustand erscheint nur bei LEERER Zustandsdatenbank plus
    # unerreichbarem Ziel (sonst zeigt die Seite bewusst die bekannten
    # Inhalte weiter). Wir stellen den echten Erststart-Zustand her:
    # Datenbank leeren, Ziel auf einen Ordner, den es nicht gibt.
    with engine.state_db._lock:
        engine.state_db._conn.execute("DELETE FROM backup_files")
        engine.state_db._conn.execute("DELETE FROM staende")
        engine.state_db._conn.commit()
    config.set("target", str(WELT / "gibts-nicht"))
    SEITE.refresh()
    warte_bis(lambda: SEITE.zustand_stack.get_visible_child_name()
              == "fehler")
    pump(300)
    foto("08-sicherungsordner-nicht-erreichbar",
         "Sicherungsordner nicht erreichbar")

    for zeile in MESSWERTE:
        print(zeile, flush=True)
    waechter_proc.terminate()
    engine.state_db.close()
    GLib.idle_add(lambda: app.quit())


app.connect("activate", aktiviere)
GLib.timeout_add(120000, lambda: (print("ZEITÜBERSCHREITUNG", flush=True),
                                  waechter_proc.terminate(), app.quit()))
app.run([])
