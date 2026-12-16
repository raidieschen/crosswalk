# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Einrichtung am Ende (1.0.5): Der Assistent sammelt nur noch, ausführt
wird mit „Fertig".

Bis dahin wird weder in ``engine.config`` (Speicher) noch in der
Konfigurationsdatei ein Sicherungsordner eingetragen und die Sicherung
startet nicht. Einzige Ausnahme ist „Zurückholen": Der
Wiederherstellungs-Assistent liest den Sicherungsordner aus
``engine.config`` – dafür wird die Sicherung angehalten und das Ziel
nur im Speicher gesetzt, bis „Fertig" alles in einem Zug speichert.

Dieses Modul lädt bewusst kein GTK – es ist ohne Oberfläche prüfbar.
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import autostart


@dataclass(frozen=True)
class Bestand:
    """Ergebnis von :func:`bestand_zaehlen`."""
    anzahl: int
    groesse: int          # Bytes, Summe der Dateigrößen
    neueste: float        # jüngste mtime (0.0 bei leerem Bestand)
    abgebrochen: bool


def bestand_zaehlen(
    ziel: str | Path,
    fortschritt: Callable[[int], None] | None = None,
    abbruch: threading.Event | None = None,
) -> Bestand:
    """Zählt die Dateien unter ``ziel`` (Ordner ``.crosswalk`` mit
    Versionen und Papierkorb zählt nicht als Sicherung).

    ``fortschritt(anzahl)`` wird laufend gerufen: höchstens alle 100,
    spätestens alle 500 Dateien, zum Schluss einmal mit der Gesamtzahl
    – nicht je Datei (das flutet die Oberfläche). ``abbruch`` ist ein
    :class:`threading.Event`, das spätestens alle 100 Dateien geprüft
    wird; dann ist ``abgebrochen`` wahr und es wird sofort
    zurückgekehrt. Fehlende oder unlesbare Ordner ergeben
    ``anzahl == 0`` – keine Ausnahme.
    """
    anzahl = 0
    groesse = 0
    neueste = 0.0
    seit_meldung = 0
    seit_pruefung = 0
    try:
        for wurzel, ordner, dateien in os.walk(ziel):
            ordner[:] = [o for o in ordner if o != ".crosswalk"]
            for name in dateien:
                anzahl += 1
                seit_meldung += 1
                seit_pruefung += 1
                try:
                    st = os.stat(os.path.join(wurzel, name))
                except OSError:
                    pass
                else:
                    groesse += st.st_size
                    if st.st_mtime > neueste:
                        neueste = st.st_mtime
                if abbruch is not None and seit_pruefung >= 100:
                    if abbruch.is_set():
                        return Bestand(anzahl, groesse, neueste, True)
                    seit_pruefung = 0
                if fortschritt is not None and seit_meldung >= 100:
                    fortschritt(anzahl)
                    seit_meldung = 0
    except OSError:
        pass
    if fortschritt is not None and (anzahl == 0 or anzahl % 100 != 0):
        # Zum Schluss einmal die Gesamtzahl – außer sie wurde ohnehin
        # gemeldet (Viehundert), sonst gäbe es eine doppelte Meldung.
        fortschritt(anzahl)
    return Bestand(anzahl, groesse, neueste, False)


class Einrichtung:
    """Sammelt die Angaben des Einrichtungs-Assistenten und führt sie
    mit :meth:`abschliessen` in einem Zug aus."""

    def __init__(self, engine) -> None:
        self.engine = engine
        self._ziel: str | None = None
        self._mount = ""
        self._fortfuehren = False
        #: Speicherwerte vor „Zurückholen" (target/expected_mount/source)
        self._merker: dict[str, str] | None = None

    # ------------------------------------------------------------ Vormerken
    def ziel_vormerken(self, ziel: str, mount: str = "") -> None:
        """Merkt den Sicherungsordner nur vor – nichts wird geschrieben.
        Eine vorherige Vormerkung wird verworfen."""
        self.ziel_verwerfen()
        self._ziel = ziel
        self._mount = mount or ""

    def fortfuehren_vormerken(self) -> None:
        """„Sicherung fortführen" vormerken – wird bei „Fertig" zu
        ``adopt_existing_on_start`` (Übernahme identischer Dateien)."""
        self._fortfuehren = True

    def zurueckholen_vorbereiten(self) -> None:
        """Bereitet „Zurückholen" vor: Sicherung anhalten, Ziel nur im
        Speicher setzen (der Wiederherstellungs-Assistent liest es aus
        ``engine.config``). Angehalten bleibt die Sicherung bis
        „Fertig"."""
        if not self._ziel:
            raise ValueError("Zurückholen ohne vorgemerktes Ziel")
        cfg = self.engine.config
        if self._merker is None:
            self._merker = {
                "target": cfg.get("target") or "",
                "expected_mount": cfg.get("expected_mount") or "",
                "source": cfg.get("source") or "",
            }
        self.engine.set_paused(True)
        werte = {"target": self._ziel}
        if self._mount and not (cfg.get("expected_mount") or "").strip():
            werte["expected_mount"] = self._mount
        if not (cfg.get("source") or "").strip():
            werte["source"] = str(Path.home())
        cfg.update(werte)  # nur im Speicher – gespeichert wird nicht

    def ziel_verwerfen(self) -> None:
        """Verwirft die Vormerkungen; von „Zurückholen" gesetzte
        Speicherwerte werden auf den vorherigen Stand zurückgenommen."""
        self._ziel = None
        self._mount = ""
        self._fortfuehren = False
        if self._merker is not None:
            self.engine.config.update(self._merker)
            self._merker = None

    def abbrechen(self) -> None:
        """Bricht die Einrichtung ab (1.0.6): nichts speichern, nichts
        neu laden, kein Zeitpunkt der Einrichtung – alle Vormerkungen
        zurücknehmen, von „Zurückholen" gesetzte Speicherwerte
        wiederherstellen. Eine angehaltene Sicherung **bleibt**
        angehalten: Das Programm endet mit dem Abbruch, bis dahin darf
        nichts mehr anlaufen. Mehrfacher Aufruf schadet nicht; danach
        wirft :meth:`abschliessen` ``ValueError`` (kein Ziel
        vorgemerkt)."""
        self.ziel_verwerfen()

    # ------------------------------------------------------------ Abschluss
    def abschliessen(
        self,
        excluded_toplevel,
        presets_enabled,
    ) -> None:
        """Schreibt alles in einem Zug und startet die Sicherung:
        Ziel, Prüfpunkt (nur wenn ermittelt und bisher leer), Quelle
        (persönlicher Ordner, wenn leer), Auswahl und Bausteine (je
        sortiert), gegebenenfalls „Fortführen" – genau einmal
        gespeichert, dann Zeitpunkt der Einrichtung, angehaltene
        Sicherung fortsetzen, genau einmal neu laden."""
        if not self._ziel:
            raise ValueError("Einrichtung ohne vorgemerktes Ziel")
        cfg = self.engine.config
        werte = {"target": self._ziel}
        if self._mount and not (cfg.get("expected_mount") or "").strip():
            werte["expected_mount"] = self._mount
        if not (cfg.get("source") or "").strip():
            werte["source"] = str(Path.home())
        werte["excluded_toplevel"] = sorted(excluded_toplevel)
        werte["presets_enabled"] = sorted(presets_enabled)
        if self._fortfuehren:
            werte["adopt_existing_on_start"] = True
        cfg.update(werte)
        cfg.save()
        # Zeitpunkt der Einrichtung – steuert u. a. den entschärften
        # Notbremse-Dialog in den ersten 24 Stunden (K1.3).
        self.engine.state_db.stat_set("setup_ts", str(time.time()))
        # Autostart genau einmal einrichten (1.0.8): Nach einer Paket-
        # Installation legt sonst niemand den Eintrag an und es läuft
        # nach dem nächsten Neustart keine Sicherung.
        autostart.einmal_einrichten(self.engine)
        self.engine.set_paused(False)
        self.engine.reload_config()
