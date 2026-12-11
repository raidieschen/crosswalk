"""Abnahmetests Crosswalk 1.0.6 – Einrichtung abbrechen – gestellt vom
Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befund (Praxistest Stefan, 10.12.2026, Paket 1.0.5-1): Der Assistent
hat keinen Abbrechen-Knopf, das Schließen-Kreuz ist ausgeblendet. Seit
1.0.5 ist ein Abbruch harmlos (vor „Fertig“ wird nichts gespeichert);
Beenden über die Leiste hat Stefan erfolgreich getestet.

Festlegung (Stefan, 10.12.2026): „Abbrechen“ auf allen drei Seiten.
Dazu der Hinweistext zur Netzlaufwerk-Prüfung im Assistenten: Dort gibt
es kein „Speichern“ und kein „Erweitert“, es gilt „Fertig“.

Neu in ``crosswalk/einrichtung.py``:

  Einrichtung.abbrechen()   nichts speichern, nichts starten; Werte,
                            die „Zurückholen“ im Speicher gesetzt hat,
                            zurücknehmen; eine angehaltene Sicherung
                            bleibt angehalten (das Programm endet ja).
"""
from __future__ import annotations

import ast
import json
import logging
import time
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import StateDB

WURZEL = Path(__file__).resolve().parent.parent
WIZARD = WURZEL / "crosswalk" / "gui" / "wizard.py"
PAGES = WURZEL / "crosswalk" / "gui" / "pages.py"
LOG = logging.getLogger("abnahme-abbruch")

HINWEIS_ASSISTENT = "ermittelt Crosswalk bei „Fertig“ selbst"
HINWEIS_EINSTELLUNGEN = "Beim Speichern versucht "
HINWEIS_ZURUECKGEHOLT = "zurückgeholten Dateien bleiben auf diesem Rechner"


@pytest.fixture
def heim(tmp_path, monkeypatch):
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    (home / "Dokumente").mkdir(parents=True)
    (home / "Dokumente" / "brief.txt").write_text("neu")
    ziel.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return tmp_path, home, ziel


def _engine(tmp: Path):
    datei = tmp / "config.json"
    cfg = Config(path=datei)
    cfg.update({
        "source": "", "target": "", "expected_mount": "",
        "selection_mode": "home_smart", "excluded_toplevel": [],
        "presets_enabled": [], "settle_seconds": 1.0, "poll_seconds": 1.0,
        "delete_mode": "trash",
    })
    return SyncEngine(cfg, StateDB(tmp / "s.db"), LOG), datei


def _datei(datei: Path) -> dict:
    return json.loads(datei.read_text(encoding="utf-8")) if datei.is_file() else {}


def _beobachten(engine, monkeypatch) -> dict:
    zaehler = {"save": 0, "reload": 0}

    def save():
        zaehler["save"] += 1

    def reload_config():
        zaehler["reload"] += 1

    monkeypatch.setattr(engine.config, "save", save)
    monkeypatch.setattr(engine, "reload_config", reload_config)
    return zaehler


def _einrichtung():
    from crosswalk import einrichtung
    if not hasattr(einrichtung.Einrichtung, "abbrechen"):
        pytest.fail("Einrichtung.abbrechen fehlt")
    return einrichtung


# ============================================================ Modul
def test_abbrechen_speichert_nichts(heim, monkeypatch):
    tmp, home, ziel = heim
    e = _einrichtung()
    engine, datei = _engine(tmp)
    zaehler = _beobachten(engine, monkeypatch)
    s = e.Einrichtung(engine)
    s.ziel_vormerken(str(ziel), "/mnt/nas")
    s.fortfuehren_vormerken()
    s.abbrechen()
    s.abbrechen()  # zweimal darf nichts ausmachen
    assert zaehler == {"save": 0, "reload": 0}, f"Abbrechen schreibt/startet: {zaehler}"
    assert engine.config.get("target") == ""
    assert engine.config.get("source") == ""
    assert not engine.config.get("adopt_existing_on_start")
    assert not engine.state_db.stat_get("setup_ts", ""), "setup_ts nach Abbruch gesetzt"
    with pytest.raises(ValueError):
        s.abschliessen([], [])  # nach Abbruch ist nichts mehr vorgemerkt


def test_abbrechen_nach_zurueckholen(heim, monkeypatch):
    tmp, home, ziel = heim
    e = _einrichtung()
    engine, datei = _engine(tmp)
    zaehler = _beobachten(engine, monkeypatch)
    s = e.Einrichtung(engine)
    s.ziel_vormerken(str(ziel))
    s.zurueckholen_vorbereiten()
    assert engine.config.get("target") == str(ziel)
    s.abbrechen()
    assert zaehler == {"save": 0, "reload": 0}, f"Abbrechen schreibt/startet: {zaehler}"
    assert engine.config.get("target") == "", "Ziel aus „Zurückholen“ bleibt im Speicher"
    assert engine.config.get("source") == ""
    assert engine.paused is True, (
        "Bis zum Programmende darf die Sicherung nicht anlaufen")
    assert not _datei(datei).get("target")


def test_abbruch_mit_laufender_sicherung(heim):
    """Zwischen Abbruch und Programmende wird nichts gesichert, danach
    steht nichts in der Konfigurationsdatei."""
    tmp, home, ziel = heim
    (ziel / "Dokumente").mkdir()
    (ziel / "Dokumente" / "brief.txt").write_text("alt-gut")
    e = _einrichtung()
    engine, datei = _engine(tmp)
    engine.start()
    try:
        s = e.Einrichtung(engine)
        s.ziel_vormerken(str(ziel))
        s.zurueckholen_vorbereiten()
        engine.restore_full(["Dokumente"], [])
        s.abbrechen()
        time.sleep(3.5)
        assert (ziel / "Dokumente" / "brief.txt").read_text() == "alt-gut"
        inhalt = sorted(str(p.relative_to(ziel)) for p in ziel.rglob("*")
                        if p.is_file() and ".crosswalk" not in p.parts)
        assert inhalt == ["Dokumente/brief.txt"], f"Nach Abbruch gesichert: {inhalt}"
    finally:
        engine.stop()
    assert not _datei(datei).get("target"), "Nach Abbruch steht ein Ziel in der Datei"


# ============================================================ Assistent (statisch)
def _text(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _methode(text: str, name: str) -> str:
    for knoten in ast.walk(ast.parse(text)):
        if isinstance(knoten, ast.FunctionDef) and knoten.name == name:
            return ast.get_source_segment(text, knoten) or ""
    pytest.fail(f"wizard.py: Methode {name} fehlt")


def test_abbrechen_auf_allen_seiten():
    """Alle drei Seiten entstehen über _seite – dort sitzt der Knopf."""
    text = _text(WIZARD)
    assert text.count("self._seite(") >= 3, "Nicht alle Seiten über _seite gebaut"
    rumpf = _methode(text, "_seite")
    assert '_("Abbrechen")' in rumpf, "Knopf „Abbrechen“ fehlt im Seitenrumpf"
    assert "_abbrechen" in rumpf, "Knopf „Abbrechen“ ist nicht verbunden"


def test_escape_bricht_ab():
    text = _text(WIZARD)
    assert "Escape" in text, "Escape-Taste nicht belegt"


def test_abbrechen_beendet_ohne_zu_speichern():
    text = _text(WIZARD)
    _methode(text, "_abbrechen")
    assert ".abbrechen()" in text, "wizard.py ruft einrichtung.abbrechen nicht auf"
    assert ".quit()" in text, "Abbrechen beendet Crosswalk nicht (app.quit)"
    assert HINWEIS_ZURUECKGEHOLT in text, (
        "Hinweis nach „Zurückholen“ fehlt: „Die zurückgeholten Dateien "
        "bleiben auf diesem Rechner. …“")


def test_hinweis_netzlaufwerk_im_assistenten():
    text = _text(PAGES)
    assert HINWEIS_ASSISTENT in text, (
        "Im Assistenten gilt „Fertig“, nicht „Speichern“/„Erweitert“")
    assert HINWEIS_EINSTELLUNGEN in text, (
        "Auf der Einstellungen-Seite bleibt der bisherige Text")
