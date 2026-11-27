"""Abnahmetests Crosswalk 0.3.1 – Leistenmenü und restliche Texte in
der aktiven Sprache – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden. Hält der
Entwickler einen Test für falsch, begründet er das im Abnahmeprotokoll.

Befunde aus der Prüfung 0.3.0 (Arbeitsauftrag 0.3.1):

* P1: Das Leistensymbol läuft als eigener Prozess und aktiviert die
  Sprache nie – Menü und Statuszeile bleiben in jeder Sprache deutsch.
* P2: Texte, die über Variablen an die Oberfläche gehen, sind
  unmarkiert (Überwachungs-Erklärung, Systemgrenzen-Angebot,
  Datenbank-Hinweis, Fortschritt „12,4 von 80 GB“, Ordner-öffnen-Fehler,
  Problemdateien-Meldung der Leiste, Ergebnis des
  Wiederherstellungs-Assistenten).
* P3: „Gesichert werden: 1 Ordner und 1 Programmdaten-Bausteine.“ –
  ohne Einzahl/Mehrzahl (fr: „1 dossiers“).

Festlegung: Diese Texte entstehen in reinen Funktionen im neuen Modul
``crosswalk/anzeige.py`` (ohne GTK prüfbar). Die deutschen Texte
bleiben wortgleich mit 0.3.0, außer bei P3 (Einzahl).
"""
from __future__ import annotations

import ast
import importlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parent.parent
PAKET = WURZEL / "crosswalk"
GUI = PAKET / "gui"
FREMD = ("en", "fr", "es")


def _i18n():
    return importlib.import_module("crosswalk.i18n")


def _anz():
    return importlib.import_module("crosswalk.anzeige")


@pytest.fixture
def sauber(monkeypatch):
    monkeypatch.setenv("LANGUAGE", "de")
    yield
    try:
        _i18n().aktivieren("de")
    except ImportError:
        pass


def _in(sprache: str, funktion, *args):
    _i18n().aktivieren(sprache)
    try:
        return funktion(*args)
    finally:
        _i18n().aktivieren("de")


# ============================================================ P1 Leiste
def _funktion(baum: ast.AST, name: str) -> ast.FunctionDef:
    for k in ast.walk(baum):
        if isinstance(k, ast.FunctionDef) and k.name == name:
            return k
    raise AssertionError(f"Funktion {name}() fehlt")


def _aufrufe(knoten: ast.AST) -> list[tuple[int, str]]:
    erg = []
    for k in ast.walk(knoten):
        if isinstance(k, ast.Call):
            f = k.func
            name = (f.attr if isinstance(f, ast.Attribute)
                    else f.id if isinstance(f, ast.Name) else "")
            erg.append((k.lineno, name))
    return sorted(erg)


def test_leiste_aktiviert_die_sprache_vor_dem_menue():
    baum = ast.parse((GUI / "tray.py").read_text(encoding="utf-8"))
    aufrufe = _aufrufe(_funktion(baum, "main"))
    namen = [n for _z, n in aufrufe]
    assert "aktivieren" in namen, (
        "tray.main() aktiviert die Sprache nicht – das Leistenmenü bleibt deutsch")
    assert "CrosswalkTray" in namen
    erst = min(z for z, n in aufrufe if n == "aktivieren")
    menue = min(z for z, n in aufrufe if n == "CrosswalkTray")
    assert erst < menue, "Sprache muss VOR dem Aufbau des Menüs aktiviert sein"


def test_leiste_baut_die_statuszeile_ueber_anzeige():
    quelle = (GUI / "tray.py").read_text(encoding="utf-8")
    assert "leisten_statuszeile" in quelle, (
        "tray.py baut die Statuszeile nicht über anzeige.leisten_statuszeile")


def test_anzeige_ist_ohne_gtk_importierbar():
    code = ("import sys, crosswalk.anzeige; "
            "sys.exit(1 if any(m == 'gi' or m.startswith('gi.') "
            "for m in sys.modules) else 0)")
    erg = subprocess.run([sys.executable, "-c", code], cwd=WURZEL,
                         capture_output=True, text=True)
    assert erg.returncode == 0, (
        f"crosswalk.anzeige lädt GTK/gi oder fehlt: {erg.stderr[-400:]}")


def test_statuszeile_deutsch(sauber):
    a = _anz()
    assert a.leisten_statuszeile("Alles aktuell", 0) == "Crosswalk: Alles aktuell"
    assert (a.leisten_statuszeile("Erster Abgleich (Indizierung)", 7)
            == "Crosswalk: Erster Abgleich läuft …")
    assert a.leisten_statuszeile("Sicherung läuft", 1) == "Crosswalk: 1 Datei ausstehend"
    assert a.leisten_statuszeile("Sicherung läuft", 3) == "Crosswalk: 3 Dateien ausstehend"
    # Unbekannter Text (z. B. Problemdateien-Meldung) geht unverändert durch.
    assert a.leisten_statuszeile("Irgendwas", 0) == "Crosswalk: Irgendwas"


@pytest.mark.parametrize("sprache, aktuell", [
    ("en", "All up to date"), ("fr", "Tout est à jour"), ("es", "Todo actualizado")])
def test_statuszeile_uebersetzt(sauber, sprache, aktuell):
    a = _anz()
    zeile = _in(sprache, a.leisten_statuszeile, "Alles aktuell", 0)
    # Französisch setzt vor dem Doppelpunkt ein Leerzeichen – beides zulässig.
    assert zeile in (f"Crosswalk: {aktuell}", f"Crosswalk : {aktuell}"), zeile
    idx = _in(sprache, a.leisten_statuszeile, "Erster Abgleich (Indizierung)", 0)
    assert idx.startswith("Crosswalk") and "Abgleich" not in idx
    eins = _in(sprache, a.leisten_statuszeile, "Sicherung läuft", 1)
    drei = _in(sprache, a.leisten_statuszeile, "Sicherung läuft", 3)
    assert "1" in eins and "3" in drei and "ausstehend" not in drei + eins
    assert eins.replace("1", "N") != drei.replace("3", "N"), "Einzahl = Mehrzahl"


def test_problemdateien_text(sauber):
    a = _anz()
    assert a.problemdateien_text(1) == "1 Datei konnte nicht gesichert werden"
    assert a.problemdateien_text(4) == "4 Dateien konnten nicht gesichert werden"
    for s in FREMD:
        t = _in(s, a.problemdateien_text, 4)
        assert "4" in t and "Dateien" not in t, f"{s}: {t}"


# ====================================================== P2 reine Texte
def test_fortschritt_groessen(sauber):
    a = _anz()
    assert a.fortschritt_groessen(12_400_000_000, 80_000_000_000) == "12,4 von 80 GB"
    assert a.fortschritt_groessen(500, 900) == "500 von 900 Bytes"
    for s in FREMD:
        t = _in(s, a.fortschritt_groessen, 12_400_000_000, 80_000_000_000)
        # 0.3.2: Dezimalzeichen je Sprache (en Punkt, sonst Komma).
        zahl = "12.4" if s == "en" else "12,4"
        assert zahl in t and "80 GB" in t and " von " not in t, f"{s}: {t}"


def test_ordner_oeffnen_fehler(sauber):
    a = _anz()
    assert a.ordner_oeffnen_fehler() == (
        "Konnte den Ordner nicht öffnen – ist das Netzlaufwerk verbunden?")
    for s in FREMD:
        assert _in(s, a.ordner_oeffnen_fehler) != a.ordner_oeffnen_fehler()


def test_datenbank_hinweis(sauber):
    a = _anz()
    mit = a.datenbank_hinweis("Thunderbird")
    ohne = a.datenbank_hinweis(None)
    assert mit.startswith("Das ist eine Programm-Datenbank von „Thunderbird“.")
    assert mit.count("Thunderbird") == 2
    assert ohne.startswith("Das ist eine Programm-Datenbank. Crosswalk holt")
    for s in FREMD:
        m = _in(s, a.datenbank_hinweis, "Thunderbird")
        o = _in(s, a.datenbank_hinweis, None)
        assert "Thunderbird" in m and m != mit and o != ohne, s


def test_ueberwachung_erklaerung(sauber):
    a = _anz()
    aus = a.ueberwachung_erklaerung("ausgefallen")
    teil = a.ueberwachung_erklaerung("eingeschraenkt")
    assert aus.startswith("Linux begrenzt, wie viele Ordner")
    assert "derzeit ganz aus" in aus and "teilweise aus" in teil
    assert aus.endswith("wieder sofort.") and teil.endswith("wieder sofort.")
    for s in FREMD:
        a_s = _in(s, a.ueberwachung_erklaerung, "ausgefallen")
        t_s = _in(s, a.ueberwachung_erklaerung, "eingeschraenkt")
        assert a_s != aus and t_s != teil and a_s != t_s, s
        assert "5" in a_s and "5" in t_s, s


def test_systemgrenze_angebot(sauber):
    a = _anz()
    t = a.systemgrenze_angebot(1234)
    assert t.startswith("Damit Crosswalk alle Ordner sofort bemerkt")
    assert "etwa 1234 Ordner" in t
    for s in FREMD:
        f = _in(s, a.systemgrenze_angebot, 1234)
        assert "1234" in f and f != t and "Ordner" not in f, s


def test_wiederherstellung_ergebnis(sauber):
    a = _anz()
    assert a.wiederherstellung_ergebnis(12, 0, 0) == "12 Dateien wiederhergestellt."
    assert a.wiederherstellung_ergebnis(1, 0, 1) == (
        "1 Datei wiederhergestellt. 1 Hinweis – Details stehen im Protokoll.")
    assert a.wiederherstellung_ergebnis(12, 2, 3) == (
        "12 Dateien wiederhergestellt. 2 danebengelegt als "
        "„(wiederhergestellt)“, weil es sie hier schon gab. "
        "3 Hinweise – Details stehen im Protokoll.")
    for s in FREMD:
        f = _in(s, a.wiederherstellung_ergebnis, 12, 2, 3)
        assert all(z in f for z in ("12", "2", "3")), s
        # Der Namenszusatz „(wiederhergestellt)“ ist der echte Dateiname
        # und bleibt deutsch; sonst nichts Deutsches.
        rest = f.replace("(wiederhergestellt)", "")
        assert "Dateien" not in rest and "Protokoll" not in rest, f"{s}: {f}"


# ============================================================ P3 Zahl
def test_gesichert_werden_deutsch(sauber):
    a = _anz()
    assert (a.gesichert_werden_text(1, 1)
            == "Gesichert werden: 1 Ordner und 1 Programmdaten-Baustein.")
    assert (a.gesichert_werden_text(9, 4)
            == "Gesichert werden: 9 Ordner und 4 Programmdaten-Bausteine.")
    assert (a.gesichert_werden_text(3, 0)
            == "Gesichert werden: 3 Ordner und 0 Programmdaten-Bausteine.")


@pytest.mark.parametrize("sprache", FREMD)
def test_gesichert_werden_einzahl(sauber, sprache):
    a = _anz()
    eins = _in(sprache, a.gesichert_werden_text, 1, 1)
    zwei = _in(sprache, a.gesichert_werden_text, 2, 2)
    assert "Ordner" not in eins
    assert eins.replace("1", "N") != zwei.replace("2", "N"), (
        f"{sprache}: Einzahl und Mehrzahl gleich – „{eins}“")


# ================================================ keine Roh-Texte mehr
_DEUTSCH = re.compile(
    r"[äöüÄÖÜß]|\b(der|die|das|den|dem|ein|eine|einen|und|oder|nicht|nur|"
    r"ist|sind|wird|werden|kann|muss|bitte|deine?|dein|du|mit|von|auf|"
    r"für|noch|alle|alles|im|es|sie|als|weil|schon|hier|zu|zum|zur|bei|"
    r"nach|aus|wie|wenn|dann|jetzt|gerade|stehen|Hinweise|Protokoll|"
    r"Datei|Dateien|Ordner|Sicherung|Stand|Stände)\b")
_LOG = {"debug", "info", "warning", "error", "exception", "critical"}
_VERGLEICH = {"startswith", "endswith", "split", "replace", "get", "index",
              "find", "count", "removeprefix", "removesuffix"}
_MARKER = {"_", "N_", "ngettext"}
# Schlüssel aus der Engine (Protokoll-Deutsch), die nur verglichen bzw.
# als Vorspann erkannt werden – keine Anzeige.
ERLAUBT = {"Übertrage: ", "Verschiebe in den Papierkorb: ", "Prüfe Ordner: ",
           "läuft gerade"}


def _deutsch(s: str) -> bool:
    if s in ERLAUBT or s.strip() in {e.strip() for e in ERLAUBT}:
        return False
    s = s.strip()
    return (len(s.split()) >= 2
            and bool(_DEUTSCH.search(s)))


def _ausnahmen(baum: ast.AST) -> set[int]:
    aus: set[int] = set()
    for k in ast.walk(baum):
        if (isinstance(k, (ast.Module, ast.ClassDef, ast.FunctionDef,
                           ast.AsyncFunctionDef))
                and k.body and isinstance(k.body[0], ast.Expr)
                and isinstance(k.body[0].value, ast.Constant)):
            aus.add(id(k.body[0].value))
        weg = None
        if isinstance(k, ast.Call):
            f = k.func
            name = (f.attr if isinstance(f, ast.Attribute)
                    else f.id if isinstance(f, ast.Name) else "")
            if name in _MARKER or name in _LOG or name in _VERGLEICH:
                weg = k
        elif isinstance(k, ast.Compare):
            weg = k
        if weg is not None:
            aus.update(id(u) for u in ast.walk(weg))
    return aus


def test_keine_deutschen_rohtexte_in_der_oberflaeche():
    """Kein deutscher Satz in gui/*.py außerhalb von _()/N_()/ngettext(),
    Protokollzeilen, Docstrings und Vergleichen."""
    funde = []
    for datei in sorted(GUI.glob("*.py")):
        quelle = datei.read_text(encoding="utf-8")
        baum = ast.parse(quelle)
        aus = _ausnahmen(baum)
        for k in ast.walk(baum):
            if id(k) in aus:
                continue
            if isinstance(k, ast.JoinedStr):
                text = "".join(v.value for v in k.values
                               if isinstance(v, ast.Constant))
                if _deutsch(text):
                    funde.append(f"gui/{datei.name}:{k.lineno} {text[:60]!r}")
                aus.update(id(u) for u in ast.walk(k))
            elif (isinstance(k, ast.Constant) and isinstance(k.value, str)
                  and _deutsch(k.value)):
                funde.append(f"gui/{datei.name}:{k.lineno} {k.value[:60]!r}")
    assert not funde, f"{len(funde)} unmarkierte Texte:\n" + "\n".join(funde)
