"""Abnahmetests Crosswalk 0.3.3 – „Über Crosswalk“ auf einer Seite –
gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden. Hält der
Entwickler einen Test für falsch, begründet er das im Abnahmeprotokoll.

Festlegungen (Arbeitsauftrag 0.3.3, Stefan 25.11.2026):

* Keine Unterseiten mehr. Alle Angaben stehen auf einer Seite, als
  Absätze aus ``crosswalk.ueber.ueber_absaetze()`` (ohne GTK prüfbar).
* Links stehen in den Absätzen als ``[Name](Adresse)``;
  ``crosswalk.ueber.als_pango()`` macht daraus Pango-Markup.
* Du-Form im Deutschen, auch im Gewährleistungsausschluss.
"""
from __future__ import annotations

import importlib
import re

import pytest

import crosswalk

FREMD = ("en", "fr", "es")
WERKZEUGE = ("Kimi", "Moonshot", "Claude", "Anthropic", "Vibe", "vibe")
LINK = re.compile(r"\[([^\[\]]+)\]\((https://[^()\s]+)\)")

URLS = [
    "https://www.gnu.org/licenses/gpl-3.0.html",
    "https://www.python.org/",
    "https://docs.gtk.org/gtk4/",
    "https://gnome.pages.gitlab.gnome.org/libadwaita/",
    "https://docs.gtk.org/gtk3/",
    "https://github.com/AyatanaIndicators/libayatana-appindicator",
    "https://pygobject.gnome.org/",
    "https://sqlite.org/",
    "https://www.gnu.org/software/gettext/",
    "https://github.com/gorakhargosh/watchdog",
    "https://crosswalk.f43.de/",
    "https://zorin.com/os/",
]

DEUTSCH = [
    f"Crosswalk {crosswalk.__version__}",
    "Crosswalk ist ein freies, quelloffenes Werkzeug zur Datensicherung.",
    "Copyright © 2026 Stefan Fehr\n"
    "Veröffentlicht unter der [GNU General Public License v3.0 oder später]"
    "(https://www.gnu.org/licenses/gpl-3.0.html).",
    "Crosswalk baut auf diesen freien Projekten auf:\n"
    "– [Python](https://www.python.org/)\n"
    "– [GTK 4](https://docs.gtk.org/gtk4/) und "
    "[libadwaita](https://gnome.pages.gitlab.gnome.org/libadwaita/) für das Fenster\n"
    "– [GTK 3](https://docs.gtk.org/gtk3/) und "
    "[Ayatana AppIndicator](https://github.com/AyatanaIndicators/libayatana-appindicator)"
    " für das Leistensymbol\n"
    "– [PyGObject](https://pygobject.gnome.org/)\n"
    "– [SQLite](https://sqlite.org/)\n"
    "– [gettext](https://www.gnu.org/software/gettext/)\n"
    "– [watchdog](https://github.com/gorakhargosh/watchdog)",
    "Den Quelltext gibt es unter [crosswalk.f43.de](https://crosswalk.f43.de/).",
    "Die Veröffentlichung dieses Programms erfolgt in der Hoffnung, dass es "
    "dir von Nutzen sein wird, aber OHNE IRGENDEINE GARANTIE, sogar ohne die "
    "implizite Garantie der MARKTREIFE oder der VERWENDBARKEIT FÜR EINEN "
    "BESTIMMTEN ZWECK.",
    "Entwickelt mit KI-Unterstützung, aus Dankbarkeit für "
    "[Zorin OS](https://zorin.com/os/) und als Beitrag zu seiner Verbreitung.",
]

GEWAEHR_EN = ("This program is distributed in the hope that it will be useful, "
              "but WITHOUT ANY WARRANTY; without even the implied warranty of "
              "MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.")


def _i18n():
    return importlib.import_module("crosswalk.i18n")


def _ueber():
    return importlib.import_module("crosswalk.ueber")


@pytest.fixture
def sauber(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "de")
    yield
    try:
        _i18n().aktivieren("de")
    except ImportError:
        pass


def _absaetze(sprache: str) -> list[str]:
    _i18n().aktivieren(sprache)
    try:
        return _ueber().ueber_absaetze()
    finally:
        _i18n().aktivieren("de")


def test_ueber_absaetze_deutsch(sauber):
    ist = _absaetze("de")
    assert len(ist) == len(DEUTSCH), f"{len(ist)} Absätze statt {len(DEUTSCH)}"
    for i, (a, b) in enumerate(zip(ist, DEUTSCH)):
        assert a == b, f"Absatz {i + 1}:\nist  {a!r}\nsoll {b!r}"


@pytest.mark.parametrize("sprache", ("de",) + FREMD)
def test_alle_links_in_jeder_sprache(sauber, sprache):
    text = "\n".join(_absaetze(sprache))
    urls = [u for _n, u in LINK.findall(text)]
    assert urls == URLS, f"{sprache}: Links/Reihenfolge abweichend: {urls}"
    rest = LINK.sub("", text)
    assert "[" not in rest and "](" not in rest, f"{sprache}: kaputter Link"


@pytest.mark.parametrize("sprache", FREMD)
def test_uebersetzt_und_ohne_werkzeugnamen(sauber, sprache):
    de, fremd = _absaetze("de"), _absaetze(sprache)
    assert len(fremd) == len(de)
    assert fremd[0] == de[0], "Titel (Name + Version) bleibt gleich"
    for i in range(1, len(de)):
        assert fremd[i] != de[i], f"{sprache}: Absatz {i + 1} nicht übersetzt"
    text = "\n".join(fremd)
    assert not any(w in text for w in WERKZEUGE), f"{sprache}: Werkzeugname"
    assert "Copyright © 2026 Stefan Fehr" in text
    ki = fremd[-1]
    assert ("AI" if sprache == "en" else "IA") in ki and "Zorin OS" in ki, ki


def test_gewaehrleistung_englisch_wie_gpl(sauber):
    assert GEWAEHR_EN in _absaetze("en")


def test_als_pango_macht_links_und_escaped():
    u = _ueber()
    erg = u.als_pango("A & B <c> [Zorin OS](https://zorin.com/os/) ende")
    assert erg == ('A &amp; B &lt;c&gt; <a href="https://zorin.com/os/">'
                   'Zorin OS</a> ende'), erg
    assert u.als_pango("ohne Link") == "ohne Link"


def test_ueber_ist_ohne_gtk_importierbar():
    import subprocess
    import sys
    from pathlib import Path
    wurzel = Path(__file__).resolve().parent.parent
    code = ("import sys, crosswalk.ueber; "
            "sys.exit(1 if any(m == 'gi' or m.startswith('gi.') "
            "for m in sys.modules) else 0)")
    erg = subprocess.run([sys.executable, "-c", code], cwd=wurzel,
                         capture_output=True, text=True)
    assert erg.returncode == 0, erg.stderr[-400:]
