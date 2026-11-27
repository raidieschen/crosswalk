"""Abnahmetests Crosswalk 0.3.5 – F4 Tempo im Wiederherstellungs-Baum –
gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden. Hält der
Entwickler einen Test für falsch, begründet er das im Abnahmeprotokoll.

Befund (Stefan 25.11.2026): Aufklappen eines Ordners dauert „spürbar
lange“. Ursache (Prüfer, Messung an 0.3.4): Jeder Aufruf von
``wiederherstellung_inhalt``/``_programmdaten``/``_suche`` liest den
gesamten Bestand und prüft jede Datei erneut gegen die Baustein-Muster
(``_ohne_bausteine``, ``_bausteine_mit_bestand``). Bei 9.000 Dateien
≈ 0,25 s je Klick nur dafür, bei 100.000 ≈ 2,7 s.

Festlegung (Arbeitsauftrag 0.3.5):
* ``StateDB.bestand_version() -> int`` steigt bei jeder Änderung an
  ``backup_files`` oder ``staende``.
* Die Engine hält den aufbereiteten Bestand zwischen und baut ihn nur
  neu, wenn sich ``bestand_version()`` oder die Baustein-Auswahl
  geändert hat. Ergebnisse sind exakt dieselben wie ohne Zwischenstand.
"""
from __future__ import annotations

import logging
import random
import statistics
import threading
import time
from dataclasses import astuple
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import StateDB

LOG = logging.getLogger("abnahme-tempo")
ALLE_BAUSTEINE = ["thunderbird", "brave", "desktop", "flatpak_config",
                  "ssh_gpg", "keyrings"]
OBEN = ["Dokumente", "Bilder", "Downloads", "Musik", "Projekte", "Schreibtisch"]
PROG = [".thunderbird/abc.default/Mail/Local Folders",
        ".config/BraveSoftware/Brave-Browser/Default",
        ".local/share/applications", ".var/app/org.beispiel.App/config",
        ".config/sonstwas", ".ssh"]


def _bestand(n: int, saat: int = 7):
    rnd = random.Random(saat)
    rels = set()
    while len(rels) < n:
        if rnd.random() < 0.25:
            rels.add(f"{rnd.choice(PROG)}/d{len(rels)}")
        else:
            tiefe = rnd.randint(0, 3)
            teile = [rnd.choice(OBEN)] + [f"o{rnd.randint(0, 25)}"
                                         for _ in range(tiefe)]
            rels.add("/".join(teile + [f"Datei_{len(rels)}.odt"]))
    rels = sorted(rels)
    staende = []
    for i, rel in enumerate(rnd.sample(rels, n // 25)):
        art = "version" if i % 3 else "trash"
        staende.append((f".crosswalk/x/{i}", rel, art, f"20261125-1{i % 10}0000", 1))
    # gelöschte Dateien: nur Stände
    for i in range(n // 100):
        staende.append((f".crosswalk/y/{i}", f"Dokumente/geloescht_{i}.odt",
                        "trash", "20261124-100000", 1))
    return rels, staende


def _engine(tmp: Path, db: StateDB, bausteine=None) -> SyncEngine:
    home, ziel = tmp / "home", tmp / "ziel"
    home.mkdir(exist_ok=True)
    ziel.mkdir(exist_ok=True)
    cfg = Config(path=tmp / f"cfg_{time.time_ns()}.json")
    cfg.update({
        "source": str(home), "target": str(ziel),
        "selection_mode": "home_smart", "excluded_toplevel": [],
        "presets_enabled": list(ALLE_BAUSTEINE if bausteine is None else bausteine),
        "expected_mount": "", "delete_mode": "trash",
    })
    return SyncEngine(cfg, db, LOG)


def _db(tmp: Path, n: int) -> StateDB:
    db = StateDB(tmp / "s.db")
    rels, staende = _bestand(n)
    db.backup_files_ersetzen([(r, 1, 0.0) for r in rels])
    db.staende_ersetzen(staende)
    db.stat_set("timeline_index_built", "1")
    return db


def _t(eintraege) -> list:
    return [astuple(e) for e in eintraege]


ORDNER = ["", "Dokumente", "Bilder", "Downloads/o3", "Projekte/o1/o2",
          "Musik/o7", "Schreibtisch", "Dokumente/o12", "Bilder/o4/o9"]


# ===================================================== Bestandsversion
def test_bestand_version_steigt_bei_jeder_bestandsaenderung(tmp_path):
    db = StateDB(tmp_path / "s.db")
    v = db.bestand_version()
    schritte = [
        lambda: db.backup_file_set("a/b.txt", 1, 0.0),
        lambda: db.backup_files_set_many([("a/c.txt", 1, 0.0)]),
        lambda: db.backup_file_remove("a/b.txt"),
        lambda: db.backup_files_ersetzen([("a/d.txt", 1, 0.0)]),
        lambda: db.stand_eintragen(".crosswalk/v/1", "a/d.txt", "version",
                                   "20261125-100000", 1),
        lambda: db.stand_austragen(".crosswalk/v/1"),
        lambda: db.staende_austragen_many([".crosswalk/v/9"]),
        lambda: db.staende_ersetzen([(".crosswalk/v/2", "a/d.txt", "trash",
                                      "20261125-100000", 1)]),
    ]
    for i, schritt in enumerate(schritte):
        schritt()
        neu = db.bestand_version()
        assert neu > v, f"Schritt {i + 1}: bestand_version unverändert"
        v = neu
    db.backup_files_all()
    db.staende_alle()
    assert db.bestand_version() == v, "Lesen darf die Version nicht ändern"


# ============================================================ Tempo
def test_aufklappen_aus_dem_zwischenstand_ist_schnell(tmp_path):
    db = _db(tmp_path, 100_000)
    e = _engine(tmp_path, db)
    t0 = time.perf_counter()
    e.wiederherstellung_inhalt("")
    kalt = time.perf_counter() - t0
    zeiten = []
    for _runde in range(3):
        for ordner in ORDNER[1:]:
            t0 = time.perf_counter()
            e.wiederherstellung_inhalt(ordner)
            zeiten.append(time.perf_counter() - t0)
        t0 = time.perf_counter()
        e.wiederherstellung_programmdaten()
        zeiten.append(time.perf_counter() - t0)
    warm = statistics.median(zeiten)
    LOG.warning("Tempo 100.000: erster Aufruf %.3f s, danach Median %.4f s",
                kalt, warm)
    assert warm <= 0.10, f"Aufklappen dauert im Median {warm:.3f} s (Soll ≤ 0,10 s)"
    assert warm <= kalt / 10, (
        f"kein Zwischenstand erkennbar: {warm:.3f} s gegen erst {kalt:.3f} s")


def test_suche_aus_dem_zwischenstand_ist_schneller(tmp_path):
    db = _db(tmp_path, 100_000)
    e = _engine(tmp_path, db)
    t0 = time.perf_counter()
    e.wiederherstellung_inhalt("")
    kalt = time.perf_counter() - t0
    zeiten = []
    for begriff in ("datei_1", "o12", "geloescht", "thunder", "xyz"):
        t0 = time.perf_counter()
        e.wiederherstellung_suche(begriff, grenze=201)
        zeiten.append(time.perf_counter() - t0)
    warm = statistics.median(zeiten)
    assert warm <= kalt / 4, f"Suche {warm:.3f} s gegen erst {kalt:.3f} s"


# ======================================================== Richtigkeit
def test_ergebnis_gleich_wie_ohne_zwischenstand(tmp_path):
    db = _db(tmp_path, 20_000)
    warm = _engine(tmp_path, db)
    for ordner in ORDNER:                      # Zwischenstand aufbauen
        warm.wiederherstellung_inhalt(ordner)
    for ordner in ORDNER:
        frisch = _engine(tmp_path, db)         # eigener, leerer Zwischenstand
        assert _t(warm.wiederherstellung_inhalt(ordner)) == _t(
            frisch.wiederherstellung_inhalt(ordner)), ordner
    frisch = _engine(tmp_path, db)
    assert _t(warm.wiederherstellung_programmdaten()) == _t(
        frisch.wiederherstellung_programmdaten())
    assert _t(warm.wiederherstellung_suche("o1", grenze=201)) == _t(
        frisch.wiederherstellung_suche("o1", grenze=201))


def _namen(eintraege) -> set:
    return {x.name for x in eintraege}


def test_aenderungen_sind_sofort_sichtbar(tmp_path):
    db = _db(tmp_path, 20_000)
    e = _engine(tmp_path, db)
    e.wiederherstellung_inhalt("Dokumente")
    assert "Neu_ab_jetzt.odt" not in _namen(e.wiederherstellung_inhalt("Dokumente"))
    db.backup_file_set("Dokumente/Neu_ab_jetzt.odt", 5, 0.0)
    assert "Neu_ab_jetzt.odt" in _namen(e.wiederherstellung_inhalt("Dokumente"))
    db.stand_eintragen(".crosswalk/p/neu", "Dokumente/Weg_damit.odt", "trash",
                       "20261125-120000", 1)
    weg = [x for x in e.wiederherstellung_inhalt("Dokumente")
           if x.name == "Weg_damit.odt"]
    assert weg and not weg[0].gesichert and weg[0].papierkorb == 1
    db.backup_file_remove("Dokumente/Neu_ab_jetzt.odt")
    assert "Neu_ab_jetzt.odt" not in _namen(e.wiederherstellung_inhalt("Dokumente"))
    assert "Neu_ab_jetzt.odt" not in _namen(
        e.wiederherstellung_suche("neu_ab", grenze=201))


def test_baustein_auswahl_aendern_wirkt_sofort(tmp_path):
    db = _db(tmp_path, 20_000)
    e = _engine(tmp_path, db)
    vorher = _t(e.wiederherstellung_programmdaten())
    e.config.update({"presets_enabled": ["desktop"]})
    nachher = _t(e.wiederherstellung_programmdaten())
    assert nachher != vorher
    frisch = _engine(tmp_path, db, bausteine=["desktop"])
    assert nachher == _t(frisch.wiederherstellung_programmdaten())
    assert _t(e.wiederherstellung_inhalt("")) == _t(frisch.wiederherstellung_inhalt(""))


def test_gleichzeitige_aufrufe_waehrend_sich_der_bestand_aendert(tmp_path):
    db = _db(tmp_path, 20_000)
    e = _engine(tmp_path, db)
    fehler: list = []
    stopp = threading.Event()

    def leser(nr: int) -> None:
        rnd = random.Random(nr)
        try:
            while not stopp.is_set():
                e.wiederherstellung_inhalt(rnd.choice(ORDNER))
                if rnd.random() < 0.2:
                    e.wiederherstellung_suche("o2", grenze=50)
        except Exception as exc:  # noqa: BLE001
            fehler.append(repr(exc))

    faeden = [threading.Thread(target=leser, args=(i,)) for i in range(6)]
    for f in faeden:
        f.start()
    for i in range(200):
        db.backup_file_set(f"Dokumente/parallel_{i}.odt", 1, 0.0)
    stopp.set()
    for f in faeden:
        f.join(30)
    assert not fehler, fehler[:3]
    frisch = _engine(tmp_path, db)
    assert _t(e.wiederherstellung_inhalt("Dokumente")) == _t(
        frisch.wiederherstellung_inhalt("Dokumente"))
    assert "parallel_199.odt" in _namen(e.wiederherstellung_inhalt("Dokumente"))
