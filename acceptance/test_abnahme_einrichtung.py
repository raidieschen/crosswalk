"""Abnahmetests Crosswalk 1.0.5 – Einrichtung erst am Ende – gestellt
vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befunde (Praxistest Stefan, 10.12.2026, Paket 1.0.4-1; im Code
bestätigt):

1. „Weiter“ in Schritt 1 prüft, SPEICHERT den Sicherungsordner und ruft
   ``engine.reload_config()`` – die Sicherung startet sofort, mit der
   Standardauswahl, bevor Schritt 2 und 3 überhaupt gezeigt wurden.
   Ordner, die man in Schritt 2 abschaltet, und die Standard-Bausteine
   sind dann schon unterwegs. Liegt am Ziel eine Sicherung und man
   wählt „Zurückholen“, kann die laufende Sicherung vorher die frischen
   Programmdaten des neuen Rechners über die gesicherten legen.
2. Die Suche nach einer vorhandenen Sicherung zählt das ganze Ziel ohne
   jede Anzeige; bei 48 GB vergehen Minuten ohne Rückmeldung,
   wiederholtes Klicken ändert nichts sichtbar.

Festlegung (Stefan, 10.12.2026): Wie bei Assistenten üblich werden erst
alle Angaben gesammelt, ausgeführt wird am Ende – mit Statusmeldung,
damit nie der Eindruck von Stillstand entsteht.

Prüfbar ohne GTK über das neue Modul ``crosswalk/einrichtung.py``:

  bestand_zaehlen(ziel, fortschritt=None, abbruch=None) -> Bestand
      Bestand: .anzahl, .groesse, .neueste, .abgebrochen
      fortschritt(anzahl) höchstens alle 100, spätestens alle 500
      Dateien, zum Schluss einmal mit der Gesamtzahl; abbruch ist ein
      threading.Event, geprüft spätestens alle 100 Dateien.
  Einrichtung(engine)
      .ziel_vormerken(ziel, mount="")   nur vormerken
      .fortfuehren_vormerken()           „Fortführen“ vormerken
      .zurueckholen_vorbereiten()        Sicherung anhalten, Ziel nur
                                         im Speicher setzen
      .ziel_verwerfen()                  Vormerkung und Speicherwerte
                                         zurücknehmen
      .abschliessen(excluded_toplevel, presets_enabled)
                                         alles auf einmal speichern,
                                         Sicherung starten
"""
from __future__ import annotations

import ast
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import StateDB

WURZEL = Path(__file__).resolve().parent.parent
WIZARD = WURZEL / "crosswalk" / "gui" / "wizard.py"
LOG = logging.getLogger("abnahme-einrichtung")


def _einrichtung():
    try:
        from crosswalk import einrichtung
    except ImportError as exc:  # pragma: no cover - Befund in 1.0.4
        pytest.fail(f"crosswalk/einrichtung.py fehlt: {exc}")
    return einrichtung


# =============================================================== Umgebung
@pytest.fixture
def heim(tmp_path, monkeypatch):
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    for ordner, datei, text in (("Dokumente", "brief.txt", "neu"),
                                ("Musik", "lied.txt", "musik")):
        (home / ordner).mkdir(parents=True)
        (home / ordner / datei).write_text(text)
    ziel.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return tmp_path, home, ziel


def _engine(tmp: Path) -> tuple[SyncEngine, Path]:
    """Zustand wie beim allerersten Start: weder Quelle noch Ziel."""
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
    if not datei.is_file():
        return {}
    return json.loads(datei.read_text(encoding="utf-8"))


def _warten(bis, timeout: float = 60.0) -> bool:
    ende = time.time() + timeout
    while time.time() < ende:
        if bis():
            return True
        time.sleep(0.1)
    return bis()


def _ziel_inhalt(ziel: Path) -> list[str]:
    return sorted(str(p.relative_to(ziel)) for p in ziel.rglob("*")
                  if p.is_file() and ".crosswalk" not in p.parts)


def _versionen(ziel: Path) -> list[Path]:
    meta = ziel / ".crosswalk"
    if not meta.is_dir():
        return []
    return [p for p in meta.rglob("*") if p.is_file()
            and ("versionen" in p.parts or "papierkorb" in p.parts)]


# ===================================================== Bestand zählen
def _baum(wurzel: Path, anzahl: int) -> None:
    for i in range(anzahl):
        ordner = wurzel / f"o{i // 100:02d}"
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / f"d{i:04d}.txt").write_bytes(b"x" * (i % 7 + 1))


def test_modul_ist_ohne_gtk_importierbar():
    code = ("import sys, crosswalk.einrichtung; "
            "sys.exit(1 if any(m == 'gi' or m.startswith('gi.') "
            "for m in sys.modules) else 0)")
    erg = subprocess.run([sys.executable, "-c", code], cwd=WURZEL,
                         capture_output=True, text=True)
    assert erg.returncode == 0, (
        f"crosswalk.einrichtung lädt GTK/gi oder fehlt: {erg.stderr[-400:]}")


def test_bestand_zaehlt_dateien_groesse_und_juengste(tmp_path):
    e = _einrichtung()
    _baum(tmp_path, 30)
    jung = tmp_path / "o00" / "d0001.txt"
    jetzt = time.time()
    os.utime(jung, (jetzt + 3600, jetzt + 3600))
    b = e.bestand_zaehlen(tmp_path)
    assert b.anzahl == 30
    assert b.groesse == sum(i % 7 + 1 for i in range(30))
    assert abs(b.neueste - (jetzt + 3600)) < 1
    assert b.abgebrochen is False


def test_bestand_ohne_crosswalk_ordner(tmp_path):
    e = _einrichtung()
    _baum(tmp_path, 5)
    meta = tmp_path / ".crosswalk" / "versionen"
    meta.mkdir(parents=True)
    for i in range(20):
        (meta / f"v{i}").write_text("alt")
    assert e.bestand_zaehlen(tmp_path).anzahl == 5, (
        "Versionen und Papierkorb (.crosswalk) zählen nicht als Sicherung")


def test_bestand_fehlender_ordner(tmp_path):
    b = _einrichtung().bestand_zaehlen(tmp_path / "gibt-es-nicht")
    assert b.anzahl == 0 and b.abgebrochen is False


def test_bestand_meldet_laufend(tmp_path):
    """Statt Minuten ohne Rückmeldung: laufende Zahl, nicht je Datei."""
    e = _einrichtung()
    _baum(tmp_path, 1234)
    meldungen: list[int] = []
    b = e.bestand_zaehlen(tmp_path, fortschritt=meldungen.append)
    assert b.anzahl == 1234
    assert meldungen, "Keine Fortschrittsmeldung"
    assert meldungen[-1] == 1234, "Zum Schluss die Gesamtzahl melden"
    assert meldungen == sorted(set(meldungen)), "Zahlen nur steigend"
    schritte = [b2 - a for a, b2 in zip([0] + meldungen, meldungen)]
    assert max(schritte) <= 500, f"Zu selten gemeldet: {meldungen}"
    assert min(schritte[:-1] or [100]) >= 100, (
        f"Zu oft gemeldet (je Datei flutet die Oberfläche): {meldungen[:10]}")


def test_bestand_laesst_sich_abbrechen(tmp_path):
    e = _einrichtung()
    _baum(tmp_path, 2000)
    abbruch = threading.Event()
    meldungen: list[int] = []

    def melden(n: int) -> None:
        meldungen.append(n)
        abbruch.set()

    b = e.bestand_zaehlen(tmp_path, fortschritt=melden, abbruch=abbruch)
    assert b.abgebrochen is True
    assert b.anzahl <= meldungen[0] + 100, (
        f"Abbruch erst nach {b.anzahl} Dateien (erste Meldung {meldungen[0]})")


# ================================================= Einrichtung: Vormerken
def test_vormerken_aendert_nichts(heim):
    tmp, home, ziel = heim
    e = _einrichtung()
    engine, datei = _engine(tmp)
    s = e.Einrichtung(engine)
    s.ziel_vormerken(str(ziel), "")
    s.fortfuehren_vormerken()
    assert engine.config.get("target") == "", "Ziel vor „Fertig“ in der Konfiguration"
    assert engine.config.get("source") == ""
    assert not engine.config.get("adopt_existing_on_start")
    assert "target" not in _datei(datei) or not _datei(datei)["target"]


def test_abschliessen_speichert_alles_auf_einmal(heim, monkeypatch):
    tmp, home, ziel = heim
    e = _einrichtung()
    engine, datei = _engine(tmp)
    neu_geladen: list[int] = []
    monkeypatch.setattr(engine, "reload_config", lambda: neu_geladen.append(1))
    gespeichert: list[dict] = []
    echt = engine.config.save

    def save():
        gespeichert.append(engine.config.as_dict())
        echt()

    monkeypatch.setattr(engine.config, "save", save)
    s = e.Einrichtung(engine)
    s.ziel_vormerken(str(ziel), "/mnt/nas")
    s.fortfuehren_vormerken()
    vorher = time.time()
    s.abschliessen({"Musik"}, ["thunderbird"])
    assert len(gespeichert) == 1, f"{len(gespeichert)}× gespeichert, erwartet 1×"
    assert neu_geladen == [1], "reload_config genau einmal, am Schluss"
    d = _datei(datei)
    assert d.get("target") == str(ziel)
    assert d.get("source") == str(home), "Quelle = persönlicher Ordner"
    assert d.get("expected_mount") == "/mnt/nas"
    assert d.get("excluded_toplevel") == ["Musik"]
    assert d.get("presets_enabled") == ["thunderbird"]
    assert d.get("adopt_existing_on_start") is True
    ts = float(engine.state_db.stat_get("setup_ts", "0") or 0)
    assert ts >= vorher - 1, "Zeitpunkt der Einrichtung (setup_ts) fehlt"


def test_abschliessen_ohne_fortfuehren(heim, monkeypatch):
    tmp, home, ziel = heim
    e = _einrichtung()
    engine, datei = _engine(tmp)
    monkeypatch.setattr(engine, "reload_config", lambda: None)
    s = e.Einrichtung(engine)
    s.ziel_vormerken(str(ziel))
    s.abschliessen([], [])
    assert not _datei(datei).get("adopt_existing_on_start")


def test_abschliessen_ohne_ziel_verweigert(heim, monkeypatch):
    tmp, home, ziel = heim
    e = _einrichtung()
    engine, datei = _engine(tmp)
    monkeypatch.setattr(engine, "reload_config", lambda: None)
    with pytest.raises(ValueError):
        e.Einrichtung(engine).abschliessen([], [])
    assert not _datei(datei).get("target")


def test_zurueckholen_haelt_an_und_schreibt_nichts(heim, monkeypatch):
    tmp, home, ziel = heim
    e = _einrichtung()
    engine, datei = _engine(tmp)
    monkeypatch.setattr(engine, "reload_config", lambda: None)
    s = e.Einrichtung(engine)
    s.ziel_vormerken(str(ziel))
    s.zurueckholen_vorbereiten()
    assert engine.paused is True, "Sicherung muss vor dem Zurückholen angehalten sein"
    assert engine.config.get("target") == str(ziel), (
        "Der Wiederherstellungs-Assistent liest das Ziel aus der Konfiguration")
    assert engine.config.get("source") == str(home)
    assert not _datei(datei).get("target"), "Zurückholen speichert nichts"
    s.ziel_verwerfen()
    assert engine.config.get("target") == "", "Anderer Ordner: Speicherwert zurück"
    assert engine.config.get("source") == ""
    s.ziel_vormerken(str(ziel))
    s.zurueckholen_vorbereiten()
    s.abschliessen([], [])
    assert engine.paused is False, "Nach „Fertig“ läuft die Sicherung"
    assert _datei(datei).get("target") == str(ziel)


# ===================================== Verhalten mit laufender Sicherung
def test_vor_fertig_wird_nichts_gesichert(heim):
    """Befund 1: Bis „Fertig“ bleibt das Ziel unberührt; danach gilt
    die Auswahl aus Schritt 2 von Anfang an (abgeschalteter Ordner
    kommt nie an)."""
    tmp, home, ziel = heim
    e = _einrichtung()
    engine, datei = _engine(tmp)
    engine.start()
    try:
        s = e.Einrichtung(engine)
        s.ziel_vormerken(str(ziel))
        time.sleep(3.5)
        assert _ziel_inhalt(ziel) == [], f"Vor „Fertig“ gesichert: {_ziel_inhalt(ziel)}"
        assert not _datei(datei).get("target")
        s.abschliessen(["Musik"], [])
        assert _warten(lambda: (ziel / "Dokumente" / "brief.txt").is_file()
                       and engine.snapshot()["pending"] == 0), (
            f"Sicherung startet nach „Fertig“ nicht: {engine.snapshot()}")
        time.sleep(1.5)
        assert not (ziel / "Musik").exists(), (
            "In Schritt 2 abgeschalteter Ordner wurde trotzdem gesichert")
    finally:
        engine.stop()


def test_zurueckholen_ueberschreibt_die_sicherung_nicht(heim):
    """Befund 1: Liegt eine Sicherung vor, legt Crosswalk vor dem
    Zurückholen nichts vom neuen Rechner darüber (keine neue Fassung)."""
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
        time.sleep(3.5)
        assert (ziel / "Dokumente" / "brief.txt").read_text() == "alt-gut"
        assert _versionen(ziel) == [], "Sicherung lief während des Zurückholens"
        assert not (ziel / "Musik").exists()
        bericht = engine.restore_full(["Dokumente"], [])
        assert bericht["dateien"] + bericht["konflikte"] >= 1
        s.fortfuehren_vormerken()
        s.abschliessen([], [])
        assert _warten(lambda: (ziel / "Musik" / "lied.txt").is_file()), (
            f"Sicherung läuft nach „Fertig“ nicht weiter: {engine.snapshot()}")
    finally:
        engine.stop()


# ========================================================= Assistent (statisch)
def _wizard() -> str:
    return WIZARD.read_text(encoding="utf-8")


def _methode(text: str, name: str) -> str:
    baum = ast.parse(text)
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.FunctionDef) and knoten.name == name:
            return ast.get_source_segment(text, knoten) or ""
    pytest.fail(f"wizard.py: Methode {name} fehlt")


def test_assistent_schreibt_nicht_selbst():
    """Gespeichert und gestartet wird nur über Einrichtung.abschliessen."""
    text = _wizard()
    verboten = {
        "pruefen_speichern": "Schritt 1 speichert nicht mehr",
        "reload_config": "Start nur über einrichtung.abschliessen",
        ".save(": "Speichern nur über einrichtung.abschliessen",
        "config.set(": "Konfiguration nur über einrichtung",
        "config.update(": "Konfiguration nur über einrichtung",
        "stat_set(": "setup_ts setzt einrichtung.abschliessen",
    }
    funde = [f"{k}: {v}" for k, v in verboten.items() if k in text]
    assert not funde, "wizard.py:\n" + "\n".join(funde)


def test_assistent_nutzt_einrichtung():
    text = _wizard()
    assert re.search(r"from \.\.einrichtung import|from crosswalk\.einrichtung import"
                     r"|import crosswalk\.einrichtung", text), (
        "wizard.py nutzt crosswalk.einrichtung nicht")
    for name in ("bestand_zaehlen(", "ziel_vormerken(", "fortfuehren_vormerken(",
                 "zurueckholen_vorbereiten(", "ziel_verwerfen(", "abschliessen("):
        assert name in text, f"wizard.py ruft {name.rstrip('(')} nicht auf"
    assert "Sicherungsordner gespeichert." not in text, (
        "Meldung wäre jetzt falsch – in Schritt 1 wird nichts gespeichert")


def test_zurueckholen_haelt_vor_dem_assistenten_an():
    rumpf = _methode(_wizard(), "_bestand_zurueckholen")
    a = rumpf.find("zurueckholen_vorbereiten(")
    b = rumpf.find("RestoreWizard(")
    assert a != -1 and b != -1 and a < b, (
        "Erst Sicherung anhalten und Ziel bereitstellen, dann den "
        "Wiederherstellungs-Assistenten öffnen")


def test_assistent_zeigt_status():
    """Kein Eindruck von Stillstand: Suche und Abschluss sagen, was läuft."""
    text = _wizard()
    assert re.search(r"Suche vorhandene Sicherung …[^\"]*\{anzahl\}", text), (
        "Laufende Zahl bei der Suche („Suche vorhandene Sicherung … "
        "({anzahl} Dateien)“) fehlt")
    assert "Richte Sicherung ein …" in text, "Statusmeldung beim Abschluss fehlt"
    assert "Prüfe Verbindung …" in text or "Prüfe Verbindung …" in (
        WURZEL / "crosswalk/gui/pages.py").read_text(encoding="utf-8")
    assert re.search(r"Gtk\.Spinner\(|Adw\.Spinner\(", text), (
        "Sichtbares Arbeitszeichen (Spinner) in Schritt 1 fehlt")
