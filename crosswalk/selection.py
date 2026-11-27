# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Auswahlmodell (Abschnitt 2): Was wird gesichert?

Die Grundregel, die jeder versteht:

    Was du im Dateimanager siehst, wird gesichert. Was versteckt ist,
    gehört Programmen und wird nicht gesichert – außer den
    Programmdaten, die du ausdrücklich ankreuzt.

Prüfreihenfolge von ``is_selected``:

1. Interne Pfade (.crosswalk, eigene Config/Daten, .SynologyDrive) → nie.
2. Oberste Ebene sichtbar → gesichert, außer abgewählt
   (``excluded_toplevel``) oder eine Markierungsdatei (.nobackup /
   CACHEDIR.TAG) liegt in einem übergeordneten Ordner.
3. Oberste Ebene versteckt → nicht gesichert, außer ein aktivierter
   Programmdaten-Baustein deckt den Pfad ab.
4. Danach greifen die allgemeinen Ausschlüsse (macht die Engine).

„Versteckt“ zählt NUR auf oberster Ebene: Versteckte Dateien innerhalb
sichtbarer Ordner (Obsidian-Vaults, .git, .gitignore …) werden ganz
normal gesichert.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from . import presets as _presets

#: Markierungsdateien, die einen Ordner von der Sicherung ausnehmen
#: (.nobackup = von Hand angelegt, CACHEDIR.TAG = Freedesktop-Standard,
#: wird von vielen Programmen selbst in ihre Cache-Ordner gelegt).
MARKER_FILES = (".nobackup", "CACHEDIR.TAG")

#: Pfade auf oberster Ebene, die niemals gesichert werden (Regel 1).
INTERNAL_TOPLEVEL = (".crosswalk", ".SynologyDrive")


class SelectionModel:
    """Beantwortet für eine Quelle: Welche Dateien werden gesichert?

    Wird bei jeder Konfigurationsänderung neu gebaut (reload_config) –
    die Erkennung der Baustein-Wurzeln kostet ein paar stat-Aufrufe und
    darf nicht bei jedem Datei-Ereignis laufen.
    """

    def __init__(
        self,
        source: Path,
        excluded_toplevel: list[str] | None = None,
        enabled_presets: list[str] | None = None,
        respect_nobackup: bool = True,
        internal_prefixes: list[str] | None = None,
    ):
        self.source = Path(source)
        self.excluded_toplevel = set(excluded_toplevel or [])
        self.enabled_presets = list(enabled_presets or [])
        self.respect_nobackup = respect_nobackup
        self.internal_prefixes = list(internal_prefixes or [])
        # Marker-Cache: Ordner → (hat_marker, Zeitpunkt). Marker-Dateien
        # ändern sich selten; bei eigenen Ereignissen wird gezielt
        # verworfen (siehe invalidate_marker_cache).
        self._marker_cache: dict[str, tuple[bool, float]] = {}
        self._marker_ttl = 30.0
        self._clock = time.monotonic  # austauschbar für Tests
        # Erkannte Baustein-Wurzeln einmalig bestimmen (Festplattenzugriff
        # pro Wurzel – nicht pro Datei-Ereignis wiederholen, M2).
        self._preset_wurzeln: list[tuple[dict, dict]] = []
        for preset_id in self.enabled_presets:
            preset = _presets.get_preset(preset_id)
            if not preset:
                continue
            for wurzel in _presets.erkannte_wurzeln(preset, self.source):
                self._preset_wurzeln.append((preset, wurzel))
        # M2: Gruppenmitgliedschaften hängen nur von Pfad + Baustein-
        # Definition ab – einmal rechnen, dann aus dem Gedächtnis
        # bedienen (steht im heißen Pfad jedes Übertragungslaufs).
        self._gruppen_cache: dict[str, list[str]] = {}

    # ------------------------------------------------------------ Regelwerk
    def is_selected(self, rel: str) -> bool:
        """Zentrale Auswahlfrage: Wird diese Datei gesichert?

        ``rel`` ist relativ zur Quelle (Engine-Konvention: os.sep-getrennt).
        """
        rel = rel.replace(os.sep, "/").strip("/")
        if not rel or rel == ".":
            return False
        first = rel.split("/")[0]
        # Regel 1: Interne Pfade niemals.
        if first in INTERNAL_TOPLEVEL:
            return False
        for prefix in self.internal_prefixes:
            prefix = prefix.replace(os.sep, "/").strip("/")
            if prefix and (rel == prefix or rel.startswith(prefix + "/")):
                return False
        # Regel 0 (H1): Ein Baustein-Treffer gewinnt IMMER – auch gegen
        # abgewählte sichtbare Ordner (Standard: „snap“) und gegen
        # Markierungsdateien. Der Baustein ist eine ausdrückliche,
        # positive Auswahl durch den Nutzer.
        if self._preset_match(rel):
            return True
        if first.startswith("."):
            # Regel 3: Versteckt auf oberster Ebene → nur via Baustein.
            return False
        # Regel 2: Sichtbar auf oberster Ebene.
        if first in self.excluded_toplevel:
            return False
        if self.respect_nobackup and self._marker_in_kette(rel):
            return False
        return True

    # Alias mit der Semantik „gehört zur aktuellen Auswahl" – die
    # Löscherkennung am Ziel darf nur innerhalb der Auswahl greifen
    # (Abschnitt 7: abgewählte Daten sind KEINE Löschungen).
    def covers(self, rel: str) -> bool:
        return self.is_selected(rel)

    def _preset_match(self, rel: str) -> bool:
        for _preset, wurzel in self._preset_wurzeln:
            if _presets.wurzel_matcht(_preset, wurzel, rel):
                return True
        return False

    # ------------------------------------------------------------ Marker
    def _marker_in_kette(self, rel: str) -> bool:
        """Liegt in einem übergeordneten Ordner eine Markierungsdatei?"""
        teile = rel.split("/")[:-1]  # nur Ordner, nicht die Datei selbst
        pfad = self.source
        for teil in teile:
            pfad = pfad / teil
            if self._hat_marker(pfad):
                return True
        return False

    def _hat_marker(self, ordner: Path) -> bool:
        key = str(ordner)
        cached = self._marker_cache.get(key)
        if cached and self._clock() - cached[1] < self._marker_ttl:
            return cached[0]
        gefunden = False
        try:
            for name in MARKER_FILES:
                if (ordner / name).exists():
                    gefunden = True
                    break
        except OSError:
            gefunden = False
        self._marker_cache[key] = (gefunden, self._clock())
        return gefunden

    def invalidate_marker_cache(self, rel: str | None = None) -> None:
        """Nach Änderungen an Markierungsdateien aufrufen."""
        if rel is None:
            self._marker_cache.clear()
            return
        key = str(self.source / rel.replace(os.sep, "/"))
        self._marker_cache.pop(key, None)
        self._marker_cache.pop(str(Path(key).parent), None)

    @staticmethod
    def ist_markerdatei(rel: str) -> bool:
        return rel.replace(os.sep, "/").rsplit("/", 1)[-1] in MARKER_FILES

    # ------------------------------------------------------------ Gruppen
    def gruppenmitglieder(self, rel: str) -> list[str]:
        """Dateien, die mit ``rel`` zwingend gemeinsam gesichert werden.

        Ergebnisse werden im Modell zwischengespeichert (M2) – das
        Modell wird ohnehin bei jeder Konfigurationsänderung neu
        gebaut."""
        rel_norm = rel.replace(os.sep, "/")
        if rel_norm not in self._gruppen_cache:
            self._gruppen_cache[rel_norm] = _presets.gruppenmitglieder(
                rel_norm, self.source, self.enabled_presets
            )
        return self._gruppen_cache[rel_norm]

    # ------------------------------------------------------------ Übersicht
    def sichtbare_eintraege(self) -> list[tuple[str, bool]]:
        """Sichtbare Einträge der obersten Ebene: [(name, ist_ordner)]."""
        result = []
        try:
            for eintrag in sorted(
                self.source.iterdir(), key=lambda p: p.name.lower()
            ):
                if eintrag.name.startswith("."):
                    continue
                result.append((eintrag.name, eintrag.is_dir()))
        except OSError:
            pass
        return result

    def ausgewaehlte_ordner(self) -> list[str]:
        """Sichtbare Ordner der obersten Ebene, die gesichert werden."""
        return [
            name
            for name, ist_ordner in self.sichtbare_eintraege()
            if ist_ordner
            and name not in self.excluded_toplevel
            and not (
                self.respect_nobackup and self._hat_marker(self.source / name)
            )
        ]

    def aktive_bausteine(self) -> list[dict]:
        """Aktivierte UND erkannte Bausteine (für Status/Übersicht)."""
        result = []
        for preset_id in self.enabled_presets:
            preset = _presets.get_preset(preset_id)
            if preset and _presets.ist_erkannt(preset, self.source):
                result.append(preset)
        return result

    def zusammenfassung(self) -> tuple[int, int]:
        """(Anzahl gesicherter Ordner, Anzahl aktiver Bausteine)."""
        return len(self.ausgewaehlte_ordner()), len(self.aktive_bausteine())

    def scan_wurzeln(self) -> list[tuple[str, str]]:
        """Startpunkte für den Vollabgleich: [(art, rel_pfad)].

        art: „baum"  – sichtbarer Ordner, komplett mit Marker-Pruning
             „datei" – lose sichtbare Datei auf oberster Ebene
             „baustein:<id>" – Dateien eines Bausteins (Positivliste)
        """
        wurzeln: list[tuple[str, str]] = []
        for name, ist_ordner in self.sichtbare_eintraege():
            if name in self.excluded_toplevel:
                continue
            if ist_ordner:
                if self.respect_nobackup and self._hat_marker(
                    self.source / name
                ):
                    continue
                wurzeln.append(("baum", name))
            else:
                wurzeln.append(("datei", name))
        for preset in self.aktive_bausteine():
            wurzeln.append((f"baustein:{preset['id']}", ""))
        return wurzeln


#: Modul-Funktion gemäß Arbeitsauftrag Abschnitt 2 – bequemer Einstieg
#: für Einzelfragen (baut jeweils ein Modell; für viele Aufrufe das
#: Modell halten und wiederverwenden).
def is_selected(
    rel_path: str,
    source: Path,
    excluded_toplevel: list[str] | None = None,
    enabled_presets: list[str] | None = None,
    respect_nobackup: bool = True,
) -> bool:
    model = SelectionModel(
        source,
        excluded_toplevel=excluded_toplevel,
        enabled_presets=enabled_presets,
        respect_nobackup=respect_nobackup,
    )
    return model.is_selected(rel_path)
