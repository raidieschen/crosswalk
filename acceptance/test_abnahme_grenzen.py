"""Abnahmetests Crosswalk 1.0.1 – ehrliche Einleitung zu „Bekannte
Grenzen“ und kein Überversprechen im CHANGELOG – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befund aus der Prüfung von 1.0.0: Der Abschnitt „Bekannte Grenzen“
begann mit „sie sind Absicht oder stehen auf dem Plan, keiner davon
gefährdet deine gesicherten Dateien“. Beides stimmt nicht: Punkt 7
(beschädigte Datei überdauert die älteren Stände), Punkt 5 („Alles
aktuell“, obwohl nichts ankommt) und Punkt 2 (Programmdaten passen
nicht zueinander) betreffen sehr wohl die Sicherung; Punkt 5 und 6 sind
weder Absicht noch eingeplant. Der CHANGELOG-Eintrag 1.0.0 versprach
einen „Hänger-Wächter ohne Fehlalarme“ – belegt ist ein Wächter, nicht
die Abwesenheit jedes Fehlalarms.
"""
from __future__ import annotations

import re
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent


def _text(rel: str) -> str:
    return (WURZEL / rel).read_text(encoding="utf-8")


def _grenzen() -> tuple[str, list[str]]:
    """Einleitung (Text vor dem ersten Listenpunkt) und Listenpunkte."""
    text = _text("README.md")
    m = re.search(r"^#{2,3}\s*Bekannte Grenzen\s*$", text, re.MULTILINE)
    assert m, "README: Abschnitt „## Bekannte Grenzen“ fehlt"
    rest = text[m.end():]
    n = re.search(r"^#{1,2}\s", rest, re.MULTILINE)
    abschnitt = rest[: n.start()] if n else rest
    erster = re.search(r"^\s*\d+\.\s+\S", abschnitt, re.MULTILINE)
    assert erster, "„Bekannte Grenzen“ ohne nummerierte Liste"
    einleitung = abschnitt[: erster.start()]
    punkte = re.split(r"^\s*\d+\.\s+", abschnitt[erster.start():],
                      flags=re.MULTILINE)[1:]
    return einleitung, punkte


def test_einleitung_verharmlost_nicht():
    einleitung, _ = _grenzen()
    flach = " ".join(einleitung.split())
    for muster, grund in (
        (r"gefährd", "behauptet, die Grenzen gefährdeten die Sicherung nicht"),
        (r"Absicht", "nennt die Grenzen „Absicht“"),
        (r"\bPlan\b", "nennt alle Grenzen eingeplant"),
        (r"\bkeine[rs]?\s+davon\b", "spricht pauschal alle Punkte frei"),
    ):
        assert not re.search(muster, flach, re.IGNORECASE), (
            f"Einleitung zu „Bekannte Grenzen“ {grund}: {flach!r}")


def test_einleitung_ohne_versionsnummer():
    """Die Nummer veraltet mit jeder Lieferung; der Stand steht oben."""
    einleitung, _ = _grenzen()
    assert not re.search(r"\d+\.\d+\.\d+", einleitung), (
        f"Einleitung nennt eine Versionsnummer: {' '.join(einleitung.split())!r}")


def test_alle_acht_grenzen_bleiben_stehen():
    _, punkte = _grenzen()
    assert len(punkte) == 8, (
        f"„Bekannte Grenzen“ hat {len(punkte)} Punkte, erwartet unverändert 8")
    text = " ".join(" ".join(punkte).split())
    for stichwort in ("1.1", "Programmdaten", "2,5 Stunden",
                      "ununterbrochen", "Alles aktuell", "Fortschrittsbalken",
                      "beschädigte", "Windows"):
        assert stichwort in text, f"„Bekannte Grenzen“: „{stichwort}“ fehlt"


def test_changelog_verspricht_keine_fehlalarmfreiheit():
    """Geprüft wird der Eintrag 1.0.0; der Eintrag 1.0.1 darf die
    gestrichene Wendung als Korrektur zitieren."""
    text = _text("CHANGELOG.md")
    m = re.search(r"^##\s*1\.0\.0\b.*$", text, re.MULTILINE)
    assert m, "CHANGELOG: Eintrag „## 1.0.0“ fehlt"
    ende = re.search(r"^##\s*\d", text[m.end():], re.MULTILINE)
    eintrag = text[m.end(): m.end() + ende.start()] if ende else text[m.end():]
    treffer = re.search(r"ohne\s+Fehlalarm", eintrag, re.IGNORECASE)
    assert not treffer, (
        "CHANGELOG 1.0.0 verspricht „ohne Fehlalarme“ – belegt ist nur der "
        "Wächter")


def test_changelog_1_0_1_nennt_die_korrektur():
    text = _text("CHANGELOG.md")
    m = re.search(r"^##\s*1\.0\.1\b.*$", text, re.MULTILINE)
    assert m, "CHANGELOG: Eintrag „## 1.0.1“ fehlt"
    ende = re.search(r"^##\s*\d", text[m.end():], re.MULTILINE)
    eintrag = text[m.end(): m.end() + ende.start()] if ende else text[m.end():]
    assert "Bekannte Grenzen" in eintrag, (
        "CHANGELOG 1.0.1 nennt die Korrektur an „Bekannte Grenzen“ nicht")
