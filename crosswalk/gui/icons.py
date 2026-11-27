# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Icons: Crosswalk-Motiv + Statusvarianten mit farbigem Punkt.

Das App-Icon liegt als PNG im Paket (gui/assets/crosswalk.png). Für
Tray und Statusanzeige gibt es vier fertig vorgerenderte Varianten mit
farbigem Statuspunkt unten rechts (gui/assets/crosswalk-<status>.png):
grün = aktuell, gelb = arbeitet, rot = Fehler, grau = offline/pausiert.

GTK4 lädt Icons aus Dateien (kein Qt-Pixmap-Zeichnen mehr nötig) –
dadurch funktioniert dieselbe Datei im Fenster, im Tray-Prozess und im
Starter.
"""
from __future__ import annotations

from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
APP_ICON = ASSETS_DIR / "crosswalk.png"

COLOR_OK = "#2e9e5b"      # grün – alles aktuell
COLOR_BUSY = "#e6a817"    # gelb – synchronisiert
COLOR_ERROR = "#d64545"   # rot – Fehler
COLOR_OFF = "#8a8f98"     # grau – offline / pausiert / gestoppt

_STATUS_FILES = {
    COLOR_OK: ASSETS_DIR / "crosswalk-ok.png",
    COLOR_BUSY: ASSETS_DIR / "crosswalk-busy.png",
    COLOR_ERROR: ASSETS_DIR / "crosswalk-error.png",
    COLOR_OFF: ASSETS_DIR / "crosswalk-off.png",
}


def status_icon_path(color_hex: str) -> Path:
    """Dateipfad der Statusvariante (Fallback: neutrales Motiv)."""
    return _STATUS_FILES.get(color_hex, APP_ICON)
