# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Konfiguration von Crosswalk.

Gespeichert als JSON unter ~/.config/crosswalk/config.json.
Alle Pfade und Schalter werden hier zentral gepflegt und validiert.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from .i18n import N_

CONFIG_DIR = Path.home() / ".config" / "crosswalk"
CONFIG_FILE = CONFIG_DIR / "config.json"

DATA_DIR = Path.home() / ".local" / "share" / "crosswalk"
LOG_FILE = DATA_DIR / "crosswalk.log"
DB_FILE = DATA_DIR / "state.db"

#: Unterordner am Ziel, in dem Versionen und Papierkorb liegen.
META_DIR_NAME = ".crosswalk"
VERSIONS_DIR_NAME = "versionen"
TRASH_DIR_NAME = "papierkorb"

#: Löschverhalten der zwei Nutzertypen.
DELETE_MODE_KEEP = "keep"    # Typ 1: am Ziel niemals löschen
DELETE_MODE_TRASH = "trash"  # Typ 2: in Papierkorb verschieben (mit Aufbewahrungsfrist)

#: Sinnvolle Standard-Ausschlüsse (Browser-Caches, Temp-Dateien …).
#: Bewusst präzise formuliert: Ein Nutzerordner, der zufällig „Cache"
#: heißt, darf nicht ausgeschlossen werden – nur bekannte Browser-/
#: App-Pfade. Die Projekt-Historie (.git) gehört MIT ins Backup.
#: Bestehende config.json-Dateien werden nicht angerührt (Ausnahme:
#: M3 – exakte Alt-Standardlisten werden automatisch ersetzt); wer die
#: Liste sonst neu laden will, nutzt Einstellungen → Erweitert →
#: „Ausgeschlossene Dateien" → „Standard wiederherstellen".
DEFAULT_EXCLUDES: list[str] = [
    "*.tmp",
    "*.temp",
    "*.swp",
    "*.swo",
    "*~",
    "~$*",
    ".~lock.*",
    "*.part",
    "*.crdownload",
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
    "*/.cache/*",
    "*/.cache",
    "*/.config/*/Cache/*",
    "*/.config/*/Code Cache/*",
    "*/.config/*/GPUCache/*",
    "*/.config/*/Service Worker/CacheStorage/*",
    # Brave explizit (ist über die allgemeinen .config-Muster schon
    # abgedeckt – der Klarheit halber trotzdem benannt).
    "*/.config/BraveSoftware/*/Cache/*",
    "*/.config/BraveSoftware/*/Code Cache/*",
    "*/.config/BraveSoftware/*/GPUCache/*",
    "*/.mozilla/firefox/*/cache2/*",
    # Flatpak: Caches und Benutzerinstallationen (groß, jederzeit
    # neu installierbar – kein Backup-Inhalt).
    "*/.var/app/*/cache/*",
    "*/.local/share/flatpak/*",
    # Steam: Spiele und Shader-/Download-Caches.
    "*/.steam/*",
    "*/.local/share/Steam/*",
    "*/.local/share/Trash/*",
    "*/.thunderbird/*/ImapMail/*",
    # Miniaturbilder und „zuletzt verwendet" – kein Nutzerinhalt,
    # ändern sich ständig (Ereignis-Flut im Echtzeit-Wächter).
    "*/.thumbnails/*",
    "*/.local/share/recently-used.xbel",
    "*/snap/*/common/.cache/*",
    "*/node_modules/*",
    "*/.svn/*",
    "*/__pycache__/*",
    "*/.Trash-*/*",
    # Arbeitsdaten des Synology-Drive-Clients (tausende Temp-/Signatur-
    # Dateien – kein Nutzerinhalt, gehoert nicht in ein Backup).
    ".SynologyDrive",
]

#: Frühere Standard-Ausschlusslisten (Stand 1.5.x). Trifft eine
#: gespeicherte Liste EXAKT eine davon, wird sie beim Laden automatisch
#: durch die aktuelle ersetzt (M3) – nur so kommen Bestandsnutzer von
#: den damaligen Fehlgriffen `*/.git/*` (Projekt-Historie fiel aus dem
#: Backup) und `*/Cache/*` (traf auch Nutzerordner namens „Cache") los.
#: Rekonstruiert aus dem Änderungsprotokoll: 1.6.1 und 2.0.0 haben die
#: Liste seitdem nur erweitert bzw. präzisiert.
ALT_STANDARD_EXCLUDES: list[list[str]] = [
    [
        "*.tmp", "*.temp", "*.swp", "*.swo", "*~", "~$*", ".~lock.*",
        "*.part", "*.crdownload", ".DS_Store", "Thumbs.db", "desktop.ini",
        "*/.cache/*", "*/.cache",
        "*/Cache/*",
        "*/Code Cache/*",
        "*/GPUCache/*",
        "*/.git/*",
        "*/.mozilla/firefox/*/cache2/*",
        "*/node_modules/*",
        "*/.svn/*",
        "*/__pycache__/*",
        "*/.Trash-*/*",
    ],
]

#: Muster, die nur aus einer alten Standardliste stammen können – der
#: Hinweis in den Einstellungen lohnt sich nur, wenn so ein Relikt in
#: einer vom Nutzer veränderten Liste steckt (M3).
_ALT_MUSTER = ("*/.git/*", "*/Cache/*")


DEFAULTS: dict[str, Any] = {
    "source": "",
    "target": "",
    # Optionaler Mountpunkt, der geprüft wird (z. B. /mnt/nas/home).
    # Leer = es reicht, dass das Ziel existiert und beschreibbar ist.
    "expected_mount": "",
    "delete_mode": DELETE_MODE_TRASH,
    # 0.2.2 (Nachtrag 1, Befund 9a): Ältere Stände werden zeitgestaffelt
    # aufbewahrt (letzte 24 h vollständig, danach ein Stand pro Tag) –
    # die alte Anzahl-Regel (keep_versions) entfällt.
    "version_days": 14,
    "trash_days": 30,
    # Sekunden, die eine Datei „ruhen" muss, bevor sie übertragen wird
    # (verhindert halb geschriebene Dateien beim Speichern).
    "settle_seconds": 2.0,
    # Intervall für Mount-Prüfung / Queue-Flush (Sekunden).
    "poll_seconds": 5.0,
    # Intervall für den kompletten Abgleich (Minuten), 0 = aus.
    "full_scan_minutes": 60,
    # Watchdog: nach so vielen Minuten ohne Fortschritt (obwohl Dateien
    # warten) wird ein hängender Zugriff als Fehler gemeldet.
    "hang_minutes": 5,
    # Notbremse gegen Massenlöschungen (Typ 2): ab so vielen echten
    # Löschungen innerhalb des gleitenden Zeitfensters – aber mindestens
    # delete_guard_min – pausiert Crosswalk hart und fragt nach, bevor
    # auch nur eine weitere Datei in den Papierkorb wandert. Die
    # Prozent-Schwelle bezieht sich auf die aktuelle Dateianzahl am Ziel.
    "delete_guard_percent": 20,
    "delete_guard_min": 50,
    # Gleitendes Zeitfenster der Notbremse in Minuten: Über Tage
    # verteilte normale Löschungen summieren sich nicht auf.
    "delete_guard_window_minutes": 10,
    "excludes": list(DEFAULT_EXCLUDES),
    "start_minimized": True,
    # Erscheinungsbild: "system" (folgt ZorinOS), "light" oder "dark".
    "theme": "system",
    # Sprache der Oberfläche (0.3.0, A4): "system" (folgt LANGUAGE/
    # LC_ALL/LC_MESSAGES/LANG) oder "de"/"en"/"fr"/"es".
    # Wirkt nach Neustart von Crosswalk.
    "sprache": "system",
    # --- Auswahlmodell (seit 2.1.0) --------------------------------------
    # „home_smart": sichtbare Ordner des Homes + angekreuzte Bausteine
    # (Standard). „folder": die ganze Quelle wie bisher (nur Sonderfälle,
    # Oberfläche: Einstellungen → Erweitert).
    "selection_mode": "home_smart",
    # Vom Nutzer abgewählte sichtbare Ordner der obersten Ebene.
    "excluded_toplevel": ["snap"],
    # Bereits bekannte sichtbare Ordner (damit neue Ordner genau einmal
    # gemeldet werden können). Wird automatisch gepflegt.
    "known_toplevel": [],
    # Angekreuzte Programmdaten-Bausteine (IDs aus presets.py).
    "presets_enabled": ["thunderbird", "brave", "desktop", "flatpak_config"],
    # Schwelle in GB: Größere NEUE Ordner werden einmalig gemeldet.
    "new_folder_notify_gb": 5,
    # .nobackup / CACHEDIR.TAG beachten (Ordner mit solchen
    # Markierungsdateien wird nicht gesichert).
    "respect_nobackup": True,
    # 0.2.2 (Befund 7c): Baustein-Dateien (Programmdaten) höchstens
    # einmal je Intervall sichern – nachlaufend: der LETZTE Stand des
    # Intervalls wird am Ende übertragen, nie verworfen. Dokumente und
    # alle übrigen Dateien bleiben ungedrosselt (Sekunden).
    # Oberfläche: Einstellungen → Erweitert („Programmdaten höchstens
    # alle … Minuten sichern"). 0 = Drosselung aus.
    "preset_min_interval_seconds": 900,
}


class Config:
    """Thread-sicherer Zugriff auf die Konfiguration."""

    def __init__(self, path: Path | None = None):
        self._path = path or CONFIG_FILE
        self._lock = threading.RLock()
        self._data: dict[str, Any] = dict(DEFAULTS)
        # M3: Wurde eine alte Standardliste automatisch ersetzt, steht
        # hier eine kurze Notiz für den Protokolleintrag (die Engine
        # liest sie einmalig aus und schreibt sie ins Protokoll).
        self.excludes_migration_note: str | None = None
        self.load()

    # ------------------------------------------------------------------ I/O
    def load(self) -> None:
        with self._lock:
            if self._path.exists():
                try:
                    raw = json.loads(self._path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        merged = dict(DEFAULTS)
                        merged.update(raw)
                        self._migrate(raw, merged)
                        self._migrate_excludes(raw, merged)
                        self._data = merged
                except (json.JSONDecodeError, OSError):
                    # Kaputte Konfiguration nicht verschlimmern – Defaults nutzen.
                    pass

    @staticmethod
    def _migrate(raw: dict, merged: dict) -> None:
        """Umstieg bestehender Installationen auf das Auswahlmodell (2.1.0).

        Konfigurationen vor 2.1.0 kennen ``selection_mode`` nicht:
        - Quelle = eigenes Home-Verzeichnis → neues Modell (home_smart);
          die bisherigen benutzerdefinierten Ausschlüsse bleiben
          unangetastet (sie stehen in ``raw`` und wurden übernommen).
        - Quelle = einzelner Ordner → Modus „folder", das bisherige
          Verhalten bleibt exakt gleich.
        Dateien am Ziel, die durch den Umstieg nicht mehr ausgewählt
        sind, gelten NICHT als gelöscht – das regelt die Engine über
        die Auswahlprüfung in der Löscherkennung (Abschnitt 7 des
        Arbeitsauftrags).
        """
        if "selection_mode" in raw:
            return
        src = os.path.normpath(
            os.path.expanduser(raw.get("source") or "")
        ) if raw.get("source") else ""
        home = os.path.normpath(str(Path.home()))
        if src and src != home:
            merged["selection_mode"] = "folder"
        # src == home oder leer → Standard „home_smart" (aus DEFAULTS).

    def _migrate_excludes(self, raw: dict, merged: dict) -> None:
        """Alte Standard-Ausschlusslisten ersetzen bzw. Hinweis merken (M3).

        - Gespeicherte Liste == eine frühere Standardliste (1.5.x)
          → automatisch durch die aktuelle ersetzen (Protokollnotiz).
        - Vom Nutzer veränderte Liste, die noch Relikte der alten
          Liste enthält (``*/.git/*``, ``*/Cache/*``) → unangetastet
          lassen, aber einen einmaligen Hinweis in den Einstellungen
          vormerken.
        """
        gespeichert = raw.get("excludes")
        if not isinstance(gespeichert, list):
            return
        aktuell = list(DEFAULT_EXCLUDES)
        if gespeichert == aktuell:
            return  # schon auf dem neuesten Stand
        for alt in ALT_STANDARD_EXCLUDES:
            if gespeichert == alt:
                merged["excludes"] = aktuell
                self.excludes_migration_note = N_(
                    "Ausschluss-Liste aus Version 1.5.x erkannt und "
                    "durch die verbesserte Standardliste ersetzt "
                    "(Projekt-Historie .git und Ordner namens „Cache“ "
                    "werden jetzt wieder gesichert)."
                )
                return
        if any(muster in gespeichert for muster in _ALT_MUSTER):
            # Nutzerliste mit Alt-Relikten: einmaliger Hinweis unter
            # Einstellungen → Erweitert (bleibt, bis er beantwortet ist).
            merged["excludes_hint_pending"] = True

    def save(self) -> None:
        with self._lock:
            # 0.2.2 (Nachtrag 1): entfallener Schlüssel aus bestehenden
            # Konfigurationen – wird ignoriert und beim Speichern
            # entfernt.
            self._data.pop("keep_versions", None)
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(self._data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            os.replace(tmp, self._path)

    # ------------------------------------------------------------- Zugriff
    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._data[key] = value

    def update(self, values: dict[str, Any]) -> None:
        with self._lock:
            self._data.update(values)

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._data)

    # ------------------------------------------------------------ Validierung
    def validate(self) -> list[str]:
        """Liefert eine Liste verständlicher Fehlermeldungen (leer = ok)."""
        problems: list[str] = []
        src = Path(self.get("source") or "")
        dst = Path(self.get("target") or "")
        if not self.get("source"):
            problems.append("Es ist noch kein Ordner zum Sichern eingetragen.")
        elif not src.is_dir():
            problems.append(
                f"Der Ordner, der gesichert werden soll, existiert nicht: {src}"
            )
        if not self.get("target"):
            problems.append("Es ist noch kein Sicherungsordner eingetragen.")
        elif not dst.is_dir():
            problems.append(
                "Der Sicherungsordner ist gerade nicht erreichbar.\n"
                "Ist der Rechner im Heimnetz und das Netzlaufwerk verbunden?"
            )
        if src and dst and str(dst).startswith(str(src) + os.sep):
            problems.append(
                "Der Sicherungsordner darf nicht innerhalb des Ordners "
                "liegen, der gesichert wird."
            )
        try:
            if int(self.get("version_days", 14)) < 0:
                raise ValueError
        except (TypeError, ValueError):
            problems.append(
                "Die Aufbewahrung älterer Stände muss eine Zahl von "
                "Tagen sein (0 = aus)."
            )
        return problems
