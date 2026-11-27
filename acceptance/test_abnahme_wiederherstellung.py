"""Abnahmetests Crosswalk – Wiederherstellung (Basis 0.2.2, entstanden als Auftrag 2.1.2) – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (siehe
Arbeitsauftrag „Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler
einen Test für falsch, begründet er das im Abnahmeprotokoll.

Die Tests beschreiben Anwender-Szenarien und nutzen nur öffentliche
Methoden der Engine:
  SyncEngine(config, state_db, logger)
  .restore_full(ordner, baustein_ids)          -> dict
  .restore_preset(preset_id, stamp | None)     -> (anzahl, probleme)
  .preset_versions(preset_id)                  -> [(stempel, zeitpunkt, anzahl)]
  .preset_backup_state(preset_id, stamp)       -> ([(rel, datei)], probleme)
  .last_restore_aufbewahrt                     -> list[Path]   (seit 0.2.2)
  .run_maintenance()                           -> None         (seit 0.2.2)
  .run_full_scan()                             -> bool         (seit 0.2.2)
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

LOG = logging.getLogger("abnahme")
PROFIL_ALT = "alt.default-release"
PROFIL_NEU = "neu.default-release"


# ----------------------------------------------------------------- Hilfen
@pytest.fixture()
def umgebung(tmp_path, monkeypatch):
    """Persönlicher Ordner + Sicherungsordner, Engine-Fabrik."""
    home = tmp_path / "home"
    ziel = tmp_path / "ziel"
    home.mkdir()
    ziel.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home-fuer-programmdaten"))
    engines: list[SyncEngine] = []

    def engine(**extra) -> SyncEngine:
        cfg = Config(path=tmp_path / f"cfg_{time.time_ns()}.json")
        cfg.update({
            "source": str(home),
            "target": str(ziel),
            "selection_mode": "home_smart",
            "excluded_toplevel": ["snap"],
            "presets_enabled": ["thunderbird", "brave"],
            "expected_mount": "",
            "settle_seconds": 0.2,
            "poll_seconds": 0.2,
            "full_scan_minutes": 0,
            "version_days": 14,
            "trash_days": 30,
            "baustein_tage": 14,
            "delete_mode": "trash",
        })
        cfg.update(extra)
        e = SyncEngine(cfg, StateDB(tmp_path / f"s_{time.time_ns()}.db"), LOG)
        engines.append(e)
        return e

    yield home, ziel, engine
    for e in engines:
        try:
            e.stop()
        except Exception:
            pass


def _schreibe(pfad: Path, inhalt: str) -> Path:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(inhalt, encoding="utf-8")
    return pfad


def _thunderbird_sicherung(ziel: Path) -> None:
    """Sicherung eines Thunderbird-Profils vom ALTEN Rechner."""
    tb = ziel / ".thunderbird"
    _schreibe(tb / "profiles.ini",
              f"[Profile0]\nName=default\nPath={PROFIL_ALT}\nDefault=1\n")
    _schreibe(tb / "installs.ini", f"[ABC]\nDefault={PROFIL_ALT}\n")
    _schreibe(tb / PROFIL_ALT / "prefs.js", "// alte Konten: 9 Stück\n")
    _schreibe(tb / PROFIL_ALT / "logins.json", '{"logins": "alt"}')
    _schreibe(tb / PROFIL_ALT / "key4.db", "schluessel-alt")
    _schreibe(tb / PROFIL_ALT / "ImapMail" / "imap.example.org"
              / "msgFilterRules.dat", "filter-alt")


def _thunderbird_einmal_gestartet(home: Path) -> None:
    """Neuer Rechner: Thunderbird installiert und EINMAL kurz geöffnet."""
    tb = home / ".thunderbird"
    _schreibe(tb / "profiles.ini",
              f"[Profile0]\nName=default\nPath={PROFIL_NEU}\nDefault=1\n")
    _schreibe(tb / "installs.ini", f"[ABC]\nDefault={PROFIL_NEU}\n")
    _schreibe(tb / PROFIL_NEU / "prefs.js", "// leeres neues Profil\n")


def _aktives_profil(home: Path) -> str:
    text = (home / ".thunderbird" / "profiles.ini").read_text(encoding="utf-8")
    for zeile in text.splitlines():
        if zeile.startswith("Path="):
            return zeile.split("=", 1)[1].strip()
    raise AssertionError("profiles.ini ohne Path=")


def _keine_konfliktkopien(wurzel: Path) -> list[str]:
    return [str(p) for p in wurzel.rglob("*") if "(wiederhergestellt" in p.name]


# ===================================================== Befund 1 (HOCH)
def test_assistent_stellt_thunderbird_her_obwohl_es_schon_einmal_lief(umgebung):
    """Neuer Rechner, Thunderbird einmal gestartet, dann „Daten
    zurückholen“: Thunderbird muss danach das GESICHERTE Profil nutzen."""
    home, ziel, engine = umgebung
    _thunderbird_sicherung(ziel)
    _thunderbird_einmal_gestartet(home)

    e = engine()
    e.restore_full([], ["thunderbird"])

    assert _aktives_profil(home) == PROFIL_ALT, (
        "Thunderbird startet weiter mit dem leeren neuen Profil – "
        "die Sicherung wird nicht benutzt.")
    assert (home / ".thunderbird" / PROFIL_ALT / "prefs.js").read_text(
        encoding="utf-8") == "// alte Konten: 9 Stück\n"
    assert (home / ".thunderbird" / PROFIL_ALT / "ImapMail" / "imap.example.org"
            / "msgFilterRules.dat").is_file()
    assert _keine_konfliktkopien(home / ".thunderbird") == [], (
        "Innerhalb eines Programmprofils darf es keine "
        "„(wiederhergestellt)“-Kopien geben – der Baustein kommt als Ganzes.")


def test_vorheriger_programmordner_wird_aufbewahrt_nicht_geloescht(umgebung):
    home, ziel, engine = umgebung
    _thunderbird_sicherung(ziel)
    _thunderbird_einmal_gestartet(home)

    e = engine()
    e.restore_full([], ["thunderbird"])

    aufbewahrt = list(getattr(e, "last_restore_aufbewahrt", []) or [])
    assert aufbewahrt, "Der vorherige Programmordner muss aufbewahrt und gemeldet werden."
    gefunden = [Path(p) for p in aufbewahrt
                if (Path(p) / PROFIL_NEU / "prefs.js").is_file()]
    assert gefunden, ("Das vorherige (neue) Profil muss vollständig "
                      "unter einem gemeldeten Pfad aufbewahrt sein.")
    # Aufbewahrung darf nicht selbst wieder als Programmprofil wirken
    # oder gesichert werden: nicht unter ~/.thunderbird.
    for p in gefunden:
        assert home / ".thunderbird" not in p.parents and p != home / ".thunderbird"


def test_zeitleiste_und_assistent_verhalten_sich_gleich(umgebung):
    """Auch „Letzte Sicherung“ über die Zeitleiste ersetzt den Baustein
    als Ganzes – keine Reste des lokalen Profils im aktiven Ordner."""
    home, ziel, engine = umgebung
    _thunderbird_sicherung(ziel)
    _thunderbird_einmal_gestartet(home)

    e = engine()
    e.restore_preset("thunderbird", None)

    assert _aktives_profil(home) == PROFIL_ALT
    assert not (home / ".thunderbird" / PROFIL_NEU).exists(), (
        "Das neue leere Profil gehört in die Aufbewahrung, nicht neben "
        "das wiederhergestellte.")
    assert getattr(e, "last_restore_aufbewahrt", None), "Aufbewahrung melden."


def test_dokumente_behalten_die_konfliktregel(umgebung):
    """Für normale Ordner bleibt es bei: vorhandene Datei bleibt,
    gesicherte kommt als „Name (wiederhergestellt).ext“ daneben."""
    home, ziel, engine = umgebung
    _schreibe(ziel / "Dokumente" / "brief.odt", "gesichert")
    _schreibe(home / "Dokumente" / "brief.odt", "lokal neuer")

    e = engine()
    e.restore_full(["Dokumente"], [])

    assert (home / "Dokumente" / "brief.odt").read_text(encoding="utf-8") == "lokal neuer"
    assert (home / "Dokumente" / "brief (wiederhergestellt).odt").read_text(
        encoding="utf-8") == "gesichert"


# ===================================================== Befund 2 (MITTEL)
def _stempel_am(tage_zurueck: int, stunde: int) -> str:
    """Fester Uhrzeitpunkt an einem Kalendertag – unabhängig davon, wann
    der Test läuft (keine Tagesgrenzen-Effekte)."""
    tag = (datetime.now() - timedelta(days=tage_zurueck)).replace(
        hour=stunde, minute=0, second=0, microsecond=0)
    return tag.strftime("%Y%m%d-%H%M%S")


def _version(ziel: Path, rel: str, stempel: str) -> None:
    ordner = ziel / ".crosswalk" / "versionen" / Path(rel).parent
    ordner.mkdir(parents=True, exist_ok=True)
    (ordner / f"{Path(rel).name}.v{stempel}").write_text(
        f"{Path(rel).name}@{stempel}", encoding="utf-8")


def _rekonstruktion(e: SyncEngine, stempel: str) -> dict[str, str]:
    plan, _probleme = e.preset_backup_state("thunderbird", stempel)
    return {rel: Path(datei).read_text(encoding="utf-8") for rel, datei in plan}


def test_jeder_angebotene_stand_ist_nach_dem_ausduennen_exakt(umgebung):
    """Nach dem Ausdünnen muss JEDER Stand, den die Zeitleiste noch
    anbietet, exakt denselben Inhalt liefern wie vor dem Ausdünnen.
    Keine Mischstände aus verschiedenen Zeitpunkten."""
    home, ziel, engine = umgebung
    p = f".thunderbird/{PROFIL_ALT}"
    (home / ".thunderbird" / PROFIL_ALT).mkdir(parents=True)
    _schreibe(ziel / ".thunderbird" / "profiles.ini", f"[Profile0]\nPath={PROFIL_ALT}\n")
    for name in ("prefs.js", "logins.json", "key4.db"):
        _schreibe(ziel / p / name, f"{name}@aktuell")

    # prefs.js ändert sich dreimal täglich, die Passwort-Gruppe nur mittags
    # an geraden Tagen – Dateien ändern sich also zu UNTERSCHIEDLICHEN Zeiten.
    for tag in range(2, 13):
        for stunde in (6, 12, 18):
            _version(ziel, f"{p}/prefs.js", _stempel_am(tag, stunde))
        if tag % 2 == 0:
            s = _stempel_am(tag, 12)
            _version(ziel, f"{p}/logins.json", s)
            _version(ziel, f"{p}/key4.db", s)
    # Jenseits der Aufbewahrung (14 Tage):
    for stunde in (6, 18):
        _version(ziel, f"{p}/prefs.js", _stempel_am(20, stunde))

    e = engine()
    vorher = {s: _rekonstruktion(e, s) for s, _z, _n in e.preset_versions("thunderbird")}
    assert vorher, "Testaufbau: es müssen Stände angeboten werden."

    e.run_maintenance()

    nachher = [s for s, _z, _n in e.preset_versions("thunderbird")]
    assert nachher, "Nach dem Ausdünnen müssen Stände übrig bleiben."
    for s in nachher:
        assert s in vorher, f"Stand {s} wurde neu erfunden."
        assert _rekonstruktion(e, s) == vorher[s], (
            f"Stand vom {s} liefert nach dem Ausdünnen einen anderen "
            "Inhalt als vorher (Mischstand).")

    # Höchstens ein Stand pro Kalendertag (älter als 24 h) …
    tage: dict[str, int] = {}
    for s in nachher:
        tage[s[:8]] = tage.get(s[:8], 0) + 1
    assert all(n == 1 for n in tage.values()), f"Mehr als ein Stand pro Tag: {tage}"
    # … mindestens einer für jeden Tag innerhalb der Aufbewahrung …
    for tag in range(2, 13):
        assert _stempel_am(tag, 0)[:8] in tage, f"Tag -{tag} hat keinen Stand mehr."
    # … und nichts jenseits der Aufbewahrung.
    assert _stempel_am(20, 0)[:8] not in tage


# ===================================================== Befund 4 (NIEDRIG)
def test_geloeschte_wiederhergestellte_datei_wird_spaeter_mitgeloescht(umgebung):
    """Nach „Daten zurückholen“ gehört die Datei zur Sicherung dieses
    Rechners: Löscht der Nutzer sie später, wandert sie am Ziel in den
    Papierkorb (Typ 2)."""
    home, ziel, engine = umgebung
    _schreibe(ziel / "Dokumente" / "alt.txt", "gesichert")

    e = engine()
    e.restore_full(["Dokumente"], [])
    (home / "Dokumente" / "alt.txt").unlink()
    assert e.run_full_scan() is True

    auftraege = e.state_db.peek_batch(1000)
    assert any(a.op == "delete" and a.rel_path == "Dokumente/alt.txt"
               for a in auftraege), (
        "Die Löschung einer zurückgeholten Datei wird nie übertragen.")


# ============================================ Regression K1 (2.1.1)
def test_neuer_rechner_loescht_keine_vorhandene_sicherung(umgebung):
    home, ziel, engine = umgebung
    for i in range(200):
        _schreibe(ziel / "Dokumente" / f"alt{i}.txt", "alt")
    _schreibe(home / "Dokumente" / "neu.txt", "neu")

    e = engine()
    assert e.run_full_scan() is True
    auftraege = e.state_db.peek_batch(1000)
    assert not [a for a in auftraege if a.op == "delete"]
