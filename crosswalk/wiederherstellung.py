# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Baum und Datenbank-Sätze für den Reiter „Wiederherstellung" (0.2.5).

Reine Datenlogik OHNE Zugriff auf den Sicherungsordner (Abschnitt 2a):
Alles rechnet auf dem „Universum" – einem Abbild der
Übertragungsliste (was ist gesichert) und der Stände-Tabelle (ältere
Stände, Papierkorb) aus der Zustandsdatenbank. Die Oberfläche und die
Abnahme nutzen ausschließlich die Methoden der Engine, die hierauf
aufbauen.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .config import META_DIR_NAME
from .i18n import _

# Begleitdateien von Programm-Datenbanken (Abschnitt 3a): Sie stehen
# nie als eigene Einträge im Baum, sondern als Satz an der Hauptdatei.
SATZ_ENDUNGEN = ("-wal", "-shm", "-journal")


@dataclass
class BaumEintrag:
    """Ein Knoten im Wiederherstellungs-Baum (Abschnitt 2)."""

    name: str
    rel: str
    typ: str                      # "ordner" | "datei" | "programmdaten" | "baustein"
    gesichert: bool = False       # liegt (aktuell) im Sicherungsordner
    staende: int = 0              # Anzahl älterer Stände
    papierkorb: int = 0           # Anzahl Papierkorb-Einträge
    satz: list[str] = field(default_factory=list)  # Begleitdateien (Namen)


def universum_aus(
    bestand: list[str], staende: list[dict]
) -> dict[str, tuple[bool, int, int]]:
    """Baut das Universum: ``rel → (gesichert, n_stände, n_papierkorb)``.

    ``bestand``: Übertragungsliste (Dateien im Sicherungsordner).
    ``staende``: Zeilen der Stände-Tabelle (art: „version"/„trash").
    Eine Datei ohne aktuellen Bestand, aber mit Ständen ist eine
    gelöschte Datei – sie bleibt an ihrem Originalort sichtbar.
    """
    uni: dict[str, list] = {}
    for rel in bestand:
        uni[rel] = [True, 0, 0]
    for eintrag in staende:
        platz = uni.setdefault(eintrag["rel_path"], [False, 0, 0])
        if eintrag["art"] == "version":
            platz[1] += 1
        elif eintrag["art"] == "trash":
            platz[2] += 1
    return {rel: (g, v, p) for rel, (g, v, p) in uni.items()}


def satz_stamm(name: str) -> str | None:
    """Ist ``name`` eine Begleitdatei (…-wal/…-shm/…-journal)? Dann
    liefert die Funktion den Namen der Hauptdatei, sonst ``None``."""
    for endung in SATZ_ENDUNGEN:
        if name.endswith(endung):
            return name[: -len(endung)]
    return None


def datei_eintrag(
    uni: dict[str, tuple[bool, int, int]], rel: str
) -> BaumEintrag:
    """BaumEintrag für EINE Datei aus dem Universum.

    Gemeinsame Erzeugerin für Baum (``kinder``) und Suche
    (``wiederherstellung_suche`) – 0.2.6 (2a): Ein Suchtreffer trägt
    dieselben Angaben wie derselbe Eintrag im Baum, weil beide aus
    derselben Funktion stammen. Begleitdateien von Datenbanken
    (-wal/-shm/-journal) stehen im Feld ``satz``, sofern sie im
    Universum sind – Haupt- und Begleitdatei liegen dabei immer im
    selben Ordner.
    """
    gesichert, n_staende, n_papierkorb = uni[rel]
    name = rel.rsplit("/", 1)[-1]
    prefix = rel[: len(rel) - len(name)]
    satz = sorted(
        (rel + endung)[len(prefix):]
        for endung in SATZ_ENDUNGEN
        if rel + endung in uni
    )
    return BaumEintrag(
        name=name,
        rel=rel,
        typ="datei",
        gesichert=gesichert,
        staende=n_staende,
        papierkorb=n_papierkorb,
        satz=satz,
    )


def kinder(
    uni: dict[str, tuple[bool, int, int]],
    ordner: str,
    *,
    versteckte: str = "zeigen",
) -> list[BaumEintrag]:
    """Direkte Kinder von ``ordner`` (``""`` = Wurzel) als BaumEintrag.

    ``versteckte``: „zeigen" (alle), „filtern" (Wurzel: keine Einträge
    mit Punkt am Anfang – die liegen unter „Programmdaten"), „nur"
    (umgekehrt: nur die versteckten – für den Programmdaten-Knoten).
    `.crosswalk` erscheint nie. Ordner kommen vor Dateien, beide
    alphabetisch (Groß-/Kleinschreibung egal). Begleitdateien von
    Datenbanken falten sich in das Feld ``satz`` ihrer Hauptdatei,
    sofern die Hauptdatei im selben Ordner steht (Abschnitt 3a).
    """
    prefix = f"{ordner}/" if ordner else ""
    ordner_namen: set[str] = set()
    dateien: dict[str, str] = {}  # Name → rel
    for rel in uni:
        if not rel.startswith(prefix):
            continue
        rest = rel[len(prefix):]
        if not rest:
            continue
        kopf, trenner, _rest = rest.partition("/")
        if kopf == META_DIR_NAME:
            continue  # interne Ablage nie anzeigen (2a)
        if versteckte != "zeigen":
            ist_versteckt = kopf.startswith(".")
            if versteckte == "filtern" and ist_versteckt:
                continue
            if versteckte == "nur" and not ist_versteckt:
                continue
        if trenner:
            ordner_namen.add(kopf)
        else:
            dateien[kopf] = rel

    # Satz-Faltung (3a): Begleitdateien nur, wenn die Hauptdatei im
    # selben Ordner (sichtbar) ist – sonst bleiben sie eigene Einträge.
    # Ihre Namen trägt die Hauptdatei im Feld ``satz`` (datei_eintrag).
    for name in list(dateien):
        stamm = satz_stamm(name)
        if stamm is not None and stamm in dateien:
            del dateien[name]

    eintraege = [
        BaumEintrag(
            name=name, rel=f"{prefix}{name}", typ="ordner", gesichert=True,
        )
        for name in sorted(ordner_namen, key=str.lower)
    ]
    for name in sorted(dateien, key=str.lower):
        eintraege.append(datei_eintrag(uni, dateien[name]))
    return eintraege


# ---------------------------------------------------------------------------
# 0.2.11 (C5): Vorauswahl und Art-Beschriftung der Stände-Liste.
# Reine Funktionen, damit die Regel ohne Oberfläche prüfbar ist – die
# Oberfläche MUSS genau diese benutzen (Arbeitsauftrag 0.2.11).
# ---------------------------------------------------------------------------
def vorauswahl_index(eintraege: list) -> int | None:
    """Welcher Stand ist vorgewählt, wenn eine Datei gewählt wird?

    ``eintraege`` ist die Liste aus ``SyncEngine.wiederherstellung_staende``
    (Objekte mit ``kind`` ∈ {"aktuell", "version", "trash"} und
    ``timestamp``).

    Gelöschte Datei (KEIN Eintrag ``aktuell``, aber mindestens ein
    ``trash``): der jüngste Papierkorb-Eintrag – das ist der letzte
    Inhalt vor dem Löschen. Ein „Älterer Stand" läge immer eine
    Speicherung davor; war der vorgewählt, holte „Wiederherstellen"
    die vorletzte Fassung zurück (Befund C5, Praxistest 0.2.10). Ein
    Eintrag ohne Zeitstempel gilt als der älteste; die Reihenfolge
    der Liste ist egal.

    Sonst (Datei vorhanden oder kein Papierkorb-Eintrag): wie bisher
    der erste „Ältere Stand", danach der aktuelle Stand, danach der
    erste Papierkorb-Eintrag. Leere Liste → ``None``.
    """
    if not eintraege:
        return None
    if not any(e.kind == "aktuell" for e in eintraege):
        papier = [i for i, e in enumerate(eintraege) if e.kind == "trash"]
        if papier:
            # Jüngster Papierkorb-Eintrag; None gilt als ältester.
            # Das Tupel vergleicht None nie mit einem Zeitstempel.
            return max(
                papier,
                key=lambda i: (eintraege[i].timestamp is not None,
                               eintraege[i].timestamp),
            )
    for gesucht in ("version", "aktuell", "trash"):
        for i, eintrag in enumerate(eintraege):
            if eintrag.kind == gesucht:
                return i
    return None


def stand_art_text(eintrag, eintraege: list) -> str:
    """Beschriftung der Art eines Standes in der Stände-Liste.

    ``aktuell`` → „Aktueller Stand auf dem NAS", ``version`` →
    „Älterer Stand", ``trash`` → „Im Papierkorb" – mit einer
    Ausnahme: Der vorgewählte Papierkorb-Eintrag einer gelöschten
    Datei (siehe :func:`vorauswahl_index`) heißt „Letzter Stand vor
    dem Löschen", damit klar ist, dass genau er den letzten Inhalt
    der Datei enthält (C5).
    """
    if eintrag.kind == "aktuell":
        return _("Aktueller Stand auf dem NAS")
    if eintrag.kind == "version":
        return _("Älterer Stand")
    wahl = vorauswahl_index(eintraege)
    if wahl is not None and eintraege[wahl] is eintrag:
        return _("Letzter Stand vor dem Löschen")
    return _("Im Papierkorb")
