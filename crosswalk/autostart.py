# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Autostart-Verwaltung: .desktop-Datei in ~/.config/autostart.

Damit startet Crosswalk bei jedem Login automatisch im Hintergrund
(Tray), ohne dass die Familie etwas einrichten muss.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

AUTOSTART_DIR = Path.home() / ".config" / "autostart"
# 0.3.7 (E2): Die Datei heißt wie die Anwendungskennung. Der alte Name
# bleibt als Altbestand bekannt, damit der Schalter zwischen Update und
# erstem Schalten den wirklichen Zustand zeigt.
DESKTOP_FILE = AUTOSTART_DIR / "de.f43.Crosswalk.desktop"
DESKTOP_FILE_ALT = AUTOSTART_DIR / "crosswalk.desktop"

# 1.0.4: Starter des Debian-Pakets. Läuft Crosswalk aus dem Paket,
# verweist der Autostart-Eintrag auf diesen festen Pfad.
PAKET_PROGRAMM = "/usr/bin/crosswalk"

DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=Crosswalk
Comment=Sichert deine Dateien auf dem Netzlaufwerk
Comment[en]=Backs up your files on the network drive
Comment[fr]=Sauvegarde vos fichiers sur le lecteur réseau
Comment[es]=Guarda tus archivos en la unidad de red
Exec={exec_line}
{tryexec_line}Icon=de.f43.Crosswalk
Terminal=false
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=3
"""


def laeuft_aus_paket() -> bool:
    """True, wenn diese Instanz aus dem installierten Debian-Paket läuft
    (Programmordner /usr/lib/crosswalk statt Quell- oder Heimordner)."""
    return str(Path(__file__).resolve()).startswith("/usr/lib/crosswalk/")


def _exec_line() -> str:
    """Startbefehl: im Paket der feste Starter, sonst bevorzugt den
    installierten Wrapper, zuletzt python -m."""
    if laeuft_aus_paket():
        return f"{PAKET_PROGRAMM} --hidden"
    wrapper = Path.home() / ".local" / "bin" / "crosswalk"
    if wrapper.exists():
        return f"{wrapper} --hidden"
    return f"{sys.executable} -m crosswalk --hidden"


def is_enabled() -> bool:
    return DESKTOP_FILE.exists() or DESKTOP_FILE_ALT.exists()


def enable() -> None:
    AUTOSTART_DIR.mkdir(parents=True, exist_ok=True)
    DESKTOP_FILE.write_text(
        DESKTOP_ENTRY.format(
            exec_line=_exec_line(),
            tryexec_line=(
                f"TryExec={PAKET_PROGRAMM}\n" if laeuft_aus_paket() else ""
            ),
        ),
        encoding="utf-8",
    )
    os.chmod(DESKTOP_FILE, 0o755)
    # Altbestand entfernen – sonst startet Crosswalk nach dem Update
    # zweimal (alter und neuer Eintrag).
    try:
        DESKTOP_FILE_ALT.unlink()
    except FileNotFoundError:
        pass


def disable() -> None:
    for datei in (DESKTOP_FILE, DESKTOP_FILE_ALT):
        try:
            datei.unlink()
        except FileNotFoundError:
            pass
