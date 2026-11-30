# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Systemgrenzen der Dateiüberwachung prüfen und anheben (Befund 0d).

Linux begrenzt je Benutzer, wie viele Ordner gleichzeitig beobachtet
werden können (``fs.inotify.max_user_watches``) und wie viele
Beobachtungs-Instanzen er offen hält (``fs.inotify.max_user_instances``,
Standard 128 – geteilt mit allen Programmen wie Syncthing oder der
GNOME-Dateisuche). Seit 2.1.3 (Befund 0a) braucht Crosswalk nur noch
EINE Instanz für alle Ordner; die Watches wachsen aber weiter mit der
Zahl der Ordner in der Auswahl.

Dieses Modul prüft die Grenzen gegen die Auswahl (Assistent und
Hinweisdialog „Mehr erfahren“) und hebt sie auf Wunsch einmalig an:
Konfiguration unter ``/etc/sysctl.d/60-crosswalk-inotify.conf`` per
``pkexec`` (Passwort-Dialog des Systems) + ``sysctl --system``.
Ablehnen ist möglich – dann gelten Teilausfall-Sicherung (0b) und
ehrliche Anzeige (0c).

UI-Hinweis: Das Wort „inotify“ gehört nicht in normale Dialoge –
Klartext („Systemeinstellung für die Dateiüberwachung“) verwenden.
"""
from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

from .i18n import _

log = logging.getLogger("crosswalk.syslimits")

# Mindestwerte aus dem Arbeitsauftrag: Instanzen mindestens 512,
# Watches mit Reserve (Faktor 2) über der Ordnerzahl der Auswahl.
MIN_INSTANZEN = 512
RESERVE_FAKTOR = 2

# Beim Anheben geschriebene Werte: großzügig, damit Ruhe ist
# (ein Watch kostet ~1 KB Kernel-Speicher – 524288 Watches sind auf
# Desktop-Systemen üblich und unproblematisch).
ZIEL_WATCHES = 524288
ZIEL_INSTANZEN = 1024

SYSCTL_DATEI = Path("/etc/sysctl.d/60-crosswalk-inotify.conf")

_GRENZEN = {
    "watches": Path("/proc/sys/fs/inotify/max_user_watches"),
    "instanzen": Path("/proc/sys/fs/inotify/max_user_instances"),
}


def lese_grenzen() -> dict[str, int | None]:
    """Aktuelle Systemgrenzen lesen (None, wenn nicht ermittelbar)."""
    werte: dict[str, int | None] = {}
    for schluessel, pfad in _GRENZEN.items():
        try:
            werte[schluessel] = int(pfad.read_text().strip())
        except (OSError, ValueError):
            werte[schluessel] = None
    return werte


def bedarf_pruefen(ordner_anzahl: int) -> dict:
    """Reichen die Grenzen für die Auswahl (mit Reserve)?

    Liefert u. a. ``ok``, ``watches_ok``, ``instanzen_ok`` sowie die
    gelesenen und benötigten Werte. Unbekannte Grenzen (None) gelten
    als unkritisch – kein falscher Alarm auf exotischen Systemen.
    """
    grenzen = lese_grenzen()
    watches_benoetigt = max(1, ordner_anzahl) * RESERVE_FAKTOR
    watches = grenzen["watches"]
    instanzen = grenzen["instanzen"]
    watches_ok = watches is None or watches >= watches_benoetigt
    instanzen_ok = instanzen is None or instanzen >= MIN_INSTANZEN
    return {
        "ok": watches_ok and instanzen_ok,
        "watches_ok": watches_ok,
        "instanzen_ok": instanzen_ok,
        "watches": watches,
        "instanzen": instanzen,
        "watches_benoetigt": watches_benoetigt,
        "instanzen_benoetigt": MIN_INSTANZEN,
    }


def vorschlag(ordner_anzahl: int) -> tuple[int, int]:
    """Zu schreibende Werte: großzügige Ziele, nie unter dem Bedarf."""
    watches = max(ZIEL_WATCHES, ordner_anzahl * RESERVE_FAKTOR)
    return watches, max(ZIEL_INSTANZEN, MIN_INSTANZEN)


def erhoehen(watches: int, instanzen: int) -> tuple[bool, str]:
    """Grenzen einmalig anheben: sysctl.d-Datei per pkexec schreiben
    und sofort laden. Liefert (Erfolg, Meldung)."""
    inhalt = (
        "# Angehoben durch Crosswalk (Befund 0d): Echtzeit-Überwachung\n"
        "# vieler Ordner. Einmalig gesetzt; Löschen der Datei +\n"
        "# „sudo sysctl --system“ stellt den Systemstandard wieder her.\n"
        f"fs.inotify.max_user_watches={watches}\n"
        f"fs.inotify.max_user_instances={instanzen}\n"
    )
    # pkexec ruft die Passwort-Abfrage des Systems auf. tee schreibt
    # als root; danach lädt sysctl --system alle sysctl.d-Dateien.
    befehl = (
        f"printf '%s' { _shell_quote(inhalt) } "
        f"| tee {_shell_quote(str(SYSCTL_DATEI))} >/dev/null "
        "&& sysctl --system >/dev/null"
    )
    try:
        erg = subprocess.run(
            ["pkexec", "sh", "-c", befehl],
            capture_output=True, text=True, timeout=120,
        )
    except FileNotFoundError:
        return False, "pkexec fehlt – bitte die Systemeinstellung von Hand anheben."
    except subprocess.TimeoutExpired:
        return False, "Zeitüberschreitung bei der Passwort-Abfrage."
    if erg.returncode == 0:
        log.info(
            _("Systemgrenzen angehoben: watches=%d, instanzen=%d"),
            watches, instanzen,
        )
        return True, ""
    # 126/127: abgebrochen/nicht autorisiert – kein Fehler im Dialog.
    fehler = (erg.stderr or "").strip()
    log.info(_("Grenzen nicht angehoben (rc=%d): %s"), erg.returncode, fehler)
    return False, fehler or "Abgebrochen oder nicht autorisiert."


def _shell_quote(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


def ordner_in_auswahl_zaehlen(selection) -> int:
    """Ordnerzahl, für die Crosswalk Watches braucht (mit Reserve
    geprüft, Befund 0d).

    Spiegelt die Beobachtungsplanung der Engine
    (``SyncEngine._desired_watch_keys``): sichtbare Ordner komplett
    (rekursive Beobachtung), Baustein-Wurzeln verengt – nur Ebenen mit
    gesichertem Inhalt zählen, ausgesparte Ordner (Caches) nicht. Die
    Zahl darf eher zu hoch als zu niedrig sein: Sie steuert nur, ob
    das Anheben ANGEBOTEN wird.
    """
    from . import presets as _presets  # lokal – Importkreis vermeiden

    quelle: Path = selection.source
    gesamt = 0

    def zaehle_baum(wurzel: Path) -> int:
        n = 1  # die Wurzel selbst
        try:
            for _w, ordner, _d in os.walk(wurzel):
                n += len(ordner)
        except OSError:
            pass
        return n

    for name in selection.ausgewaehlte_ordner():
        pfad = quelle / name
        if pfad.is_dir():
            gesamt += zaehle_baum(pfad)

    for preset, wurzel in selection._preset_wurzeln:
        pfad = quelle / wurzel["pfad"]
        if pfad.is_file():
            gesamt += 1  # flacher Elternordner
            continue
        if not pfad.is_dir():
            continue
        relevant = _presets.relevante_unterordner(wurzel)
        if relevant is None:
            gesamt += zaehle_baum(pfad)  # keine Eingrenzung: alles
            continue
        gesamt += 1  # Wurzel flach
        aussparungen = _presets.beobachten_aussparungen(preset, wurzel)
        try:
            profile = [p for p in pfad.iterdir() if p.is_dir()]
        except OSError:
            continue
        for profil in profile:
            gesamt += 1  # Profilordner flach
            try:
                unter = [u for u in profil.iterdir() if u.is_dir()]
            except OSError:
                continue
            for u in unter:
                if u.name not in relevant:
                    continue
                if _presets.ausgespart(u.name, aussparungen):
                    continue
                gesamt += zaehle_baum(u)
    return gesamt
