# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Startpunkt von Crosswalk.

    crosswalk            → startet im Hintergrund, Fenster bei Bedarf über Tray
    crosswalk --show     → startet mit geöffnetem Fenster
    crosswalk --verbose  → ausführlichere Logausgabe
"""
from __future__ import annotations

import argparse
import os

from . import APP_NAME, __version__
from .config import DB_FILE, Config
from .engine import SyncEngine
from .logger import ring_handler, setup_logging
from .state import StateDB


def main() -> int:
    parser = argparse.ArgumentParser(prog="crosswalk", description=APP_NAME)
    parser.add_argument("--show", action="store_true",
                        help="Fenster direkt anzeigen")
    parser.add_argument("--hidden", action="store_true",
                        help="nur im Tray starten (Standard, z. B. Autostart)")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--version", action="version",
                        version=f"{APP_NAME} {__version__}")
    args = parser.parse_args()

    logger = setup_logging(verbose=args.verbose)

    config = Config()
    # 0.3.0 (A4): Sprache aktivieren, bevor GTK importiert wird – so
    # ziehen auch GTK-eigene Texte (Dateiauswahl, Über-Fenster) mit.
    # 1.0.3: Sie steht auch vor der ersten Protokollzeile, damit das
    # Protokoll der eingestellten Sprache folgt.
    from .i18n import _, aktivieren, sprache_waehlen
    aktivieren(sprache_waehlen(config.get("sprache"), os.environ))
    logger.info(_("Starte %s %s"), APP_NAME, __version__)

    state_db = StateDB(DB_FILE)
    engine = SyncEngine(config, state_db, logger)

    from .gui.app import run_app

    start_hidden = not args.show or args.hidden
    return run_app(engine, ring_handler, start_hidden)


if __name__ == "__main__":
    raise SystemExit(main())
