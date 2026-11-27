"""End-to-End-Tests der Sync-Engine mit echten Dateioperationen.

Laufen headless (ohne GUI):  python3 -m pytest tests/ -v
"""
from __future__ import annotations

import logging
import shutil
import time
from datetime import datetime, timedelta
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

    def make(_shared_db: bool = False, **overrides):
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
        # _shared_db: echter Neustart derselben Installation (gleiche
        # state.db → die Übertragungsliste aus K1 bleibt erhalten).
        db = (
            tmp_path / "gemeinsam.db"
            if _shared_db
            else tmp_path / f"s_{time.time_ns()}.db"
        )
        engine = SyncEngine(cfg, StateDB(db), log)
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
        time.sleep(0.1)
    return False


def test_new_and_modified_files_sync(setup):
    src, dst, make = setup
    engine = make()
    engine.start()
    (src / "hallo.txt").write_text("Version 1", encoding="utf-8")
    assert wait_for(lambda: (dst / "hallo.txt").is_file())
    time.sleep(0.5)
    # gleiche Größe, anderer Inhalt – muss trotzdem ankommen
    (src / "hallo.txt").write_text("Version 2", encoding="utf-8")
    assert wait_for(lambda: (dst / "hallo.txt").read_text() == "Version 2")


def test_versionierung_behaelt_neuere_staende(setup):
    """0.2.2, Nachtrag 1 (9a/9b): Beim Übertragen wird nichts mehr
    ausgedünnt – alle Stände der letzten 24 Stunden bleiben
    vollständig erhalten.

    Regression: Bis 2.1.3 löschte die Anzahl-Regel (keep_versions)
    ab der vierten Änderung sofort wieder die NEUEREN älteren Stände
    (die Liste kommt neueste-zuerst, wurde aber wie älteste-zuerst
    behandelt) – man kam nie an die Fassung von gestern heran."""
    src, dst, make = setup
    engine = make()
    engine.start()
    for i in range(1, 7):
        (src / "dok.txt").write_text(f"Stand {i}", encoding="utf-8")
        # Jede Übertragung abwarten, sonst kann unter Last ein
        # Zwischenstand zusammengelegt werden (Ereignisbündelung) und
        # die Inhaltsprüfung unten wird racy. Der Abstand hält außerdem
        # die Stempel (Sekunden-Genauigkeit) unterscheidbar.
        assert wait_for(
            lambda i=i: (dst / "dok.txt").is_file()
            and (dst / "dok.txt").read_text(encoding="utf-8")
            == f"Stand {i}")
        time.sleep(1.1)
    versions = VersionStore(dst).list_versions("dok.txt")
    # 9b: Beim Übertragen wurde nichts gelöscht – alle fünf älteren
    # Stände (die Fassungen 1 bis 5) liegen noch vor.
    assert {v.file.read_text(encoding="utf-8") for v in versions} == {
        "Stand 1", "Stand 2", "Stand 3", "Stand 4", "Stand 5"}
    # 9a: Auch der Pflegelauf rührt sie nicht an – alle sind jünger
    # als 24 Stunden.
    engine.run_maintenance()
    versions = VersionStore(dst).list_versions("dok.txt")
    assert len(versions) == 5


def test_ausduennen_zeitstaffelung(setup):
    """0.2.2, Nachtrag 1 (9a/9c): zeitgestaffelte Aufbewahrung im
    Pflegelauf – die letzten 24 Stunden bleiben vollständig, für
    jeden älteren Kalendertag innerhalb der Frist bleibt genau der
    JÜNGSTE Stand, jenseits der Frist entfällt alles. Baustein-Stände
    (Stichtage-Regel) und unleserliche Stempel bleiben unangetastet,
    Entferntes wird im selben Schritt aus der Datenbank ausgetragen."""
    src, dst, make = setup
    # Die Baustein-Wurzel muss existieren, damit der Baustein als
    # erkannt gilt (Quelle ODER Sicherungsordner – wie in 2.1.2).
    (src / ".thunderbird" / "abc.default-release").mkdir(parents=True)
    engine = make(version_days=14, presets_enabled=["thunderbird"])
    store = VersionStore(dst)
    jetzt = datetime(2026, 11, 20, 12, 0, 0)

    def lege_an(rel: str, stempel_text: str) -> Path:
        datei = store.versions_root / f"{rel}.v{stempel_text}"
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text(stempel_text, encoding="utf-8")
        engine.state_db.stand_eintragen(
            f".crosswalk/versionen/{rel}.v{stempel_text}",
            rel, "version", stempel_text, 1,
        )
        return datei

    def stempel(**delta) -> str:
        return (jetzt - timedelta(**delta)).strftime("%Y%m%d-%H%M%S")

    bericht = "Dokumente/bericht.txt"
    frisch = [lege_an(bericht, stempel(hours=h)) for h in (1, 6, 20)]
    tag2_aelter = lege_an(bericht, stempel(days=2, hours=4))
    tag2_juengster = lege_an(bericht, stempel(days=2))
    abgelaufen = lege_an(bericht, stempel(days=20))
    unleserlich = lege_an(bericht, "kein-datum")
    baustein = lege_an(
        ".thunderbird/abc.default-release/prefs.js", stempel(days=20)
    )

    entfernt = engine._thin_normale_staende(store, jetzt=jetzt)
    assert entfernt == 2
    for datei in (*frisch, tag2_juengster, unleserlich, baustein):
        assert datei.exists(), f"zu Unrecht entfernt: {datei.name}"
    assert not tag2_aelter.exists(), "älterer Stand des Tages blieb"
    assert not abgelaufen.exists(), "Stand jenseits der Frist blieb"
    # 9c: Ausgetragen wird im selben Schritt aus der Datenbank.
    verblieben = {e["zieldatei"] for e in engine.state_db.staende_alle()}
    assert len(verblieben) == 6
    assert not any(
        z.endswith(tag2_aelter.name) or z.endswith(abgelaufen.name)
        for z in verblieben
    )


def test_delete_type1_keeps_target(setup):
    src, dst, make = setup
    engine = make(delete_mode="keep")
    engine.start()
    (src / "behalten.odt").write_text("wichtig", encoding="utf-8")
    assert wait_for(lambda: (dst / "behalten.odt").is_file())
    (src / "behalten.odt").unlink()
    time.sleep(2.0)
    assert (dst / "behalten.odt").is_file()
    assert VersionStore(dst).list_trash("behalten.odt") == []


def test_delete_type2_moves_to_trash(setup):
    src, dst, make = setup
    engine = make(delete_mode="trash")
    engine.start()
    (src / "weg.odt").write_text("alt", encoding="utf-8")
    assert wait_for(lambda: (dst / "weg.odt").is_file())
    (src / "weg.odt").unlink()
    assert wait_for(
        lambda: len(VersionStore(dst).list_trash("weg.odt")) == 1
        and not (dst / "weg.odt").exists()
    )


def test_exclusions(setup):
    src, dst, make = setup
    engine = make()
    engine.start()
    (src / ".cache").mkdir()
    (src / ".cache" / "browser.bin").write_text("cache", encoding="utf-8")
    (src / "notiz.tmp").write_text("tmp", encoding="utf-8")
    (src / "wichtig.odt").write_text("behalten", encoding="utf-8")
    assert wait_for(lambda: (dst / "wichtig.odt").is_file())
    time.sleep(2.0)
    assert not (dst / ".cache" / "browser.bin").exists()
    assert not (dst / "notiz.tmp").exists()


def test_offline_replay_priority(setup):
    """Mount weg → Änderungen sammeln → Mount da → alles wird nachgeholt."""
    src, dst, make = setup
    engine = make()
    engine.start()
    (src / "vorher.txt").write_text("online", encoding="utf-8")
    assert wait_for(lambda: (dst / "vorher.txt").is_file())

    # Mount „ausfallen" lassen: Ziel umbenennen → nicht erreichbar
    hidden = dst.parent / "ziel_versteckt"
    dst.rename(hidden)
    time.sleep(0.6)

    (src / "unterwegs1.txt").write_text("offline 1", encoding="utf-8")
    (src / "unterwegs2.txt").write_text("offline 2", encoding="utf-8")
    time.sleep(1.5)
    assert engine.state_db.pending_count() >= 2

    # Mount kommt wieder → Nachhol-Sync
    hidden.rename(dst)
    assert wait_for(
        lambda: (dst / "unterwegs1.txt").is_file()
        and (dst / "unterwegs2.txt").is_file(),
        timeout=15,
    )
    assert wait_for(lambda: engine.state_db.pending_count() == 0)


def test_trash_purge(tmp_path):
    dst = tmp_path / "ziel"
    dst.mkdir()
    store = VersionStore(dst)
    old_file = tmp_path / "alt.txt"
    old_file.write_text("uralt", encoding="utf-8")
    trashed = store.move_to_trash("alt.txt", old_file)
    assert trashed is not None
    # künstlich altern: Seit 1.6.0 zählt der Lösch-Stempel im Dateinamen,
    # nicht mehr die mtime (die shutil.move vom Original mitbringt).
    from datetime import datetime, timedelta

    stamp_pos = trashed.name.rfind(".d")
    aged_stamp = (datetime.now() - timedelta(days=31)).strftime("%Y%m%d-%H%M%S")
    aged = trashed.with_name(trashed.name[: stamp_pos + 2] + aged_stamp)
    trashed.rename(aged)
    assert len(store.purge_trash(30)) == 1
    assert not aged.exists()


def test_restore_from_version(tmp_path):
    dst = tmp_path / "ziel"
    dst.mkdir()
    store = VersionStore(dst)
    current = dst / "dok.txt"
    current.write_text("alter Stand", encoding="utf-8")
    version = store.store_version("dok.txt", current)
    assert version is not None
    restored_to = tmp_path / "quelle" / "dok.txt"
    store.restore(version, restored_to)
    assert restored_to.read_text(encoding="utf-8") == "alter Stand"


# ----------------------------------------------------------- 1.4.0: Härtung
def test_synology_drive_in_default_excludes():
    """Der Synology-Drive-Client-Muell gehoert nicht ins Backup."""
    from crosswalk.config import DEFAULT_EXCLUDES
    from crosswalk.exclusions import is_excluded

    assert is_excluded(
        ".SynologyDrive/temp/1/.SynologyWorkingDirectory/Sign/09/71/.xx",
        DEFAULT_EXCLUDES,
    )
    assert is_excluded(".SynologyDrive", DEFAULT_EXCLUDES)
    assert not is_excluded("Dokumente/brief.docx", DEFAULT_EXCLUDES)


def test_internal_data_dir_never_synced(setup, monkeypatch):
    """Eigenes Datenverzeichnis in der Quelle darf nie synchronisiert
    werden (Log + state.db wuerden eine Endlosschleife ausloesen)."""
    import crosswalk.engine as engine_mod

    src, dst, make = setup
    fake_data = src / ".local" / "share" / "crosswalk"
    fake_data.mkdir(parents=True)
    (fake_data / "crosswalk.log").write_text("log", encoding="utf-8")
    (fake_data / "state.db").write_text("db", encoding="utf-8")
    (src / "normal.txt").write_text("ok", encoding="utf-8")
    monkeypatch.setattr(engine_mod, "DATA_DIR", fake_data)

    engine = make()
    engine.start()
    assert wait_for(lambda: (dst / "normal.txt").is_file())
    assert wait_for(lambda: engine.snapshot()["state"].value == "Alles aktuell")
    assert not (dst / ".local").exists()
    assert engine.state_db.pending_count() == 0


def test_watchdog_reports_hung_worker(setup, monkeypatch):
    """Ein haengender Zugriff (toter Mount) muss als Fehler sichtbar
    werden statt dauerhaft 'Synchronisiere' vorzutaeuschen."""
    import threading

    from crosswalk.engine import EngineState

    src, dst, make = setup
    (src / "a.txt").write_text("a", encoding="utf-8")
    engine = make(hang_minutes=0.02)  # ~1.2 s bis zur Meldung
    block = threading.Event()  # nicht gesetzt = Zugriff blockiert
    real_process = engine._process

    def blocking(rel, op, **kwargs):
        block.wait(10)
        return real_process(rel, op, **kwargs)

    monkeypatch.setattr(engine, "_process", blocking)
    engine.start()
    assert wait_for(
        lambda: engine.snapshot()["state"] == EngineState.ERROR, timeout=20
    )
    assert "hängt" in engine.snapshot()["last_error"]
    # Ziel kommt wieder -> Uebertragung laeuft weiter und erholt sich.
    block.set()
    assert wait_for(lambda: (dst / "a.txt").is_file(), timeout=15)
    assert wait_for(
        lambda: engine.snapshot()["state"] != EngineState.ERROR, timeout=15
    )


def test_startup_logs_target(caplog, setup):
    """Beim Start wird der Zielordner ins Log geschrieben."""
    src, dst, make = setup
    engine = make()
    with caplog.at_level(logging.INFO, logger="test"):
        engine.start()
    messages = [r.getMessage() for r in caplog.records]
    assert any("Zielordner:" in m for m in messages)
    assert any(str(dst) in m for m in messages)


# ----------------------------------------------------------- 1.4.1: Öffner
def test_reveal_in_file_manager_reports_result(monkeypatch, tmp_path):
    """Rueckgabecode des Öffners wird ehrlich weitergemeldet."""
    import crosswalk.engine as engine_mod

    class FakeProc:
        def __init__(self, code):
            self._code = code

        def wait(self, timeout=None):
            return self._code

    monkeypatch.setattr(
        engine_mod.subprocess, "Popen", lambda *a, **k: FakeProc(0)
    )
    assert SyncEngine.reveal_in_file_manager(tmp_path) is True

    monkeypatch.setattr(
        engine_mod.subprocess, "Popen", lambda *a, **k: FakeProc(4)
    )
    assert SyncEngine.reveal_in_file_manager(tmp_path) is False


def test_reveal_in_file_manager_fallback(monkeypatch, tmp_path):
    """xdg-open fehlt -> gio wird versucht; fehlt alles -> False."""
    import crosswalk.engine as engine_mod

    calls = []

    class FakeProc:
        def wait(self, timeout=None):
            return 0

    def fake_popen(cmd, **kwargs):
        calls.append(cmd[0])
        if cmd[0] == "xdg-open":
            raise OSError("nicht gefunden")
        return FakeProc()

    monkeypatch.setattr(engine_mod.subprocess, "Popen", fake_popen)
    assert SyncEngine.reveal_in_file_manager(tmp_path) is True
    assert calls == ["xdg-open", "gio"]

    def always_missing(cmd, **kwargs):
        raise OSError("fehlt")

    monkeypatch.setattr(engine_mod.subprocess, "Popen", always_missing)
    assert SyncEngine.reveal_in_file_manager(tmp_path) is False


def test_reveal_in_file_manager_timeout(monkeypatch, tmp_path):
    """Ein hängender Öffner (toter Mount) wird nicht ewig abgewartet."""
    import subprocess as sp

    import crosswalk.engine as engine_mod

    class HangingProc:
        def wait(self, timeout=None):
            raise sp.TimeoutExpired(cmd="xdg-open", timeout=timeout)

    monkeypatch.setattr(
        engine_mod.subprocess, "Popen", lambda *a, **k: HangingProc()
    )
    start = time.time()
    assert SyncEngine.reveal_in_file_manager(tmp_path, timeout=0.1) is False
    assert time.time() - start < 5


# ----------------------------------------------------------- 1.5.0: Härtung
def test_atomic_copy_leaves_no_temp_or_half_file(setup):
    """Nach dem Sync: keine Temp-Dateien, Inhalt + mtime stimmen."""
    src, dst, make = setup
    f = src / "dok.txt"
    f.write_text("Version 1", encoding="utf-8")
    old = time.time() - 3600
    import os as _os

    _os.utime(f, (old, old))
    engine = make()
    engine.start()
    assert wait_for(lambda: (dst / "dok.txt").is_file())
    assert wait_for(lambda: engine.snapshot()["state"].value == "Alles aktuell")
    assert (dst / "dok.txt").read_text(encoding="utf-8") == "Version 1"
    # copy2-Zeitstempel muss erhalten bleiben (Toleranz 2 s).
    assert abs((dst / "dok.txt").stat().st_mtime - old) < 2
    assert not list(dst.rglob(".crosswalk-tmp-*"))
    # Überschreiben: alter Stand landet als Version, neuer Stand atomar.
    f.write_text("Version 2", encoding="utf-8")
    engine.notify_changed(str(f))
    assert wait_for(
        lambda: (dst / "dok.txt").read_text(encoding="utf-8") == "Version 2"
    )
    assert not list(dst.rglob(".crosswalk-tmp-*"))
    store = VersionStore(dst)
    versions = store.list_versions("dok.txt")
    assert versions and versions[0].file.read_text(encoding="utf-8") == "Version 1"


def test_atomic_copy_failure_keeps_old_file(setup, monkeypatch):
    """Schlägt das Umbenennen fehl, bleibt der alte Stand komplett."""
    import crosswalk.engine as engine_mod

    src, dst, make = setup
    (src / "dok.txt").write_text("alt", encoding="utf-8")
    engine = make()
    engine.start()
    assert wait_for(lambda: (dst / "dok.txt").is_file())
    assert wait_for(lambda: engine.snapshot()["state"].value == "Alles aktuell")

    (src / "dok.txt").write_text("neu", encoding="utf-8")
    real_replace = engine_mod.os.replace

    def boom(*a, **k):
        raise OSError("Verbindung weg")

    monkeypatch.setattr(engine_mod.os, "replace", boom)
    engine.notify_changed(str(src / "dok.txt"))
    time.sleep(2)
    monkeypatch.setattr(engine_mod.os, "replace", real_replace)
    assert (dst / "dok.txt").read_text(encoding="utf-8") == "alt"
    assert not list(dst.rglob(".crosswalk-tmp-*"))
    # Nach dem Fehler bleibt der Auftrag erhalten und holt auf.
    # 0.2.9: Dateifehler bekommen eine Wartezeitstaffel – für diesen
    # Test wird sie übersprungen (entspricht „Erneut versuchen").
    engine.state_db.retry("dok.txt")
    assert wait_for(
        lambda: (dst / "dok.txt").read_text(encoding="utf-8") == "neu"
    )


def test_mount_guard_blocks_writes(setup):
    """Ist der Pflicht-Mountpunkt kein Mount, wird nichts geschrieben."""
    src, dst, make = setup
    (src / "a.txt").write_text("a", encoding="utf-8")
    engine = make(expected_mount=str(src.parent / "kein-mount"))
    (src.parent / "kein-mount").mkdir()
    engine.start()
    time.sleep(2)
    assert not (dst / "a.txt").exists()
    assert engine.snapshot()["state"].value == "Ziel nicht erreichbar"


def test_unfinished_file_is_not_copied(setup):
    """Eine aktiv wachsende Datei wird erst kopiert, wenn sie ruht."""
    import threading

    src, dst, make = setup
    target = src / "waechst.bin"
    target.write_bytes(b"x" * 100)
    stop_writing = threading.Event()

    def writer():
        while not stop_writing.is_set():
            with open(target, "ab") as fh:
                fh.write(b"x" * 100)
            time.sleep(0.1)

    thread = threading.Thread(target=writer, daemon=True)
    thread.start()
    engine = make()
    engine.start()
    # Solange geschrieben wird, darf nichts (oder kein Endstand) ankommen.
    time.sleep(1.5)
    final_size = target.stat().st_size
    if (dst / "waechst.bin").exists():
        assert (dst / "waechst.bin").stat().st_size <= final_size
    stop_writing.set()
    thread.join(timeout=3)
    final = target.read_bytes()
    assert wait_for(
        lambda: (dst / "waechst.bin").exists()
        and (dst / "waechst.bin").read_bytes() == final,
        timeout=15,
    )


def test_delete_guard_trips_and_allow(setup):
    """Notbremse stoppt bei der Schwelle, „zulassen" setzt fort."""
    from crosswalk.engine import EngineState

    src, dst, make = setup
    for i in range(60):
        (dst / f"datei_{i}.txt").write_text("x", encoding="utf-8")
    engine = make()
    engine.state_db.stat_set("synced_total", "100")  # Schwelle: max(50, 20%)
    for i in range(60):
        engine.state_db.enqueue(f"datei_{i}.txt", "delete")
    engine.start()
    assert wait_for(
        lambda: engine.snapshot()["delete_guard"], timeout=15
    )
    assert engine.snapshot()["state"] == EngineState.PAUSED
    remaining = list(dst.glob("datei_*.txt"))
    assert len(remaining) == 10  # 50 verarbeitet, dann gestoppt
    engine.allow_deletes()
    assert wait_for(lambda: not list(dst.glob("datei_*.txt")), timeout=15)


def test_delete_guard_cancel_drops_pending(setup):
    """„Verwerfen" löscht alle wartenden Löschaufträge, Ziel bleibt."""
    src, dst, make = setup
    for i in range(60):
        (dst / f"datei_{i}.txt").write_text("x", encoding="utf-8")
    engine = make()
    engine.state_db.stat_set("synced_total", "100")
    for i in range(60):
        engine.state_db.enqueue(f"datei_{i}.txt", "delete")
    engine.start()
    assert wait_for(lambda: engine.snapshot()["delete_guard"], timeout=15)
    removed = engine.cancel_pending_deletes()
    assert removed == 10
    assert engine.state_db.pending_count() == 0
    time.sleep(1.5)  # es darf nichts mehr passieren
    assert len(list(dst.glob("datei_*.txt"))) == 10
    assert engine.snapshot()["state"].value == "Alles aktuell"


def test_per_file_log_is_debug_only(setup, caplog):
    """Einzelübertragungen landen nur im Debug-Log, die Zusammenfassung
    im normalen Info-Log."""
    src, dst, make = setup
    (src / "a.txt").write_text("a", encoding="utf-8")
    engine = make()
    with caplog.at_level(logging.DEBUG, logger="test"):
        engine.start()
        assert wait_for(lambda: (dst / "a.txt").is_file())
        wait_for(lambda: engine.snapshot()["state"].value == "Alles aktuell")
    records = [r for r in caplog.records if "Übertragen (#" in r.getMessage()]
    assert records and all(r.levelno == logging.DEBUG for r in records)
    assert any(
        "Übertragungslauf" in r.getMessage() and r.levelno == logging.INFO
        for r in caplog.records
    )


# ----------------------------------------------------------- 1.5.1: Feinschliff
def test_queued_excluded_items_are_skipped(setup):
    """Aufträge, die VOR einem Ausschluss eingereiht wurden, werden
    nicht mehr übertragen (gilt auch für .SynologyDrive-Müll)."""
    src, dst, make = setup
    junk = src / ".SynologyDrive" / "temp" / "1"
    junk.mkdir(parents=True)
    (junk / "sign.xx").write_text("müll", encoding="utf-8")
    (src / "echt.txt").write_text("inhalt", encoding="utf-8")
    engine = make()
    # Direkt in die Queue – so, als stammte der Auftrag aus alter Zeit.
    engine.state_db.enqueue(".SynologyDrive/temp/1/sign.xx", "upsert")
    engine.state_db.enqueue("echt.txt", "upsert")
    engine.start()
    assert wait_for(lambda: (dst / "echt.txt").is_file())
    assert wait_for(lambda: engine.state_db.pending_count() == 0)
    assert not (dst / ".SynologyDrive").exists()


def test_scan_orders_visible_files_first(setup):
    """Beim Abgleich kommen sichtbare Dateien vor Punktdateien dran.

    Modus „folder": Im Standard-Modus „home_smart" (ab 2.1.0) werden
    versteckte Einträge der obersten Ebene gar nicht mehr gesichert –
    die Sortierung betrifft den klassischen Vollabgleich."""
    src, dst, make = setup
    (src / "b.txt").write_text("b", encoding="utf-8")
    (src / ".versteckt.txt").write_text("h", encoding="utf-8")
    (src / "adir").mkdir()
    (src / "adir" / "x.txt").write_text("x", encoding="utf-8")
    (src / ".hdir").mkdir()
    (src / ".hdir" / "y.txt").write_text("y", encoding="utf-8")
    engine = make(selection_mode="folder")
    engine._full_scan()  # synchron, ohne Worker
    order = [item.rel_path for item in engine.state_db.peek_batch(100)]
    assert order.index("b.txt") < order.index(".versteckt.txt")
    assert order.index("adir/x.txt") < order.index(".hdir/y.txt")
    assert order.index("b.txt") < order.index(".hdir/y.txt")


def test_stale_temp_files_are_cleaned_up(setup):
    """Temp-Leichen (> 1 h) werden entfernt, frische bleiben liegen."""
    import os as _os

    src, dst, make = setup
    stale = dst / ".crosswalk-tmp-alt123"
    stale.write_text("halb", encoding="utf-8")
    old = time.time() - 7200
    _os.utime(stale, (old, old))
    fresh = dst / ".crosswalk-tmp-frisch"
    fresh.write_text("gerade eben", encoding="utf-8")
    (src / "a.txt").write_text("a", encoding="utf-8")
    engine = make()
    engine.start()
    assert wait_for(lambda: (dst / "a.txt").is_file())
    assert not stale.exists()
    assert fresh.exists()


# ---------------------------------------------------------------- Punkt 1
def test_purge_trash_uses_stamp_not_mtime(tmp_path):
    """Aufbewahrungsfrist bemisst sich am Löschdatum im Dateinamen.

    Reproduziert den bestätigten Fehler: Eine vor 400 Tagen zuletzt
    geänderte Datei, die heute gelöscht wird, darf beim nächsten
    Aufräumlauf NICHT sofort endgültig entfernt werden (shutil.move
    erhält die uralte mtime).
    """
    import os
    from datetime import datetime, timedelta

    dst = tmp_path / "ziel"
    dst.mkdir()
    store = VersionStore(dst)

    old = dst / "uralt.txt"
    old.write_text("alt", encoding="utf-8")
    old_time = time.time() - 400 * 86400
    os.utime(old, (old_time, old_time))  # mtime 400 Tage zurück
    entry = store.move_to_trash("uralt.txt", old)
    assert entry is not None
    # Heute in den Papierkorb verschoben → Frist läuft ab heute:
    assert store.purge_trash(30) == []
    assert entry.exists()

    # Derselbe Eintrag mit Papierkorb-Stempel vor 31 Tagen → fällig.
    stamp_pos = entry.name.rfind(".d")
    aged_stamp = (datetime.now() - timedelta(days=31)).strftime("%Y%m%d-%H%M%S")
    aged = entry.with_name(entry.name[: stamp_pos + 2] + aged_stamp)
    entry.rename(aged)
    assert len(store.purge_trash(30)) == 1
    assert not aged.exists()


def test_purge_trash_keeps_entries_without_stamp(tmp_path):
    """Einträge ohne parsebaren Zeitstempel bleiben liegen (nur Log)."""
    dst = tmp_path / "ziel"
    dst.mkdir()
    store = VersionStore(dst)
    store.trash_root.mkdir(parents=True)
    weird = store.trash_root / "ohne-stempel.txt"
    weird.write_text("?", encoding="utf-8")
    assert store.purge_trash(30) == []
    assert weird.exists()


# ---------------------------------------------------------------- Punkt 2
def test_deleted_folder_is_removed_at_target(setup):
    """Wird ein Ordner aus der Quelle herausbewegt (z. B. Nautilus
    „In den Papierkorb"), meldet watchdog nur das Ordner-Ereignis.
    Trotzdem müssen alle enthaltenen Dateien am Ziel in den Papierkorb
    wandern und der Ordner am Ziel verschwinden."""
    src, dst, make = setup
    outside = src.parent / "ausserhalb"
    outside.mkdir()
    engine = make(delete_mode="trash")
    engine.start()
    folder = src / "projekt"
    folder.mkdir()
    for i in range(3):
        (folder / f"datei_{i}.txt").write_text(f"inhalt {i}", encoding="utf-8")
    assert wait_for(lambda: (dst / "projekt" / "datei_2.txt").is_file())
    assert wait_for(lambda: engine.state_db.pending_count() == 0)

    # Ordner komplett aus der Quelle herausbewegen:
    folder.rename(outside / "projekt")

    store = VersionStore(dst)
    assert wait_for(
        lambda: len(store.list_trash("projekt/datei_0.txt")) == 1
        and len(store.list_trash("projekt/datei_1.txt")) == 1
        and len(store.list_trash("projekt/datei_2.txt")) == 1,
        timeout=15,
    )
    # Der (jetzt leere) Ordner am Ziel wird aufgeräumt:
    assert wait_for(lambda: not (dst / "projekt").exists())


def test_full_scan_detects_delete_while_stopped(setup):
    """Löschung bei gestoppter Engine: Der Vollabgleich nach dem
    Neustart erkennt die fehlende Quell-Datei und räumt das Ziel auf.

    Ein echter Neustart benutzt dieselbe state.db (K1: Übertragungs-
    liste) – darum hier bewusst _shared_db. Eine FRISCHE Installation
    auf einem neuen Rechner darf dieselbe Datei dagegen NICHT löschen
    (abgedeckt in tests/test_transferred.py)."""
    src, dst, make = setup
    engine = make(delete_mode="trash", _shared_db=True)
    engine.start()
    (src / "weg_damit.txt").write_text("alt", encoding="utf-8")
    assert wait_for(lambda: (dst / "weg_damit.txt").is_file())
    assert wait_for(lambda: engine.state_db.pending_count() == 0)
    engine.stop()

    # Löschen, während niemand zuschaut:
    (src / "weg_damit.txt").unlink()

    engine2 = make(delete_mode="trash", _shared_db=True)
    engine2.start()
    store = VersionStore(dst)
    assert wait_for(
        lambda: len(store.list_trash("weg_damit.txt")) == 1
        and not (dst / "weg_damit.txt").exists(),
        timeout=15,
    )


def test_full_scan_never_deletes_engine_temp_files(setup):
    """Eigene Temp-Dateien der atomaren Übertragung am Ziel dürfen
    die Löscherkennung nicht als „in der Quelle gelöscht" einstufen."""
    src, dst, make = setup
    (src / "echt.txt").write_text("inhalt", encoding="utf-8")
    (dst / "echt.txt").write_text("inhalt", encoding="utf-8")
    active_tmp = dst / ".crosswalk-tmp-aktiv123"
    active_tmp.write_text("wird gerade kopiert", encoding="utf-8")
    engine = make(delete_mode="trash")
    engine._full_scan()  # synchron, ohne Worker
    assert engine.state_db.pending_count() == 0
    assert active_tmp.exists()


# ---------------------------------------------------------------- Punkt 3
def test_delete_guard_ignores_temp_file_saves(setup):
    """KeePassXC-Muster (Temp-Datei schreiben, auf Zielnamen umbenennen)
    darf die Notbremse NICHT auslösen: Gezählt wird nur, was am Ziel
    wirklich in den Papierkorb wandert."""
    src, dst, make = setup
    engine = make(delete_mode="trash")
    # 200 Speichervorgänge → 200 Löschaufträge für Temp-Dateien, die am
    # Ziel nie existierten (vor dem Umbenennen nichts synchronisiert).
    for i in range(200):
        engine.state_db.enqueue(f".datenbank.kdbx.tmp{i}", "delete")
    engine._flush_queue()
    assert engine.state_db.pending_count() == 0
    assert engine.snapshot()["delete_count"] == 0
    assert not engine.snapshot()["delete_guard"]


def test_delete_guard_limit_uses_target_file_count(setup):
    """Die Schwelle bemisst sich an der aktuellen Dateianzahl am Ziel,
    nicht an der Summe aller jemals übertragenen Dateien (die wächst
    unbegrenzt und würde die Notbremse mit der Zeit abstumpfen)."""
    src, dst, make = setup
    engine = make(delete_mode="trash")
    engine.state_db.stat_set("target_file_count", "10000")
    engine.state_db.stat_set("synced_total", "999999999")
    # 20 % von 10.000 = 2.000, nicht 20 % von ~1 Milliarde.
    assert engine._delete_limit() == 2000


def test_delete_guard_window_slides(setup):
    """Über das Zeitfenster verteilte Löschungen summieren sich nicht:
    60 echte Löschungen, auf zwei Blöcke jenseits des Fensters verteilt,
    lösen die Notbremse nicht aus."""
    src, dst, make = setup
    engine = make(delete_mode="trash", delete_guard_window_minutes=10)
    engine.state_db.stat_set("target_file_count", "100")  # Limit: 50
    fake_now = [1_000_000.0]
    engine._clock = lambda: fake_now[0]
    for i in range(60):
        (dst / f"alt_{i}.txt").write_text("x", encoding="utf-8")

    for i in range(30):
        engine.state_db.enqueue(f"alt_{i}.txt", "delete")
    engine._flush_queue()
    assert not engine.snapshot()["delete_guard"]

    fake_now[0] += 11 * 60  # Zeitfenster ist verstrichen
    for i in range(30, 60):
        engine.state_db.enqueue(f"alt_{i}.txt", "delete")
    engine._flush_queue()
    assert not engine.snapshot()["delete_guard"]
    assert engine.state_db.pending_count() == 0
    assert not list(dst.glob("alt_*.txt"))
    assert engine.snapshot()["delete_count"] == 30  # nur das laufende Fenster


def test_delete_guard_trips_on_real_deletes_in_window(setup):
    """60 echte Löschungen INNERHALB des Fensters lösen aus (Limit 50)."""
    src, dst, make = setup
    engine = make(delete_mode="trash", delete_guard_window_minutes=10)
    engine.state_db.stat_set("target_file_count", "100")
    for i in range(60):
        (dst / f"echt_{i}.txt").write_text("x", encoding="utf-8")
        engine.state_db.enqueue(f"echt_{i}.txt", "delete")
    engine._flush_queue()
    assert engine.snapshot()["delete_guard"]
    assert engine._paused
    assert len(list(dst.glob("echt_*.txt"))) == 10  # 50 verschoben, dann Stopp


# ---------------------------------------------------------------- Punkt 4
def test_events_do_not_spawn_thread_per_file(setup):
    """5.000 Dateien auf einmal in die Quelle kopiert: Die Ereignis-
    Verarbeitung darf nicht pro Datei einen Thread starten (früher
    starb watchdogs Dispatcher an „can't start new thread“ und die
    Echtzeit-Überwachung endete unbemerkt)."""
    import threading as _threading

    src, dst, make = setup
    engine = make()
    engine.start()
    baseline = _threading.active_count()
    for i in range(5000):
        (src / f"masse_{i}.txt").write_text("x", encoding="utf-8")
    peak = _threading.active_count()
    assert peak - baseline < 20  # keine Thread-Flut
    assert wait_for(
        lambda: len(list(dst.glob("masse_*.txt"))) == 5000, timeout=180
    )
    assert wait_for(lambda: engine.state_db.pending_count() == 0, timeout=60)


def test_observer_restart_when_dead(setup):
    """Stirbt der Observer-Thread, meldet der Wächter einen Fehler
    und startet die Überwachung neu."""
    src, dst, make = setup
    engine = make()
    engine.start()
    assert wait_for(lambda: engine._observer is not None)
    # Absturz simulieren: Thread beenden, Verweis aber stehen lassen.
    dead = engine._observer
    dead.stop()
    dead.join(timeout=10)
    assert not dead.is_alive()
    assert wait_for(
        lambda: engine._observer is not None
        and engine._observer is not dead
        and engine._observer.is_alive(),
        timeout=30,
    )
    # Und die neu gestartete Überwachung funktioniert auch wirklich:
    (src / "nach_neustart.txt").write_text("da", encoding="utf-8")
    assert wait_for(lambda: (dst / "nach_neustart.txt").is_file(), timeout=15)


# ---------------------------------------------------------------- Punkt 5
def _age_stamp(file: Path, suffix: str, days: int) -> Path:
    """Verschiebt den Datumsstempel im Dateinamen um ``days`` Tage zurück."""
    from datetime import datetime, timedelta

    stamp_pos = file.name.rfind(suffix)
    raw = file.name[stamp_pos + len(suffix):]
    ts = datetime.strptime(raw, "%Y%m%d-%H%M%S") - timedelta(days=days)
    aged = file.with_name(
        file.name[: stamp_pos + len(suffix)] + ts.strftime("%Y%m%d-%H%M%S")
    )
    file.rename(aged)
    return aged


def test_orphan_versions_are_purged(tmp_path):
    """Versionen gelöschter Dateien: werden nach Ablauf der Frist
    entfernt – Versionen existierender Dateien bleiben unberührt."""
    dst = tmp_path / "ziel"
    dst.mkdir()
    store = VersionStore(dst)

    # Datei 3× ändern → 3 Versionen …
    current = dst / "dok.txt"
    for i in range(3):
        current.write_text(f"Stand {i}", encoding="utf-8")
        store.store_version("dok.txt", current)
        time.sleep(1.1)  # eindeutige Stempel (Sekunden-Auflösung)
    assert len(store.list_versions("dok.txt")) == 3

    # … dann löschen und die Stempel künstlich um 31 Tage altern:
    current.unlink()
    for version in store.list_versions("dok.txt"):
        _age_stamp(version.file, ".v", 31)
    assert len(store.purge_orphan_versions(30)) == 3
    assert store.list_versions("dok.txt") == []
    # Leere Versionsordner sind mit aufgeräumt:
    assert not store.versions_root.exists() or not any(
        store.versions_root.iterdir()
    )

    # Gegenprobe: Original existiert → Versionen bleiben unberührt.
    current.write_text("lebt", encoding="utf-8")
    store.store_version("dok.txt", current)
    for version in store.list_versions("dok.txt"):
        _age_stamp(version.file, ".v", 31)
    assert store.purge_orphan_versions(30) == []
    assert len(store.list_versions("dok.txt")) == 1


# ---------------------------------------------------------------- Punkt 6
def test_default_excludes_are_precise():
    """Überarbeitete Standard-Ausschlüsse: Die Projekt-Historie (.git)
    und ein Nutzerordner namens „Cache“ werden MIT gesichert; bekannte
    Browser-/App-Caches, Mülleimer und IMAP-Zwischenlager fliegen raus."""
    from crosswalk.config import DEFAULT_EXCLUDES
    from crosswalk.exclusions import is_excluded

    # Abnahme laut Arbeitsauftrag:
    assert not is_excluded("Dokumente/Cache/notiz.txt", DEFAULT_EXCLUDES)
    assert not is_excluded("IdeaProjects/x/.git/HEAD", DEFAULT_EXCLUDES)
    # Weiterhin ausgeschlossen:
    assert is_excluded(
        ".config/google-chrome/Default/Cache/f", DEFAULT_EXCLUDES
    )
    assert is_excluded(
        ".config/chromium/Default/Code Cache/js/x", DEFAULT_EXCLUDES
    )
    assert is_excluded(".cache/fontconfig/abc", DEFAULT_EXCLUDES)
    assert is_excluded(".local/share/Trash/files/foo", DEFAULT_EXCLUDES)
    assert is_excluded(".var/app/org.beispiel.App/cache/x", DEFAULT_EXCLUDES)
    assert is_excluded(
        ".thunderbird/abc.default/ImapMail/pop.example.com/INBOX",
        DEFAULT_EXCLUDES,
    )


def test_default_excludes_extended_home_scenario():
    """Erweiterte Standard-Ausschlüsse (1.6.1): Die Quelle ist bewusst
    das ganze Home-Verzeichnis – die Liste entscheidet, ob ein
    schlankes Backup oder ein Cache-Archiv entsteht."""
    from crosswalk.config import DEFAULT_EXCLUDES
    from crosswalk.exclusions import is_excluded

    # Weiterhin MIT im Backup:
    assert not is_excluded("Dokumente/Cache/notiz.txt", DEFAULT_EXCLUDES)
    assert not is_excluded("IdeaProjects/x/.git/HEAD", DEFAULT_EXCLUDES)
    assert not is_excluded("Bilder/urlaub.jpg", DEFAULT_EXCLUDES)
    # Neu ausgeschlossen:
    assert is_excluded(".local/share/flatpak/repo/config", DEFAULT_EXCLUDES)
    assert is_excluded(
        ".config/BraveSoftware/Brave-Browser/Cache/x", DEFAULT_EXCLUDES
    )
    assert is_excluded(
        ".config/BraveSoftware/Brave-Browser/Code Cache/js/x",
        DEFAULT_EXCLUDES,
    )
    assert is_excluded(
        ".config/BraveSoftware/Brave-Browser/GPUCache/x", DEFAULT_EXCLUDES
    )
    assert is_excluded(".steam/steamapps/common/spiel/x", DEFAULT_EXCLUDES)
    assert is_excluded(".local/share/Steam/steamapps/x", DEFAULT_EXCLUDES)
    assert is_excluded(".thumbnails/normal/abc.png", DEFAULT_EXCLUDES)
    assert is_excluded(".local/share/recently-used.xbel", DEFAULT_EXCLUDES)
    assert is_excluded("snap/firefox/common/.cache/x", DEFAULT_EXCLUDES)
