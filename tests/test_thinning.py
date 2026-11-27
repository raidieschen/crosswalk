"""Tests zur Stichtag-Ausdünnung der Baustein-Stände (2.1.2, Befund 2+3).

Regeln (Arbeitsauftrag 2.1.2, Abschnitt 2):
- Alle Stempel der letzten 24 Stunden sind Stichtage und bleiben.
- Pro älterem Kalendertag innerhalb „baustein_tage" ist der ÄLTESTE
  Stempel des Tages der Stichtag (Stand vor der ersten Änderung des
  Tages = Zustand am Ende des Vortags).
- Pro Stichtag K und Datei F bleibt genau die Version, die „Stand vom
  K" liefert (älteste Version von F mit Stempel >= K); alle anderen
  sind entbehrlich.
- preset_versions() bietet nur Stichtage an; jeder angebotene Stand
  muss nach dem Ausdünnen exakt denselben Zustand liefern wie vorher.

Befund 3: Die Kalenderuhr wird injiziert (engine._jetzt bzw. Parameter
jetzt) – der Test hängt nicht mehr von der Tageszeit ab, zu der er
läuft.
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
from crosswalk.versioning import VersionStore

log = logging.getLogger("test")

PROFIL = ".thunderbird/abc.default-release"

# Feste Referenzzeit: 12:00 mittags – keiner der erzeugten Stempel
# liegt dadurch nahe an einer Tagesgrenze.
JETZT = datetime(2026, 6, 15, 12, 0, 0)


@pytest.fixture()
def setup(tmp_path):
    src = tmp_path / "quelle"
    dst = tmp_path / "ziel"
    (src / ".thunderbird").mkdir(parents=True)
    (src / ".thunderbird" / "abc.default-release").mkdir()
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
                "presets_enabled": ["thunderbird"],
            }
        )
        cfg.update(overrides)
        engine = SyncEngine(cfg, StateDB(tmp_path / f"s_{time.time_ns()}.db"), log)
        engine._jetzt = lambda: JETZT  # injizierte Kalenderuhr
        engines.append(engine)
        return engine

    yield src, dst, make
    for engine in engines:
        engine.stop()


def _stempel(**abstand) -> str:
    return (JETZT - timedelta(**abstand)).strftime("%Y%m%d-%H%M%S")


def _tag_stempel(tage_zurueck: int, stunde: int) -> str:
    """Stempel an einem bestimmten Kalendertag zu einer festen Uhrzeit
    – alle Stempel eines „Tages" liegen so wirklich im selben
    Kalendertag (Stichtage werden kalendertagsweise bestimmt)."""
    tag = JETZT.date() - timedelta(days=tage_zurueck)
    return datetime(tag.year, tag.month, tag.day, stunde, 0, 0).strftime(
        "%Y%m%d-%H%M%S"
    )


def _version(dst: Path, rel: str, stempel: str, inhalt: str = "") -> Path:
    ordner = dst / ".crosswalk" / "versionen" / Path(rel).parent
    ordner.mkdir(parents=True, exist_ok=True)
    datei = ordner / f"{Path(rel).name}.v{stempel}"
    datei.write_text(inhalt or f"stand {stempel}", encoding="utf-8")
    return datei


def _gruppenstand(dst: Path, stempel: str) -> list[Path]:
    """Ein gemeinsamer Stand der Passwort-Gruppe (beide Dateien)."""
    return [
        _version(dst, f"{PROFIL}/logins.json", stempel),
        _version(dst, f"{PROFIL}/key4.db", stempel),
    ]


def _staende_sichern(engine) -> dict[str, dict[str, str]]:
    """Alle angebotenen Stände → rekonstruierter Inhalt je Datei."""
    return {
        stempel: {
            rel: quelldatei.read_text(encoding="utf-8")
            for rel, quelldatei in engine.preset_backup_state(
                "thunderbird", stempel
            )[0]
        }
        for stempel, _zeit, _anzahl in engine.preset_versions("thunderbird")
    }


def test_ausduennung_ueber_20_tage(setup):
    """Abnahme M1 in der 2.1.2-Fassung: 20 Tage Stände → 24 h komplett,
    dann pro Kalendertag innerhalb von 14 Tagen genau der Stand, den
    der Stichtag (ältester Stempel des Tages) braucht; Rest weg."""
    src, dst, make = setup
    # Letzte 24 Stunden: drei Stände – alle bleiben.
    frisch = [_stempel(hours=h) for h in (1, 5, 23)]
    for stempel in frisch:
        _gruppenstand(dst, stempel)
    # Tage -2 bis -19: je drei Stände pro Tag (02, 08, 20 Uhr).
    tages_stempel: dict[int, list[str]] = {}
    for tag in range(2, 20):
        tages_stempel[tag] = [_tag_stempel(tag, h) for h in (2, 8, 20)]
        for stempel in tages_stempel[tag]:
            _gruppenstand(dst, stempel)

    engine = make()
    vorher = _staende_sichern(engine)

    entfernt = engine._thin_preset_versions(VersionStore(dst), jetzt=JETZT)
    assert entfernt > 0

    store = VersionStore(dst)
    verblieben_logins = {
        v.file.name.rsplit(".v", 1)[1]
        for v in store.list_versions(f"{PROFIL}/logins.json")
    }
    verblieben_key = {
        v.file.name.rsplit(".v", 1)[1]
        for v in store.list_versions(f"{PROFIL}/key4.db")
    }

    # 1. Alles innerhalb von 24 h bleibt (jeder Stempel ist Stichtag).
    for stempel in frisch:
        assert stempel in verblieben_logins

    # 2. Tage -2 bis -13: pro Tag bleibt genau die Version, die der
    #    Stichtag (ältester Stempel des Tages) rekonstruiert. Hier ist
    #    das der 02-Uhr-Stand = das Minimum des Tages. (Tag -14 wird
    #    von der Frist mitten durchschnitten: sein 02-Uhr-Stempel ist
    #    bereits älter als 14 Tage, der 20-Uhr-Stempel nicht – der
    #    Grenztag wird von Punkt 4 unten mit abgedeckt.)
    for tag in range(2, 14):
        uebrig = [s for s in tages_stempel[tag] if s in verblieben_logins]
        assert uebrig == [min(tages_stempel[tag])], (
            f"Tag -{tag}: erwartet genau der Stichtag-Stand "
            f"(ältester des Tages), übrig: {uebrig}"
        )

    # 3. Jenseits der 14 Tage: alles weg.
    for tag in range(15, 20):
        for stempel in tages_stempel[tag]:
            assert stempel not in verblieben_logins

    # 4. Jeder angebotene Stand liefert nach dem Ausdünnen exakt
    #    denselben Zustand wie vorher (Stichtag-Exaktheit).
    assert _staende_sichern(engine) == vorher


def test_gruppen_bleiben_bei_unterschiedlichen_stempeln_konsistent(setup):
    """Befund 2, Punkt 4: Gruppen bleiben automatisch konsistent.

    logins.json und key4.db haben UNTERSCHIEDLICHE Stempel-Sätze.
    Trotzdem muss jeder angebotene Stand nach dem Ausdünnen denselben
    Zustand liefern wie vorher – für beide Gruppendateien."""
    _src, dst, make = setup
    # logins.json: täglich 06/18 Uhr; key4.db: nur jeden zweiten Tag
    # mittags – asymmetrische Stempel.
    for tag in range(2, 13):
        for h in (6, 18):
            _version(dst, f"{PROFIL}/logins.json", _tag_stempel(tag, h))
        if tag % 2 == 0:
            _version(dst, f"{PROFIL}/key4.db", _tag_stempel(tag, 12))

    engine = make()
    vorher = _staende_sichern(engine)
    assert vorher, "keine Stände angeboten – Testaufbau falsch"

    engine._thin_preset_versions(VersionStore(dst), jetzt=JETZT)
    nachher = _staende_sichern(engine)

    # Dieselben Stichtage werden angeboten …
    assert set(nachher) == set(vorher)
    # … und liefern denselben Zustand, in dem logins.json und key4.db
    # jeweils zusammengehören (Stand, der so existiert hat).
    assert nachher == vorher
    for stempel, dateien in nachher.items():
        assert f"{PROFIL}/logins.json" in dateien
        assert f"{PROFIL}/key4.db" in dateien


def test_normale_dateien_bleiben_unberuehrt(setup):
    """Gewöhnliche Dateien (kein Baustein) dürfen von der Stichtage-
    Regel der Bausteine nichts merken – für sie gilt die Tages-Regel
    aus ``_thin_normale_staende`` (0.2.2, Nachtrag 1: version_days)."""
    _src, dst, make = setup
    uralt = _stempel(days=30)
    normale = _version(dst, "Dokumente/normal.txt", uralt)
    engine = make()
    engine._thin_preset_versions(VersionStore(dst), jetzt=JETZT)
    assert normale.is_file(), "Normale Datei wurde ausgedünnt – Fehler!"


def test_ausduennung_abschaltbar(setup):
    """baustein_tage = 0 schaltet die Ausdünnung komplett ab."""
    _src, dst, make = setup
    alt = _stempel(days=10)
    dateien = _gruppenstand(dst, alt)
    engine = make(baustein_tage=0)
    entfernt = engine._thin_preset_versions(VersionStore(dst), jetzt=JETZT)
    assert entfernt == 0
    for datei in dateien:
        assert datei.is_file()


def test_gruppenstempel_geht_nur_geschlossen(setup):
    """Jenseits der Frist verschwinden ALLE Mitgliedsdateien eines
    Gruppen-Stempels – kein halber Stand (M1, gilt weiter)."""
    _src, dst, make = setup
    alt = _stempel(days=20)  # jenseits der Frist → muss komplett weg
    dateien = _gruppenstand(dst, alt)
    engine = make()
    engine._thin_preset_versions(VersionStore(dst), jetzt=JETZT)
    for datei in dateien:
        assert not datei.exists()
