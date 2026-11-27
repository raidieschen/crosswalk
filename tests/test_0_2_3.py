"""Eigene Tests zu 0.2.3 – Arbeitsauftrag-Abschnitte 1–3.

- Abschnitt 1: Mindestbestand älterer Stände (jüngster älterer Stand
  bleibt immer; bei gelöschten Dateien begrenzt die Papierkorb-Frist).
- Abschnitt 2: Stände mit Kollisions-Suffix („…vSTEMPEL-1") werden
  überall erkannt; bei gleichem Stempel ist das höhere Suffix der
  jüngere Stand.
- Abschnitt 3: Nach einem fehlgeschlagenen Pflegelauf frühestens nach
  einer Stunde ein neuer Versuch; die Sperre übersteht den Neustart.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import EngineState, SyncEngine
from crosswalk.state import StateDB
from crosswalk.versioning import (
    VersionStore,
    _parse_stamp,
    parse_stempel,
)

log = logging.getLogger("test")

JETZT = datetime(2026, 6, 15, 12, 0, 0)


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


def _stempel(**abstand) -> str:
    return (JETZT - timedelta(**abstand)).strftime("%Y%m%d-%H%M%S")


def _stand(engine, dst: Path, rel: str, stempel: str) -> Path:
    """Fabriziert einen älteren Stand – auf der Platte UND in der
    Zeitleisten-Datenbank (so wie der Pflegelauf ihn vorfindet)."""
    datei = dst / ".crosswalk" / "versionen" / f"{rel}.v{stempel}"
    datei.parent.mkdir(parents=True, exist_ok=True)
    datei.write_text(f"stand {stempel}", encoding="utf-8")
    engine.state_db.stand_eintragen(
        f".crosswalk/versionen/{rel}.v{stempel}", rel, "version",
        stempel, 1,
    )
    return datei


# ====================================================== Abschnitt 1
def test_mindestbestand_juengster_stand_bleibt_immer(setup):
    """1a: Der jüngste ältere Stand einer gesicherten Datei bleibt
    erhalten – auch jenseits von version_days."""
    src, dst, make = setup
    (src / "Dokumente").mkdir()
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "steuer.ods").write_text("aktuell")
    engine = make()
    engine.state_db.backup_file_set("Dokumente/steuer.ods")
    alt20 = _stand(engine, dst, "Dokumente/steuer.ods", _stempel(days=20))
    alt25 = _stand(engine, dst, "Dokumente/steuer.ods", _stempel(days=25))
    alt40 = _stand(engine, dst, "Dokumente/steuer.ods", _stempel(days=40))

    entfernt = engine._thin_normale_staende(VersionStore(dst), jetzt=JETZT)

    assert entfernt == 2
    assert alt20.exists(), "jüngster älterer Stand (Mindestbestand) fehlt"
    assert not alt25.exists() and not alt40.exists()


def test_mindestbestand_haelt_keine_zusaetzlichen_staende_fest(setup):
    """1a, Gegenprobe: Liegt ein jüngerer Stand innerhalb der Frist,
    entfallen ältere wie bisher – der Mindestbestand hält nichts
    Zusätzliches fest."""
    src, dst, make = setup
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "brief.odt").write_text("aktuell")
    engine = make()
    engine.state_db.backup_file_set("Dokumente/brief.odt")
    neu = _stand(engine, dst, "Dokumente/brief.odt", _stempel(days=3))
    alt = _stand(engine, dst, "Dokumente/brief.odt", _stempel(days=30))

    engine._thin_normale_staende(VersionStore(dst), jetzt=JETZT)

    assert neu.exists(), "Stand innerhalb der Frist fehlt"
    assert not alt.exists(), "älterer Stand blieb zu Unrecht erhalten"


def test_mindestbestand_geloeschter_dateien_endet_mit_papierkorb(setup):
    """1b: Fehlt die Datei im Sicherungsordner, bleibt ihr jüngster
    Stand nur bis zum Ende der Papierkorb-Frist (trash_days)."""
    src, dst, make = setup
    engine = make(version_days=14, trash_days=30)
    g20 = _stand(engine, dst, "Dokumente/weg.odt", _stempel(days=20))
    g22 = _stand(engine, dst, "Dokumente/weg.odt", _stempel(days=22))
    uralt = _stand(engine, dst, "Dokumente/uralt.odt", _stempel(days=35))

    engine._thin_normale_staende(VersionStore(dst), jetzt=JETZT)

    assert g20.exists(), "jüngster Stand innerhalb trash_days fehlt"
    assert not g22.exists(), "weiterer Stand folgt nicht der Tages-Regel"
    assert not uralt.exists(), "jenseits der Papierkorb-Frist blieb etwas"


def test_mindestbestand_bei_abgeschalteter_ausduennung(setup):
    """1d: version_days = 0 schaltet das Ausdünnen ganz ab – dann wird
    auch nichts 'zugunsten' des Mindestbestands angefasst."""
    src, dst, make = setup
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "a.odt").write_text("aktuell")
    engine = make(version_days=0)
    engine.state_db.backup_file_set("Dokumente/a.odt")
    staende = [
        _stand(engine, dst, "Dokumente/a.odt", _stempel(days=d))
        for d in (5, 20, 40)
    ]

    entfernt = engine._thin_normale_staende(VersionStore(dst), jetzt=JETZT)

    assert entfernt == 0
    assert all(s.exists() for s in staende)


# ====================================================== Abschnitt 2
def test_parse_stempel_akzeptiert_kollisions_suffix():
    """2a: Die gemeinsame Zerlegefunktion erkennt beide Formen."""
    assert parse_stempel("20261115-185017") == (
        datetime(2026, 11, 15, 18, 50, 17), 0)
    assert parse_stempel("20261115-185017-1") == (
        datetime(2026, 11, 15, 18, 50, 17), 1)
    assert parse_stempel("20261115-185017-12") == (
        datetime(2026, 11, 15, 18, 50, 17), 12)
    for ungueltig in ("kein-datum", "20261115", "20261115-185017-x",
                      "20261115-185017-1a", "20261340-101500"):
        assert parse_stempel(ungueltig) is None, ungueltig
    # Dateiname-Ebene: Basisname + Zeitpunkt + Kollisionsnummer.
    assert _parse_stamp("a.odt.v20261115-185017-1", ".v") == (
        "a.odt", datetime(2026, 11, 15, 18, 50, 17), 1)


def test_kollisions_staende_in_der_zeitleiste(setup):
    """2a/2b: Stände mit Suffix erscheinen in der Zeitleiste; bei
    gleichem Zeitpunkt sortiert das höhere Suffix nach vorne."""
    src, dst, make = setup
    engine = make()
    t = _stempel(days=5)
    _stand(engine, dst, "Dokumente/a.odt", t)
    _stand(engine, dst, "Dokumente/a.odt", f"{t}-1")

    staende = engine.datei_staende("Dokumente/a.odt")

    namen = [s.file.name for s in staende]
    assert namen == [f"a.odt.v{t}-1", f"a.odt.v{t}"], namen
    assert staende[0].kollision == 1 and staende[1].kollision == 0


def test_ausduennen_kollisions_suffix_jüngster_des_tages(setup):
    """2b: Von zwei Ständen desselben Tages mit gleichem Stempel bleibt
    der mit dem höheren Suffix."""
    src, dst, make = setup
    (dst / "Dokumente").mkdir()
    (dst / "Dokumente" / "a.odt").write_text("aktuell")
    engine = make()
    engine.state_db.backup_file_set("Dokumente/a.odt")
    t5 = _stempel(days=5)
    normal = _stand(engine, dst, "Dokumente/a.odt", t5)
    kollision = _stand(engine, dst, "Dokumente/a.odt", f"{t5}-1")

    engine._thin_normale_staende(VersionStore(dst), jetzt=JETZT)

    assert kollision.exists(), "höheres Suffix = jüngster Stand des Tages"
    assert not normal.exists(), "niedrigeres Suffix hätte fallen müssen"


def test_papierkorb_kollisions_suffix_laeuft_ab(setup):
    """2a: Papierkorb-Einträge mit Suffix laufen mit der Frist ab."""
    src, dst, make = setup
    engine = make(trash_days=30)
    pk = dst / ".crosswalk" / "papierkorb" / "Dokumente"
    pk.mkdir(parents=True)
    # purge_trash misst an der echten Uhr – Stempel daher von jetzt.
    jetzt = datetime.now().replace(microsecond=0)
    alt = (jetzt - timedelta(days=40)).strftime("%Y%m%d-%H%M%S")
    neu = (jetzt - timedelta(days=2)).strftime("%Y%m%d-%H%M%S")
    for name in (f"x.odt.d{alt}", f"x.odt.d{alt}-1", f"y.odt.d{neu}-1"):
        (pk / name).write_text("x")

    engine.run_maintenance()

    assert sorted(f.name for f in pk.glob("*")) == [f"y.odt.d{neu}-1"]


def test_baustein_stichtage_mit_kollisions_suffix(setup):
    """2a/2c: Auch Baustein-Stände mit Suffix sind lesbar – sie werden
    von der Stichtage-Regel erfasst (und nicht als 'unleserlich' für
    immer liegen gelassen). Jenseits der Frist entfallen sie."""
    src, dst, make = setup
    (src / ".thunderbird" / "abc.default-release").mkdir(parents=True)
    engine = make(presets_enabled=["thunderbird"])
    profil = ".thunderbird/abc.default-release"
    alt = _stempel(days=20)  # jenseits baustein_tage (14)
    dateien = [
        _stand(engine, dst, f"{profil}/logins.json", alt),
        _stand(engine, dst, f"{profil}/key4.db", f"{alt}-1"),
    ]

    entfernt = engine._thin_preset_versions(VersionStore(dst), jetzt=JETZT)

    assert entfernt == 2, f"Suffix-Stände blieben unangetastet: {entfernt}"
    assert not any(d.exists() for d in dateien)


# ====================================================== Abschnitt 3
def test_fehlgeschlagener_pflegelauf_wird_gesperrt(setup, monkeypatch):
    """3a: Nach einem Fehlversuch frühestens nach einer Stunde erneut –
    in ein paar Sekunden darf es genau EINEN Versuch geben. 3b: Die
    Sicherung läuft weiter, die Anzeige bleibt im Normalzustand."""
    src, dst, make = setup
    engine = make()
    engine.state_db.stat_set("last_maintenance", str(time.time() - 25 * 3600))
    versuche = []

    def kaputt():
        versuche.append(time.time())
        raise OSError("Netzlaufwerk-Fehler (simuliert)")

    monkeypatch.setattr(engine, "run_maintenance", kaputt)
    engine.start()
    time.sleep(5)
    (src / "neu.txt").write_text("neu")
    ziel = dst / "neu.txt"
    ende = time.time() + 10
    while time.time() < ende and not ziel.exists():
        time.sleep(0.2)

    assert len(versuche) == 1, f"{len(versuche)} Versuche – erwartet 1"
    assert ziel.exists(), "Echtzeit-Sicherung lief nicht weiter"
    assert engine.snapshot()["state"] in (
        EngineState.IDLE, EngineState.SYNCING, EngineState.CHECKING,
    ), f"Anzeige hängt im Fehlerzustand: {engine.snapshot()['state']}"
    # Die Sperre ist in der Zustandsdatenbank vermerkt.
    assert float(
        engine.state_db.stat_get("maintenance_retry_after", "0")
    ) > time.time()


def test_pflegelauf_sperre_uebersteht_neustart(setup, monkeypatch):
    """3a: Ein Neustart umgeht die Sperre nicht – der Merker steht in
    der Zustandsdatenbank. Nach einem Erfolg wird sie aufgehoben."""
    src, dst, make = setup
    db_pfad = src.parent / "gemeinsam.db"
    cfg = Config(path=src.parent / f"cfg_{time.time_ns()}.json")
    cfg.update({
        "source": str(src), "target": str(dst),
        "settle_seconds": 0.2, "poll_seconds": 0.2,
        "version_days": 14, "trash_days": 30,
        "full_scan_minutes": 0, "expected_mount": "",
    })
    db = StateDB(db_pfad)
    db.stat_set("last_maintenance", str(time.time() - 25 * 3600))
    # Als ob der letzte Versuch gerade erst scheiterte:
    db.stat_set("maintenance_retry_after", str(time.time() + 3600))
    engine = SyncEngine(cfg, db, log)
    versuche = []
    monkeypatch.setattr(
        engine, "run_maintenance",
        lambda: versuche.append(time.time()),
    )
    engine.start()
    try:
        time.sleep(4)
    finally:
        engine.stop()
    assert versuche == [], "Sperre wurde nach dem Neustart ignoriert"
