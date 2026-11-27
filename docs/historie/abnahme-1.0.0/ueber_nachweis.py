"""Bildschirmnachweis für 1.0.0 (Auftrag 1.0.0, Nachweis 5.2):
Das Über-Fenster zeigt die Versionsnummer 1.0.0, deutsch.

Echtes Fenster, echte Anwendung (Wegwerf-Ablage), Aktion „about",
Aufnahme des Bildschirms mit ImageMagick. Das Skript ist
Nachweisinstrument und gehört nicht zur Anwendung.

Aufruf (im Quellbaum):
    xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- \
        python3 ueber_nachweis.py
"""
from __future__ import annotations

import logging
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import GLib  # noqa: E402

from crosswalk import __version__  # noqa: E402
from crosswalk import i18n as _i18n  # noqa: E402
from crosswalk.config import Config  # noqa: E402
from crosswalk.engine import SyncEngine  # noqa: E402
from crosswalk.state import StateDB  # noqa: E402

_i18n.aktivieren("de")

ZIEL = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
    "/tmp/ueber-1.0.0.png")


def pumpen(sek: float) -> None:
    ende = time.monotonic() + sek
    ctx = GLib.MainContext.default()
    while time.monotonic() < ende:
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.01)


def main() -> int:
    assert __version__ == "1.0.0", f"unerwartete Version: {__version__}"
    from crosswalk.ueber import ueber_absaetze
    kopf = ueber_absaetze()[0]
    print(f"Erster Über-Absatz: {kopf!r}")
    assert "1.0.0" in kopf, "Versionsnummer fehlt im Über-Text"

    tmp = Path(tempfile.mkdtemp(prefix="cw-ueber-"))
    quelle = tmp / "quelle"
    ziel = tmp / "ziel"
    quelle.mkdir()
    ziel.mkdir()
    db = StateDB(tmp / "state.db")
    cfg = Config(tmp / "config.json")
    cfg.update({
        "source": str(quelle), "target": str(ziel),
        "selection_mode": "home_smart", "excluded_toplevel": [],
        "presets_enabled": [],
        "expected_mount": "", "delete_mode": "trash",
    })
    engine = SyncEngine(cfg, db, logging.getLogger("cw-ueber"))

    from crosswalk.gui.app import CrosswalkApp
    from crosswalk.logger import ring_handler

    app = CrosswalkApp(engine, ring_handler, start_hidden=False)
    app.register(None)
    app.do_activate()
    pumpen(1.0)
    app.activate_action("about", None)
    pumpen(1.5)

    r = subprocess.run(
        ["/usr/bin/import", "-window", "root", str(ZIEL)],
        capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        return 1
    print(f"Bild gespeichert: {ZIEL}")
    app.activate_action("quit", None)
    pumpen(0.5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
