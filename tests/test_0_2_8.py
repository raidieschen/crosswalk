"""0.2.8: Kopierpfad (Teil 1) und Fortschritt nach Bytes (Teil 2).

Teil 1: ALLES, was in den Sicherungsordner schreibt, läuft über die
zentrale blockweise Kopierfunktion (blockcopy.copy_in_blocks) –
regelmäßiges Leeren des Schreibpuffers (os.fsync/os.fdatasync am
offenen Deskriptor, Schwelle ``flush_mib``), Rückmeldung nur gelandeter
Bytes, Abbruch/Pause zwischen den Blöcken, Temp-Datei wird bei Abbruch
entfernt.

Teil 2: Der Fortschritt eines Abgleichs folgt den Bytes: Phase
„zaehlen" (Auswahl einmal lokal durchlaufen, ohne Zugriff auf den
Sicherungsordner), Phase „abgleich" (Gesamtwerte fest, erledigt wächst
blockweise bzw. mit voller Größe bei identischen/verschwundenen
Dateien), Phase „fertig" (bytes_erledigt == bytes_gesamt, bleibt
stehen). Die Oberfläche liest ausschließlich snapshot()["fortschritt"].
"""
from __future__ import annotations

import logging
import os
import shutil
import threading
import time
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import StateDB
from crosswalk.versioning import VersionStore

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


def wait_for(condition, timeout=10.0):
    start = time.time()
    while time.time() - start < timeout:
        if condition():
            return True
        time.sleep(0.05)
    return False


# ---------------------------------------------------------------------------
# Teil 1: Kopierpfad
# ---------------------------------------------------------------------------
def test_1a_alle_schreibwege_ueber_zentrale_kopierfunktion(
    setup, monkeypatch
):
    """1a: Alles, was in den Sicherungsordner schreibt, läuft über
    blockcopy.copy_in_blocks – kein direkter shutil.copy*-Aufruf mit
    Ziel im Sicherungsordner mehr.

    Zwei Prüfungen in einem Lauf:
    - shutil.copy/copy2/copyfile sind scharf geschaltet: Jeder Aufruf
      mit Ziel im Sicherungsordner lässt den Test sofort platzen.
    - Die zentralen Funktionen (Engine UND Altstand-Ablage) werden
      wirklich benutzt (Aufrufzähler > 0)."""
    src, dst, make = setup
    engine = make()
    ziel_wurzel = str(dst) + os.sep

    def falle(name):
        original = getattr(shutil, name)

        def vermint(src_path, dst_path, *args, **kwargs):
            assert not str(dst_path).startswith(ziel_wurzel), (
                f"shutil.{name} schreibt direkt in den Sicherungsordner: "
                f"{dst_path} – das muss über copy_in_blocks laufen."
            )
            return original(src_path, dst_path, *args, **kwargs)

        return vermint

    monkeypatch.setattr(shutil, "copy", falle("copy"))
    monkeypatch.setattr(shutil, "copy2", falle("copy2"))
    monkeypatch.setattr(shutil, "copyfile", falle("copyfile"))

    import crosswalk.engine as engine_modul
    import crosswalk.versioning as versioning_modul

    aufrufe = {"engine": 0, "versionierung": 0}
    echt_engine = engine_modul.copy_in_blocks
    echt_versionierung = versioning_modul.copy_in_blocks

    def zaehler_engine(*args, **kwargs):
        aufrufe["engine"] += 1
        return echt_engine(*args, **kwargs)

    def zaehler_versionierung(*args, **kwargs):
        aufrufe["versionierung"] += 1
        return echt_versionierung(*args, **kwargs)

    monkeypatch.setattr(engine_modul, "copy_in_blocks", zaehler_engine)
    monkeypatch.setattr(versioning_modul, "copy_in_blocks",
                        zaehler_versionierung)

    engine.start()
    (src / "dok.txt").write_text("Stand 1", encoding="utf-8")
    assert wait_for(lambda: (dst / "dok.txt").is_file())
    time.sleep(1.2)  # Stempel unterscheidbar + Ruhephase
    (src / "dok.txt").write_text("Stand 2 – geändert", encoding="utf-8")
    assert wait_for(
        lambda: len(VersionStore(dst).list_versions("dok.txt")) == 1
    )
    assert wait_for(
        lambda: (dst / "dok.txt").read_text(encoding="utf-8")
        == "Stand 2 – geändert"
    )
    # Neue/geänderte Datei UND Altstand-Ablage liefen über die Zentrale.
    assert aufrufe["engine"] >= 2  # erstmalig + geändert
    assert aufrufe["versionierung"] == 1  # der Altstand


def test_1f_abbruch_mitten_in_datei_temp_weg_und_stop_wartet_nicht(
    setup, monkeypatch
):
    """1f: Beenden mitten in einer großen Datei – der Abbruch wirkt
    zwischen den Blöcken, die angefangene Temp-Datei wird entfernt,
    stop() wartet nicht auf das Dateiende."""
    src, dst, make = setup
    # Kleine Leer-Schwelle (4 MiB) + gebremstes fdatasync: Die
    # Übertragung der 120 MiB dauert ohne Abbruch etwa 6 Sekunden.
    engine = make(flush_mib=4)
    echt_fdatasync = os.fdatasync

    def gebremst(fd):
        time.sleep(0.2)
        return echt_fdatasync(fd)

    monkeypatch.setattr(os, "fdatasync", gebremst)
    (src / "riesig.bin").write_bytes(os.urandom(120 * 1024 * 1024))

    engine.start()
    # Abwarten, bis die Übertragung der großen Datei läuft (Temp da).
    assert wait_for(
        lambda: list(dst.glob("**/.crosswalk-tmp-*")), timeout=15
    )
    start = time.monotonic()
    engine.stop()
    dauer = time.monotonic() - start
    # Ohne Abbruch zwischen den Blöcken läge der Abbruch erst nach
    # ~6 s Dateiende vor (bzw. am 10-s-Join-Limit des Workers).
    assert dauer < 4.0, f"stop() dauerte {dauer:.1f} s – wartet auf Dateiende"
    # Keine angefangene Temp-Datei darf liegen bleiben.
    time.sleep(0.3)
    assert not list(dst.glob("**/.crosswalk-tmp-*"))
    # Die große Datei darf nicht (halb) am Ziel aufgetaucht sein.
    assert not (dst / "riesig.bin").exists()


def test_1h_hash_meldet_jeden_block_an_den_waechter(setup, monkeypatch):
    """1h: Der Tiefenabgleich (_hash) meldet je gelesenem 1-MiB-Block
    an den Wächter – eine große Datei gilt beim Prüfen nicht als
    „hängt"."""
    src, dst, make = setup
    engine = make()
    pings = 0

    def ping():
        nonlocal pings
        pings += 1

    monkeypatch.setattr(engine, "_progress_ping", ping)
    gross = src / "gross.bin"
    gross.write_bytes(os.urandom(3 * 1024 * 1024 + 100))  # 3 volle + Rest
    engine._hash(gross)
    assert pings == 4  # je gelesenem Block genau eine Meldung

    # Auch über den Vergleichspfad (_files_equal mit abweichender
    # mtime → SHA-256) müssen die Meldungen fließen.
    pings = 0
    kopie = src / "kopie.bin"
    shutil.copy2(gross, kopie)
    aendern = gross.stat().st_mtime + 10  # mtime weicht ab → Tiefenprüfung
    os.utime(kopie, (aendern, aendern))
    assert engine._files_equal(gross, kopie) is True
    assert pings >= 8  # beide Dateien blockweise gelesen


# ---------------------------------------------------------------------------
# Teil 2: Fortschritt nach Bytes
# ---------------------------------------------------------------------------
def _lege_dateien_an(src: Path, plan: dict[str, int]) -> tuple[int, int]:
    """Legt Dateien laut Plan (rel → Größe) an, liefert (Anzahl, Bytes)."""
    anzahl, gesamt = 0, 0
    for rel, groesse in plan.items():
        pfad = src / rel
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_bytes(os.urandom(groesse))
        anzahl += 1
        gesamt += groesse
    return anzahl, gesamt


def test_2a_zaehlen_folder_modus_ohne_zielzugriff(setup):
    """2a (os.walk-Zweig): Die Zählphase durchläuft die Auswahl lokal –
    derselbe Durchlauf wie der Abgleich (Modus „folder"), komplett
    ohne Zugriff auf den Sicherungsordner (hier bewusst gelöscht)."""
    src, dst, make = setup
    anzahl, gesamt = _lege_dateien_an(
        src, {"a.txt": 1000, "ordner/b.txt": 2000, "ordner/tief/c.txt": 500}
    )
    engine = make(selection_mode="folder")
    engine._build_selection()
    assert engine._selection is None  # Modus „folder" → os.walk-Zweig
    # Beweis „ohne NAS-Zugriff": der Sicherungsordner existiert nicht.
    shutil.rmtree(dst)
    engine._lauf_beginnen()
    assert engine._lauf_zaehlen(src) is True
    fortschritt = engine.snapshot()["fortschritt"]
    assert fortschritt["phase"] == "zaehlen"
    assert fortschritt["dateien_erledigt"] == anzahl
    assert fortschritt["bytes_erledigt"] == gesamt
    assert engine._lauf_groessen == {
        "a.txt": 1000, "ordner/b.txt": 2000, "ordner/tief/c.txt": 500,
    }
    # Atomarer Umschaltpunkt: Gesamtwerte stehen mit Beginn fest.
    engine._lauf_abgleich_beginnen()
    fortschritt = engine.snapshot()["fortschritt"]
    assert fortschritt["phase"] == "abgleich"
    assert (fortschritt["bytes_gesamt"], fortschritt["dateien_gesamt"]) == (
        gesamt, anzahl,
    )
    assert (fortschritt["bytes_erledigt"], fortschritt["dateien_erledigt"]) == (
        0, 0,
    )


def test_2b_verrechnung_ohne_uebertragung_und_deckelung(setup):
    """2b: Identische/verschwundene Dateien verrechnen die volle
    gezählte Größe; blockweise Bytes sind auf die gezählte Größe
    gedeckelt (Datei wuchs nach dem Zählen → nie über 100 %)."""
    src, dst, make = setup
    anzahl, gesamt = _lege_dateien_an(
        src, {"gleich.txt": 4000, "wuchs.bin": 3000}
    )
    engine = make(selection_mode="folder")
    engine._lauf_beginnen()
    assert engine._lauf_zaehlen(src) is True
    engine._lauf_abgleich_beginnen()

    # „gleich.txt" ist am Ziel identisch → volle Größe ohne Übertragung.
    engine._lauf_ohne_uebertragung("gleich.txt")
    fortschritt = engine.snapshot()["fortschritt"]
    assert fortschritt["bytes_erledigt"] == 4000
    assert fortschritt["dateien_erledigt"] == 1

    # „wuchs.bin" wuchs nach dem Zählen: 5000 gelandete Bytes werden
    # auf die gezählten 3000 gedeckelt, der Rest beim Dateiende.
    engine._lauf_bytes("wuchs.bin", 5000)
    fortschritt = engine.snapshot()["fortschritt"]
    assert fortschritt["bytes_erledigt"] == 4000 + 3000  # Deckel
    engine._lauf_datei_fertig("wuchs.bin")

    fortschritt = engine.snapshot()["fortschritt"]
    assert fortschritt["phase"] == "fertig"
    assert fortschritt["bytes_erledigt"] == fortschritt["bytes_gesamt"] == gesamt
    assert fortschritt["dateien_erledigt"] == fortschritt["dateien_gesamt"] == anzahl

    # Doppelte Verrechnung ändert nichts (abgerechnet-Set).
    engine._lauf_datei_fertig("gleich.txt")
    assert engine.snapshot()["fortschritt"]["phase"] == "fertig"


def test_2c_fortschritt_live_fertig_und_keine_rueckschritte(setup):
    """2b/2c im echten Lauf (Modus „folder"): Der Beobachter sammelt
    alle Snapshots – die Phasen gehen nie rückwärts, der erste
    abgleich-Snapshot trägt die festen Gesamtwerte, am Ende gilt
    bytes_erledigt == bytes_gesamt und die Anzeige bleibt stehen."""
    src, dst, make = setup
    plan = {f"ordner/datei_{i:02d}.txt": 100 + i for i in range(20)}
    plan["gross.bin"] = 200_000
    anzahl, gesamt = _lege_dateien_an(src, plan)
    engine = make(selection_mode="folder")

    verlauf: list[tuple[str, int, int, int, int]] = []
    beobachter_stop = threading.Event()

    def beobachten():
        while not beobachter_stop.is_set():
            f = engine.snapshot()["fortschritt"]
            if f is not None:
                verlauf.append(
                    (f["phase"], f["bytes_gesamt"], f["bytes_erledigt"],
                     f["dateien_gesamt"], f["dateien_erledigt"])
                )
            time.sleep(0.005)

    faden = threading.Thread(target=beobachten, daemon=True)
    faden.start()
    engine.start()
    assert wait_for(
        lambda: (engine.snapshot()["fortschritt"] or {}).get("phase")
        == "fertig",
        timeout=30,
    )
    beobachter_stop.set()
    faden.join(timeout=2)

    assert verlauf, "kein Fortschritt beobachtet"
    rang = {"zaehlen": 0, "abgleich": 1, "fertig": 2}
    phasen = [rang[v[0]] for v in verlauf]
    assert phasen == sorted(phasen), "Phasen gingen rückwärts"

    abgleich = [v for v in verlauf if v[0] == "abgleich"]
    assert abgleich, "Phase „abgleich“ nie gesehen"
    erster = abgleich[0]
    # Mit Beginn des Abgleichs stehen die Gesamtwerte fest (= 100 %).
    assert (erster[1], erster[3]) == (gesamt, anzahl)
    assert erster[2] <= erster[1]  # erledigt nie über gesamt
    # Monotonie der Anteile.
    anteile = [v[2] / v[1] if v[1] else 1.0 for v in abgleich]
    for vorher, nachher in zip(anteile, anteile[1:]):
        assert nachher + 1e-12 >= vorher, "Balken lief rückwärts"

    letzter = verlauf[-1]
    assert letzter[0] == "fertig"
    assert (letzter[2], letzter[4]) == (letzter[1], letzter[3]) == (
        gesamt, anzahl,
    )
    # Alle Dateien sind wirklich gelandet (kein Rechentrick).
    for rel in plan:
        assert (dst / rel).is_file(), f"{rel} fehlt am Ziel"
    # 2c: „fertig" bleibt stehen.
    time.sleep(0.6)
    f = engine.snapshot()["fortschritt"]
    assert f is not None and f["phase"] == "fertig"
    assert (f["bytes_erledigt"], f["dateien_erledigt"]) == (gesamt, anzahl)


def test_2e_echtzeit_uebertragung_ohne_lauf_zeigt_keinen_balkenlauf(setup):
    """2e: Eine einzelne Echtzeit-Übertragung außerhalb eines Abgleichs
    gehört nicht in den Lauf-Fortschritt – fortschritt bleibt None
    (die Oberfläche zeigt dann keinen Balken, nur die Zeile „Übertrage …"
    mit echter Rate aus den gelandeten Bytes)."""
    src, dst, make = setup
    engine = make(selection_mode="folder")
    engine.start()
    assert wait_for(
        lambda: (engine.snapshot()["fortschritt"] or {}).get("phase")
        == "fertig",
        timeout=30,
    )
    # Leere Auswahl → „fertig" steht schon; eine neue Datei ist eine
    # Echtzeit-Übertragung, kein neuer Lauf.
    (src / "spontan.txt").write_text("gerade eben", encoding="utf-8")
    assert wait_for(lambda: (dst / "spontan.txt").is_file())
    assert wait_for(
        lambda: engine.snapshot()["throughput"]["mb_per_s"] > 0
    )
    # Der Lauf-Fortschritt bleibt beim alten Stand (leerer Lauf) bzw.
    # None – auf keinen Fall zählt die Echtzeit-Datei in einen Lauf.
    f = engine.snapshot()["fortschritt"]
    assert f is None or f["dateien_gesamt"] == 0
