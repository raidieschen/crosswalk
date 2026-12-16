# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Autostart-Verwaltung: .desktop-Datei in ~/.config/autostart.

Damit startet Crosswalk bei jedem Login automatisch im Hintergrund
(Tray), ohne dass die Familie etwas einrichten muss.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from .i18n import _

log = logging.getLogger("crosswalk")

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


#: Schlüssel in der Zustandsdatenbank: „Autostart wurde bereits
#: eingerichtet". Er gehört zu diesem Rechner, nicht zu den
#: Einstellungen – darum nicht in der config.json (1.0.8).
MERKER = "autostart_eingerichtet"


def enable() -> bool:
    """Legt den Autostart-Eintrag an. True bei Erfolg; ein
    Schreibfehler (OSError) wird ins Protokoll geschrieben und mit
    False gemeldet – keine Ausnahme (der Schalter in den Einstellungen
    wertet die Rückgabe aus)."""
    try:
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
    except OSError as fehler:
        log.warning(
            _("Autostart konnte nicht eingerichtet werden: %s"), fehler)
        return False
    return True


def disable() -> bool:
    """Entfernt den Autostart-Eintrag. Ein fehlender Eintrag ist kein
    Fehler; True bei Erfolg, False nur bei einem echten OSError."""
    try:
        for datei in (DESKTOP_FILE, DESKTOP_FILE_ALT):
            try:
                datei.unlink()
            except FileNotFoundError:
                pass
    except OSError as fehler:
        log.warning(
            _("Autostart konnte nicht entfernt werden: %s"), fehler)
        return False
    return True


def einmal_einrichten(engine) -> bool:
    """Richtet den Autostart genau einmal ein – aufgerufen beim Abschluss
    der Einrichtung und bei jedem Programmstart aus dem Paket.

    Es passiert nur etwas, wenn alles zutrifft: Crosswalk läuft aus dem
    Paket, Quell- und Zielordner sind eingerichtet und der Merker steht
    noch nicht. Wer den Autostart in den Einstellungen abschaltet,
    bekommt ihn so nicht wieder eingeschaltet. Gelingt das Anlegen
    nicht, bleibt der Merker frei – der nächste Start versucht es
    erneut."""
    if not laeuft_aus_paket():
        return False
    cfg = engine.config
    if (not (cfg.get("source") or "").strip()
            or not (cfg.get("target") or "").strip()):
        return False
    if engine.state_db.stat_get(MERKER):
        return False
    if not enable():
        return False
    engine.state_db.stat_set(MERKER, "1")
    log.info(
        _("Autostart eingerichtet – Crosswalk startet ab jetzt bei jeder "
          "Anmeldung."))
    return True
