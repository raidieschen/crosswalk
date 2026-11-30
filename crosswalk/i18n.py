# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Mehrsprachigkeit von Crosswalk (0.3.0, Befund A4).

Der Quelltext bleibt deutsch; die Oberfläche (Fenster, Leistenmenü,
Dialoge, Benachrichtigungen, Kommentar im Menüeintrag) und seit 1.0.3
auch das Protokoll laufen über gettext-Kataloge in Deutsch, Englisch,
Französisch und Spanisch. Im Protokoll ist jede feste Meldung am
Log-Aufruf mit ``_()`` markiert; Dateiorte, Zahlen und Fehlertexte
des Systems bleiben Argumente und werden nicht übersetzt.

- ``sprache_waehlen`` ist eine reine Funktion: Einstellung
  (``"system"`` oder Sprachcode) + Umgebung → aktiver Sprachcode.
  Nicht unterstützte Sprachen fallen auf Englisch.
- ``aktivieren`` lädt den Katalog und setzt ``LANGUAGE``, damit auch
  GTK-eigene Texte (Dateiauswahl, Knöpfe im Über-Fenster) mitziehen.
- ``_`` übersetzt zur Laufzeit in die aktive Sprache – auch wenn das
  aufrufende Modul vor ``aktivieren()`` importiert wurde (Weitergabe
  an den jeweils aktuellen Katalog, kein einmal gebundenes gettext).
- ``N_`` markiert Konstanten (z. B. Zustandsnamen), die bei der
  Anzeige mit ``_()`` übersetzt werden; die Werte selbst bleiben
  deutsch, damit Vergleiche unverändert bleiben – im Protokoll
  werden sie beim Einsetzen mit ``_()`` übersetzt.
"""
from __future__ import annotations

import gettext
import os
from pathlib import Path

#: Unterstützte Sprachen (Deutsch ist Quellsprache, ohne Katalog).
SPRACHEN = ("de", "en", "fr", "es")

#: Kataloge liegen im Paket (werden von install.sh mitkopiert).
LOCALE_DIR = Path(__file__).resolve().parent / "locale"

_DOMAENE = "crosswalk"

#: Aktiver Katalog; None bzw. NullTranslations = Deutsch (Quelltext).
_katalog: gettext.NullTranslations = gettext.NullTranslations()
_aktiv = "de"


def N_(botschaft: str) -> str:
    """Markiert einen Text für den Katalog, ohne ihn hier zu
    übersetzen (Übersetzung erst bei der Anzeige mit ``_()``)."""
    return botschaft


#: Anzeigenamen der Sprachen – jeder in seiner eigenen Sprache, damit
#: die Auswahl in den Einstellungen in jeder Systemsprache lesbar
#: bleibt. „Systemsprache" ist markiert (folgt der Anzeigesprache).
SPRACH_NAMEN = {
    "system": N_("Systemsprache"),
    "de": "Deutsch",
    "en": "English",
    "fr": "Français",
    "es": "Español",
}


def _kern(code: str) -> str:
    """„fr_FR.UTF-8" → „fr" (Charset/Variante/Land abschneiden)."""
    teil = code.strip().split(".", 1)[0].split("@", 1)[0]
    return teil.replace("-", "_").split("_", 1)[0].lower()


def _unterstuetzt(code: str) -> str | None:
    kandidat = _kern(code)
    return kandidat if kandidat in SPRACHEN else None


def sprache_waehlen(einstellung: str | None, umgebung) -> str:
    """Reine Funktion: Einstellung + Umgebungsvariablen → Sprachcode.

    Reihenfolge: ein gültiger Sprachcode in der Einstellung gewinnt
    immer; sonst („system", leer oder unbekannt) LANGUAGE → LC_ALL →
    LC_MESSAGES → LANG, wobei die erste unterstützte Sprache gewinnt
    (LANGUAGE darf eine Doppelpunkt-Liste tragen). Nichts davon
    unterstützt → Englisch."""
    gewaehlt = (einstellung or "").strip()
    if gewaehlt in SPRACHEN:
        return gewaehlt
    for variable in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        wert = (umgebung.get(variable) or "").strip()
        if not wert:
            continue
        teile = wert.split(":") if variable == "LANGUAGE" else [wert]
        for teil in teile:
            treffer = _unterstuetzt(teil)
            if treffer:
                return treffer
    return "en"


def aktivieren(sprache: str) -> str:
    """Lädt den Katalog für die Sprache und setzt ``LANGUAGE`` (damit
    GTK-eigene Texte mitziehen). Unbekannte Sprache → Englisch. Gibt
    den tatsächlich aktivierten Code zurück."""
    global _katalog, _aktiv
    ziel = sprache if sprache in SPRACHEN else "en"
    os.environ["LANGUAGE"] = ziel
    _katalog = gettext.translation(
        _DOMAENE, localedir=LOCALE_DIR, languages=[ziel], fallback=True)
    _aktiv = ziel
    return ziel


def aktive_sprache() -> str:
    """Der zuletzt über ``aktivieren`` gesetzte Sprachcode."""
    return _aktiv


def _(botschaft: str) -> str:
    """Übersetzt zur Laufzeit in die aktive Sprache (späte Bindung –
    siehe Modulkommentar)."""
    return _katalog.gettext(botschaft)


def ngettext(einzahl: str, mehrzahl: str, anzahl: int) -> str:
    """Einzahl/Mehrzahl zur Laufzeit (Pluralform je Sprache)."""
    return _katalog.ngettext(einzahl, mehrzahl, anzahl)
