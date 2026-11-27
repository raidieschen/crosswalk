"""Tests zum dconf-Befund H2 (Arbeitsauftrag 2.1.1).

Vorher: Die Binärdatei (.config/dconf/user) und der lesbare Abzug
(dconf-sicherung.txt) bekamen UNTERSCHIEDLICHE Stempel, und die
Wiederherstellung spielte den gerade lokal herumliegenden – beliebig
aktuellen – Abzug ein statt den des gewählten Stands. Ergebnis: Der
Baustein „Desktop-Einstellungen" stellte faktisch nichts wieder her.

Jetzt:
- Beide Dateien bilden eine Gruppe (identischer Stempel, H2 + 4.3).
- Der Abzug wird VOR der Übertragung frisch geschrieben.
- Die Wiederherstellung spielt den Abzug DES GEWÄHLTEN STANDS ein.
- Die Erfolgsmeldung nennt nur, was wirklich eingespielt wurde.
"""
from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path

import pytest

from crosswalk import presets as _presets
from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import OP_UPSERT, StateDB

log = logging.getLogger("test")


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
                # 0.2.2 (Befund 7c): Diese Tests prüfen die Gruppen-
                # Mechanik (H2), nicht die Drossel – darum ohne
                # Mindestabstand, damit jeder Lauf sofort überträgt.
                "preset_min_interval_seconds": 0,
            }
        )
        cfg.update(overrides)
        engine = SyncEngine(cfg, StateDB(tmp_path / f"s_{time.time_ns()}.db"), log)
        engines.append(engine)
        return engine

    yield src, dst, make
    for engine in engines:
        engine.stop()


# ------------------------------------------------------------ Gruppe
def test_gruppe_user_und_abzug_von_beiden_seiten(tmp_path):
    """„user" und „dconf-sicherung.txt" bilden EINE Gruppe – egal,
    von welcher Seite man kommt (H2: gemeinsamer Stempel)."""
    home = tmp_path
    (home / ".config" / "dconf").mkdir(parents=True)
    von_user = _presets.gruppenmitglieder(
        ".config/dconf/user", home, ["desktop"])
    assert von_user == [
        ".config/dconf/user",
        ".config/dconf/dconf-sicherung.txt",
    ]
    von_abzug = _presets.gruppenmitglieder(
        ".config/dconf/dconf-sicherung.txt", home, ["desktop"])
    assert von_abzug == von_user


def test_thunderbird_gruppen_bleiben_profilbezogen(tmp_path):
    """Die Verallgemeinerung für wurzeldirekte Dateien darf die
    Profil-Logik (erster Unterordner) nicht verändern."""
    home = tmp_path
    (home / ".thunderbird").mkdir(parents=True)
    mitglieder = _presets.gruppenmitglieder(
        ".thunderbird/abc.default-release/key4.db", home, ["thunderbird"])
    assert mitglieder == [
        ".thunderbird/abc.default-release/logins.json",
        ".thunderbird/abc.default-release/key4.db",
        ".thunderbird/abc.default-release/secring.gpg",
        ".thunderbird/abc.default-release/pubring.gpg",
        ".thunderbird/abc.default-release/encrypted-openpgp-passphrase.txt",
    ]


# ------------------------------------------------------------ Sichern
def test_abzug_frisch_und_gleicher_stempel(setup, monkeypatch):
    """Der Abzug wird VOR der Übertragung frisch geschrieben und
    bekommt mit der Binärdatei denselben Stempel (H2)."""
    src, dst, make = setup
    dconf = src / ".config" / "dconf"
    dconf.mkdir(parents=True)
    (dconf / "user").write_text("x" * 100, encoding="utf-8")
    zaehler = {"n": 0}
    abzug = dconf / "dconf-sicherung.txt"

    def fake_dump(self):
        zaehler["n"] += 1
        abzug.write_text(f"abzug-{zaehler['n']}", encoding="utf-8")

    monkeypatch.setattr(SyncEngine, "_write_dconf_dump", fake_dump)

    engine = make(presets_enabled=["desktop"])
    engine._full_scan()
    engine._flush_queue()
    assert zaehler["n"] == 1, "Abzug wurde im ersten Lauf geschrieben"
    assert (dst / ".config" / "dconf" / "user").is_file()
    assert (dst / ".config" / "dconf" / "dconf-sicherung.txt").read_text(
        encoding="utf-8") == "abzug-1"

    # Änderung an der Binärdatei (deutlich andere Größe, damit der
    # Vergleich nicht über die mtime-Toleranz stolpert).
    (dconf / "user").write_text("y" * 400, encoding="utf-8")
    engine.state_db.enqueue(".config/dconf/user", OP_UPSERT)
    engine._flush_queue()

    assert zaehler["n"] == 2, "Abzug wurde vor der Übertragung erneuert"
    assert (dst / ".config" / "dconf" / "dconf-sicherung.txt").read_text(
        encoding="utf-8") == "abzug-2"  # frisch, nicht abgestanden

    versionen = dst / ".crosswalk" / "versionen" / ".config" / "dconf"
    stempel_user = {
        p.name.rsplit(".v", 1)[1] for p in versionen.glob("user.v*")
    }
    stempel_abzug = {
        p.name.rsplit(".v", 1)[1]
        for p in versionen.glob("dconf-sicherung.txt.v*")
    }
    assert stempel_user, "Binärdatei bekam keine Version"
    assert stempel_user == stempel_abzug, (
        "Abzug und Binärdatei haben unterschiedliche Stempel – genau "
        "der H2-Fehler."
    )


# ------------------------------------------------------------ Einspielen
def test_wiederherstellung_nutzt_abzug_des_gewaehlten_stands(
        setup, monkeypatch):
    """H2-Kern: dconf load bekommt den Abzug DES GEWÄHLTEN STANDS –
    niemals den gerade lokal herumliegenden."""
    src, dst, make = setup
    dconf_ziel = dst / ".config" / "dconf"
    dconf_ziel.mkdir(parents=True)
    (dconf_ziel / "user").write_text("db-sicherung", encoding="utf-8")
    (dconf_ziel / "dconf-sicherung.txt").write_text(
        "abzug-aktuell", encoding="utf-8")
    stempel = "20250102-100000"
    versionen = dst / ".crosswalk" / "versionen" / ".config" / "dconf"
    versionen.mkdir(parents=True)
    (versionen / f"dconf-sicherung.txt.v{stempel}").write_text(
        "abzug-stand-T", encoding="utf-8")
    # Lokal liegt ein GANZ ANDERER (aktueller) Abzug herum:
    dconf_lokal = src / ".config" / "dconf"
    dconf_lokal.mkdir(parents=True)
    (dconf_lokal / "dconf-sicherung.txt").write_text(
        "abzug-LOKAL", encoding="utf-8")
    (dconf_lokal / "user").write_text("db-lokal", encoding="utf-8")

    eingespielt: list[bytes] = []

    class _Proc:
        returncode = 0

    def fake_run(cmd, **kwargs):
        if list(cmd)[:2] == ["dconf", "load"]:
            eingespielt.append(kwargs["stdin"].read())
        return _Proc()

    monkeypatch.setattr(subprocess, "run", fake_run)

    engine = make(presets_enabled=["desktop"])
    restauriert, probleme = engine.restore_preset("desktop", stempel)
    assert probleme == []
    assert restauriert == 1  # nur der Abzug (Binärdatei nie roh)
    assert eingespielt == [b"abzug-stand-T"]
    assert engine.last_restore_einstellungen is True
    # Die laufende Einstellungs-Datenbank bleibt unangetastet:
    assert (dconf_lokal / "user").read_text(encoding="utf-8") == "db-lokal"


def test_wiederherstellung_ohne_abzug_meldet_ehrlich(setup, monkeypatch):
    """Kein Abzug im Stand → nichts wird eingespielt, und die
    Oberfläche erfährt das wahrheitsgemäß (H2: klare Ansage)."""
    src, dst, make = setup
    apps = dst / ".local" / "share" / "applications"
    apps.mkdir(parents=True)
    (apps / "eigenes-programm.desktop").write_text(
        "[Desktop Entry]", encoding="utf-8")

    aufgerufen: list[list] = []

    class _Proc:
        returncode = 0

    def fake_run(cmd, **kwargs):
        aufgerufen.append(list(cmd))
        return _Proc()

    monkeypatch.setattr(subprocess, "run", fake_run)

    engine = make(presets_enabled=["desktop"])
    restauriert, probleme = engine.restore_preset("desktop", None)
    assert probleme == []
    assert restauriert == 1
    assert aufgerufen == [], "dconf load ohne Abzug – darf nicht sein"
    assert engine.last_restore_einstellungen is False
    assert (src / ".local" / "share" / "applications"
            / "eigenes-programm.desktop").is_file()


def test_wiederherstellung_dconf_fehlschlag_ist_klarer_fehler(
        setup, monkeypatch):
    """Schlägt dconf load fehl, steht das als deutlicher Hinweis im
    Ergebnis – statt falscher Erfolgsmeldung (H2)."""
    _src, dst, make = setup
    dconf_ziel = dst / ".config" / "dconf"
    dconf_ziel.mkdir(parents=True)
    (dconf_ziel / "user").write_text("db", encoding="utf-8")
    (dconf_ziel / "dconf-sicherung.txt").write_text(
        "abzug", encoding="utf-8")

    class _Proc:
        returncode = 1

    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: _Proc())

    engine = make(presets_enabled=["desktop"])
    restauriert, probleme = engine.restore_preset("desktop", None)
    assert restauriert == 1
    assert probleme and "dconf load" in probleme[0]
    assert engine.last_restore_einstellungen is False
