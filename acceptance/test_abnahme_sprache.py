"""Abnahmetests Crosswalk 0.3.0 – Mehrsprachigkeit (A4) – gestellt vom
Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden. Hält der
Entwickler einen Test für falsch, begründet er das im Abnahmeprotokoll.

Festlegungen (Arbeitsauftrag 0.3.0, Abschnitt 2):

* Sprachen: Deutsch (Quelltext), Englisch, Französisch, Spanisch.
* Einstellung ``sprache``: ``"system"`` (Standard) oder ein Sprachcode.
  „system“ folgt LANGUAGE → LC_ALL → LC_MESSAGES → LANG; nicht
  unterstützte Sprache → Englisch.
* gettext, Domäne ``crosswalk``, Kataloge im Paket unter
  ``crosswalk/locale/<sprache>/LC_MESSAGES/crosswalk.{po,mo}``.
* Markiert wird mit ``_("…")``, ``N_("…")`` (Konstanten, Übersetzung bei
  der Anzeige) und ``ngettext("…", "…", n)``. Platzhalter benannt:
  ``_("{anzahl} Dateien").format(anzahl=n)`` – keine f-Strings in der
  Markierung.
* Protokollzeilen (Logdatei) folgen seit 1.0.3 ebenfalls der Sprache
  (test_abnahme_protokollsprache.py).

Was diese Tests NICHT können: Texte, die über Variablen an die
Oberfläche gelangen, ohne markiert zu sein. Dafür gibt es die
Bildschirmfotos in vier Sprachen (Auftrag, Abschnitt 6).
"""
from __future__ import annotations

import ast
import gettext
import importlib
import re
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parent.parent
PAKET = WURZEL / "crosswalk"
LOCALE = PAKET / "locale"
FREMD = ("en", "fr", "es")

PLURAL = {
    "en": "nplurals=2; plural=(n != 1);",
    "es": "nplurals=2; plural=(n != 1);",
    "fr": "nplurals=2; plural=(n > 1);",
}

# Verbindliche Begriffe (Arbeitsauftrag 0.3.0, Abschnitt 3). Änderungen
# nur über den Prüfer.
GLOSSAR = {
    "Status": ("Status", "État", "Estado"),
    "Auswahl": ("Selection", "Sélection", "Selección"),
    "Wiederherstellung": ("Restore", "Restauration", "Restauración"),
    "Einstellungen": ("Settings", "Paramètres", "Configuración"),
    "Protokoll": ("Log", "Journal", "Registro"),
    "Alles aktuell": ("All up to date", "Tout est à jour",
                      "Todo actualizado"),
    # 0.3.2 (Stefan, 25.11.2026): Backup-Werkzeug, kein Sync.
    "Jetzt sichern": ("Back up now", "Sauvegarder maintenant",
                      "Hacer copia ahora"),
    "Erster Abgleich (Indizierung)": ("Initial check (indexing)",
                                      "Vérification initiale (indexation)",
                                      "Comprobación inicial (indexación)"),
    "Pausieren": ("Pause", "Mettre en pause", "Pausar"),
    "Fortsetzen": ("Resume", "Reprendre", "Reanudar"),
    "Wiederherstellen": ("Restore", "Restaurer", "Restaurar"),
    "Aktueller Stand auf dem NAS": ("Current version on the NAS",
                                    "Version actuelle sur le NAS",
                                    "Versión actual en el NAS"),
    "Älterer Stand": ("Older version", "Version antérieure",
                      "Versión anterior"),
    "Im Papierkorb": ("In the trash", "Dans la corbeille",
                      "En la papelera"),
    "Letzter Stand vor dem Löschen": ("Last version before deletion",
                                      "Dernière version avant suppression",
                                      "Última versión antes de eliminar"),
    "Hilfe": ("Help", "Aide", "Ayuda"),
    "Über Crosswalk": ("About Crosswalk", "À propos de Crosswalk",
                       "Acerca de Crosswalk"),
    "Sprache": ("Language", "Langue", "Idioma"),
    "Systemsprache": ("System language", "Langue du système",
                      "Idioma del sistema"),
}


def _i18n():
    return importlib.import_module("crosswalk.i18n")


@pytest.fixture
def sauber(monkeypatch):
    """Stellt nach dem Test Deutsch und die Umgebung wieder her."""
    monkeypatch.setenv("LANGUAGE", "de")
    yield
    try:
        importlib.import_module("crosswalk.i18n").aktivieren("de")
    except ImportError:
        pass  # Modul fehlt – der Test selbst ist schon rot


# ============================================================ .po lesen
_ESC = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}


def _unescape(s: str) -> str:
    return re.sub(r'\\(.)', lambda m: _ESC.get(m.group(1), m.group(0)), s)


def _po(sprache: str) -> tuple[dict, dict, list[str]]:
    """→ (Einträge, Kopf-Felder, Fehler). Eintrag-Schlüssel: msgid oder
    (msgid, msgid_plural); Wert: dict mit msgstr / msgstr[n] und Flags."""
    datei = LOCALE / sprache / "LC_MESSAGES" / "crosswalk.po"
    assert datei.is_file(), f"{datei.relative_to(WURZEL)} fehlt"
    eintraege: dict = {}
    fehler: list[str] = []
    akt: dict = {}
    feld = None

    def abschliessen():
        nonlocal akt
        if "msgid" in akt:
            schluessel = (akt["msgid"] if "msgid_plural" not in akt
                          else (akt["msgid"], akt["msgid_plural"]))
            if schluessel in eintraege:
                fehler.append(f"doppelt: {schluessel!r}")
            if "msgctxt" in akt:
                fehler.append(f"msgctxt nicht vorgesehen: {schluessel!r}")
            eintraege[schluessel] = akt
        akt = {}

    for nr, zeile in enumerate(
            datei.read_text(encoding="utf-8").splitlines(), 1):
        z = zeile.strip()
        if not z:
            abschliessen()
            feld = None
            continue
        if z.startswith("#,"):
            if "msgid" in akt:
                abschliessen()
            akt.setdefault("flags", set()).update(
                f.strip() for f in z[2:].split(","))
            continue
        if z.startswith("#"):
            continue
        m = re.match(r'^(msgctxt|msgid_plural|msgid|msgstr(?:\[\d+\])?)\s+"(.*)"$', z)
        if m:
            if m.group(1) == "msgid" and "msgid" in akt:
                abschliessen()
            feld = m.group(1)
            akt[feld] = _unescape(m.group(2))
            continue
        m = re.match(r'^"(.*)"$', z)
        if m and feld:
            akt[feld] += _unescape(m.group(1))
            continue
        fehler.append(f"Zeile {nr} unverständlich: {zeile[:60]}")
    abschliessen()
    kopf_roh = eintraege.pop("", {}).get("msgstr", "")
    kopf = dict(z.split(":", 1) for z in kopf_roh.splitlines() if ":" in z)
    kopf = {k.strip(): v.strip() for k, v in kopf.items()}
    return eintraege, kopf, fehler


def _uebersetzungen(e: dict) -> list[str]:
    return [v for k, v in e.items() if k.startswith("msgstr")]


# =================================================== Markierungen im Code
MARKER = {"_": 1, "N_": 1, "ngettext": 2}


def _markierungen() -> tuple[set, list[str]]:
    """Alle markierten Texte im Paket → (Schlüssel, Verstöße)."""
    gefunden: set = set()
    verstoesse: list[str] = []
    for datei in sorted(PAKET.rglob("*.py")):
        rel = datei.relative_to(WURZEL)
        baum = ast.parse(datei.read_text(encoding="utf-8"))
        for knoten in ast.walk(baum):
            if not (isinstance(knoten, ast.Call)
                    and isinstance(knoten.func, ast.Name)
                    and knoten.func.id in MARKER):
                continue
            n = MARKER[knoten.func.id]
            args = knoten.args[:n]
            if len(args) < n:
                continue
            if all(isinstance(a, ast.Constant) and isinstance(a.value, str)
                   for a in args):
                werte = [a.value for a in args]
                gefunden.add(werte[0] if n == 1 else tuple(werte))
            elif any(isinstance(a, (ast.JoinedStr, ast.BinOp))
                     for a in args):
                verstoesse.append(
                    f"{rel}:{knoten.lineno} f-String/Verkettung in "
                    f"{knoten.func.id}(…)")
            # _(variable) ist erlaubt: Anzeige einer N_-Konstante.
    return gefunden, verstoesse


# ================================================================ Tests
def test_sprachen():
    assert tuple(_i18n().SPRACHEN) == ("de", "en", "fr", "es")


@pytest.mark.parametrize("einstellung, umgebung, erwartet", [
    ("system", {"LANG": "fr_FR.UTF-8"}, "fr"),
    ("system", {"LANG": "de_DE.UTF-8"}, "de"),
    ("system", {"LANG": "de_AT.UTF-8"}, "de"),
    ("system", {"LANG": "es_MX.UTF-8"}, "es"),
    ("system", {"LANG": "en_GB.UTF-8"}, "en"),
    ("system", {"LANG": "it_IT.UTF-8"}, "en"),
    ("system", {"LANG": "C.UTF-8"}, "en"),
    ("system", {}, "en"),
    ("system", {"LANGUAGE": "it:fr:de", "LANG": "de_DE.UTF-8"}, "fr"),
    ("system", {"LANGUAGE": "", "LANG": "es_ES.UTF-8"}, "es"),
    ("system", {"LC_ALL": "es_ES.UTF-8", "LANG": "de_DE.UTF-8"}, "es"),
    ("system", {"LC_MESSAGES": "fr_FR.UTF-8", "LANG": "de_DE.UTF-8"}, "fr"),
    ("es", {"LANG": "de_DE.UTF-8"}, "es"),
    ("en", {"LANGUAGE": "de"}, "en"),
    ("de", {"LANG": "fr_FR.UTF-8"}, "de"),
    ("xx", {"LANG": "fr_FR.UTF-8"}, "fr"),
    ("", {"LANG": "es_ES.UTF-8"}, "es"),
])
def test_sprache_waehlen(einstellung, umgebung, erwartet):
    assert _i18n().sprache_waehlen(einstellung, umgebung) == erwartet


def test_einstellung_sprache_standard_ist_system():
    from crosswalk import config
    assert config.DEFAULTS.get("sprache") == "system"


def test_sprachnamen_fuer_die_auswahl():
    """Auswahlliste: „Systemsprache“ + Sprachnamen in der eigenen
    Sprache (Endonyme) – unabhängig von der eingestellten Sprache."""
    namen = _i18n().SPRACH_NAMEN
    assert namen["de"] == "Deutsch"
    assert namen["en"] == "English"
    assert namen["fr"] == "Français"
    assert namen["es"] == "Español"
    assert namen["system"] == "Systemsprache"


def test_kataloge_liegen_im_paket():
    assert Path(_i18n().LOCALE_DIR).resolve() == LOCALE.resolve()


@pytest.mark.parametrize("sprache", FREMD)
def test_katalog_laedt(sprache):
    t = gettext.translation("crosswalk", localedir=LOCALE,
                            languages=[sprache], fallback=False)
    assert isinstance(t, gettext.GNUTranslations)


@pytest.mark.parametrize("sprache", FREMD)
def test_po_vollstaendig_und_sauber(sprache):
    eintraege, kopf, fehler = _po(sprache)
    assert not fehler, "\n".join(fehler[:20])
    assert "charset=UTF-8" in kopf.get("Content-Type", ""), kopf
    assert kopf.get("Language") == sprache, kopf
    assert kopf.get("Plural-Forms") == PLURAL[sprache], (
        f"Plural-Forms für {sprache}: {kopf.get('Plural-Forms')!r}")
    leer = [k for k, e in eintraege.items()
            if not all(_uebersetzungen(e))]
    unscharf = [k for k, e in eintraege.items()
                if "fuzzy" in e.get("flags", set())]
    assert not leer, f"{len(leer)} unübersetzt, z. B. {leer[:5]}"
    assert not unscharf, f"{len(unscharf)} fuzzy, z. B. {unscharf[:5]}"


@pytest.mark.parametrize("sprache", FREMD)
def test_mo_passt_zur_po(sprache):
    """Die mitgelieferte .mo ist aus der aktuellen .po erzeugt."""
    eintraege, _kopf, _f = _po(sprache)
    erwartet = {}
    for k, e in eintraege.items():
        if isinstance(k, tuple):
            for feld, wert in e.items():
                m = re.fullmatch(r"msgstr\[(\d+)\]", feld)
                if m:
                    erwartet[(k[0], int(m.group(1)))] = wert
        else:
            erwartet[k] = e["msgstr"]
    with open(LOCALE / sprache / "LC_MESSAGES" / "crosswalk.mo", "rb") as f:
        katalog = dict(gettext.GNUTranslations(f)._catalog)
    katalog.pop("", None)
    fehlt = sorted(str(k) for k in erwartet if katalog.get(k) != erwartet[k])
    zuviel = sorted(str(k) for k in katalog if k not in erwartet)
    assert not fehlt and not zuviel, (
        f".mo veraltet – abweichend: {fehlt[:5]}, überzählig: {zuviel[:5]}")


def test_keine_fstrings_in_markierungen():
    _g, verstoesse = _markierungen()
    assert not verstoesse, "\n".join(verstoesse[:30])


@pytest.mark.parametrize("sprache", FREMD)
def test_katalog_passt_zum_code(sprache):
    """Jeder markierte Text steht im Katalog – und nichts Verwaistes."""
    im_code, _v = _markierungen()
    eintraege, _k, _f = _po(sprache)
    im_katalog = set(eintraege)
    fehlt = sorted(map(str, im_code - im_katalog))
    verwaist = sorted(map(str, im_katalog - im_code))
    assert not fehlt and not verwaist, (
        f"{sprache}: {len(fehlt)} fehlen im Katalog {fehlt[:5]}; "
        f"{len(verwaist)} verwaist {verwaist[:5]}")


def test_genug_markiert():
    """Grobe Untergrenze: Die Oberfläche hat mehrere hundert Texte."""
    im_code, _v = _markierungen()
    assert len(im_code) >= 250, f"nur {len(im_code)} markierte Texte"


_PLATZ = re.compile(r"(?<!\{)\{([A-Za-z_][A-Za-z0-9_]*)[^{}]*\}(?!\})"
                    r"|%(?:\([A-Za-z_]+\))?[sdif]")
_POSITIONAL = re.compile(r"(?<!\{)\{\d*(?:[!:][^{}]*)?\}(?!\})")


def test_platzhalter_sind_benannt():
    im_code, _v = _markierungen()
    texte = [t for k in im_code for t in (k if isinstance(k, tuple) else (k,))]
    schlecht = [t for t in texte if _POSITIONAL.search(t)]
    assert not schlecht, f"Unbenannte Platzhalter: {schlecht[:5]}"


@pytest.mark.parametrize("sprache", FREMD)
def test_platzhalter_bleiben_erhalten(sprache):
    """Fehlt in der Übersetzung ein {name}, stürzt die Anzeige ab."""
    eintraege, _k, _f = _po(sprache)
    falsch = []
    for k, e in eintraege.items():
        quelle = k[1] if isinstance(k, tuple) else k
        soll = sorted(_PLATZ.findall(quelle))
        for ue in _uebersetzungen(e):
            if sorted(_PLATZ.findall(ue)) != soll and not (
                    isinstance(k, tuple) and set(_PLATZ.findall(ue))
                    <= set(soll)):
                falsch.append(f"{quelle!r} → {ue!r}")
    assert not falsch, "\n".join(falsch[:10])


@pytest.mark.parametrize("sprache", FREMD)
def test_wirklich_uebersetzt(sprache):
    """Mehrwortige Texte dürfen nicht einfach deutsch bleiben."""
    eintraege, _k, _f = _po(sprache)
    lang = [(k, e) for k, e in eintraege.items()
            if len((k[0] if isinstance(k, tuple) else k).split()) >= 3]
    gleich = [k for k, e in lang
              if (k[0] if isinstance(k, tuple) else k)
              in _uebersetzungen(e)]
    assert len(gleich) <= 0.05 * max(len(lang), 1), (
        f"{len(gleich)} von {len(lang)} unverändert deutsch, "
        f"z. B. {gleich[:5]}")


@pytest.mark.parametrize("i, sprache", list(enumerate(FREMD)))
def test_glossar(i, sprache):
    eintraege, _k, _f = _po(sprache)
    abweichend = []
    for de, ziele in GLOSSAR.items():
        e = eintraege.get(de)
        ist = e.get("msgstr") if e else None
        if ist != ziele[i]:
            abweichend.append(f"{de!r}: soll {ziele[i]!r}, ist {ist!r}")
    assert not abweichend, "\n".join(abweichend)


@pytest.mark.parametrize("i, sprache", list(enumerate(FREMD)))
def test_aktivieren_uebersetzt_zur_laufzeit(sauber, i, sprache):
    i18n = _i18n()
    i18n.aktivieren(sprache)
    for de, ziele in GLOSSAR.items():
        assert i18n._(de) == ziele[i], de
    assert i18n.N_("Alles aktuell") == "Alles aktuell"
    i18n.aktivieren("de")
    assert i18n._("Alles aktuell") == "Alles aktuell"
    assert i18n.ngettext("eine Datei", "{anzahl} Dateien", 2) == (
        "{anzahl} Dateien")


def test_aktivieren_setzt_language_fuer_gtk(sauber):
    """Damit GTK-eigene Texte (Dateiauswahl, Über-Fenster) mitziehen."""
    import os
    i18n = _i18n()
    i18n.aktivieren("fr")
    assert os.environ.get("LANGUAGE", "").split(":")[0].startswith("fr")
    i18n.aktivieren("es")
    assert os.environ.get("LANGUAGE", "").split(":")[0].startswith("es")


def test_unbekannte_sprache_faellt_auf_englisch(sauber):
    i18n = _i18n()
    i18n.aktivieren("it")
    assert i18n._("Jetzt sichern") == "Back up now"


# ======================================== keine deutschen Roh-Texte an der GUI
_KW = {"label", "title", "subtitle", "heading", "body", "description",
       "tooltip_text", "placeholder_text", "text", "comments",
       "secondary_text", "message", "tooltip"}
_POS = {"set_label": 0, "set_title": 0, "set_subtitle": 0, "set_heading": 0,
        "set_body": 0, "set_text": 0, "set_tooltip_text": 0,
        "set_placeholder_text": 0, "set_description": 0, "set_markup": 0,
        "add_response": 1, "add_titled": 2, "add_titled_with_icon": 2,
        "Label": 0, "new_with_label": 0, "new_with_mnemonic": 0}
# Anzeige-Helfer: alle Argumente sind Oberflächentexte (Stand 0.2.13;
# Umbenennen eines Helfers entbindet nicht von der Markierung).
_ALLE_ARGS = {"show_toast", "add_button", "new_from_strings", "_seite",
              "_add", "_sub", "_headline", "_lade_platzhalter",
              "_append_stamp_row", "_make_stat", "_choose_folder",
              "_open_doc"}


def _textig(s: str) -> bool:
    s = s.strip()
    return (bool(re.search(r"[A-Za-zÄÖÜäöüß]{2}", s)) and s != "Crosswalk"
            and not re.fullmatch(r"[a-z0-9_.:/\-]+", s)
            and not re.fullmatch(r"[\w.\-/]+\.[A-Za-z]{1,4}", s))


def _roh(n) -> list:
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return [n] if _textig(n.value) else []
    if isinstance(n, ast.JoinedStr):
        t = "".join(v.value for v in n.values if isinstance(v, ast.Constant))
        return [n] if _textig(t) else []
    if isinstance(n, ast.IfExp):
        return _roh(n.body) + _roh(n.orelse)
    if isinstance(n, ast.BinOp):
        return _roh(n.left) + _roh(n.right)
    if isinstance(n, (ast.List, ast.Tuple)):
        return [r for e in n.elts for r in _roh(e)]
    return []


def test_keine_rohen_texte_an_der_oberflaeche():
    """Texte, die direkt an GTK-Beschriftungen gehen, sind markiert."""
    funde = []
    for datei in sorted((PAKET / "gui").glob("*.py")):
        quelle = datei.read_text(encoding="utf-8")
        for c in ast.walk(ast.parse(quelle)):
            if not isinstance(c, ast.Call):
                continue
            f = c.func
            name = (f.attr if isinstance(f, ast.Attribute)
                    else f.id if isinstance(f, ast.Name) else None)
            args = [k.value for k in c.keywords if k.arg in _KW]
            if name in _POS and len(c.args) > _POS[name]:
                args.append(c.args[_POS[name]])
            if (name == "new" and isinstance(f, ast.Attribute)
                    and isinstance(f.value, ast.Attribute)
                    and f.value.attr in ("Notification", "Toast") and c.args):
                args.append(c.args[0])
            if (name == "append" and len(c.args) == 2
                    and isinstance(c.args[1], ast.Constant)
                    and str(c.args[1].value).startswith(("app.", "win."))):
                args.append(c.args[0])
            if name in _ALLE_ARGS or (
                    isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
                    and f.value.id == "compat"):
                args += list(c.args) + [k.value for k in c.keywords]
            for a in args:
                for r in _roh(a):
                    funde.append(f"gui/{datei.name}:{r.lineno} "
                                 f"{(ast.get_source_segment(quelle, r) or '')[:50]}")
    assert not funde, f"{len(funde)} unmarkierte Texte:\n" + "\n".join(funde[:40])


def test_unterstrich_wird_nicht_ueberschrieben():
    """``for _ in range(8)`` in einer Funktion, die auch ``_("…")``
    aufruft, macht ``_`` dort lokal → UnboundLocalError beim Aufbau des
    Fensters. In Modulen, die ``_`` importieren, ist ``_`` als
    Wegwerfname tabu (stattdessen z. B. ``_nr``)."""
    funde = []
    for datei in sorted(PAKET.rglob("*.py")):
        baum = ast.parse(datei.read_text(encoding="utf-8"))
        importiert = any(
            isinstance(k, ast.ImportFrom) and any(a.name == "_" and a.asname is None
                                                  for a in k.names)
            for k in ast.walk(baum))
        if not importiert:
            continue
        for k in ast.walk(baum):
            if ((isinstance(k, ast.Name) and k.id == "_"
                 and isinstance(k.ctx, ast.Store))
                    or (isinstance(k, ast.arg) and k.arg == "_")):
                funde.append(f"{datei.relative_to(WURZEL)}:{k.lineno}")
    assert not funde, "„_“ überschrieben: " + ", ".join(funde)


@pytest.mark.parametrize("sprache", FREMD)
def test_bausteine_sind_uebersetzbar(sprache):
    """Name, Beschreibung und Hinweise der Programmdaten-Bausteine
    erscheinen im Assistenten und in „Auswahl“ – also N_() + Anzeige
    mit _()."""
    from crosswalk import presets
    eintraege, _k, _f = _po(sprache)
    fehlt = [d[f] for d in presets.PRESETS
             for f in ("name", "beschreibung", "wiederherstellen_hinweis",
                       "mehr_erfahren")
             if isinstance(d.get(f), str) and d[f].strip()
             and d[f] not in eintraege]
    assert not fehlt, f"{len(fehlt)} Baustein-Texte fehlen im Katalog: {fehlt[:3]}"
