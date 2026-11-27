"""Abnahmetests Crosswalk 0.2.11 – Vorauswahl bei gelöschten Dateien (C5) – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befund C5 (Praxistest 0.2.10, 24.11.2026, zweimal nachgestellt): Bei
einer GELÖSCHTEN Datei war rechts der neueste „Ältere Stand“ vorgewählt,
nicht der Papierkorb-Eintrag. Der Papierkorb-Eintrag ist aber der letzte
Inhalt vor dem Löschen; ein älterer Stand ist immer eine Speicherung
zurück. Ein Klick auf „Wiederherstellen“ holte so die vorletzte Fassung
(Belege: 11,1 KB im Papierkorb, vorgewählt 10,5 KB).

Die Regel wird als reine Funktion in ``crosswalk.wiederherstellung``
verlangt, damit sie ohne Oberfläche prüfbar ist; die Oberfläche MUSS
genau diese Funktionen benutzen:

  vorauswahl_index(eintraege) -> int | None
  stand_art_text(eintrag, eintraege) -> str

``eintraege`` ist die Liste aus ``SyncEngine.wiederherstellung_staende``
(Objekte mit ``kind`` ∈ {"aktuell","version","trash"} und ``timestamp``).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import crosswalk.wiederherstellung as W


def vorauswahl_index(eintraege):
    return W.vorauswahl_index(eintraege)


def stand_art_text(eintrag, eintraege):
    return W.stand_art_text(eintrag, eintraege)


@dataclass
class E:
    kind: str
    timestamp: datetime | None
    size: int = 1000
    rel_path: str = "Dokumente/a.odt"
    file: Path = Path("/x")


def t(hhmm: str) -> datetime:
    h, m = hhmm.split(":")
    return datetime(2026, 11, 24, int(h), int(m))


# --------------------------------------------------------- Vorauswahl
def test_geloescht_papierkorb_ist_vorgewaehlt():
    """Der Fall aus dem Praxistest: Papierkorb 15:04, Stände 15:02/15:01."""
    e = [E("trash", t("15:04"), 11100), E("version", t("15:02"), 10500),
         E("version", t("15:01"), 10000), E("version", t("15:01"), 8100)]
    assert vorauswahl_index(e) == 0


def test_geloescht_neuester_papierkorb_auch_wenn_nicht_vorn():
    """Reihenfolge der Liste darf die Wahl nicht bestimmen – maßgeblich
    ist der jüngste Papierkorb-Eintrag."""
    e = [E("version", t("15:02")), E("trash", t("14:00")),
         E("trash", t("15:04")), E("version", t("13:00"))]
    assert vorauswahl_index(e) == 2


def test_geloescht_ohne_papierkorb_neuester_stand():
    e = [E("version", t("15:02")), E("version", t("15:01"))]
    assert vorauswahl_index(e) == 0


def test_vorhanden_bleibt_neuester_aelterer_stand():
    """Vorhandene Datei: unverändert der neueste ältere Stand (0.2.6)."""
    e = [E("aktuell", t("15:10")), E("version", t("15:02")),
         E("version", t("15:01"))]
    assert vorauswahl_index(e) == 1


def test_vorhanden_mit_altem_papierkorb_bleibt_beim_staende():
    """Datei wurde früher gelöscht und neu angelegt: es gibt einen
    aktuellen Stand – dann gilt die Regel für vorhandene Dateien."""
    e = [E("aktuell", t("15:10")), E("trash", t("15:05")),
         E("version", t("15:02"))]
    assert vorauswahl_index(e) == 2


def test_vorhanden_ohne_staende_aktueller_stand():
    assert vorauswahl_index([E("aktuell", t("15:10"))]) == 0


def test_leer():
    assert vorauswahl_index([]) is None


def test_papierkorb_ohne_zeitstempel_verliert_gegen_datierten():
    e = [E("trash", None), E("trash", t("15:04"))]
    assert vorauswahl_index(e) == 1


# --------------------------------------------------------- Beschriftung
def test_beschriftung_geloescht():
    e = [E("trash", t("15:04")), E("trash", t("14:00")),
         E("version", t("15:02"))]
    assert stand_art_text(e[0], e) == "Letzter Stand vor dem Löschen"
    assert stand_art_text(e[1], e) == "Im Papierkorb"
    assert stand_art_text(e[2], e) == "Älterer Stand"


def test_beschriftung_vorhanden():
    e = [E("aktuell", t("15:10")), E("trash", t("15:05")),
         E("version", t("15:02"))]
    assert stand_art_text(e[0], e) == "Aktueller Stand auf dem NAS"
    assert stand_art_text(e[1], e) == "Im Papierkorb"
    assert stand_art_text(e[2], e) == "Älterer Stand"


def test_vorgewaehlter_eintrag_traegt_die_eindeutige_beschriftung():
    """Was vorgewählt ist, heißt bei gelöschten Dateien auch so."""
    e = [E("version", t("15:02")), E("trash", t("15:04")),
         E("version", t("15:01"))]
    i = vorauswahl_index(e)
    assert stand_art_text(e[i], e) == "Letzter Stand vor dem Löschen"
