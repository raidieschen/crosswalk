#!/usr/bin/env python3
"""Erzeugt die Bildschirmfotos fuer docs/abnahme-0.2.8/ – alle im
echten MainWindow der Anwendung (Arbeitsauftrag 0.2.8, Abnahme:
4 Bildschirmfotos des neuen Fortschritts).

    1. Phase „zaehlen": „Sicherung wird vorbereitet …" mit Zaehlstand
    2. Phase „abgleich": Balken nach Bytes + Text
       „X von Y MB · A von B Dateien · R MB/s"
    3. Grosse Datei in Arbeit mit echter Rate (Zeile „Gerade eben")
    4. Phase „fertig": kein Balken, Status „Alle Dateien sind auf dem
       neuesten Stand"

Aufruf (aus dem Wurzelverzeichnis des Pakets):

    xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- \
        python3 docs/abnahme-0.2.8/bilder_erzeugen.py [ZIELORDNER]

ZIELORDNER ist der Ablageort der PNG-Dateien (Vorgabe: der Ordner
dieses Skripts). Die Welt (Quelle mit 12.000 kleinen Dateien und drei
grossen Dateien, Sicherungsordner) baut das Skript in einem temporaeren
Verzeichnis selbst auf.

Damit die grossen Dateien im Bild „in Arbeit" sind, bremst das Skript
os.fsync/os.fdatasync fuer grosse Dateien auf etwa 64 MB/s (0,5 s je
Leerung des 32-MiB-Puffers) – die gezeigte Rate ist die echte, aus den
gelandeten Bytes gerechnete Rate des Laufs.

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


def warte_bis(bedingung, ms: int = 60000) -> None:
    ende = time.monotonic() + ms / 1000
    while time.monotonic() < ende:
        pump(60)
        if bedingung():
            return
    raise RuntimeError("Zeitüberschreitung beim Warten auf die Ansicht")


def baue_welt_a() -> tuple[Path, Path]:
    """Welt fuer Foto 1 (Phase „zaehlen"): 100.000 kleine Dateien –
    das Zaehlen dauert gut zehn Sekunden, das Foto hat ein sicheres
    Fenster. Der Abgleich dieser Welt wird nicht abgewartet; nach dem
    Foto wird die Engine gestoppt und auf Welt B umgeschaltet."""
    src, dst = WELT / "quelle_a", WELT / "ziel_a"
    src.mkdir(parents=True)
    dst.mkdir(parents=True)
    for projekt in range(200):
        ordner = src / "Dokumente" / f"projekt_{projekt:03d}"
        ordner.mkdir(parents=True)
        for i in range(500):
            (ordner / f"notiz_{i:03d}.txt").write_text(
                f"Projekt {projekt}, Notiz {i}\n", "utf-8")
    return src, dst


def baue_welt_b() -> tuple[Path, Path]:
    """Welt fuer die Fotos 2-4 (Abgleich, Rate, fertig).

    12.000 kleine Dateien in „Dokumente" und drei grosse Dateien in
    „Bilder" (damit der Bytes-Balken und die Rate etwas zu zeigen
    haben). „Bilder" kommt alphabetisch vor „Dokumente" – die grossen
    Dateien werden also frueh im Abgleich uebertragen."""
    src, dst = WELT / "quelle_b", WELT / "ziel_b"
    src.mkdir(parents=True)
    dst.mkdir(parents=True)
    for projekt in range(40):
        ordner = src / "Dokumente" / f"projekt_{projekt:02d}"
        ordner.mkdir(parents=True)
        for i in range(300):
            (ordner / f"notiz_{i:03d}.txt").write_text(
                f"Projekt {projekt}, Notiz {i}\n", "utf-8")
    bilder = src / "Bilder" / "2026"
    bilder.mkdir(parents=True)
    for i in range(3):
        (bilder / f"iso_image_{i + 1}.img").write_bytes(
            os.urandom(250 * 1024 * 1024))
    return src, dst


src_a, dst_a = baue_welt_a()
src, dst = baue_welt_b()
config = Config(WELT / "config.json")
# Erst Welt A (Zaehlphase), nach Foto 1 Umschaltung auf Welt B.
config.set("source", str(src_a))
config.set("target", str(dst_a))
config.set("version_days", 14)
config.set("presets_enabled", [])
config.set("settle_seconds", 0.2)
config.set("poll_seconds", 0.2)
engine = SyncEngine(config, StateDB(WELT / "state.db"),
                    logging.getLogger("bilder"))

# Grosse Dateien auf etwa 64 MB/s bremsen: 0,5 s je Leerung des
# 32-MiB-Schreibpuffers. Kleine Dateien bleiben ungebremst (ihr
# Schluss-fsync kostet sonst den ganzen Lauf).
_echt_fdatasync = os.fdatasync
_echt_fsync = os.fsync


def _gebremst(fd) -> float:
    return 0.5 if os.fstat(fd).st_size > 4 * 1024 * 1024 else 0.0


def fdatasync_gebremst(fd) -> None:
    dauer = _gebremst(fd)
    if dauer:
        time.sleep(dauer)
    return _echt_fdatasync(fd)


def fsync_gebremst(fd) -> None:
    dauer = _gebremst(fd)
    if dauer:
        time.sleep(dauer)
    return _echt_fsync(fd)


os.fdatasync = fdatasync_gebremst
os.fsync = fsync_gebremst

from crosswalk.gui.app import CrosswalkApp  # noqa: E402

app = CrosswalkApp(engine, ring_handler, start_hidden=False)
if not app.register(None):
    raise SystemExit("Kein Session-Bus – mit dbus-run-session starten")

waechter_proc = subprocess.Popen(  # noqa: S603
    [sys.executable, os.path.abspath(__file__), WAECHTER_ARG,
     os.environ["DISPLAY"], str(MARKER), str(ZIEL)],
    stdin=subprocess.DEVNULL,
)


def fortschritt() -> dict | None:
    return engine.snapshot().get("fortschritt")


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


def aktiviere(_app) -> None:
    # WICHTIG: kein set_default_size() – unter Xvfb bricht es die
    # Auslieferung von GLib.idle_add aus Threads.
    app.do_activate()  # Fenster bauen (idempotent)
    warte_bis(lambda: app.window is not None)
    pump(300)
    win = app.window
    win.stack.set_visible_child_name("status")
    pump(200)

    # Erstabgleich starten (Welt A) – Foto 1 entsteht waehrend der
    # Zaehlphase, danach wird auf Welt B umgeschaltet.
    engine.start()

    # -------------------------------- Foto 1: Phase „zaehlen"
    # 100.000 Dateien: Das Zaehlen dauert gut zehn Sekunden – ein
    # sicheres Fenster mitten in der Phase.
    warte_bis(lambda: (fortschritt() or {}).get("phase") == "zaehlen"
              and (fortschritt() or {}).get("dateien_erledigt", 0) > 30000)
    pump(300)  # Anzeige nachziehen lassen (Zaehlstand, Balken pulsierend)
    foto("01-phase-zaehlen",
         "Phase „zaehlen“: Sicherung wird vorbereitet, Dateien gezählt")

    # Welt A ist fertig fotografiert – ohne den Abgleich der 100.000
    # Dateien abzuwarten auf Welt B umschalten und neu starten.
    engine.stop()
    config.set("source", str(src))
    config.set("target", str(dst))
    config.save()
    engine.reload_config()
    engine.start()
    pump(300)

    # -------------------------------- Foto 2: Phase „abgleich" mit Balken
    warte_bis(lambda: (f := fortschritt()) is not None
              and f.get("phase") == "abgleich"
              and f["bytes_gesamt"] > 0
              and 0.05 < f["bytes_erledigt"] / f["bytes_gesamt"] < 0.85)
    pump(400)
    foto("02-phase-abgleich-balken",
         "Phase „abgleich“: Balken nach Bytes, Text mit Rate")

    # -------------------------------- Foto 3: grosse Datei, echte Rate
    warte_bis(lambda: "iso_image" in (engine.snapshot().get(
        "current_operation") or "")
        and (engine.snapshot().get("throughput") or {}).get(
            "mb_per_s", 0.0) > 20)
    pump(400)
    foto("03-grosse-datei-echte-rate",
         "Grosse Datei in Arbeit – „Gerade eben“ zeigt die echte Rate")

    # -------------------------------- Foto 4: Phase „fertig"
    # 30.000 kleine Dateien brauchen einige Minuten – grosszuegiges
    # Zeitfenster.
    warte_bis(lambda: (fortschritt() or {}).get("phase") == "fertig"
              and engine.snapshot().get("pending", 1) == 0, ms=600000)
    pump(800)  # Zustand IDLE + „Gerade eben"-Zeile einrücken lassen
    foto("04-phase-fertig",
         "Phase „fertig“: kein Balken, „Alle Dateien sind auf dem "
         "neuesten Stand“")

    waechter_proc.terminate()
    engine.stop()
    engine.state_db.close()
    GLib.idle_add(lambda: app.quit())


app.connect("activate", aktiviere)
GLib.timeout_add(300000, lambda: (print("ZEITÜBERSCHREITUNG", flush=True),
                                  waechter_proc.terminate(), app.quit()))
app.run([])
