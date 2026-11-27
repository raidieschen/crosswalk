"""Eigene Tests zu 0.2.5 – Reiter „Wiederherstellung" (Logik).

- Abschnitt 1/2: Baum aus der Zustandsdatenbank (Ordner zuerst,
  alphabetisch; versteckte Wurzel-Einträge nur unter „Programmdaten";
  gelöschte Dateien an ihrem Originalort; .crosswalk nie).
- Abschnitt 3: Datenbanken als Satz (Anzeige gefaltet, Rückgabe als
  Satz, -shm nie zurückgeholt).
- Umkehrbarkeit und Fehlpfade von ``wiederherstellen``.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import StateDB

log = logging.getLogger("test")

JETZT = datetime.now().replace(microsecond=0)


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
                "version_days": 0,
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


def _beide(src: Path, dst: Path, rel: str, inhalt: str = "x") -> None:
    for seite in (src, dst):
        p = seite / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(inhalt, encoding="utf-8")


def _stand(dst: Path, rel: str, zeitpunkt: datetime, inhalt: str = "alt",
           art: str = "v") -> Path:
    ordner = "versionen" if art == "v" else "papierkorb"
    p = dst / ".crosswalk" / ordner / f"{rel}.{art}{zeitpunkt:%Y%m%d-%H%M%S}"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(inhalt, encoding="utf-8")
    return p


def _namen(eintraege) -> list[str]:
    return [e.name for e in eintraege]


# ------------------------------------------------ Abschnitt 1: Baum
def test_baum_sortierung_ordner_zuerst_alphabetisch(setup):
    """1b: Ordner vor Dateien, beide alphabetisch (Groß-/Klein egal)."""
    src, dst, make = setup
    _beide(src, dst, "b-ordner/datei.txt")
    _beide(src, dst, "A-ordner/datei.txt")
    _beide(src, dst, "zettel.txt")
    _beide(src, dst, "Apfel.txt")
    engine = make()
    engine.run_maintenance()

    namen = _namen(engine.wiederherstellung_inhalt(""))
    # Ohne versteckte Wurzel-Einträge gibt es keinen Programmdaten-Knoten:
    assert namen == ["A-ordner", "b-ordner", "Apfel.txt", "zettel.txt"]


def test_baum_wurzel_ohne_versteckte_programmdaten_mit_versteckten(setup):
    """1b: Versteckte Wurzel-Einträge erscheinen nicht in der Wurzel,
    sondern unter „Programmdaten" – .crosswalk nie."""
    src, dst, make = setup
    _beide(src, dst, "Dokumente/brief.odt")
    _beide(src, dst, ".bashrc")
    _beide(src, dst, ".config/app/einstellung.ini")
    engine = make()
    engine.run_maintenance()

    wurzel = engine.wiederherstellung_inhalt("")
    assert _namen(wurzel) == ["Dokumente", "Programmdaten"]
    pd = {e.name: e for e in engine.wiederherstellung_programmdaten()}
    assert set(pd) == {".bashrc", ".config"}
    assert pd[".bashrc"].typ == "datei" and pd[".bashrc"].gesichert
    assert pd[".config"].typ == "ordner"
    assert ".crosswalk" not in pd
    # Tiefer im Baum sind versteckte Ordner ganz normal erreichbar:
    kinder = engine.wiederherstellung_inhalt(".config")
    assert _namen(kinder) == ["app"]


def test_geloeschte_datei_und_leerer_ordner_bleiben_sichtbar(setup):
    """1b: Gelöschte Dateien stehen an ihrem Originalort; Ordner, die
    nur noch Gelöschtes enthalten, erscheinen ebenfalls."""
    src, dst, make = setup
    _beide(src, dst, "Dokumente/brief.odt")
    _stand(dst, "Alt/rechnung.pdf", JETZT - timedelta(days=2), art="d")
    engine = make()
    engine.run_maintenance()

    wurzel = _namen(engine.wiederherstellung_inhalt(""))
    assert "Alt" in wurzel, "Ordner nur mit Gelöschtem fehlt"
    alt = {e.name: e for e in engine.wiederherstellung_inhalt("Alt")}
    assert alt["rechnung.pdf"].gesichert is False
    assert alt["rechnung.pdf"].papierkorb == 1


def test_staende_aktuell_zuerst_dann_neueste_zuerst(setup):
    """1c: Rechts beginnt die Liste mit dem aktuellen Stand (nur wenn
    gesichert), dann ältere Stände und Papierkorb, neueste zuerst."""
    src, dst, make = setup
    _beide(src, dst, "Dokumente/brief.odt", "neu")
    _stand(dst, "Dokumente/brief.odt", JETZT - timedelta(days=1), "v1")
    _stand(dst, "Dokumente/brief.odt", JETZT - timedelta(hours=3), "v2")
    _stand(dst, "Dokumente/weg.odt", JETZT - timedelta(hours=1), art="d")
    engine = make()
    engine.run_maintenance()

    st = engine.wiederherstellung_staende("Dokumente/brief.odt")
    assert [s.kind for s in st] == ["aktuell", "version", "version"]
    assert st[0].file == dst / "Dokumente" / "brief.odt"
    assert st[1].timestamp > st[2].timestamp
    assert st[1].file.read_text(encoding="utf-8") == "v2"
    nur_pk = engine.wiederherstellung_staende("Dokumente/weg.odt")
    assert [s.kind for s in nur_pk] == ["trash"]


# ------------------------------------------------ Abschnitt 3: Satz
def test_satz_faltung_nur_mit_hauptdatei(setup):
    """3a: Begleitdateien falten sich nur, wenn die Hauptdatei im
    selben Ordner steht – sonst bleiben sie eigene Einträge."""
    src, dst, make = setup
    _beide(src, dst, "app/db.sqlite")
    _beide(src, dst, "app/db.sqlite-wal")
    _beide(src, dst, "app/db.sqlite-journal")
    # Waise: Begleitdatei ohne Hauptdatei
    _beide(src, dst, "app/alt.sqlite-wal")
    engine = make()
    engine.run_maintenance()

    eintraege = {e.name: e for e in engine.wiederherstellung_inhalt("app")}
    assert set(eintraege) == {"db.sqlite", "alt.sqlite-wal"}
    assert eintraege["db.sqlite"].satz == [
        "db.sqlite-journal", "db.sqlite-wal"
    ]


def test_satz_wiederherstellung_waehlt_passenden_wal_stand(setup):
    """3b: Zum Stempel S der Hauptdatei gehört der älteste -wal-Stand
    mit Stempel ≥ S – nicht der zeitlich nächste DAVOR."""
    src, dst, make = setup
    db = "app/db.sqlite"
    _beide(src, dst, db, "db neu")
    _beide(src, dst, db + "-wal", "wal neu")
    s_haupt = JETZT - timedelta(days=2)
    _stand(dst, db, s_haupt, "db alt")
    _stand(dst, db + "-wal", s_haupt + timedelta(seconds=5), "wal passend")
    _stand(dst, db + "-wal", s_haupt - timedelta(hours=1), "wal zu frueh")
    engine = make()
    engine.run_maintenance()

    alt = [s for s in engine.wiederherstellung_staende(db)
           if s.kind == "version"]
    geschrieben = engine.wiederherstellen(db, alt[0])
    assert (src / db).read_text(encoding="utf-8") == "db alt"
    assert (src / (db + "-wal")).read_text(encoding="utf-8") == "wal passend"
    assert set(geschrieben) == {db, db + "-wal"}


def test_satz_wal_ohne_stand_faellt_auf_aktuell_zurueck(setup):
    """3b: Kein -wal-Stand ≥ S → der aktuelle Stand auf dem NAS."""
    src, dst, make = setup
    db = "app/db.sqlite"
    _beide(src, dst, db, "db neu")
    _beide(src, dst, db + "-wal", "wal aktuell")
    _stand(dst, db, JETZT - timedelta(days=2), "db alt")
    _stand(dst, db + "-wal", JETZT - timedelta(days=5), "wal uralt")
    engine = make()
    engine.run_maintenance()

    alt = [s for s in engine.wiederherstellung_staende(db)
           if s.kind == "version"]
    engine.wiederherstellen(db, alt[0])
    assert (src / (db + "-wal")).read_text(encoding="utf-8") == "wal aktuell"


def test_satz_wal_ganz_ohne_bestand_wird_lokal_entfernt(setup):
    """3b: Weder Stand noch aktueller Bestand → lokale -wal wird
    entfernt (sonst passt sie garantiert nicht zur alten Hauptdatei)."""
    src, dst, make = setup
    db = "app/db.sqlite"
    _beide(src, dst, db, "db neu")
    (src / (db + "-wal")).write_text("wal lokal", encoding="utf-8")
    _stand(dst, db, JETZT - timedelta(days=2), "db alt")
    # -wal existiert NUR noch als uralter Stand (< S), nicht aktuell:
    _stand(dst, db + "-wal", JETZT - timedelta(days=5), "wal uralt")
    engine = make()
    engine.run_maintenance()

    alt = [s for s in engine.wiederherstellung_staende(db)
           if s.kind == "version"]
    geschrieben = engine.wiederherstellen(db, alt[0])
    assert not (src / (db + "-wal")).exists()
    assert db + "-wal" in geschrieben


def test_satz_shm_wird_nie_zurueckgeholt(setup):
    """3b: -shm wird auch beim aktuellen Stand nur lokal entfernt –
    SQLite baut sie neu auf, eine alte -shm passt nie."""
    src, dst, make = setup
    db = "app/db.sqlite"
    _beide(src, dst, db, "db neu")
    _beide(src, dst, db + "-shm", "shm neu")
    engine = make()
    engine.run_maintenance()

    aktuell = engine.wiederherstellung_staende(db)[0]
    assert aktuell.kind == "aktuell"
    geschrieben = engine.wiederherstellen(db, aktuell)
    assert not (src / (db + "-shm")).exists()
    assert (src / db).read_text(encoding="utf-8") == "db neu"
    assert set(geschrieben) == {db, db + "-shm"}


def test_wiederherstellen_dconf_sperre_gilt_weiter(setup):
    """2c: .config/dconf/user wird niemals roh zurückgeschrieben."""
    src, dst, make = setup
    rel = ".config/dconf/user"
    _beide(src, dst, rel, "binär")
    _stand(dst, rel, JETZT - timedelta(days=1), "alt")
    engine = make()
    engine.run_maintenance()

    alt = [s for s in engine.wiederherstellung_staende(rel)
           if s.kind == "version"]
    assert engine.wiederherstellen(rel, alt[0]) == []
    assert (src / rel).read_text(encoding="utf-8") == "binär"


def test_wiederherstellen_gewoehnliche_datei_umkehrbar(setup):
    """1e: gewöhnliche Datei → genau ein Pfad betroffen; Quelldatei
    defekt/weg → ehrliche leere Rückgabe statt Ausnahme."""
    src, dst, make = setup
    _beide(src, dst, "Dokumente/brief.odt", "neu")
    _stand(dst, "Dokumente/brief.odt", JETZT - timedelta(days=1), "alt")
    engine = make()
    engine.run_maintenance()

    staende = engine.wiederherstellung_staende("Dokumente/brief.odt")
    alt = [s for s in staende if s.kind == "version"][0]
    assert engine.wiederherstellen("Dokumente/brief.odt", alt) == [
        "Dokumente/brief.odt"
    ]
    assert (src / "Dokumente" / "brief.odt").read_text(
        encoding="utf-8") == "alt"
    # Stand-Datei am Ziel entfernt → kein stiller Erfolg:
    alt.file.unlink()
    assert engine.wiederherstellen("Dokumente/brief.odt", alt) == []


# ------------------------------------------------ Abschnitt 1d: Suche
def test_suche_findet_jede_datei_mit_pfad(setup):
    """1d: Die Suche findet gesicherte, gelöschte UND versteckte
    Dateien – Treffer tragen den Pfad (rel) für die Trefferliste."""
    src, dst, make = setup
    _beide(src, dst, "Dokumente/brief.odt")
    _beide(src, dst, ".config/app/einstellung.ini")
    _stand(dst, "Alt/rechnung.pdf", JETZT - timedelta(days=2), art="d")
    engine = make()
    engine.run_maintenance()

    treffer = {e.rel: e for e in engine.wiederherstellung_suche("")}
    assert treffer == {}  # leerer Suchtext → keine Treffer
    assert {e.rel for e in engine.wiederherstellung_suche("brief")} == {
        "Dokumente/brief.odt"
    }
    # Versteckte Dateien sind auffindbar:
    assert {e.rel for e in engine.wiederherstellung_suche("einstellung")} == {
        ".config/app/einstellung.ini"
    }
    # Gelöschte Dateien sind auffindbar, über den Ordnernamen auch:
    weg = engine.wiederherstellung_suche("rechnung")
    assert [e.rel for e in weg] == ["Alt/rechnung.pdf"]
    assert weg[0].gesichert is False and weg[0].papierkorb == 1
    assert any(e.rel == "Alt/rechnung.pdf"
               for e in engine.wiederherstellung_suche("alt"))


def test_suche_faltet_datenbank_satze(setup):
    """1d+3a: -wal/-shm/-journal sind keine eigenen Treffer, solange
    die Hauptdatei im Universum ist."""
    src, dst, make = setup
    _beide(src, dst, "app/db.sqlite")
    _beide(src, dst, "app/db.sqlite-wal")
    engine = make()
    engine.run_maintenance()

    treffer = {e.rel for e in engine.wiederherstellung_suche("db")}
    assert treffer == {"app/db.sqlite"}
