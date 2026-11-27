"""Abnahmetests Crosswalk 0.3.0 – Lizenz und „Über Crosswalk“ (A5) –
gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden. Hält der
Entwickler einen Test für falsch, begründet er das im Abnahmeprotokoll.

Festlegungen (Arbeitsauftrag 0.3.0, Abschnitt 4):

* Lizenz GPL-3.0-or-later, Volltext in ``LICENSE`` (Paketwurzel).
* Jede Quelldatei unter ``crosswalk/`` trägt in den ersten drei Zeilen
  ``SPDX-License-Identifier: GPL-3.0-or-later`` und
  ``SPDX-FileCopyrightText: … Stefan Fehr``.
* ``crosswalk.ueber.ueber_info()`` liefert die Angaben des
  Über-Fensters als reine Daten (ohne GTK prüfbar).
* Nachtrag 25.11.2026 (Stefan): In der Anwendung steht nur
  „© 2026 Stefan Fehr · Entwickelt mit KI-Unterstützung (…)“. Keine
  Werkzeugnamen (Kimi, Moonshot, Claude, Anthropic) in den Über-Daten,
  in keiner Sprache. Der genaue Wortlaut des KI-Hinweises wird nicht
  geprüft (Bildschirmfotos + Durchsicht Prüfer).
"""
from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest

import crosswalk

WURZEL = Path(__file__).resolve().parent.parent
PAKET = WURZEL / "crosswalk"
SPDX = "SPDX-License-Identifier: GPL-3.0-or-later"
ENTWICKLER = "Stefan Fehr"
COPYRIGHT = "© 2026 Stefan Fehr"
WERKZEUGE = ("Kimi", "Moonshot", "Claude", "Anthropic")


def _ueber():
    return importlib.import_module("crosswalk.ueber")


@pytest.fixture
def sauber(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "de")
    yield
    try:
        importlib.import_module("crosswalk.i18n").aktivieren("de")
    except ImportError:
        pass  # Modul fehlt – der Test selbst ist schon rot


# ================================================================ Lizenz
def test_lizenzdatei_ist_der_gplv3_volltext():
    p = WURZEL / "LICENSE"
    assert p.is_file(), "LICENSE fehlt in der Paketwurzel"
    t = p.read_text(encoding="utf-8")
    for teil in ("GNU GENERAL PUBLIC LICENSE", "Version 3, 29 June 2007",
                 "TERMS AND CONDITIONS", "END OF TERMS AND CONDITIONS",
                 "How to Apply These Terms to Your New Programs"):
        assert teil in t, f"LICENSE: „{teil}“ fehlt"
    assert len(t) > 30000, "LICENSE ist kein Volltext"


def test_jede_quelldatei_traegt_spdx_kopf():
    ohne = []
    for datei in sorted(PAKET.rglob("*.py")):
        kopf = "\n".join(datei.read_text(encoding="utf-8").splitlines()[:3])
        if SPDX not in kopf or not re.search(
                rf"SPDX-FileCopyrightText:.*{ENTWICKLER}", kopf):
            ohne.append(str(datei.relative_to(WURZEL)))
    assert not ohne, f"{len(ohne)} Dateien ohne SPDX-Kopf: {ohne[:10]}"


def test_alter_lizenzvermerk_ist_weg():
    funde = [str(p.relative_to(WURZEL))
             for p in [*PAKET.rglob("*.py"), WURZEL / "README.md"]
             if re.search(r"[Aa]lle Rechte vorbehalten|Privates Projekt",
                          p.read_text(encoding="utf-8"))]
    assert not funde, f"Alter Vermerk noch in: {funde}"


def test_readme_nennt_die_lizenz():
    t = (WURZEL / "README.md").read_text(encoding="utf-8")
    assert "GPL-3.0-or-later" in t and "LICENSE" in t


# ========================================================= Über Crosswalk
def test_ueber_info_angaben():
    info = _ueber().ueber_info()
    assert info["name"] == "Crosswalk"
    assert info["version"] == crosswalk.__version__
    assert ENTWICKLER in info["entwickler"]
    assert info["copyright"].strip() == COPYRIGHT, (
        f"copyright ist „{info['copyright']}“, erwartet „{COPYRIGHT}“")
    assert info["ki"].strip(), "KI-Hinweis fehlt"
    assert info["lizenz"] == "GPL-3.0-or-later"
    assert info["lizenz_url"] == "https://www.gnu.org/licenses/gpl-3.0.html"
    assert info["kommentar"].strip()


def test_ueber_info_wird_uebersetzt(sauber):
    i18n = importlib.import_module("crosswalk.i18n")
    infos = {}
    for sprache in ("de", "en", "fr", "es"):
        i18n.aktivieren(sprache)
        infos[sprache] = _ueber().ueber_info()
    de = infos["de"]
    for sprache in ("en", "fr", "es"):
        andere = infos[sprache]
        assert andere["ki"] != de["ki"] and andere["kommentar"] != de["kommentar"], (
            f"Über-Texte bleiben auf {sprache} deutsch")
    funde = [(sprache, feld, wert)
             for sprache, info in infos.items()
             for feld, wert in info.items()
             if isinstance(wert, str)
             and any(w.lower() in wert.lower() for w in WERKZEUGE)]
    assert not funde, (
        f"Werkzeugnamen gehören nicht in die Anwendung (Nachtrag 25.11.2026): {funde}")


def test_ueber_fenster_nutzt_die_daten_und_gpl():
    """0.3.3 (Stefan, 25.11.2026): eigenes Über-Fenster auf einer Seite
    statt Adw.AboutWindow mit Unterseiten „Details“/„Rechtliches“. Die
    GPL steht als Link im Text (geprüft in test_abnahme_ueber.py)."""
    quelle = (PAKET / "gui" / "window.py").read_text(encoding="utf-8")
    assert "ueber_absaetze" in quelle, "window.py baut das Über-Fenster nicht aus ueber_absaetze()"
    assert "AboutWindow" not in quelle and "AboutDialog" not in quelle, (
        "Über-Fenster nutzt noch die libadwaita-Vorlage mit Unterseiten")
