"""Tests zur Beobachtungs-Verengung M2 (Arbeitsauftrag 2.1.1).

Vorher: Baustein-Wurzeln wurden komplett rekursiv beobachtet – ein
laufender Browser mit zigtausend Cache-Dateien erzeugte damit Dauer-
Rauschen, und jede Flatpak-App brachte ihr gesamtes Datenverzeichnis
unter Beobachtung.

Jetzt:
- Flatpak: „.var/app" flach (erkennt neue Programme) + je
  „.var/app/<id>/config" ein eigener Beobachtungspunkt.
- Brave/Thunderbird: Cache-, Mail- und sonstige Ablagen ohne
  gesicherte Dateien bekommen keine Beobachtungspunkte.
- Abnahme: 1000 Dateien in Braves Cache → kein einziger
  notify_changed-Aufruf.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

import pytest

from crosswalk import presets as _presets
from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import StateDB

log = logging.getLogger("test")

BRAVE = ".config/BraveSoftware/Brave-Browser"
TB = ".thunderbird/abc.default-release"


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


def _baustein_landschaft(src: Path) -> None:
    """Brave + Thunderbird + drei Flatpak-Apps, wie in der Abnahme."""
    # Brave mit Profil und allen typischen Ablagen
    profil = src / BRAVE / "Default"
    for ordner in ("Cache", "Code Cache", "GPUCache", "Service Worker",
                   "Extensions", "Local Extension Settings"):
        (profil / ordner).mkdir(parents=True)
    (src / BRAVE / "Local State").write_text("{}", encoding="utf-8")
    # Thunderbird mit Profil
    tb = src / TB
    for ordner in ("cache2", "ImapMail", "Mail", "extensions",
                   "calendar-data"):
        (tb / ordner).mkdir(parents=True)
    (src / ".thunderbird" / "profiles.ini").write_text(
        "[Profile0]\n", encoding="utf-8")
    # Drei Flatpak-Apps mit jeweils config + cache
    for app_id in ("org.onlyoffice.desktopeditors", "com.example.App",
                   "org.example.Werkzeug"):
        (src / ".var" / "app" / app_id / "config").mkdir(parents=True)
        (src / ".var" / "app" / app_id / "cache").mkdir(parents=True)


# ------------------------------------------------------ Einheit: Helfer
def test_relevante_unterordner_aus_positivliste():
    brave = _presets.get_preset("brave")
    wurzel = _presets.wurzeln_des_bausteins(brave)[0]
    assert _presets.relevante_unterordner(wurzel) == {
        "Extensions", "Local Extension Settings", "Sync Extension Settings",
    }
    flatpak = _presets.get_preset("flatpak_config")
    wurzel_f = _presets.wurzeln_des_bausteins(flatpak)[0]
    assert _presets.relevante_unterordner(wurzel_f) == {"config"}
    assert _presets.relevante_unterordner(
        {"einschliessen": ["**"]}) is None


def test_ausgespart_trifft_profilebene():
    aussparungen = ["*/Cache", "*/ImapMail"]
    assert _presets.ausgespart("Cache", aussparungen)
    assert _presets.ausgespart("ImapMail", aussparungen)
    assert not _presets.ausgespart("Extensions", aussparungen)


# ------------------------------------------------------ Beobachtungspunkte
def test_beobachtungspunkte_verengt(setup):
    """Abnahme M2: Punkte-Liste auf dem System mit Brave + TB +
    3 Flatpaks – keine Cache-/Mail-Pfade mehr darin."""
    src, _dst, make = setup
    _baustein_landschaft(src)
    engine = make(presets_enabled=["brave", "thunderbird", "flatpak_config"])
    engine.reload_config()
    wunsch = engine._desired_watch_keys(src)

    # Flatpak: .var/app flach + je config rekursiv, KEIN cache.
    assert wunsch[".var/app"] == (False, src / ".var" / "app")
    for app_id in ("org.onlyoffice.desktopeditors", "com.example.App",
                   "org.example.Werkzeug"):
        schluessel = f".var/app/{app_id}/config"
        assert wunsch.get(schluessel, (None, None))[0] is True, schluessel
    assert not any("cache" in k for k in wunsch)

    # Brave: Wurzel + Profil flach, Extensions rekursiv – nichts mit
    # Cache/GPUCache/Service Worker.
    assert wunsch[BRAVE][0] is False
    assert wunsch[f"{BRAVE}/Default"][0] is False
    assert wunsch[f"{BRAVE}/Default/Extensions"][0] is True
    assert not any(
        begriff in k for k in wunsch
        for begriff in ("Cache", "GPUCache", "Service Worker")
    )

    # Thunderbird: Profil flach, extensions rekursiv – cache2, ImapMail
    # und Mail tauchen NICHT auf.
    assert wunsch[TB][0] is False
    assert wunsch[f"{TB}/extensions"][0] is True
    assert not any(
        begriff in k for k in wunsch
        for begriff in ("cache2", "ImapMail", "Mail")
    )


def test_neue_flatpak_app_taucht_in_wunschliste_auf(setup):
    """Kommt eine App hinzu, ändert sich die Wunschliste → der
    Beobachter wird neu aufgesetzt (flacher Punkt auf .var/app)."""
    src, _dst, make = setup
    _baustein_landschaft(src)
    engine = make(presets_enabled=["flatpak_config"])
    engine.reload_config()
    vorher = set(engine._desired_watch_keys(src))
    (src / ".var" / "app" / "org.neu.App" / "config").mkdir(parents=True)
    nachher = set(engine._desired_watch_keys(src))
    assert ".var/app/org.neu.App/config" in nachher - vorher


# ------------------------------------------------------ Abnahme: Stille
def test_1000_cache_dateien_kein_notify(setup):
    """Abnahme M2: 1000 Dateien in Braves Cache/ erzeugen KEINEN
    notify_changed-Aufruf; eine Lesezeichen-Änderung kommt sehr wohl
    an."""
    src, _dst, make = setup
    _baustein_landschaft(src)
    engine = make(presets_enabled=["brave"])
    aufrufe: list[str] = []
    original = engine.notify_changed

    def spion(abs_path: str):
        aufrufe.append(abs_path)
        return original(abs_path)

    engine.notify_changed = spion  # Direkt am Objekt, vor start()
    engine.start()
    assert wait_for(lambda: engine._observer is not None)
    assert wait_for(lambda: engine.state_db.pending_count() == 0)
    aufrufe.clear()

    cache = src / BRAVE / "Default" / "Cache"
    for i in range(1000):
        (cache / f"daten-{i:04d}.bin").write_bytes(b"x" * 64)
    # Kurz abwarten: Wären die Punkte rekursiv, lägen längst Hunderte
    # Ereignisse vor.
    time.sleep(2.0)
    assert not any("Cache" in pfad for pfad in aufrufe), (
        f"{sum('Cache' in p for p in aufrufe)} Cache-Ereignisse trotz "
        "Verengung – M2 greift nicht."
    )

    # Gegenprobe: Eine gesicherte Datei löst weiterhin aus.
    (src / BRAVE / "Default" / "Bookmarks").write_text(
        "lesezeichen", encoding="utf-8")
    assert wait_for(lambda: any("Bookmarks" in p for p in aufrufe))
