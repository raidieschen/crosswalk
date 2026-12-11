# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Selbst-Neustart nach einem Paket-Update (1.0.7).

Dieses Modul ist bewusst frei von GTK – es lässt sich ohne ``gi``
importieren (Abnahmetest). Läuft Crosswalk aus dem Debian-Paket
(``laeuft_aus_paket``), prüft die Anwendung im Takt ``PRUEF_TAKT``, ob
die installierte Version noch der laufenden entspricht. Nach einem
Update ersetzt sich der Prozess per ``os.execv`` selbst – aber erst,
nachdem die Sicherung sauber beendet wurde (``gui/app.py``, ``run_app``).
"""
from __future__ import annotations

import os
from pathlib import Path

VERSION_DATEI = Path("/usr/lib/crosswalk/VERSION")
STARTER = "/usr/bin/crosswalk"
# Sekunden zwischen zwei Prüfungen: spätestens eine Minute nach einem
# Update startet Crosswalk neu.
PRUEF_TAKT = 60


def installierte_version(pfad: Path = VERSION_DATEI) -> str | None:
    """Liest die Version des installierten Pakets.

    Fehlt die Datei (Quelltext-Installation), ist sie leer oder nicht
    lesbar, gilt: keine Information – kein Neustart.
    """
    try:
        text = pfad.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text or None


def neustart_noetig(laufend: str, installiert: str | None) -> bool:
    """Nur wenn die installierte Version bekannt ist und abweicht."""
    return bool(installiert) and installiert != laufend


def neustart_befehl(fenster_sichtbar: bool) -> list[str]:
    """Startargumente wie bisher: sichtbares Fenster → ``--show``,
    Hintergrundbetrieb → ``--hidden``."""
    return [STARTER, "--show" if fenster_sichtbar else "--hidden"]


def neustart_ausfuehren(befehl: list[str]) -> None:
    """Ersetzt den laufenden Prozess – kehrt nicht zurück."""
    os.execv(befehl[0], befehl)
