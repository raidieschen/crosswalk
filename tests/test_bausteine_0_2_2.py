"""Tests zu Arbeitsauftrag 0.2.2 – Befund 7 (Programmdaten-Bausteine).

7a: LevelDB-/SQLite-Journaldateien sind aus ALLEN Bausteinen
    ausgeschlossen (Arbeitsdateien, keine Nutzdaten) – Manifeste,
    CURRENT und die Datenbanken selbst bleiben dabei.
7b: Eigene Ausschlüsse gelten auch INNERHALB der Bausteine; die
    Standard-Ausschlussliste gilt dort weiterhin nicht.
7c: Baustein-Dateien werden höchstens einmal je Intervall gesichert –
    nachlaufend, der letzte Stand geht nicht verloren. Gruppen
    (logins.json + key4.db) werden gemeinsam gedrosselt und gemeinsam
    übertragen, nie als Mischstand. Der Snapshot meldet die nächste
    fällige Sicherung für die eine Zeile in „Gerade eben".
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

import pytest

from crosswalk import presets as _presets
from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import OP_UPSERT, StateDB

log = logging.getLogger("test-0.2.2-bausteine")

TB = ".thunderbird/abc.default-release"


@pytest.fixture()
def setup(tmp_path):
    src = tmp_path / "quelle"
    dst = tmp_path / "ziel"
    (src / TB).mkdir(parents=True)
    (src / "Dokumente").mkdir()
    dst.mkdir()
    engines = []

    def make(**overrides):
        cfg = Config(path=tmp_path / f"cfg_{time.time_ns()}.json")
        cfg.update(
            {
                "source": str(src),
                "target": str(dst),
                "selection_mode": "home_smart",
                "excluded_toplevel": [],
                "settle_seconds": 0.2,
                "poll_seconds": 0.2,
                "full_scan_minutes": 0,
                "expected_mount": "",
                "delete_mode": "trash",
                "presets_enabled": ["thunderbird"],
                # Grundeinstellung der Tests: ohne Drossel (die Drossel-
                # Tests setzen ihr Intervall selbst).
                "preset_min_interval_seconds": 0,
            }
        )
        cfg.update(overrides)
        engine = SyncEngine(
            cfg, StateDB(tmp_path / f"s_{time.time_ns()}.db"), log
        )
        engine._build_selection()
        engines.append(engine)
        return engine

    yield src, dst, make
    for engine in engines:
        try:
            engine.stop()
        except Exception:  # noqa: BLE001 – Aufräumen darf nie scheitern
            pass


# ------------------------------------------------------------------ 7a
def test_journal_muster_stehen_in_allen_bausteinen():
    pflicht = (
        "**/[0-9]*.log",
        "**/LOG",
        "**/LOG.old",
        "**/LOCK",
        "**/logs/**",
        "**/*-wal",
        "**/*-shm",
        "**/*-journal",
    )
    for preset in _presets.PRESETS:
        for muster in pflicht:
            assert muster in preset["ausschliessen"], (
                f"Baustein {preset['id']}: Ausschluss {muster} fehlt"
            )


def test_journaldateien_werden_nicht_uebertragen(setup):
    src, dst, make = setup
    # LevelDB- und SQLite-Programmdaten unter einer Flatpak-App
    # (flatpak_config schließt */config/** ein – wie Signal/Element).
    signal = src / ".var/app/org.signal.Signal/config/Signal"
    leveldb = signal / "Local Storage" / "leveldb"
    leveldb.mkdir(parents=True)
    (signal / "sql").mkdir()
    for datei in (
        leveldb / "LOCK", leveldb / "LOG", leveldb / "LOG.old",
        leveldb / "000123.log",
        signal / "sql" / "db.sqlite-wal", signal / "sql" / "db.sqlite-shm",
        signal / "sql" / "db.sqlite-journal",
    ):
        datei.write_text("x", encoding="utf-8")
    (signal / "logs").mkdir()
    (signal / "logs" / "debug.txt").write_text("x", encoding="utf-8")
    # Nutzdaten und Manifeste müssen bleiben:
    for datei in (
        signal / "config.json",
        leveldb / "MANIFEST-000001", leveldb / "CURRENT",
        leveldb / "000456.ldb", signal / "sql" / "db.sqlite",
    ):
        datei.write_text("x", encoding="utf-8")
    engine = make(presets_enabled=["flatpak_config"])
    engine._full_scan()
    engine._flush_queue()
    ziel_signal = dst / ".var/app/org.signal.Signal/config/Signal"
    ziel_leveldb = ziel_signal / "Local Storage" / "leveldb"
    for pfad in (
        ziel_signal / "config.json",
        ziel_leveldb / "MANIFEST-000001", ziel_leveldb / "CURRENT",
        ziel_leveldb / "000456.ldb", ziel_signal / "sql" / "db.sqlite",
    ):
        assert pfad.is_file(), f"{pfad.name} fehlt im Sicherungsordner"
    for pfad in (
        ziel_leveldb / "LOCK", ziel_leveldb / "LOG", ziel_leveldb / "LOG.old",
        ziel_leveldb / "000123.log",
        ziel_signal / "sql" / "db.sqlite-wal",
        ziel_signal / "sql" / "db.sqlite-shm",
        ziel_signal / "sql" / "db.sqlite-journal",
    ):
        assert not pfad.exists(), f"{pfad.name} wurde gesichert"
    assert not (ziel_signal / "logs").exists(), "logs/-Ordner wurde gesichert"


def test_flatpak_programme_schliessen_log_dateien_aus(setup):
    src, dst, make = setup
    signal = src / ".var/app/org.signal.Signal/config/Signal"
    (signal / "logs").mkdir(parents=True)
    (signal / "logs" / "log.txt").write_text("x", encoding="utf-8")
    (signal / "app.log").write_text("x", encoding="utf-8")
    (signal / "config.json").write_text("{}", encoding="utf-8")
    engine = make(presets_enabled=["flatpak_config"])
    engine._full_scan()
    engine._flush_queue()
    basis = dst / ".var/app/org.signal.Signal/config/Signal"
    assert (basis / "config.json").is_file()
    assert not (basis / "app.log").exists(), "*.log gehört nicht in die Sicherung"
    assert not (basis / "logs").exists(), "logs/-Ordner gehört nicht in die Sicherung"


# ------------------------------------------------------------------ 7b
def test_eigene_ausschluesse_gelten_innerhalb_der_bausteine(setup):
    src, dst, make = setup
    profil = src / TB
    (profil / "prefs.js").write_text("x", encoding="utf-8")
    (profil / "meine-notiz.meintest").write_text("x", encoding="utf-8")
    engine = make(excludes=["*.meintest"])
    engine._full_scan()
    engine._flush_queue()
    assert (dst / TB / "prefs.js").is_file()
    assert not (dst / TB / "meine-notiz.meintest").exists(), (
        "Eigener Ausschluss wurde innerhalb des Bausteins ignoriert."
    )


def test_standard_ausschluesse_gelten_nicht_innerhalb_der_bausteine(setup):
    """Die Standard-Liste (z. B. ImapMail) nimmt dem Baustein sonst
    Thunderbird-Daten weg – innerhalb der Bausteine zählen nur die
    Baustein-Muster und die eigenen Ausschlüsse (Befund 7b)."""
    src, dst, make = setup
    imap = src / TB / "ImapMail" / "imap.example.org"
    imap.mkdir(parents=True)
    (imap / "msgFilterRules.dat").write_text("x", encoding="utf-8")
    engine = make()
    engine._full_scan()
    engine._flush_queue()
    assert (
        dst / TB / "ImapMail" / "imap.example.org" / "msgFilterRules.dat"
    ).is_file(), "Standardliste griff innerhalb des Bausteins (7b)"


# ------------------------------------------------------------------ 7c
def _sichere(engine, src, dst, rel: str, inhalt: str) -> None:
    (src / rel).write_text(inhalt, encoding="utf-8")
    engine.state_db.enqueue(rel, OP_UPSERT)
    engine._flush_queue()


def _intervall_abgelaufen(engine) -> None:
    """Simuliert: Das Drossel-Intervall ist verstrichen (letzte
    Übertragung liegt weit zurück, Nachläufe sind fällig) – so wie es
    der Settler nach Ablauf der Zeit sieht."""
    with engine._lock:
        for key in list(engine._preset_letzte):
            engine._preset_letzte[key] = time.monotonic() - 100000
        for key, (due, rels) in list(engine._preset_nachlauf.items()):
            engine._preset_nachlauf[key] = (0.0, rels)


def test_erste_uebertragung_geht_sofort(setup):
    src, dst, make = setup
    engine = make(preset_min_interval_seconds=3600)
    _sichere(engine, src, dst, f"{TB}/prefs.js", "eins")
    assert (dst / TB / "prefs.js").read_text(encoding="utf-8") == "eins"


def test_zweite_aenderung_kommt_nachlaufend_aber_sicher(setup):
    src, dst, make = setup
    engine = make(preset_min_interval_seconds=3600)
    rel = f"{TB}/prefs.js"
    _sichere(engine, src, dst, rel, "eins")
    assert (dst / TB / "prefs.js").read_text(encoding="utf-8") == "eins"

    # Zweite Änderung innerhalb des Intervalls: gedrosselt, nichts
    # bleibt in der Warteschlange liegen, Nachlauf ist vorgemerkt.
    _sichere(engine, src, dst, rel, "zwei")
    assert (dst / TB / "prefs.js").read_text(encoding="utf-8") == "eins"
    assert engine.state_db.pending_count() == 0
    assert engine._preset_nachlauf, "Nachlauf wurde nicht vorgemerkt"

    # „Gerade eben" bekommt die Uhrzeit der nächsten Sicherung.
    assert engine.snapshot()["preset_next_sync"], (
        "Snapshot meldet keine nächste Baustein-Sicherung"
    )

    # Nachlauf fällig → der LETZTE Stand kommt an (nichts geht verloren).
    _intervall_abgelaufen(engine)
    faellig = engine._preset_nachlauf_faellig()
    assert faellig == [rel]
    engine.state_db.enqueue_many([(r, OP_UPSERT) for r in faellig])
    engine._flush_queue()
    assert (dst / TB / "prefs.js").read_text(encoding="utf-8") == "zwei"


def test_dokumente_werden_nicht_gedrosselt(setup):
    src, dst, make = setup
    engine = make(preset_min_interval_seconds=3600)
    rel = "Dokumente/brief.txt"
    _sichere(engine, src, dst, rel, "eins")
    _sichere(engine, src, dst, rel, "zwei")
    assert (dst / rel).read_text(encoding="utf-8") == "zwei"
    assert not engine._preset_nachlauf


def test_gruppe_wird_gemeinsam_gedrosselt_und_gesichert(setup):
    """logins.json + key4.db (Gruppe): Beide geändert → beide warten
    gemeinsam auf das Intervallende und kommen gemeinsam an – der
    Sicherungsordner sieht nie einen Mischstand (Befund 7c)."""
    src, dst, make = setup
    login = f"{TB}/logins.json"
    schluessel = f"{TB}/key4.db"
    # Erstabgleich: beide Dateien kommen gemeinsam an (erste Übertragung
    # der Gruppe ist ungedrosselt).
    (src / login).write_text("l1", encoding="utf-8")
    (src / schluessel).write_text("k1", encoding="utf-8")
    engine = make(preset_min_interval_seconds=3600)
    engine._full_scan()
    engine._flush_queue()
    assert (dst / TB / "logins.json").read_text(encoding="utf-8") == "l1"
    assert (dst / TB / "key4.db").read_text(encoding="utf-8") == "k1"

    # Beide ändern sich innerhalb des Intervalls (zwei Aufträge).
    (src / login).write_text("l2", encoding="utf-8")
    (src / schluessel).write_text("k2", encoding="utf-8")
    engine.state_db.enqueue_many([(login, OP_UPSERT), (schluessel, OP_UPSERT)])
    engine._flush_queue()
    assert (dst / TB / "logins.json").read_text(encoding="utf-8") == "l1"
    assert (dst / TB / "key4.db").read_text(encoding="utf-8") == "k1", (
        "Mischstand: key4.db wurde ohne logins.json gesichert"
    )

    # Nachlauf fällig: beide kommen im selben Lauf mit demselben Stempel.
    _intervall_abgelaufen(engine)
    faellig = engine._preset_nachlauf_faellig()
    assert sorted(faellig) == sorted([login, schluessel])
    engine.state_db.enqueue_many([(r, OP_UPSERT) for r in faellig])
    engine._flush_queue()
    assert (dst / TB / "logins.json").read_text(encoding="utf-8") == "l2"
    assert (dst / TB / "key4.db").read_text(encoding="utf-8") == "k2"

    versionen = dst / ".crosswalk" / "versionen" / TB
    stempel_logins = {
        p.name.rsplit(".v", 1)[1] for p in versionen.glob("logins.json.v*")
    }
    stempel_key4 = {
        p.name.rsplit(".v", 1)[1] for p in versionen.glob("key4.db.v*")
    }
    assert stempel_logins and stempel_logins == stempel_key4, (
        "Gruppenmitglieder haben unterschiedliche Stempel: "
        f"{stempel_logins} != {stempel_key4}"
    )


def test_intervall_null_schaltet_die_drossel_ab(setup):
    src, dst, make = setup
    engine = make(preset_min_interval_seconds=0)
    rel = f"{TB}/prefs.js"
    _sichere(engine, src, dst, rel, "eins")
    _sichere(engine, src, dst, rel, "zwei")
    assert (dst / TB / "prefs.js").read_text(encoding="utf-8") == "zwei"
    assert not engine._preset_nachlauf
    assert engine.snapshot()["preset_next_sync"] == ""
