"""Abnahmetests Crosswalk 1.0.7, Nachtrag 1 – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befunde (Prüfer, 11.12.2026, Lieferung 1.0.7-1):

1. lintian auf ``crosswalk-apt-source_1.0-1_all.deb`` meldet
   ``W: initial-upload-closes-no-bugs``. Ziel des Auftrags war: beide
   Pakete ohne ``E:``/``W:``. Lücke im Abnahmepaket (lintian lief nur für
   ``crosswalk``) und im Auftrag (Ausnahmedatei „optional“).
2. Die Handbuchseiten erwähnen weder die Paketquelle noch den
   Selbst-Neustart nach einem Update.

Festlegung (Stefan, 11.12.2026): 1.0.7 wird ein sauberer Stand; erst
danach wird hochgeladen. Versionen bleiben ``1.0.7-1`` und ``1.0-1`` –
beide Pakete sind noch nirgends veröffentlicht.
"""
from __future__ import annotations

import re
import shutil
import subprocess

import pytest

from test_abnahme_paketquelle import (  # noqa: F401  (Fixtures)
    pakete, quelle_inhalt,
)
from test_abnahme_paket import deb, inhalt  # noqa: F401  (Fixtures)
from test_abnahme_paketpflege import (
    MAN_DE, MAN_EN, _abschnitte, _entpackt, _klartext,
)

OVERRIDE = "usr/share/lintian/overrides/crosswalk-apt-source"
DATEIEN = {"en": "FILES", "de": "DATEIEN"}


# ============================================================= lintian
def test_apt_source_ausnahme_nur_fuer_itp(quelle_inhalt):
    """Genau eine begründete Ausnahme: das ITP-Verfahren des
    Debian-Archivs (``Closes:`` im ersten Eintrag) gilt hier nicht."""
    p = quelle_inhalt / OVERRIDE
    assert p.is_file(), f"{OVERRIDE} fehlt im Paket"
    zeilen = [z.strip() for z in p.read_text(encoding="utf-8").splitlines() if z.strip()]
    kommentare = [z for z in zeilen if z.startswith("#")]
    regeln = [z for z in zeilen if not z.startswith("#")]
    assert kommentare, "Begründung als Kommentarzeile fehlt"
    assert len(regeln) == 1, f"Nur eine Ausnahme erlaubt: {regeln}"
    assert re.fullmatch(r"crosswalk-apt-source: initial-upload-closes-no-bugs(\s+\[.*\])?",
                        regeln[0]), f"Ausnahme nur für initial-upload-closes-no-bugs: {regeln[0]}"
    modus = p.stat().st_mode & 0o777
    assert modus == 0o644


@pytest.mark.parametrize("paket", ["crosswalk", "crosswalk-apt-source"])
def test_lintian_beide_pakete(pakete, paket):
    lintian = shutil.which("lintian")
    if not lintian:
        pytest.skip("lintian fehlt – Prüfer führt es aus")
    r = subprocess.run([lintian, "--fail-on", "error,warning", str(pakete[paket])],
                       capture_output=True, text=True, timeout=600)
    befunde = [z for z in r.stdout.splitlines() if re.match(r"^[EW]: ", z)]
    assert r.returncode == 0 and not befunde, f"lintian {paket}:\n" + "\n".join(
        befunde or [r.stdout[-800:], r.stderr[-800:]])


# ====================================================== Handbuchseiten
@pytest.mark.parametrize("sprache,rel", [("en", MAN_EN), ("de", MAN_DE)])
def test_handbuch_nennt_paketquelle(inhalt, sprache, rel):
    roff = _entpackt(inhalt, rel)
    text = _klartext(roff)
    dateien = _klartext(_abschnitte(roff).get(DATEIEN[sprache], ""))
    assert "/etc/apt/sources.list.d/crosswalk.sources" in dateien, (
        f"{sprache}: Quell-Eintrag fehlt unter {DATEIEN[sprache]}")
    assert "crosswalk-apt-source" in dateien, (
        f"{sprache}: {DATEIEN[sprache]} nennt nicht, woher der Quell-Eintrag kommt")
    assert "apt purge crosswalk-apt-source" in text, (
        f"{sprache}: wie man Paketquelle und Schlüssel wieder entfernt")


@pytest.mark.parametrize("sprache,rel,muster", [
    ("en", MAN_EN, r"restart"),
    ("de", MAN_DE, r"startet[^.]*\bneu\b|\bneu ?start"),
])
def test_handbuch_nennt_neustart(inhalt, sprache, rel, muster):
    text = _klartext(_entpackt(inhalt, rel))
    assert re.search(muster, text, re.IGNORECASE), (
        f"{sprache}: Selbst-Neustart nach einem Update nicht beschrieben")
