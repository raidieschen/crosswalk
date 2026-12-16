"""Abnahmetests Crosswalk – lintian und Handbuchseiten zur Paketquelle
(1.0.7 Nachtrag 1, angepasst für ein Paket in 1.0.8) – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

1.0.8: ``crosswalk`` trägt die Paketquelle selbst ein. lintian meldet dann
``E: package-installs-apt-sources``; dafür gibt es genau eine begründete
Ausnahme. Sonst bleibt das Ziel: keine ``E:``/``W:``.
"""
from __future__ import annotations

import re
import shutil
import subprocess

import pytest

from test_abnahme_paketquelle import (  # noqa: F401  (Fixtures)
    pakete,
)
from test_abnahme_paket import deb, inhalt  # noqa: F401  (Fixtures)
from test_abnahme_paketpflege import (
    MAN_DE, MAN_EN, _abschnitte, _entpackt, _klartext,
)

OVERRIDE = "usr/share/lintian/overrides/crosswalk"
DATEIEN = {"en": "FILES", "de": "DATEIEN"}


# ============================================================= lintian
def test_genau_eine_begruendete_ausnahme(inhalt):
    p = inhalt / OVERRIDE
    assert p.is_file(), f"{OVERRIDE} fehlt im Paket"
    zeilen = [z.strip() for z in p.read_text(encoding="utf-8").splitlines() if z.strip()]
    regeln = [z for z in zeilen if not z.startswith("#")]
    assert len(zeilen) > len(regeln), "Begründung als Kommentarzeile fehlt"
    assert len(regeln) == 1, f"Nur eine Ausnahme erlaubt: {regeln}"
    assert re.fullmatch(r"crosswalk: package-installs-apt-sources(\s+\[.*\])?", regeln[0]), (
        f"Ausnahme nur für package-installs-apt-sources: {regeln[0]}")
    assert p.stat().st_mode & 0o777 == 0o644


def test_lintian_ohne_befund(pakete):
    lintian = shutil.which("lintian")
    if not lintian:
        pytest.skip("lintian fehlt – Prüfer führt es aus")
    r = subprocess.run([lintian, "--fail-on", "error,warning", str(pakete["crosswalk"])],
                       capture_output=True, text=True, timeout=600)
    befunde = [z for z in r.stdout.splitlines() if re.match(r"^[EW]: ", z)]
    assert r.returncode == 0 and not befunde, "lintian:\n" + "\n".join(
        befunde or [r.stdout[-800:], r.stderr[-800:]])


# ====================================================== Handbuchseiten
@pytest.mark.parametrize("sprache,rel", [("en", MAN_EN), ("de", MAN_DE)])
def test_handbuch_nennt_paketquelle(inhalt, sprache, rel):
    roff = _entpackt(inhalt, rel)
    text = _klartext(roff)
    dateien = _klartext(_abschnitte(roff).get(DATEIEN[sprache], ""))
    assert "/etc/apt/sources.list.d/crosswalk.sources" in dateien, (
        f"{sprache}: Quell-Eintrag fehlt unter {DATEIEN[sprache]}")
    assert "/etc/apt/keyrings/crosswalk.asc" in dateien, (
        f"{sprache}: Schlüssel fehlt unter {DATEIEN[sprache]}")
    assert re.search(r"apt purge crosswalk(?!-)", text), (
        f"{sprache}: wie man Paketquelle und Schlüssel wieder entfernt")


@pytest.mark.parametrize("sprache,rel,muster", [
    ("en", MAN_EN, r"restart"),
    ("de", MAN_DE, r"startet[^.]*\bneu\b|\bneu ?start"),
])
def test_handbuch_nennt_neustart(inhalt, sprache, rel, muster):
    text = _klartext(_entpackt(inhalt, rel))
    assert re.search(muster, text, re.IGNORECASE), (
        f"{sprache}: Selbst-Neustart nach einem Update nicht beschrieben")
