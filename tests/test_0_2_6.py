"""Eigene Tests 0.2.6 – Suche: Grenze, Mindestlaenge, Reihenfolge,
Satz-Gleichheit mit dem Baum (Arbeitsauftrag 0.2.6, Abschnitte 1/2)."""
from __future__ import annotations

import logging
import time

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

    def make(dateien: dict[str, str], **overrides):
        for rel, inhalt in dateien.items():
            for seite in (src, dst):
                p = seite / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(inhalt)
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
                "presets_enabled": [],
            }
        )
        cfg.update(overrides)
        engine = SyncEngine(cfg, StateDB(tmp_path / f"s_{time.time_ns()}.db"), log)
        engines.append(engine)
        engine.run_maintenance()
        return engine

    yield make
    for engine in engines:
        engine.stop()


DB = ".var/app/org.beispiel.App/sql/db.sqlite"


def _welt() -> dict[str, str]:
    d = {f"Dokumente/Rechnung_{i:03d}.odt": "x" for i in range(250)}
    d["Alt/Rechnungen/brief.odt"] = "y"
    d["Dokumente/rechnung.odt"] = "z"
    d[DB] = "db"
    d[DB + "-wal"] = "wal"
    d[DB + "-shm"] = "shm"
    return d


def test_ein_zeichen_sucht_nicht(setup):
    e = setup(_welt())
    assert e.wiederherstellung_suche("") == []
    assert e.wiederherstellung_suche("e") == []
    assert e.wiederherstellung_suche("  r  ") == []
    assert e.wiederherstellung_suche("re"), "ab zwei Zeichen wird gesucht"


def test_grenze_schneidet_hinten_ab(setup):
    e = setup(_welt())
    assert len(e.wiederherstellung_suche("rechnung")) == 200
    assert len(e.wiederherstellung_suche("rechnung", grenze=50)) == 50
    assert len(e.wiederherstellung_suche("rechnung", grenze=1000)) == 252
    # 251 Namen-Treffer: Grenze 251 laesst den Pfad-Treffer weg.
    kurz = e.wiederherstellung_suche("rechnung", grenze=251)
    assert "brief.odt" not in [t.name for t in kurz]


def test_namen_vor_pfad_alpha(setup):
    e = setup(_welt())
    treffer = e.wiederherstellung_suche("rechnung", grenze=1000)
    assert treffer[-1].name == "brief.odt", (
        "Treffer nur im Ordnerpfad gehoert ans Ende")
    vorne = [t.rel for t in treffer[:-1]]
    assert vorne == sorted(vorne, key=str.lower)


def test_suchtreffer_traegt_satz_wie_der_baum(setup):
    e = setup(_welt())
    treffer = e.wiederherstellung_suche("db.sqlite")
    assert [t.name for t in treffer] == ["db.sqlite"]
    assert set(treffer[0].satz) == {"db.sqlite-wal", "db.sqlite-shm"}


def test_suchtreffer_gleicht_baumeintrag_allgemein(setup):
    e = setup(_welt())
    for begriff, ordner in (
        ("rechnung.odt", "Dokumente"),
        ("db.sqlite", ".var/app/org.beispiel.App/sql"),
        ("brief.odt", "Alt/Rechnungen"),
    ):
        baum = {x.rel: x for x in e.wiederherstellung_inhalt(ordner)}
        for t in e.wiederherstellung_suche(begriff):
            b = baum[t.rel]
            assert (t.name, t.typ, t.gesichert, t.staende, t.papierkorb,
                    set(t.satz)) == (
                        b.name, b.typ, b.gesichert, b.staende,
                        b.papierkorb, set(b.satz)), t.rel
