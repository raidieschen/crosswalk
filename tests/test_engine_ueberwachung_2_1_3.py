"""Engine-Tests zu Befund 0b/0c (2.1.3): Teilausfall-Sicherung,
ehrliche Anzeige, Neuversuche – plus Befund 6 (Electron-Caches).
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

import pytest

from crosswalk import presets as _presets
from crosswalk.config import Config
from crosswalk.engine import EngineState, SyncEngine
from crosswalk.state import StateDB

LOG = logging.getLogger("test-0bc")


def _config(tmp: Path, home: Path, ziel: Path, **extra) -> Config:
    cfg = Config(path=tmp / f"cfg_{time.time_ns()}.json")
    cfg.update({
        "source": str(home),
        "target": str(ziel),
        "selection_mode": "home_smart",
        "excluded_toplevel": [],
        "presets_enabled": [],
        "expected_mount": "",
        "settle_seconds": 1.0,
        "poll_seconds": 1.0,
        "delete_mode": "trash",
        "full_scan_minutes": 60,
    })
    cfg.update(extra)
    return cfg


@pytest.fixture()
def laufende_engine(tmp_path):
    home = tmp_path / "home"
    ziel = tmp_path / "ziel"
    (home / "Dokumente").mkdir(parents=True)
    ziel.mkdir()
    e = SyncEngine(_config(tmp_path, home, ziel), StateDB(tmp_path / "s.db"), LOG)
    e.start()
    ende = time.time() + 60
    while time.time() < ende:
        s = e.snapshot()
        if s["state"] == EngineState.IDLE and s["pending"] == 0:
            break
        time.sleep(0.2)
    yield e
    e.stop()


def _warte_aufs_warten(e: SyncEngine, timeout: float = 30) -> float:
    """Wartet, bis der nächste Abgleich wieder in der Zukunft liegt,
    und liefert den geplanten Zeitpunkt."""
    ende = time.time() + timeout
    while time.time() < ende:
        naechster = e._next_full_scan
        if naechster > time.time() + 1:
            return naechster
        time.sleep(0.1)
    raise AssertionError("Kein nächster Abgleich geplant.")


# ------------------------------------------------------------- Befund 0c
def test_watch_status_ok_im_normallauf(laufende_engine):
    snap = laufende_engine.snapshot()
    assert snap["watch_status"] == "ok"
    assert snap["watch_unbeobachtet"] == 0


def test_watch_status_ausgefallen_ohne_observer(laufende_engine):
    e = laufende_engine
    e._observer.stop()
    e._observer.join(timeout=5)
    e._observer = None
    e._observer_starting = False
    assert e.watch_status() == "ausgefallen"
    assert e.snapshot()["watch_status"] == "ausgefallen"


def test_watch_status_eingeschraenkt_mit_fehlstellen(laufende_engine):
    e = laufende_engine
    e._watch_fehlstellen.add("/irgendwo/config")
    assert e.watch_status() == "eingeschraenkt"
    assert e.snapshot()["watch_unbeobachtet"] == 1


def test_watch_status_ok_ohne_quelle(tmp_path):
    cfg = Config(path=tmp_path / "c.json")  # keine Quelle konfiguriert
    e = SyncEngine(cfg, StateDB(tmp_path / "s.db"), LOG)
    assert e.watch_status() == "ok"  # nichts zu melden


# ------------------------------------------------------------- Befund 0b
def test_fuenf_minuten_takt_bei_einschraenkung(laufende_engine):
    """Nicht beobachtete Ordner werden alle 5 Minuten geprüft, statt
    stündlich (Befund 0b)."""
    e = laufende_engine
    e._watch_fehlstellen.add("/irgendwo/config")
    e.request_full_scan()  # löst sofortigen Abgleich aus
    naechster = _warte_aufs_warten(e)
    rest = naechster - time.time()
    # 5 Minuten statt 60 – mit Toleranz für die Testlaufzeit
    assert 240 < rest <= 300.5, f"Nächster Abgleich erst in {rest:.0f}s"


def test_normaler_takt_ohne_einschraenkung(laufende_engine):
    e = laufende_engine
    e.request_full_scan()
    naechster = _warte_aufs_warten(e)
    rest = naechster - time.time()
    assert rest > 3000, f"Takt unerwartet verkürzt: {rest:.0f}s"


def test_neuversuch_nach_gescheitertem_aufbau(laufende_engine, monkeypatch):
    """Befund 0b: War der Aufbau gescheitert (observer None), wird mit
    Abklingzeit erneut versucht – das Limit kann sich ändern."""
    e = laufende_engine
    aufrufe = []
    monkeypatch.setattr(
        e, "_start_observer_async", lambda: aufrufe.append(time.time()))
    e._observer = None
    e._observer_starting = False
    e._observer_naechster_versuch = 0.0
    e._ensure_observer_alive()
    assert len(aufrufe) == 1, "Kein Neuversuch nach Totalausfall"
    e._ensure_observer_alive()
    assert len(aufrufe) == 1, "Abklingzeit ignoriert (zu früh erneut)"


def test_resync_ohne_neustart_schleife(laufende_engine, monkeypatch):
    """Dauerhafte Fehlstellen dürfen bei _resync_watches KEINE
    Neustart-Schleife auslösen (Vergleich gegen den Wunsch, nicht
    gegen die gelungenen Anmeldungen)."""
    e = laufende_engine
    assert e._observer is not None
    aufrufe = []
    monkeypatch.setattr(
        e, "_start_observer_async", lambda: aufrufe.append(1))
    e._watch_fehlstellen.add("/dauerhaft/kaputt")
    e._resync_watches()
    e._resync_watches()
    assert aufrufe == [], "Fehlstellen lösen Neustart-Schleife aus"
    # Echte Auswahländerung (neuer Top-Level-Ordner) → Umbau über den
    # normalen Ereignispfad (notify_dir_created → _resync_watches).
    (Path(e.config.get("source")) / "Neu").mkdir()
    ende = time.time() + 5
    while time.time() < ende and not aufrufe:
        time.sleep(0.05)
    time.sleep(2)  # etwaige Folgeereignisse abklingen lassen
    assert len(aufrufe) == 1, \
        f"Auswahländerung muss genau EINEN Umbau auslösen: {aufrufe}"


def test_settler_ueberlebt_fehler(laufende_engine, monkeypatch):
    """Ein Fehler beim Einreihen darf den Settler-Thread nie töten –
    sonst stoppt die Echtzeit-Sicherung lautlos (Befund 0)."""
    e = laufende_engine
    orig = e.state_db.enqueue_many
    einmal = {"ausstehend": True}

    def einmal_kaputt(batch, **kwargs):
        if einmal["ausstehend"]:
            einmal["ausstehend"] = False
            raise RuntimeError("simulierter Fehler")
        return orig(batch, **kwargs)

    monkeypatch.setattr(e.state_db, "enqueue_many", einmal_kaputt)
    home = Path(e.config.get("source"))
    (home / "Dokumente" / "erste.txt").write_text("x")
    time.sleep(2.5)  # Settle 1 s + Tick 0,5 s + Puffer
    assert e._settler.is_alive(), "Settler-Thread gestorben"
    (home / "Dokumente" / "zweite.txt").write_text("y")
    ende = time.time() + 5
    while time.time() < ende:
        if e.state_db.pending_count() >= 1:
            break
        time.sleep(0.1)
    assert e.state_db.pending_count() >= 1, \
        "Nach dem Fehler wird nichts mehr eingereiht"


def test_overflow_stoesst_abgleich_an(laufende_engine):
    """IN_Q_OVERFLOW → sofortiger lokaler Abgleich (Befund 0a)."""
    e = laufende_engine
    e._next_full_scan = time.time() + 3600
    e._on_watch_overflow()
    assert e._next_full_scan == 0.0


# ------------------------------------------------------------- Befund 6
def _signal_struktur(home: Path) -> Path:
    """Nachgebaute Signal-Struktur (Electron) – Praxisbefund 6."""
    cfg = home / ".var" / "app" / "org.signal.Signal" / "config"
    signal = cfg / "Signal"
    (signal / "GPUCache").mkdir(parents=True)
    (signal / "GPUCache" / "data_1").write_bytes(b"x" * 100)
    (signal / "Code Cache" / "js").mkdir(parents=True)
    (signal / "Code Cache" / "js" / "index").write_text("x")
    (signal / "Crashpad" / "pending").mkdir(parents=True)
    (signal / "blob_storage").mkdir(parents=True)
    (signal / "IndexedDB" / "leveldb").mkdir(parents=True)
    (signal / "IndexedDB" / "leveldb" / "LOCK").write_text("")
    (signal / "IndexedDB" / "leveldb" / "LOG").write_text("")
    (signal / "IndexedDB" / "leveldb" / "LOG.old").write_text("")
    (signal / "Service Worker" / "CacheStorage").mkdir(parents=True)
    (signal / "Session Storage").mkdir(parents=True)
    (signal / "SingletonLock").write_text("")
    (signal / "SingletonSocket").write_text("")
    (signal / "SingletonCookie").write_text("")
    (signal / "irgendwas.lock").write_text("")
    (cfg / "pulse").mkdir(parents=True)
    (cfg / "pulse" / "cookie").write_text("x")
    # Echte Einstellungen, die BLEIBEN müssen:
    (signal / "config.json").write_text("{}")
    (signal / "Preferences").write_text("{}")
    (signal / "sql" ).mkdir(exist_ok=True)
    (signal / "sql" / "db.sqlite").write_text("x")
    return cfg


def test_befund_6_electron_caches_ausgeschlossen(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    cfg = _signal_struktur(home)
    preset = _presets.get_preset("flatpak_config")
    dateien = set(_presets.dateien_des_bausteins(preset, home))
    assert dateien, "Baustein liefert gar keine Dateien"
    ausgeschlossen = (
        "GPUCache", "Code Cache", "Crashpad", "blob_storage",
        "IndexedDB", "Service Worker", "Session Storage", "pulse/cookie",
    )
    for rel in dateien:
        for muster in ausgeschlossen:
            assert muster not in rel, f"{muster} wird gesichert: {rel}"
        name = rel.rsplit("/", 1)[-1]
        assert name not in (
            "LOCK", "LOG", "LOG.old", "SingletonLock", "SingletonSocket",
            "SingletonCookie"), f"Sperr-/Laufzeitdatei gesichert: {rel}"
        assert not name.endswith(".lock"), f"*.lock gesichert: {rel}"
    assert ".var/app/org.signal.Signal/config/Signal/config.json" in dateien
    assert ".var/app/org.signal.Signal/config/Signal/Preferences" in dateien
    assert ".var/app/org.signal.Signal/config/Signal/sql/db.sqlite" in dateien


def test_befund_6_auswahl_frage_live(tmp_path):
    """Dieselben Ausschlüsse über die Auswahl-Frage (Ereignispfad)."""
    from crosswalk.selection import SelectionModel

    home = tmp_path / "home"
    home.mkdir()
    _signal_struktur(home)
    sel = SelectionModel(
        source=home, excluded_toplevel=[],
        enabled_presets=["flatpak_config"], respect_nobackup=False,
    )
    basis = ".var/app/org.signal.Signal/config/Signal"
    assert not sel.is_selected(f"{basis}/GPUCache/data_1")
    assert not sel.is_selected(f"{basis}/IndexedDB/leveldb/LOCK")
    assert not sel.is_selected(f"{basis}/IndexedDB/leveldb/LOG")
    assert not sel.is_selected(f"{basis}/IndexedDB/leveldb/LOG.old")
    assert not sel.is_selected(f"{basis}/SingletonLock")
    assert not sel.is_selected(f"{basis}/irgendwas.lock")
    assert not sel.is_selected(
        ".var/app/org.signal.Signal/config/pulse/cookie")
    assert sel.is_selected(f"{basis}/config.json")
    assert sel.is_selected(f"{basis}/sql/db.sqlite")
