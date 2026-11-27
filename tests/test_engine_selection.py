"""Integrations-Tests: Engine + Auswahlmodell (Arbeitsauftrag 2.1.0).

Deckt ab:
- Abschnitt 3:  Selektive Beobachtung (.cache erzeugt KEINE Ereignisse)
- Abschnitt 4.3: Gruppen werden mit identischem Stempel versioniert
- Abschnitt 5:  Hinweis bei großem neuem Ordner (genau einmal)
- Abschnitt 7:  Abgewählte Zieldaten sind keine Löschungen + Aufräumen
"""
from __future__ import annotations

import logging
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
                # 0.2.2 (Befund 7c): Diese Tests prüfen Gruppen- und
                # Auswahl-Mechanik, nicht die Baustein-Drossel – darum
                # ohne Mindestabstand, damit jeder Lauf sofort überträgt.
                "preset_min_interval_seconds": 0,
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
        time.sleep(0.1)
    return False


def tb_profil(src: Path) -> Path:
    profil = src / ".thunderbird" / "abc.default-release"
    profil.mkdir(parents=True, exist_ok=True)
    return profil


def versionen(dst: Path, rel_dir: str) -> list[Path]:
    ordner = dst / ".crosswalk" / "versionen" / rel_dir
    return sorted(ordner.iterdir()) if ordner.is_dir() else []


# -------------------------------------------- Abschnitt 3: Beobachtung
def test_cache_erzeugt_keine_ereignisse(setup):
    """Änderungen in .cache/ lösen keinen Queue-Eintrag aus (Abschnitt 3)."""
    src, dst, make = setup
    (src / ".cache").mkdir()
    (src / "Dokumente").mkdir()
    engine = make()
    engine.start()
    assert wait_for(lambda: engine._observer is not None)
    assert wait_for(lambda: engine.state_db.pending_count() == 0)
    # Viel Lärm im Cache – darf die Queue nicht berühren.
    for i in range(5):
        (src / ".cache" / f"rauschen{i}.bin").write_text("x" * 100, encoding="utf-8")
    (src / ".cache" / "rauschen0.bin").write_text("y" * 100, encoding="utf-8")
    time.sleep(1.5)  # settle 0.2 s + Puffer
    assert engine.state_db.pending_count() == 0
    assert not (dst / ".cache").exists()


def test_beobachtungspunkte_nur_auswahl(setup):
    """Protokoll der Beobachtungspunkte: Wurzel flach + Auswahl rekursiv."""
    src, dst, make = setup
    (src / "Dokumente").mkdir()
    (src / "Bilder").mkdir()
    (src / ".cache").mkdir()
    (src / ".config").mkdir()
    engine = make()
    engine._build_selection()
    wunsch = engine._desired_watch_keys(src)
    # Wurzel (flach) + zwei sichtbare Ordner – .cache/.config nicht dabei
    assert "" in wunsch and wunsch[""][0] is False
    assert wunsch["Dokumente"][0] is True
    assert wunsch["Bilder"][0] is True
    assert ".cache" not in wunsch
    assert ".config" not in wunsch


def test_verstecktes_in_sichtbarem_ordner_kommt_mit(setup):
    """.obsidian/ innerhalb von Dokumente wird gesichert (Abschnitt 2.2)."""
    src, dst, make = setup
    obs = src / "Dokumente" / "notizen" / ".obsidian"
    obs.mkdir(parents=True)
    (obs / "config.json").write_text("{}", encoding="utf-8")
    engine = make()
    engine.start()
    assert wait_for(
        lambda: (dst / "Dokumente" / "notizen" / ".obsidian" / "config.json").is_file()
    )


# -------------------------------------------- Abschnitt 4.3: Gruppen
def test_gruppe_bekommt_identischen_stempel(setup):
    """Ändert sich nur key4.db, werden key4.db UND logins.json mit
    identischem Stempel versioniert (Abschnitt 4.3)."""
    src, dst, make = setup
    profil = tb_profil(src)
    (profil / "logins.json").write_text('{"logins": []}', encoding="utf-8")
    (profil / "key4.db").write_text("schluessel-stand-1", encoding="utf-8")
    engine = make(presets_enabled=["thunderbird"])
    engine._full_scan()
    engine._flush_queue()
    assert (dst / ".thunderbird" / "abc.default-release" / "key4.db").is_file()
    assert versionen(dst, ".thunderbird/abc.default-release") == []

    time.sleep(1.1)  # sicher ein anderer Sekunden-Stempel
    (profil / "key4.db").write_text("schluessel-stand-2", encoding="utf-8")
    engine.state_db.enqueue(".thunderbird/abc.default-release/key4.db", "upsert")
    engine._flush_queue()

    rel_dir = ".thunderbird/abc.default-release"
    vorhanden = versionen(dst, rel_dir)
    key4_v = [v for v in vorhanden if v.name.startswith("key4.db.v")]
    logins_v = [v for v in vorhanden if v.name.startswith("logins.json.v")]
    assert len(key4_v) == 1, f"key4-Versionen: {vorhanden}"
    assert len(logins_v) == 1, f"logins-Versionen: {vorhanden}"
    stempel_key4 = key4_v[0].name.rsplit(".v", 1)[1]
    stempel_logins = logins_v[0].name.rsplit(".v", 1)[1]
    assert stempel_key4 == stempel_logins
    # Der neue Stand liegt regulär am Ziel.
    assert (
        dst / rel_dir / "key4.db"
    ).read_text(encoding="utf-8") == "schluessel-stand-2"


def test_gruppe_ueber_ereignis_pfad(setup):
    """Ereignis-Pfad (watchdog → notify_changed): ALLE Gruppenmitglieder
    landen in der Queue – trotzdem muss EIN gemeinsamer Stand entstehen
    (Regression: Abnahme 2.1.0 fand key4.db ohne logins.json)."""
    src, dst, make = setup
    profil = tb_profil(src)
    (profil / "logins.json").write_text('{"logins": []}', encoding="utf-8")
    (profil / "key4.db").write_text("schluessel-stand-1", encoding="utf-8")
    engine = make(presets_enabled=["thunderbird"])
    engine._full_scan()
    engine._flush_queue()
    assert versionen(dst, ".thunderbird/abc.default-release") == []

    time.sleep(1.1)  # sicher ein anderer Sekunden-Stempel
    (profil / "key4.db").write_text("schluessel-stand-2", encoding="utf-8")
    engine.notify_changed(str(profil / "key4.db"))
    # Der Settler würde nach der Ruhephase einreihen – hier sofort:
    with engine._lock:
        faellig = list(engine._settle_due)
        engine._settle_due.clear()
    engine.state_db.enqueue_many([(rel, "upsert") for rel in faellig])
    # Beide Mitglieder stehen in der Queue (Ereignis-Pfad!)
    assert engine.state_db.has_pending(
        ".thunderbird/abc.default-release/key4.db")
    assert engine.state_db.has_pending(
        ".thunderbird/abc.default-release/logins.json")
    engine._flush_queue()

    rel_dir = ".thunderbird/abc.default-release"
    vorhanden = versionen(dst, rel_dir)
    key4_v = [v for v in vorhanden if v.name.startswith("key4.db.v")]
    logins_v = [v for v in vorhanden if v.name.startswith("logins.json.v")]
    assert len(key4_v) == 1, f"key4-Versionen: {vorhanden}"
    assert len(logins_v) == 1, f"logins-Versionen: {vorhanden}"
    stempel_key4 = key4_v[0].name.rsplit(".v", 1)[1]
    stempel_logins = logins_v[0].name.rsplit(".v", 1)[1]
    assert stempel_key4 == stempel_logins


def test_gruppe_vereinigung_alle_fuenf_dateien(setup):
    """H3: Änderung an key4.db → ALLE fünf Gruppendateien (Zugänge +
    OpenPGP) werden mit identischem Stempel versioniert."""
    src, dst, make = setup
    profil = tb_profil(src)
    namen = [
        "logins.json", "key4.db", "secring.gpg", "pubring.gpg",
        "encrypted-openpgp-passphrase.txt",
    ]
    for name in namen:
        (profil / name).write_text(f"{name}-stand-1", encoding="utf-8")
    engine = make(presets_enabled=["thunderbird"])
    engine._full_scan()
    engine._flush_queue()
    assert versionen(dst, ".thunderbird/abc.default-release") == []

    time.sleep(1.1)
    (profil / "key4.db").write_text("schluessel-stand-2", encoding="utf-8")
    engine.state_db.enqueue(".thunderbird/abc.default-release/key4.db", "upsert")
    engine._flush_queue()

    rel_dir = ".thunderbird/abc.default-release"
    vorhanden = versionen(dst, rel_dir)
    stempel = set()
    for name in namen:
        versioniert = [v for v in vorhanden if v.name.startswith(f"{name}.v")]
        assert len(versioniert) == 1, f"{name}: {vorhanden}"
        stempel.add(versioniert[0].name.rsplit(".v", 1)[1])
    assert len(stempel) == 1, f"unterschiedliche Stempel: {stempel}"


def test_gruppenstempel_in_baustein_staenden(setup):
    """preset_versions fasst die Gruppe zu EINEM Stand zusammen."""
    src, dst, make = setup
    profil = tb_profil(src)
    (profil / "logins.json").write_text("a", encoding="utf-8")
    (profil / "key4.db").write_text("b", encoding="utf-8")
    engine = make(presets_enabled=["thunderbird"])
    engine._full_scan()
    engine._flush_queue()
    time.sleep(1.1)
    (profil / "key4.db").write_text("b2", encoding="utf-8")
    engine.state_db.enqueue(".thunderbird/abc.default-release/key4.db", "upsert")
    engine._flush_queue()
    staende = engine.preset_versions("thunderbird")
    assert len(staende) == 1
    stempel, _zeitpunkt, anzahl = staende[0]
    assert anzahl == 2  # key4.db + logins.json im selben Stand


def test_baustein_wiederherstellen(setup):
    """restore_preset spielt alle Baustein-Dateien auf den Stand zurück."""
    src, dst, make = setup
    profil = tb_profil(src)
    (profil / "prefs.js").write_text("alt", encoding="utf-8")
    engine = make(presets_enabled=["thunderbird"])
    engine._full_scan()
    engine._flush_queue()
    time.sleep(1.1)
    (profil / "prefs.js").write_text("neu", encoding="utf-8")
    engine.state_db.enqueue(".thunderbird/abc.default-release/prefs.js", "upsert")
    engine._flush_queue()
    staende = engine.preset_versions("thunderbird")
    assert staende
    restauriert, probleme = engine.restore_preset("thunderbird", staende[0][0])
    assert probleme == []
    assert restauriert == 1
    assert (profil / "prefs.js").read_text(encoding="utf-8") == "alt"


# -------------------------------------------- Abschnitt 5: Neue Ordner
def test_neuer_ordner_hinweis_ueber_schwelle(setup, caplog):
    """2 MB Ordner bei 1 MB Schwelle → genau EIN Hinweis, Dateien kommen
    trotzdem an. 100 KB Ordner → kein Hinweis (Abschnitt 5)."""
    src, dst, make = setup
    engine = make(new_folder_notify_gb=1 / 1024**3 * 1024**2)  # 1 MB in GB
    engine.config.set("new_folder_notify_gb", 1 * 1024**2 / 1024**3)
    engine.start()
    assert wait_for(lambda: engine._known_initialized, timeout=15)
    assert wait_for(lambda: engine.state_db.pending_count() == 0)

    # Großer neuer Ordner (2 MB)
    gross = src / "Videos"
    gross.mkdir()
    (gross / "film.bin").write_bytes(b"\0" * (2 * 1024 * 1024))
    assert wait_for(lambda: (dst / "Videos" / "film.bin").is_file(), timeout=20)
    assert wait_for(
        lambda: engine.snapshot()["new_folder_notice"] is not None, timeout=15
    )
    hinweis = engine.snapshot()["new_folder_notice"]
    assert hinweis["name"] == "Videos"
    assert hinweis["size"] >= 2 * 1024 * 1024

    # „In Ordnung" – Hinweis weg, kein zweiter für denselben Ordner.
    engine.accept_new_folder()
    assert engine.snapshot()["new_folder_notice"] is None
    assert "Videos" in engine.config.get("known_toplevel", [])

    # Kleiner Ordner (100 KB) → kein Hinweis.
    klein = src / "Notizen"
    klein.mkdir()
    (klein / "n.bin").write_bytes(b"\0" * (100 * 1024))
    assert wait_for(lambda: (dst / "Notizen" / "n.bin").is_file(), timeout=20)
    time.sleep(2)
    assert engine.snapshot()["new_folder_notice"] is None


def test_neuer_ordner_nicht_sichern(setup):
    """„Nicht sichern": Ordner landet auf der Auswahlliste, Zieldaten
    bleiben stehen (Abschnitt 5)."""
    src, dst, make = setup
    engine = make(new_folder_notify_gb=0.000001)  # ~1 Byte → immer Hinweis
    engine.start()
    assert wait_for(lambda: engine._known_initialized, timeout=15)
    neu = src / "Rohdaten"
    neu.mkdir()
    (neu / "bild.cr2").write_bytes(b"\0" * 4096)
    assert wait_for(
        lambda: engine.snapshot()["new_folder_notice"] is not None, timeout=15
    )
    engine.exclude_new_folder()
    assert "Rohdaten" in engine.config.get("excluded_toplevel", [])
    assert "Rohdaten" not in engine.config.get("known_toplevel", [])
    assert engine.snapshot()["new_folder_notice"] is None
    assert engine._selection is not None
    assert not engine._selection.is_selected("Rohdaten/bild.cr2")


# -------------------------------------------- Abschnitt 7: Migration
def test_abgewaehlte_zieldaten_sind_keine_loeschungen(setup):
    """Altlasten am Ziel (.cache, .local) werden nach der Migration NICHT
    als Löschung erkannt – keine Aufträge, keine Notbremse (Abschnitt 7)."""
    src, dst, make = setup
    (src / "Dokumente").mkdir()
    (src / "Dokumente" / "brief.txt").write_text("x", encoding="utf-8")
    # Altlasten am Ziel aus der Zeit vor 2.1.0:
    (dst / ".cache" / "programm").mkdir(parents=True)
    (dst / ".cache" / "programm" / "alt.bin").write_text("alt", encoding="utf-8")
    (dst / ".local" / "share").mkdir(parents=True)
    (dst / ".local" / "share" / "daten.db").write_text("alt", encoding="utf-8")
    engine = make(delete_mode="trash", delete_guard_min=1, delete_guard_percent=1)
    engine._full_scan()
    engine._flush_queue()
    # Dokumente kamen an …
    assert (dst / "Dokumente" / "brief.txt").is_file()
    # … aber KEINE Löschaufträge für die Altlasten eingereiht/verarbeitet.
    assert (dst / ".cache" / "programm" / "alt.bin").is_file()
    assert (dst / ".local" / "share" / "daten.db").is_file()
    assert engine.state_db.pending_count() == 0
    assert not engine.snapshot()["delete_guard"]
    store = VersionStore(dst)
    assert store.list_trash() == []


def test_abwahl_eines_ordners_loescht_nichts(setup):
    """Wird ein sichtbarer Ordner abgewählt, bleibt sein bisheriger Stand
    am Ziel komplett erhalten (Abschnitt 7)."""
    src, dst, make = setup
    (src / "Dokumente").mkdir()
    (src / "Dokumente" / "brief.txt").write_text("x", encoding="utf-8")
    (src / "Bilder").mkdir()
    (src / "Bilder" / "foto.jpg").write_text("jpg", encoding="utf-8")
    engine = make(delete_mode="trash")
    engine._full_scan()
    engine._flush_queue()
    assert (dst / "Bilder" / "foto.jpg").is_file()
    # Abwählen + neu abgleichen
    engine.config.set("excluded_toplevel", ["Bilder"])
    engine.reload_config()
    engine._full_scan()
    engine._flush_queue()
    assert (dst / "Bilder" / "foto.jpg").is_file()  # unangetastet
    assert VersionStore(dst).list_trash() == []


def test_loeschung_IN_der_auswahl_funktioniert_weiter(setup):
    """Zum Vergleich: Eine echte Löschung innerhalb der Auswahl wandert
    weiterhin in den Papierkorb."""
    src, dst, make = setup
    (src / "Dokumente").mkdir()
    (src / "Dokumente" / "brief.txt").write_text("x", encoding="utf-8")
    engine = make(delete_mode="trash")
    engine._full_scan()
    engine._flush_queue()
    assert (dst / "Dokumente" / "brief.txt").is_file()
    (src / "Dokumente" / "brief.txt").unlink()
    engine._full_scan()
    engine._flush_queue()
    assert not (dst / "Dokumente" / "brief.txt").exists()
    papierkorb = VersionStore(dst).list_trash()
    assert len(papierkorb) == 1
    assert papierkorb[0].rel_path == "Dokumente/brief.txt"


def test_cleanup_raeumt_genau_die_altlasten_weg(setup):
    """Der Aufräum-Knopf verschiebt genau die nicht mehr ausgewählten
    Zieldaten in den Papierkorb (Abschnitt 7)."""
    src, dst, make = setup
    (src / "Dokumente").mkdir()
    (src / "Dokumente" / "brief.txt").write_text("x", encoding="utf-8")
    (dst / ".cache" / "programm").mkdir(parents=True)
    (dst / ".cache" / "programm" / "alt.bin").write_text("alt", encoding="utf-8")
    (dst / ".local" / "share").mkdir(parents=True)
    (dst / ".local" / "share" / "daten.db").write_text("alt", encoding="utf-8")
    engine = make(delete_mode="trash")
    engine._full_scan()
    engine._flush_queue()
    assert (dst / "Dokumente" / "brief.txt").is_file()

    anzahl, groesse = engine.unselected_target_overview()
    assert anzahl == 2
    assert groesse == 6  # „alt" + „alt"

    engine.request_cleanup_unselected()
    engine._run_cleanup_unselected()  # synchron statt über den Worker
    assert not (dst / ".cache").exists()
    assert not (dst / ".local").exists()
    assert (dst / "Dokumente" / "brief.txt").is_file()  # Auswahl bleibt
    papierkorb = VersionStore(dst).list_trash()
    assert len(papierkorb) == 2
    rels = {eintrag.rel_path.replace("\\", "/") for eintrag in papierkorb}
    assert rels == {".cache/programm/alt.bin", ".local/share/daten.db"}
    # Übersicht ist danach leer
    assert engine.unselected_target_overview() == (0, 0)
