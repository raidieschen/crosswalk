"""Abnahmetests Crosswalk 0.3.2 – Backup statt Sync, Zahlen je Sprache,
KI-Hinweis – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden. Hält der
Entwickler einen Test für falsch, begründet er das im Abnahmeprotokoll.

Festlegungen (Arbeitsauftrag 0.3.2):

* Grundsatz (Stefan, 25.11.2026): Crosswalk ist ein Backup-Werkzeug
  (einseitig Notebook → NAS), kein Sync. Kein für Anwender sichtbarer
  Text beschreibt Crosswalk als „synchronisierend“ – in keiner Sprache.
  Ausnahme: der Produktname „Brave Sync“.
* Zahlen je Sprache über ``crosswalk.anzeige``: ``zahl()``,
  ``dezimal()``, ``groesse()``. Einheiten KB/MB/GB bleiben in allen
  Sprachen gleich.
* KI-Hinweis: „Entwickelt mit KI-Unterstützung“, ohne „Vibe Coding“.
"""
from __future__ import annotations

import ast
import importlib
import re
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parent.parent
PAKET = WURZEL / "crosswalk"
LOCALE = PAKET / "locale"
FREMD = ("en", "fr", "es")
NNBSP = " "   # schmales geschütztes Leerzeichen (Französisch)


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


def _in(sprache, funktion, *args):
    _i18n().aktivieren(sprache)
    try:
        return funktion(*args)
    finally:
        _i18n().aktivieren("de")


# ======================================================= Backup, kein Sync
_SYNC_DE = re.compile(r"[Ss]ynchronisier|[Ss]ynchronisation|\bSync\b")
_SYNC_FREMD = re.compile(r"(?i)sync|sincroniz")
# Produkt- bzw. Ordnernamen fremder Programme, keine Beschreibung von Crosswalk.
_ERLAUBT = ("Brave Sync", "Sync Extension Settings")


def _ohne_erlaubte(text: str) -> str:
    for e in _ERLAUBT:
        text = text.replace(e, "")
    return text


def _docstrings(baum) -> set[int]:
    ids = set()
    for k in ast.walk(baum):
        if (isinstance(k, (ast.Module, ast.ClassDef, ast.FunctionDef,
                           ast.AsyncFunctionDef))
                and k.body and isinstance(k.body[0], ast.Expr)
                and isinstance(k.body[0].value, ast.Constant)):
            ids.add(id(k.body[0].value))
    return ids


def test_kein_sync_in_texten_des_codes():
    """Kein Text im Paket (Oberfläche, Meldungen, Protokoll, Menüeintrag,
    Autostart) beschreibt Crosswalk als synchronisierend. Kommentare,
    Docstrings und interne Namen (z. B. Aktion „sync-now“) sind frei."""
    funde = []
    for datei in sorted(PAKET.rglob("*.py")):
        quelle = datei.read_text(encoding="utf-8")
        baum = ast.parse(quelle)
        doc = _docstrings(baum)
        for k in ast.walk(baum):
            if (isinstance(k, ast.Constant) and isinstance(k.value, str)
                    and id(k) not in doc
                    and _SYNC_DE.search(_ohne_erlaubte(k.value))):
                funde.append(f"{datei.relative_to(WURZEL)}:{k.lineno} "
                             f"{k.value[:60]!r}")
    assert not funde, f"{len(funde)} Texte mit „Sync“:\n" + "\n".join(funde)


def test_kein_sync_im_installer():
    for name in ("install.sh",):
        text = (WURZEL / name).read_text(encoding="utf-8")
        zeilen = [z for z in text.splitlines()
                  if z.startswith("Comment") and _SYNC_FREMD.search(z)]
        assert not zeilen, f"{name}: {zeilen}"


def _po_eintraege(sprache: str) -> list[tuple[str, str]]:
    """(msgid, msgstr) – einfache Auswertung wie in test_abnahme_sprache."""
    text = (LOCALE / sprache / "LC_MESSAGES" / "crosswalk.po").read_text(
        encoding="utf-8")
    paare, akt, feld = [], {}, None
    for zeile in text.splitlines() + [""]:
        zeile = zeile.strip()
        m = re.match(r'^(msgid|msgid_plural|msgstr(?:\[\d\])?)\s+"(.*)"$', zeile)
        if m:
            if m.group(1) == "msgid" and akt:
                paare.append(akt)
                akt = {}
            feld = m.group(1)
            akt[feld] = m.group(2)
        elif zeile.startswith('"') and feld:
            akt[feld] += zeile[1:-1]
        elif not zeile and akt:
            paare.append(akt)
            akt, feld = {}, None
    erg = []
    for e in paare:
        if not e.get("msgid"):
            continue
        ids = " ".join(v for k, v in e.items() if k.startswith("msgid"))
        strs = " ".join(v for k, v in e.items() if k.startswith("msgstr"))
        erg.append((ids, strs))
    return erg


@pytest.mark.parametrize("sprache", FREMD)
def test_kein_sync_in_den_katalogen(sprache):
    funde = []
    for msgid, msgstr in _po_eintraege(sprache):
        if _SYNC_DE.search(_ohne_erlaubte(msgid)):
            funde.append(f"msgid: {msgid[:60]}")
        if _SYNC_FREMD.search(_ohne_erlaubte(msgstr)):
            funde.append(f"msgstr: {msgstr[:60]}")
    assert not funde, f"{sprache}: {len(funde)} Einträge:\n" + "\n".join(funde)


def test_kein_sync_im_readme():
    text = _ohne_erlaubte((WURZEL / "README.md").read_text(encoding="utf-8"))
    treffer = sorted(set(re.findall(r"\w*[Ss]ynchronisi\w*", text)))
    assert not treffer, f"README beschreibt Crosswalk als Sync: {treffer}"


def test_zustand_und_knopf_deutsch(sauber):
    from crosswalk.engine import EngineState
    assert EngineState.SYNCING.value == "Sicherung läuft"
    werte = {s.value for s in EngineState}
    assert not any(_SYNC_DE.search(w) for w in werte), werte


@pytest.mark.parametrize("sprache, erwartet", [
    ("en", "Backup in progress"), ("fr", "Sauvegarde en cours"),
    ("es", "Copia de seguridad en curso")])
def test_zustand_sicherung_laeuft_uebersetzt(sauber, sprache, erwartet):
    t = _in(sprache, _i18n()._, "Sicherung läuft")
    assert t == erwartet, f"{sprache}: {t}"


# ================================================================ Zahlen
@pytest.mark.parametrize("sprache, n, erwartet", [
    ("de", 9253, "9.253"), ("de", 1234567, "1.234.567"), ("de", 999, "999"),
    ("en", 9253, "9,253"), ("en", 1234567, "1,234,567"),
    ("fr", 9253, f"9{NNBSP}253"), ("fr", 1234567, f"1{NNBSP}234{NNBSP}567"),
    ("es", 9253, "9.253"), ("es", 1234567, "1.234.567"),
])
def test_zahl(sauber, sprache, n, erwartet):
    assert _in(sprache, _anz().zahl, n) == erwartet


@pytest.mark.parametrize("sprache, erwartet", [
    ("de", "12,4"), ("en", "12.4"), ("fr", "12,4"), ("es", "12,4")])
def test_dezimal(sauber, sprache, erwartet):
    assert _in(sprache, _anz().dezimal, 12.43) == erwartet


@pytest.mark.parametrize("sprache, wert, erwartet", [
    ("de", 957_100_000, "957,1 MB"), ("de", 8_900_000_000, "8,9 GB"),
    ("de", 1_234_567, "1,2 MB"), ("de", 146_200, "146,2 KB"),
    ("de", 999, "999 Bytes"), ("de", 1, "1 Byte"), ("de", 0, "0 Bytes"),
    ("en", 957_100_000, "957.1 MB"), ("en", 8_900_000_000, "8.9 GB"),
    ("fr", 957_100_000, "957,1 MB"), ("es", 957_100_000, "957,1 MB"),
])
def test_groesse(sauber, sprache, wert, erwartet):
    assert _in(sprache, _anz().groesse, wert) == erwartet


@pytest.mark.parametrize("sprache", FREMD)
def test_groesse_byte_einzahl_uebersetzt(sauber, sprache):
    eins = _in(sprache, _anz().groesse, 1)
    viele = _in(sprache, _anz().groesse, 999)
    assert eins.startswith("1 ") and viele.startswith("999 ")
    assert eins[2:] != viele[4:], f"{sprache}: Einzahl = Mehrzahl ({eins})"


def test_oberflaeche_formatiert_zahlen_nicht_mehr_selbst():
    """gui/*.py ersetzt keine Dezimal- oder Tausenderzeichen mehr von
    Hand – das macht anzeige.py je Sprache."""
    funde = []
    for datei in sorted((PAKET / "gui").glob("*.py")):
        quelle = datei.read_text(encoding="utf-8")
        for k in ast.walk(ast.parse(quelle)):
            if (isinstance(k, ast.Call) and isinstance(k.func, ast.Attribute)
                    and k.func.attr == "replace" and len(k.args) == 2
                    and all(isinstance(a, ast.Constant) for a in k.args)
                    and {k.args[0].value, k.args[1].value} == {".", ","}):
                funde.append(f"gui/{datei.name}:{k.lineno}")
            if (isinstance(k, ast.FormattedValue) and k.format_spec is not None
                    and "," in ast.unparse(k.format_spec)):
                funde.append(f"gui/{datei.name}:{k.lineno} (Format „,“)")
    assert not funde, "Zahlen von Hand formatiert:\n" + "\n".join(funde)


# ============================================================ KI-Hinweis
def test_ki_hinweis_ohne_vibe_coding(sauber):
    ueber = importlib.import_module("crosswalk.ueber")
    assert ueber.ueber_info()["ki"] == "Entwickelt mit KI-Unterstützung"
    for s in FREMD:
        ki = _in(s, ueber.ueber_info)["ki"]
        assert "vibe" not in ki.lower() and ki != "Entwickelt mit KI-Unterstützung", s
