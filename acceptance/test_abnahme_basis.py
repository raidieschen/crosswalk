"""Abnahmetests Crosswalk – Versionsnummer und Dokumentation (Stand
0.2.8) – gestellt vom Prüfer. Nicht verändern.

0.2.3 (Abschnitt V des Arbeitsauftrags): Jede Lieferung trägt eine
eigene, fortlaufende Versionsnummer. Bei jeder künftigen Lieferung
setzt der Prüfer hier nur ``VERSION`` und ``VORGAENGER`` neu."""
from __future__ import annotations

import re
from pathlib import Path

import crosswalk

WURZEL = Path(__file__).resolve().parent.parent
VERSION = "1.0.2"
VORGAENGER = "1.0.1"

# Begriffe, die in Anwender-Dokumentation nicht (mehr) vorkommen dürfen:
# veraltete Technik, alter Name, Herstellerbindung, Fachbegriffe statt
# der festgelegten Klartext-Begriffe.
# 1.0.0: Die alte Zählung vor der Beta lief bis 2.1.x. Seit 1.0.0 sind
# Nummern „1.x“ wieder gültig; verboten bleibt nur die alte 2.x-Reihe.
VERBOTEN = [
    r"\bPySide", r"\bQt\b", r"SynoSync", r"\bSynology Drive\b",
    r"Crosswalk\s+2\.\d", r"[Vv]ersion\s+2\.\d",
]


def _text(rel: str) -> str:
    p = WURZEL / rel
    assert p.is_file(), f"{rel} fehlt"
    return p.read_text(encoding="utf-8")


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(t) for t in text.split("."))


def test_versionsnummer_ist_die_neue():
    assert crosswalk.__version__ == VERSION, (
        f"__version__ ist {crosswalk.__version__}, erwartet {VERSION}")


def test_versionsnummer_hat_genau_drei_stellen():
    assert re.fullmatch(r"\d+\.\d+\.\d+", crosswalk.__version__), (
        "Schema ist MAJOR.MINOR.PATCH – keine vierte Stelle, keine Zusätze")


def test_version_aus_der_kommandozeile():
    import subprocess
    import sys
    aus = subprocess.run(
        [sys.executable, "-m", "crosswalk", "--version"],
        cwd=WURZEL, capture_output=True, text=True, timeout=60,
    )
    assert aus.stdout.strip() == f"Crosswalk {VERSION}", (
        f"--version liefert „{aus.stdout.strip() or aus.stderr.strip()}“")


def test_changelog_ist_fortlaufend():
    """Jede Version genau einmal, neueste oben, streng absteigend –
    und der Vorgänger steht direkt darunter (keine Lieferung ohne
    eigenen Eintrag, keine Lücke, keine Nummer doppelt)."""
    text = _text("CHANGELOG.md")
    nummern = re.findall(r"^##\s*\[?(\d+\.\d+\.\d+)", text, re.MULTILINE)
    assert len(nummern) == len(set(nummern)), (
        f"Versionsnummer mehrfach im CHANGELOG: {nummern}")
    assert nummern == sorted(nummern, key=_v, reverse=True), (
        f"CHANGELOG nicht absteigend sortiert: {nummern}")
    assert nummern[:2] == [VERSION, VORGAENGER], (
        f"Erwartet {VERSION}, darunter {VORGAENGER} – vorhanden: {nummern[:2]}")


def test_abnahmeprotokoll_zur_version():
    docs = WURZEL / "docs"
    aktuell = sorted(p.name for p in docs.glob("ABNAHMEPROTOKOLL-*.md"))
    assert aktuell == [f"ABNAHMEPROTOKOLL-{VERSION}.md"], (
        f"In docs/ gehört genau das Protokoll zu {VERSION}, "
        f"ältere nach docs/historie/ – vorhanden: {aktuell}")
    assert (docs / "historie" / f"ABNAHMEPROTOKOLL-{VORGAENGER}.md").is_file(), (
        f"Protokoll {VORGAENGER} nicht in docs/historie/ aufbewahrt")
    kopf = _text(f"docs/ABNAHMEPROTOKOLL-{VERSION}.md").splitlines()[0]
    assert VERSION in kopf, f"Überschrift nennt {VERSION} nicht: {kopf}"


def test_changelog_beginnt_mit_der_basisversion():
    text = _text("CHANGELOG.md")
    erste = re.search(r"^##\s*\[?(\d+\.\d+\.\d+)", text, re.MULTILINE)
    assert erste and erste.group(1) == VERSION, "Oberster CHANGELOG-Eintrag ist nicht " + VERSION
    assert not re.search(r"^##\s*\[?2\.", text, re.MULTILINE), (
        "Alte 2.x-Einträge gehören in docs/historie/, nicht in den aktuellen CHANGELOG")


def test_historie_ist_aufbewahrt_nicht_geloescht():
    hist = WURZEL / "docs" / "historie"
    assert hist.is_dir(), "docs/historie/ fehlt"
    assert any(hist.glob("CHANGELOG*")), "Bisheriger CHANGELOG nicht in docs/historie/ aufbewahrt"


def test_anwender_dokumentation_ist_aktuell():
    dateien = ["README.md", "docs/KONFIGURATION.md", "docs/ARCHITEKTUR.md"]
    for rel in dateien:
        text = _text(rel)
        assert VERSION in text or rel != "README.md", f"README nennt die Version {VERSION} nicht"
        for muster in VERBOTEN:
            treffer = re.search(muster, text)
            assert not treffer, f"{rel}: veralteter Begriff „{treffer.group(0)}“"


def test_konfigurationsreferenz_ist_vollstaendig():
    from crosswalk.config import DEFAULTS
    text = _text("docs/KONFIGURATION.md")
    fehlend = [k for k in DEFAULTS if f"`{k}`" not in text]
    assert not fehlend, f"In docs/KONFIGURATION.md nicht beschrieben: {fehlend}"
