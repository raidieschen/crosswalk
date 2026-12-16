"""Abnahmetests Crosswalk 1.0.8 – Autostart ab der Einrichtung – gestellt
vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befund (Prüfer, 16.12.2026, mit dem veröffentlichten Paket 1.0.7-1
nachgestellt): Nach einer frischen Paket-Installation legt niemand den
Autostart an – das tun nur ``install.sh`` und der Schalter in den
Einstellungen. Nach dem nächsten Neustart läuft keine Sicherung, ohne
jeden Hinweis. Dasselbe trifft, wer von ``install.sh`` auf das Paket
umsteigt: ``uninstall.sh`` entfernt den Autostart, die Einrichtung bleibt,
der Assistent erscheint nicht mehr.

Zweiter Befund: ``enable()``/``disable()`` geben nichts zurück, der
Schalter wertet das als Fehler und meldet jedes Mal „Autostart konnte
nicht geändert werden“.

Soll (``crosswalk/autostart.py``, ohne GTK):

  MERKER = "autostart_eingerichtet"      # Schlüssel in state_db (stats)
  enable() -> bool, disable() -> bool    # False bei OSError, keine Ausnahme
  einmal_einrichten(engine) -> bool      # genau einmal, nur aus dem Paket,
                                         # nur mit Quelle und Ziel

Aufgerufen wird es in ``Einrichtung.abschliessen()`` und beim
Programmstart (``gui/app.py``, ``do_startup``).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from crosswalk import autostart

WURZEL = Path(__file__).resolve().parent.parent
DATEI = "de.f43.Crosswalk.desktop"


class _Config(dict):
    gespeichert = 0

    def save(self):
        self.gespeichert += 1


class _Db:
    def __init__(self):
        self.werte: dict[str, str] = {}

    def stat_get(self, key, default=""):
        return self.werte.get(key, default)

    def stat_set(self, key, value):
        self.werte[key] = value


class _Engine:
    def __init__(self, **cfg):
        self.config = _Config(source="/home/x", target="/mnt/x", **cfg)
        self.state_db = _Db()
        self.geladen = 0

    def set_paused(self, _an):
        pass

    def reload_config(self):
        self.geladen += 1


@pytest.fixture
def ordner(tmp_path, monkeypatch) -> Path:
    d = tmp_path / "config" / "autostart"
    monkeypatch.setattr(autostart, "AUTOSTART_DIR", d)
    monkeypatch.setattr(autostart, "DESKTOP_FILE", d / DATEI)
    monkeypatch.setattr(autostart, "DESKTOP_FILE_ALT", d / "crosswalk.desktop")
    monkeypatch.setattr(autostart, "laeuft_aus_paket", lambda: True)
    return d


# ============================================================== Rückgabe
def test_schalter_meldet_erfolg(ordner):
    """Der Schalter zeigt seine Fehlermeldung bei ``not ok``."""
    assert autostart.enable() is True
    assert (ordner / DATEI).is_file()
    assert autostart.disable() is True
    assert not (ordner / DATEI).exists()
    assert autostart.disable() is True, "Ausschalten ohne Eintrag ist kein Fehler"


def test_schalter_meldet_misserfolg(ordner):
    ordner.parent.mkdir(parents=True)
    ordner.write_text("kein Ordner")
    assert autostart.enable() is False, "Schreibfehler → False, keine Ausnahme"


# ====================================================== genau einmal
def test_einmal_einrichten(ordner):
    e = _Engine()
    assert autostart.einmal_einrichten(e) is True
    text = (ordner / DATEI).read_text(encoding="utf-8")
    assert "Exec=/usr/bin/crosswalk --hidden" in text
    assert e.state_db.werte.get(autostart.MERKER), "Merker nicht gesetzt"
    assert autostart.MERKER == "autostart_eingerichtet"


def test_abgeschaltet_bleibt_abgeschaltet(ordner):
    e = _Engine()
    autostart.einmal_einrichten(e)
    autostart.disable()
    assert autostart.einmal_einrichten(e) is False
    assert not (ordner / DATEI).exists(), (
        "Wer den Autostart abschaltet, bekommt ihn nicht wieder eingeschaltet")


def test_nur_aus_dem_paket(ordner, monkeypatch):
    monkeypatch.setattr(autostart, "laeuft_aus_paket", lambda: False)
    e = _Engine()
    assert autostart.einmal_einrichten(e) is False
    assert not ordner.exists() and not e.state_db.werte


@pytest.mark.parametrize("fehlt", ["source", "target"])
def test_nicht_vor_der_einrichtung(ordner, fehlt):
    e = _Engine()
    e.config[fehlt] = ""
    assert autostart.einmal_einrichten(e) is False
    assert not ordner.exists() and not e.state_db.werte


def test_misserfolg_wird_spaeter_nachgeholt(ordner):
    ordner.parent.mkdir(parents=True)
    ordner.write_text("kein Ordner")
    e = _Engine()
    assert autostart.einmal_einrichten(e) is False
    assert not e.state_db.werte, "Ohne Erfolg kein Merker – sonst nie wieder ein Versuch"
    ordner.unlink()
    assert autostart.einmal_einrichten(e) is True


# ============================================================ Aufrufer
def test_fertig_im_assistenten_richtet_ein(ordner):
    from crosswalk.einrichtung import Einrichtung
    e = _Engine()
    e.config["target"] = ""
    x = Einrichtung(e)
    x.ziel_vormerken("/mnt/nas/x")
    assert not ordner.exists(), "Vor „Fertig“ wird nichts eingerichtet"
    x.abschliessen(["snap"], ["desktop"])
    assert (ordner / DATEI).is_file(), "„Fertig“ richtet den Autostart nicht ein"
    assert e.config.gespeichert == 1 and e.geladen == 1


def test_programmstart_holt_es_nach():
    """Umstieg von install.sh: eingerichtet, aber ohne Autostart."""
    text = (WURZEL / "crosswalk/gui/app.py").read_text(encoding="utf-8")
    rumpf = re.split(r"\n    def ", text.split("def do_startup", 1)[1])[0]
    assert re.search(r"\beinmal_einrichten\(self\.engine\)", rumpf), (
        "do_startup ruft autostart.einmal_einrichten(self.engine) nicht auf")


# ================================================================ Doku
def test_readme_autostart():
    text = (WURZEL / "README.md").read_text(encoding="utf-8")
    abschnitt = text.split("## Installation", 1)[1].split("### Aus dem Quelltext", 1)[0]
    assert re.search(r"bei\s+jeder\s+Anmeldung", abschnitt), (
        "README/Installation: Crosswalk startet ab der Einrichtung bei jeder Anmeldung")
    assert "Abmelden und wieder anmelden" not in abschnitt, "Schritt entfällt"
