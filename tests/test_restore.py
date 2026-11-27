"""Tests zur Baustein-Wiederherstellung K2 (Arbeitsauftrag 2.1.1).

Vorher (Befund K2): restore_preset konnte NUR Dateien zurückspielen,
zu denen es ältere Stände gab – ein frisch eingerichteter Rechner
(keine eigenen Stände) bekam gar nichts wiederhergestellt.

Jetzt:
- K2.1 „Letzte Sicherung": ALLE Baustein-Dateien aus dem
  Sicherungsordner; der Baustein erscheint, sobald eine Datei dort
  liegt (auch ohne lokale Erkennung).
- K2.2 „Stand vom T": je Datei die älteste Version mit Stempel >= T,
  sonst die aktuelle Datei im Sicherungsordner – immer das komplette
  Profil.
- K2.3 Leeres System: Ordnerstruktur und profiles.ini werden
  mit angelegt.
- K2.4 Wiederherstellungs-Assistent: Konfliktregel „lokale Datei
  bleibt, gesicherte wird als ‚Name (wiederhergestellt).ext'
  danebengelegt".
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import StateDB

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
            }
        )
        cfg.update(overrides)
        engine = SyncEngine(cfg, StateDB(tmp_path / f"s_{time.time_ns()}.db"), log)
        engines.append(engine)
        return engine

    yield src, dst, make
    for engine in engines:
        engine.stop()


def _tb_sicherung(dst: Path) -> Path:
    """Thunderbird-Sicherung im Ziel, als käme sie vom alten Gerät."""
    profil = dst / ".thunderbird" / "abc.default-release"
    profil.mkdir(parents=True, exist_ok=True)
    (dst / ".thunderbird" / "profiles.ini").write_text(
        "[Profile0]\nName=default-release\nPath=abc.default-release\n",
        encoding="utf-8",
    )
    (profil / "prefs.js").write_text("prefs", encoding="utf-8")
    (profil / "logins.json").write_text("{}", encoding="utf-8")
    (profil / "key4.db").write_text("schluessel", encoding="utf-8")
    return profil


def _version_anlegen(dst: Path, rel: str, stempel: str, inhalt: str) -> None:
    """Legt direkt einen älteren Stand mit festem Stempel an."""
    ordner = dst / ".crosswalk" / "versionen" / Path(rel).parent
    ordner.mkdir(parents=True, exist_ok=True)
    (ordner / f"{Path(rel).name}.v{stempel}").write_text(
        inhalt, encoding="utf-8"
    )


# ------------------------------------------------------------ K2.1/K2.3
def test_letzte_sicherung_ohne_eigene_staende(setup):
    """Frischer Rechner, Sicherung vom alten Gerät: ‚Letzte Sicherung'
    spielt ALLE Baustein-Dateien zurück – ohne dass es Stände gibt
    (K2.1), und legt die Profilstruktur samt profiles.ini an (K2.3)."""
    src, dst, make = setup
    _tb_sicherung(dst)
    engine = make(presets_enabled=["thunderbird"])
    assert not (src / ".thunderbird").exists()  # Neuinstallation

    dateien = engine.preset_backup_files("thunderbird")
    assert ".thunderbird/abc.default-release/prefs.js" in dateien
    assert ".thunderbird/profiles.ini" in dateien

    restauriert, probleme = engine.restore_preset("thunderbird", None)
    assert probleme == []
    assert restauriert == len(dateien) >= 4
    profil = src / ".thunderbird" / "abc.default-release"
    assert (profil / "prefs.js").read_text(encoding="utf-8") == "prefs"
    assert (profil / "key4.db").read_text(encoding="utf-8") == "schluessel"
    # K2.3: Ordnerstruktur und profiles.ini sind wieder da.
    assert (src / ".thunderbird" / "profiles.ini").is_file()


def test_baustein_erscheint_sobald_datei_im_sicherungsordner(setup):
    """Der Baustein ist auffindbar, sobald Dateien im Sicherungsordner
    liegen – auch wenn lokal (noch) kein Profil existiert und der
    Baustein gar nicht eingeschaltet ist (K2.1)."""
    _src, dst, make = setup
    _tb_sicherung(dst)
    engine = make(presets_enabled=[])
    assert engine.preset_backup_files("thunderbird")
    assert "thunderbird" in engine.backup_bausteine()
    assert "brave" not in engine.backup_bausteine()


def test_letzte_sicherung_laest_geloeschte_dateien_weg(setup):
    """Eine Datei, die es nur noch als älteren Stand gibt, gehört
    NICHT zur ‚Letzten Sicherung' (sie wurde ja gelöscht)."""
    src, dst, make = setup
    profil_ziel = _tb_sicherung(dst)
    (profil_ziel / "key4.db").unlink()
    _version_anlegen(
        dst, ".thunderbird/abc.default-release/key4.db",
        "20250101-100000", "uralt",
    )
    engine = make(presets_enabled=["thunderbird"])
    plan, probleme = engine.preset_backup_state("thunderbird", None)
    assert probleme == []
    rels = [rel for rel, _ in plan]
    assert ".thunderbird/abc.default-release/key4.db" not in rels
    restauriert, probleme = engine.restore_preset("thunderbird", None)
    assert probleme == []
    assert not (src / ".thunderbird" / "abc.default-release" / "key4.db"
                ).exists()


# ------------------------------------------------------------ K2.2
def test_stand_vom_t_komposition(setup):
    """Abnahme K2.2: Datei A geändert zu T1 und T3, Datei B zu T2
    (mit Vorgänger), Datei C nur einmal zu T2 geschrieben.

    ‚Stand vom T2' = A in der Fassung zwischen T1 und T3 (älteste
    Version mit Stempel >= T2) + B in der Fassung VOR T2 (Version mit
    Stempel T2) + C in der aktuellen Fassung (keine Version)."""
    src, dst, make = setup
    profil_ziel = _tb_sicherung(dst)
    t1, t2, t3 = "20250101-100000", "20250102-100000", "20250103-100000"
    del t1  # T1 ist nur der Schreibzeitpunkt von A, kein Stand-Eintrag
    # A: aktuell „A3"; die Version vom Überschreiben zu T3 enthält die
    # Fassung „A1", die zwischen T1 und T3 aktuell war.
    (profil_ziel / "logins.json").write_text("A3", encoding="utf-8")
    _version_anlegen(
        dst, ".thunderbird/abc.default-release/logins.json", t3, "A1")
    # B: vor T2 „B-vorher", zu T2 überschrieben mit „B2".
    (profil_ziel / "key4.db").write_text("B2", encoding="utf-8")
    _version_anlegen(
        dst, ".thunderbird/abc.default-release/key4.db", t2, "B-vorher")
    # C: nur einmal geschrieben (zu T2), keine Versionen.
    (profil_ziel / "prefs.js").write_text("C2", encoding="utf-8")

    engine = make(presets_enabled=["thunderbird"])
    restauriert, probleme = engine.restore_preset("thunderbird", t2)
    assert probleme == []
    assert restauriert >= 4  # A, B, C + profiles.ini
    profil = src / ".thunderbird" / "abc.default-release"
    assert (profil / "logins.json").read_text(encoding="utf-8") == "A1"
    assert (profil / "key4.db").read_text(encoding="utf-8") == "B-vorher"
    assert (profil / "prefs.js").read_text(encoding="utf-8") == "C2"


def test_stand_vom_t_nicht_rekonstruierbar_meldet_hinweis(setup):
    """Datei nur als Stand VOR T vorhanden und aktuell gelöscht →
    klarer Hinweis statt stiller Lücke (K2.2, ehrliche Meldung)."""
    _src, dst, make = setup
    profil_ziel = _tb_sicherung(dst)
    (profil_ziel / "key4.db").unlink()
    _version_anlegen(
        dst, ".thunderbird/abc.default-release/key4.db",
        "20250101-100000", "uralt",
    )
    engine = make(presets_enabled=["thunderbird"])
    _restauriert, probleme = engine.restore_preset(
        "thunderbird", "20250102-100000")
    assert any("key4.db" in p for p in probleme)


# ------------------------------------------------------------ K2.4
def test_restore_full_konfliktregel(setup):
    """Lokale Datei bleibt unangetastet, die gesicherte wird als
    ‚Name (wiederhergestellt).ext' danebengelegt (K2.4)."""
    src, dst, make = setup
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "bericht.txt").write_text(
        "sicherung", encoding="utf-8")
    (dst / "Dokumente" / "notiz.txt").write_text(
        "nur in der sicherung", encoding="utf-8")
    (src / "Dokumente").mkdir()
    (src / "Dokumente" / "bericht.txt").write_text(
        "lokal", encoding="utf-8")
    engine = make()
    bericht = engine.restore_full(["Dokumente"], [])
    assert bericht["probleme"] == []
    assert bericht["dateien"] == 2
    assert bericht["konflikte"] == 1
    assert (src / "Dokumente" / "bericht.txt").read_text(
        encoding="utf-8") == "lokal"
    assert (src / "Dokumente" / "bericht (wiederhergestellt).txt"
            ).read_text(encoding="utf-8") == "sicherung"
    assert (src / "Dokumente" / "notiz.txt").read_text(
        encoding="utf-8") == "nur in der sicherung"


def test_restore_full_konflikt_nummeriert_weiter(setup):
    """Existiert auch ‚(wiederhergestellt)' schon, wird nummeriert."""
    src, dst, make = setup
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "bericht.txt").write_text(
        "sicherung", encoding="utf-8")
    (src / "Dokumente").mkdir()
    (src / "Dokumente" / "bericht.txt").write_text("lokal", encoding="utf-8")
    (src / "Dokumente" / "bericht (wiederhergestellt).txt").write_text(
        "frueher", encoding="utf-8")
    engine = make()
    bericht = engine.restore_full(["Dokumente"], [])
    assert bericht["konflikte"] == 1
    assert (src / "Dokumente" / "bericht (wiederhergestellt 2).txt"
            ).read_text(encoding="utf-8") == "sicherung"


def test_restore_full_baustein_legt_profilstruktur_an(setup):
    """Baustein-Wiederherstellung auf leerem System über den
    Assistenten: Ordnerstruktur + profiles.ini entstehen (K2.3)."""
    src, dst, make = setup
    _tb_sicherung(dst)
    engine = make(presets_enabled=[])
    bericht = engine.restore_full([], ["thunderbird"])
    assert bericht["probleme"] == []
    assert bericht["dateien"] == 4
    assert (src / ".thunderbird" / "profiles.ini").is_file()
    assert (src / ".thunderbird" / "abc.default-release" / "prefs.js"
            ).is_file()


def test_restore_full_fortschritt_wird_gemeldet(setup):
    """Der Fortschritts-Rückruf läuft von 0..1 (Assistent Schritt 3)."""
    _src, dst, make = setup
    (dst / "Dokumente").mkdir()
    for i in range(3):
        (dst / "Dokumente" / f"datei-{i}.txt").write_text(
            f"inhalt {i}", encoding="utf-8")
    engine = make()
    aufrufe = []
    bericht = engine.restore_full(
        ["Dokumente"], [],
        fortschritt=lambda anteil, rel: aufrufe.append((anteil, rel)))
    assert bericht["dateien"] == 3
    assert len(aufrufe) == 3
    assert aufrufe[-1][0] == pytest.approx(1.0)


def test_backup_ordner_ignoriert_verstecktes_und_meta(setup):
    """Schritt 1 zeigt nur sichtbare Ordner – nicht .crosswalk und
    keine versteckten Programmordner (die laufen über Bausteine)."""
    _src, dst, make = setup
    _tb_sicherung(dst)
    (dst / "Dokumente").mkdir(exist_ok=True)
    (dst / "Bilder").mkdir()
    (dst / ".crosswalk").mkdir(exist_ok=True)
    (dst / ".config").mkdir()
    engine = make()
    assert engine.backup_ordner() == ["Bilder", "Dokumente"]
