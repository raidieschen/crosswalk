"""0.2.10: Ruhe nach Änderungen (Befund F0 – dconf-Übertragungsschleife).

Der Abzug der Desktop-Einstellungen liegt im überwachten Ordner; wurde
er bei jedem Lauf neu geschrieben, zündete er die eigene Überwachung
endlos (4.501 inhaltsgleiche Stände im Praxistest). Jetzt gilt:

- 2.1 Der Abzug wird nur bei geändertem Inhalt geschrieben.
- 2.2 Erst die Drossel, dann der Abzug; die Drossel wird scharf, sobald
  irgendein Gruppenmitglied übertragen wurde (auch über den Partner-
  Zweig, auch bei der Erstsicherung).
- 2.3 Ohne echte Inhaltsänderung in der Gruppe: kein Stand, keine
  Übertragung; kein zweiter Stand durch Doppel-Aufträge im selben Lauf.
- 2.4 „N übertragen" zählt nur wirklich kopierte Dateien (Partner
  eingeschlossen); bei 0 entfällt die Zeile.

Die Abnahmetests des Prüfers (acceptance/test_abnahme_ruhe.py) prüfen
das Gesamtverhalten mit echter Überwachung. Diese Datei prüft die
einzelnen Regeln gezielt und enthält den vom Auftrag geforderten
Thunderbird-Test (andere Gruppe als dconf, gleiche Regeln).
"""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import OP_UPSERT, StateDB

log = logging.getLogger("test")

TB = ".thunderbird/abc.default-release"
DCONF = ".config/dconf"


@pytest.fixture()
def setup(tmp_path):
    src = tmp_path / "quelle"
    dst = tmp_path / "ziel"
    src.mkdir()
    dst.mkdir()
    engines = []

    def make(**overrides):
        cfg = Config(path=tmp_path / f"cfg_{time.time_ns()}.json")
        cfg.update(
            {
                "source": str(src),
                "target": str(dst),
                "settle_seconds": 0.2,
                "poll_seconds": 0.2,
                "version_days": 14,
                "trash_days": 30,
                "full_scan_minutes": 0,
                "expected_mount": "",
                "preset_min_interval_seconds": 0,
            }
        )
        cfg.update(overrides)
        engine = SyncEngine(
            cfg, StateDB(tmp_path / f"s_{time.time_ns()}.db"), log)
        engines.append(engine)
        return engine

    yield src, dst, make
    for engine in engines:
        engine.stop()


def schreibe(src: Path, rel: str, inhalt: str) -> Path:
    p = src / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(inhalt, encoding="utf-8")
    return p


def staende(dst: Path, rel_dir: str, name: str) -> list[str]:
    versionen = dst / ".crosswalk" / "versionen" / rel_dir
    if not versionen.is_dir():
        return []
    return sorted(p.name for p in versionen.glob(f"{name}.v*"))


def dconf_attrappe(tmp_path: Path, monkeypatch, user: Path) -> None:
    """`dconf dump /` gibt den Inhalt von `user` aus (wie die Abnahme)."""
    attrappe = tmp_path / "bin"
    attrappe.mkdir(exist_ok=True)
    skript = attrappe / "dconf"
    skript.write_text(
        '#!/bin/sh\n'
        'if [ "$1" = "dump" ]; then cat "$CW_TEST_DCONF_USER"; exit $?; fi\n'
        'exit 0\n'
    )
    skript.chmod(0o755)
    monkeypatch.setenv(
        "PATH", f"{attrappe}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("CW_TEST_DCONF_USER", str(user))


def intervall_abgelaufen(engine: SyncEngine) -> None:
    """Alle Drossel-Merker so altern, als sei das Intervall vorbei."""
    for key in list(engine._preset_letzte):
        engine._preset_letzte[key] = time.monotonic() - 100000
    for key, (due, rels) in list(engine._preset_nachlauf.items()):
        engine._preset_nachlauf[key] = (0.0, rels)


# ------------------------------------------- Pflicht-Test aus dem Auftrag
def test_thunderbird_ein_mitglied_geaendert_ein_stand_dann_ruhe(
    setup, caplog,
):
    """Thunderbird-Gruppe: Änderung NUR an key4.db → je GENAU EIN Stand
    von key4.db und logins.json mit demselben Stempel (der logins-Stand
    enthält den alten Inhalt) – danach Ruhe: ein weiterer Lauf ohne
    Änderung erzeugt weder Stände noch Übertragungszeilen."""
    src, dst, make = setup
    schreibe(src, f"{TB}/logins.json", "logins-alt")
    schreibe(src, f"{TB}/key4.db", "schluessel-alt")
    engine = make(presets_enabled=["thunderbird"])
    engine._full_scan()
    with caplog.at_level(logging.INFO, logger="test"):
        engine._flush_queue()
    assert (dst / TB / "logins.json").read_text() == "logins-alt"
    assert (dst / TB / "key4.db").read_text() == "schluessel-alt"
    # Erstsicherung legt keine Stände an (nichts Altes zu bewahren).
    assert staende(dst, TB, "logins.json") == []
    assert staende(dst, TB, "key4.db") == []

    caplog.clear()
    schreibe(src, f"{TB}/key4.db", "schluessel-NEU")
    with caplog.at_level(logging.INFO, logger="test"):
        engine.state_db.enqueue(f"{TB}/key4.db", OP_UPSERT)
        engine._flush_queue()

    logins_staende = staende(dst, TB, "logins.json")
    key4_staende = staende(dst, TB, "key4.db")
    assert len(key4_staende) == 1, f"key4.db: {key4_staende}"
    assert len(logins_staende) == 1, (
        f"unverändertes Gruppenmitglied braucht genau einen Stand "
        f"mit dem Gruppenstempel: {logins_staende}")
    assert (key4_staende[0].rsplit(".v", 1)[1]
            == logins_staende[0].rsplit(".v", 1)[1]), (
        "kein gemeinsamer Stempel: "
        f"{key4_staende} vs. {logins_staende}")
    versionen = dst / ".crosswalk" / "versionen" / TB
    assert (versionen / logins_staende[0]).read_text() == "logins-alt"
    assert (versionen / key4_staende[0]).read_text() == "schluessel-alt"
    assert (dst / TB / "logins.json").read_text() == "logins-alt"

    # Ruhe: dieselben Aufträge ohne jede Änderung noch einmal – nichts
    # darf mehr passieren (das war die F0-Schleife).
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="test"):
        engine.state_db.enqueue_many(
            [(f"{TB}/key4.db", OP_UPSERT),
             (f"{TB}/logins.json", OP_UPSERT)])
        engine._flush_queue()
        engine._flush_queue()
    assert staende(dst, TB, "logins.json") == logins_staende
    assert staende(dst, TB, "key4.db") == key4_staende
    laeufe = [r.getMessage() for r in caplog.records
              if "Übertragungslauf" in r.getMessage()]
    assert laeufe == [], f"Leerlauf-Läufe protokolliert: {laeufe}"


# ------------------------------------------------------------------ 2.1
def test_abzug_nur_bei_inhaltsaenderung_neu(setup, tmp_path, monkeypatch):
    """Gleicher Dump-Inhalt: Datei bleibt unangetastet (Inode UND
    mtime), Rückgabe False. Geänderter Inhalt: geschrieben, True."""
    src, dst, make = setup
    user = schreibe(src, f"{DCONF}/user", "stand-1")
    dconf_attrappe(tmp_path, monkeypatch, user)
    engine = make(presets_enabled=["desktop"])
    abzug = src / DCONF / "dconf-sicherung.txt"

    assert engine._write_dconf_dump() is True  # erster Abzug überhaupt
    kennung = (abzug.stat().st_ino, abzug.stat().st_mtime_ns)
    assert engine._write_dconf_dump() is False
    assert (abzug.stat().st_ino, abzug.stat().st_mtime_ns) == kennung, (
        "Abzug bei gleichem Inhalt ersetzt (das zündet die Überwachung)")

    user.write_text("stand-2", encoding="utf-8")
    assert engine._write_dconf_dump() is True
    assert abzug.read_text(encoding="utf-8") == "stand-2"


# ------------------------------------------------------------------ 2.2
def test_drossel_scharf_durch_partner_und_kein_abzug_in_der_wartezeit(
    setup, tmp_path, monkeypatch,
):
    """Die Drossel bleibt nach einem nachlaufenden Lauf SCHARF, obwohl
    die Binärdatei selbst unverändert war und nur über den Partner-
    Zweig mitkam (vorher: ab da nie wieder gedrosselt → Schleife).
    Und: In der Wartezeit wird der Abzug nicht geschrieben."""
    src, dst, make = setup
    user = schreibe(src, f"{DCONF}/user", "stand-1")
    dconf_attrappe(tmp_path, monkeypatch, user)
    engine = make(presets_enabled=["desktop"],
                  preset_min_interval_seconds=3600)
    abzug = src / DCONF / "dconf-sicherung.txt"

    engine._full_scan()
    engine._flush_queue()  # Erstsicherung scharf geschaltet
    assert (dst / DCONF / "user").is_file()
    assert (dst / DCONF / "dconf-sicherung.txt").is_file()
    assert engine._preset_letzte, "Erstsicherung schaltet die Drossel nicht"

    # Änderung innerhalb des Intervalls: gedrosselt, KEIN Abzug.
    user.write_text("stand-2", encoding="utf-8")
    kennung = (abzug.stat().st_ino, abzug.stat().st_mtime_ns)
    engine.state_db.enqueue(f"{DCONF}/user", OP_UPSERT)
    engine._flush_queue()
    assert (abzug.stat().st_ino, abzug.stat().st_mtime_ns) == kennung, (
        "Abzug in der Drossel-Wartezeit geschrieben")
    assert (dst / DCONF / "user").read_text() == "stand-1"

    # Intervall vorbei → Nachlauf: Abzug überträgt, die unveränderte
    # Binärdatei kommt über den Partner-Zweig mit.
    intervall_abgelaufen(engine)
    faellig = engine._preset_nachlauf_faellig()
    engine.state_db.enqueue_many([(r, OP_UPSERT) for r in faellig])
    vorher = min(engine._preset_letzte.values())
    engine._flush_queue()
    assert (dst / DCONF / "user").read_text() == "stand-2"
    assert (dst / DCONF / "dconf-sicherung.txt").read_text() == "stand-2"
    nachher = min(engine._preset_letzte.values())
    assert nachher > vorher, (
        "Partner-Übertragung hat die Drossel nicht scharf geschaltet – "
        "der alte F0-Zustand (nie wieder gedrosselt)")

    # Und bleibt scharf: ein sofortiger weiterer Lauf wird gedrosselt.
    user.write_text("stand-3", encoding="utf-8")
    engine.state_db.enqueue(f"{DCONF}/user", OP_UPSERT)
    engine._flush_queue()
    assert (dst / DCONF / "user").read_text() == "stand-2"
    assert engine._preset_nachlauf, "Nachlauf nicht vorgemerkt"


# ------------------------------------------------------------------ 2.3
def test_kein_zweiter_stand_bei_doppeltem_auftrag_im_lauf(setup):
    """Liegen zwei Aufträge derselben Gruppendatei in einem Lauf,
    entsteht trotzdem nur EIN Stand je Mitglied."""
    src, dst, make = setup
    schreibe(src, f"{TB}/logins.json", "l1")
    schreibe(src, f"{TB}/key4.db", "k1")
    engine = make(presets_enabled=["thunderbird"])
    engine._full_scan()
    engine._flush_queue()

    schreibe(src, f"{TB}/key4.db", "k2")
    engine.state_db.enqueue_many(
        [(f"{TB}/key4.db", OP_UPSERT), (f"{TB}/key4.db", OP_UPSERT),
         (f"{TB}/logins.json", OP_UPSERT)])
    engine._flush_queue()

    assert len(staende(dst, TB, "key4.db")) == 1
    assert len(staende(dst, TB, "logins.json")) == 1


# ------------------------------------------------------------------ 2.4
def test_protokoll_zaehlt_nur_echte_kopien(setup, caplog):
    """Zeitstempel-Anfassen allein ist keine Übertragung; Gruppen-
    Partner, die wirklich kopiert wurden, werden mitgezählt."""
    src, dst, make = setup
    schreibe(src, "brief.txt", "alt")
    schreibe(src, f"{TB}/logins.json", "l1")
    schreibe(src, f"{TB}/key4.db", "k1")
    engine = make(presets_enabled=["thunderbird"])
    engine._full_scan()
    with caplog.at_level(logging.INFO, logger="test"):
        engine._flush_queue()

    caplog.clear()
    jetzt = time.time()
    os.utime(src / "brief.txt", (jetzt, jetzt))
    with caplog.at_level(logging.INFO, logger="test"):
        engine.state_db.enqueue("brief.txt", OP_UPSERT)
        engine._flush_queue()
    assert not [r for r in caplog.records
                if "Übertragungslauf" in r.getMessage()], (
        "unveränderte Datei erzeugte eine Übertragungszeile")

    caplog.clear()
    with caplog.at_level(logging.INFO, logger="test"):
        schreibe(src, f"{TB}/key4.db", "k2")
        engine.state_db.enqueue(f"{TB}/key4.db", OP_UPSERT)
        engine._flush_queue()
    zeilen = [r.getMessage() for r in caplog.records
              if "Übertragungslauf" in r.getMessage()]
    assert len(zeilen) == 1 and "2 übertragen" in zeilen[0], (
        f"key4.db + mitgezogener Partner logins.json = 2: {zeilen}")
