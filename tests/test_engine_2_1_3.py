"""Tests zu Arbeitsauftrag 2.1.3 – „Echtzeit-Sicherung zuverlässig".

Befund 1: Warteschlange hat Vorrang während des Abgleichs; der
          regelmäßige Abgleich vergleicht lokal gegen die
          Übertragungsliste (Größe + Änderungszeit), Tiefenabgleich
          nur noch bei Erstlauf/K1/täglich.
Befund 2: Anzeige zeigt nie „Gestoppt", solange gearbeitet wird;
          „Letzte Übertragung" übersteht den Neustart.
Befund 3: Zeitleisten-Daten aus EINEM Durchlauf (Versionen-Index),
          nur die Unterordner der Baustein-Wurzeln.
Befund 4: sync_now() meldet ehrlich zurück, ob ein Abgleich läuft.
Befund 5: Markierungsdatei „running" + absturz.log.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import EngineState, SyncEngine
from crosswalk.state import OP_DELETE, OP_UPSERT, StateDB
from crosswalk.versioning import VersionStore

log = logging.getLogger("test-2.1.3")


def _warte_bis_fertig(engine: SyncEngine, timeout: float = 60) -> None:
    ende = time.time() + timeout
    while time.time() < ende:
        s = engine.snapshot()
        if s["state"] == EngineState.IDLE and s["pending"] == 0:
            return
        time.sleep(0.1)
    raise AssertionError(f"Engine nicht fertig: {engine.snapshot()}")


@pytest.fixture()
def gesichert(tmp_path):
    """Wie die Abnahme: Erstlauf komplett, Engine beendet, gemeinsame
    Zustandsdatenbank – ``neustart()`` liefert jeweils eine frische
    Engine (= Programmneustart)."""
    src = tmp_path / "quelle"
    dst = tmp_path / "ziel"
    src.mkdir()
    dst.mkdir()
    for ordner in ("Dokumente", "Bilder", "Notizen"):
        (src / ordner).mkdir()
        for i in range(4):
            (src / ordner / f"datei{i}.txt").write_text(
                f"{ordner}-{i}", encoding="utf-8"
            )
    db_pfad = tmp_path / "state.db"
    engines: list[SyncEngine] = []

    def neustart(**extra) -> SyncEngine:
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
                "delete_mode": "trash",
            }
        )
        cfg.update(extra)
        engine = SyncEngine(cfg, StateDB(db_pfad), log)
        engines.append(engine)
        return engine

    erst = neustart()
    erst.start()
    _warte_bis_fertig(erst)
    erst.stop()
    erst.state_db.close()

    yield src, dst, neustart
    for engine in engines:
        try:
            engine.stop()
        except Exception:  # noqa: BLE001
            pass


def _auftraege(engine: SyncEngine) -> tuple[list[str], list[str]]:
    items = engine.state_db.peek_batch(1000)
    upserts = [i.rel_path for i in items if i.op == OP_UPSERT]
    deletes = [i.rel_path for i in items if i.op == OP_DELETE]
    return upserts, deletes


# ===================================================== Befund 1b
def test_regulaerer_abgleich_braucht_das_ziel_nicht(gesichert):
    """Härtester Beweis für den lokalen Vergleich: Selbst wenn der
    komplette Sicherungsordner WEG ist, darf der regelmäßige Abgleich
    bei unverändertem Bestand nichts einreihen (und nicht abstürzen)."""
    import shutil

    src, dst, neustart = gesichert
    engine = neustart()
    shutil.rmtree(dst)  # Netzlaufwerk „abgezogen"
    assert engine.run_full_scan() is True
    upserts, deletes = _auftraege(engine)
    assert upserts == [] and deletes == []


def test_geaenderte_datei_wird_lokal_erkannt(gesichert):
    """Eintrag mit Größe/Zeit + geänderte Quelle → eingereiht – ohne
    dass der Test dem Ziel auch nur eine Datei anfasst."""
    src, dst, neustart = gesichert
    engine = neustart()
    ziel_datei = dst / "Dokumente" / "datei0.txt"
    ziel_inhalt_vorher = ziel_datei.read_text(encoding="utf-8")
    quelldatei = src / "Dokumente" / "datei0.txt"
    quelldatei.write_text("komplett neuer inhalt", encoding="utf-8")
    assert engine.run_full_scan() is True
    upserts, _deletes = _auftraege(engine)
    assert upserts == ["Dokumente/datei0.txt"]
    # Das Ziel wurde vom Abgleich nicht angefasst (rein lokaler Vergleich).
    assert ziel_datei.read_text(encoding="utf-8") == ziel_inhalt_vorher


def test_nur_geaenderte_zeit_wird_erkannt(gesichert):
    """Gleiche Größe, mtime jenseits der 2-s-Toleranz → eingereiht."""
    src, _dst, neustart = gesichert
    engine = neustart()
    quelldatei = src / "Notizen" / "datei1.txt"
    quelldatei.touch()
    alt = time.time() - 3600
    import os

    os.utime(quelldatei, (alt, alt))
    assert engine.run_full_scan() is True
    upserts, _deletes = _auftraege(engine)
    assert upserts == ["Notizen/datei1.txt"]


def test_alt_eintrag_ohne_groesse_zeit_wird_beim_tiefenabgleich_ergaenzt(
    gesichert,
):
    """Migration: Alt-Eintrag (NULL) → regelmäßiger Abgleich prüft „wie
    heute" gegen das Ziel; der Tiefenabgleich ergänzt Größe/Zeit."""
    src, _dst, neustart = gesichert
    engine = neustart()
    rel = "Dokumente/datei2.txt"
    # Alt-Eintrag simulieren: ohne Größe/Zeit umschreiben.
    engine.state_db._conn.execute(
        "UPDATE transferred SET src_size = NULL, src_mtime = NULL "
        "WHERE rel_path = ?",
        (rel,),
    )
    engine.state_db._conn.commit()
    # Regelmäßiger Abgleich: „wie heute" gegen das Ziel → nichts neu.
    assert engine.run_full_scan() is True
    assert _auftraege(engine) == ([], [])
    # Tiefenabgleich: ergänzt die Werte.
    assert engine._full_scan(deep=True) is True
    groesse, mtime = engine.state_db.transferred_map()[rel]
    assert groesse is not None and mtime is not None
    st = (src / rel).stat()
    assert groesse == st.st_size
    assert abs(mtime - st.st_mtime) < 0.01


def test_datei_ohne_eintrag_wird_eingereiht_aber_nicht_still_adoptiert(
    gesichert,
):
    """Eine Zieldatei, die diese Installation NIE übertragen hat,
    bekommt keinen Eintrag – sie wird zwar eingereiht, aber beim
    Überspringen (schon gleich) nicht still übernommen."""
    src, dst, neustart = gesichert
    engine = neustart()
    rel = "Dokumente/fremd.txt"
    inhalt = "fremd, aber identisch"
    (src / rel).write_text(inhalt, encoding="utf-8")
    (dst / rel).write_text(inhalt, encoding="utf-8")
    assert engine.run_full_scan() is True
    upserts, _ = _auftraege(engine)
    assert upserts == [rel]
    engine._flush_queue()
    assert not engine.state_db.was_transferred(rel)


def test_loescherkennung_gegen_uebertragungsliste(gesichert):
    """Gelöschte Quelldatei → Löschauftrag aus der Übertragungsliste,
    ohne Ziel-Durchlauf; fremde Zieldateien bleiben unangetastet."""
    src, dst, neustart = gesichert
    engine = neustart()
    (dst / "Dokumente" / "fremd.txt").write_text("fremd", encoding="utf-8")
    (src / "Bilder" / "datei0.txt").unlink()
    assert engine.run_full_scan() is True
    _upserts, deletes = _auftraege(engine)
    assert deletes == ["Bilder/datei0.txt"]


def test_ausgeschlossenes_bleibt_auch_bei_loescherkennung_verschont(
    gesichert,
):
    """Abschnitt 7: Was ausgeschlossen ist, ist keine Löschung – auch
    nicht über die Übertragungsliste."""
    src, _dst, neustart = gesichert
    engine = neustart(excluded_toplevel=["Notizen"])
    engine.reload_config()
    for datei in (src / "Notizen").iterdir():
        datei.unlink()
    assert engine.run_full_scan() is True
    _upserts, deletes = _auftraege(engine)
    assert not any(d.startswith("Notizen/") for d in deletes)


# ===================================================== Befund 1a
def test_warteschlange_wird_mitten_im_abgleich_abgearbeitet(gesichert):
    """Befund 1a: Ein während des Abgleichs eingereihtes Paket wartet
    NICHT auf dessen Ende – die Verzeichnis-Spülpunkte übertragen es."""
    src, dst, neustart = gesichert
    engine = neustart()
    rel = "Notizen/dringend.txt"
    (src / rel).write_text("dringend", encoding="utf-8")
    engine.state_db.enqueue(rel, OP_UPSERT)
    # Nur der Abgleich, kein separater Übertragungslauf danach:
    assert engine.run_full_scan() is True
    assert (dst / rel).is_file(), (
        "Die Warteschlange wurde während des Abgleichs nicht "
        "abgearbeitet (Spülpunkte fehlen)."
    )
    assert (dst / rel).read_text(encoding="utf-8") == "dringend"


# ===================================================== Befund 2
def test_start_zeigt_sofort_pruefen_statt_gestoppt(gesichert):
    src, _dst, neustart = gesichert
    engine = neustart()
    engine.start()
    try:
        assert engine.snapshot()["state"] == EngineState.CHECKING
    finally:
        engine.stop()


def test_erster_start_zeigt_indizierung(tmp_path):
    src = tmp_path / "quelle"
    dst = tmp_path / "ziel"
    src.mkdir()
    dst.mkdir()
    (src / "a.txt").write_text("a", encoding="utf-8")
    cfg = Config(path=tmp_path / "cfg.json")
    cfg.update(
        {
            "source": str(src),
            "target": str(dst),
            "settle_seconds": 0.2,
            "poll_seconds": 0.2,
            "expected_mount": "",
        }
    )
    engine = SyncEngine(cfg, StateDB(tmp_path / "s.db"), log)
    engine.start()
    try:
        assert engine.snapshot()["state"] == EngineState.INDEXING
    finally:
        engine.stop()


def test_letzte_uebertragung_uebersteht_neustart(gesichert):
    _src, _dst, neustart = gesichert
    engine = neustart()
    assert engine.snapshot()["last_sync"], (
        "Letzte Übertragung ging beim Neustart verloren."
    )
    # Und sie bleibt auch nach weiteren Übertragungen aktuell.
    engine.start()
    _warte_bis_fertig(engine)
    engine.stop()
    assert engine.snapshot()["last_sync"]


def test_ohne_uebertragung_bleibt_anzeige_ehrlich_leer(tmp_path):
    cfg = Config(path=tmp_path / "cfg.json")
    engine = SyncEngine(cfg, StateDB(tmp_path / "s.db"), log)
    assert engine.snapshot()["last_sync"] == ""


# ===================================================== Befund 4
def test_sync_now_meldet_laufenden_abgleich(gesichert):
    _src, _dst, neustart = gesichert
    engine = neustart()
    engine._scan_laeuft = True
    assert engine.sync_now() is False
    engine._scan_laeuft = False
    assert engine.sync_now() is True
    assert engine._next_full_scan == 0.0


# ===================================================== Befund 5
def test_markierung_und_absturzprotokoll(gesichert, tmp_path, monkeypatch):
    from crosswalk import engine as engine_modul

    datadir = tmp_path / "data"
    monkeypatch.setattr(engine_modul, "DATA_DIR", datadir)
    _src, _dst, neustart = gesichert
    engine = neustart()
    engine.start()
    try:
        assert (datadir / "running").is_file()
        assert (datadir / "absturz.log").is_file()
    finally:
        engine.stop()
    assert not (datadir / "running").exists()


def test_liegengebliebene_markierung_wird_gemeldet(
    gesichert, tmp_path, monkeypatch, caplog
):
    from crosswalk import engine as engine_modul

    datadir = tmp_path / "data"
    datadir.mkdir()
    markierung = datadir / "running"
    markierung.write_text("2026-11-19 10:00:00\n", encoding="utf-8")
    monkeypatch.setattr(engine_modul, "DATA_DIR", datadir)
    _src, _dst, neustart = gesichert
    engine = neustart()
    with caplog.at_level(logging.WARNING, logger="test-2.1.3"):
        engine.start()
    try:
        assert any(
            "nicht ordnungsgemäß beendet" in r.getMessage()
            for r in caplog.records
        )
    finally:
        engine.stop()


# ===================================================== Befund 3
def _schreibe_stand(vdir: Path, name: str, stempel: str) -> None:
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / f"{name}.v{stempel}").write_text(stempel, encoding="utf-8")


def test_versionen_index_liest_nur_baustein_unterordner(tmp_path):
    """20.000 fremde Stände dürfen den Baustein-Index nicht bremsen –
    und tauchen auch nicht darin auf."""
    ziel = tmp_path / "ziel"
    profil = ".thunderbird/abc.default-release"
    (ziel / profil).mkdir(parents=True)
    (ziel / ".thunderbird" / "profiles.ini").write_text(
        "[Profile0]\nPath=abc.default-release\n"
    )
    stempel = (datetime.now() - timedelta(days=2)).strftime("%Y%m%d-%H%M%S")
    _schreibe_stand(
        ziel / ".crosswalk" / "versionen" / profil, "prefs.js", stempel
    )
    fremd = ziel / ".crosswalk" / "versionen" / "Dokumente"
    fremd.mkdir(parents=True)
    for i in range(2000):
        (fremd / f"brief{i}.odt.v20261110-120000").write_text("x")

    cfg = Config(path=tmp_path / "cfg.json")
    cfg.update(
        {
            "source": str(tmp_path / "quelle"),
            "target": str(ziel),
            "presets_enabled": ["thunderbird"],
        }
    )
    engine = SyncEngine(cfg, StateDB(tmp_path / "s.db"), log)
    store = VersionStore(ziel)
    index = engine._versionen_index(store, ["thunderbird"])
    assert index, "Baustein-Stände fehlen im Index"
    assert all(rel.startswith(".thunderbird/") for rel in index), (
        "Der Index enthält fremde Stände – der Durchlauf war nicht auf "
        "die Baustein-Unterordner beschränkt."
    )
    # Mit und ohne vorberechneten Index muss dasselbe herauskommen.
    staende_mit = engine.preset_versions("thunderbird", index=index)
    staende_ohne = engine.preset_versions("thunderbird")
    assert staende_mit == staende_ohne
    plan_mit, _ = engine.preset_backup_state(
        "thunderbird", staende_ohne[0][0], index=index
    )
    plan_ohne, _ = engine.preset_backup_state(
        "thunderbird", staende_ohne[0][0]
    )
    assert plan_mit == plan_ohne


def test_list_versions_liest_nur_den_unterordner(tmp_path):
    ziel = tmp_path / "ziel"
    store = VersionStore(ziel)
    stempel = "20261110-120000"
    _schreibe_stand(
        ziel / ".crosswalk" / "versionen" / "Dokumente",
        "brief.odt",
        stempel,
    )
    _schreibe_stand(
        ziel / ".crosswalk" / "versionen" / "Bilder",
        "foto.jpg",
        stempel,
    )
    treffer = store.list_versions("Dokumente/brief.odt")
    assert [v.rel_path for v in treffer] == ["Dokumente/brief.odt"]
    # Ungrenzt weiterhin alles.
    assert len(store.list_versions()) == 2
    # Nichts passendes → leer, kein Fehler.
    assert store.list_versions("Dokumente/andere.odt") == []
