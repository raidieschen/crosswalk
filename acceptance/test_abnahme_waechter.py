"""Abnahmetests Crosswalk 0.3.6 – Hänge-Wächter ohne Fehlalarm (F5) –
gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess", Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befund F5 (Auftraggeber, Praxis 25.11.2026; im Code 0.3.4 bestätigt):
Der Wächter misst „Stille" ab der letzten Übertragung – auch über eine
Ruhephase hinweg – und zählt alles Wartende mit, auch Aufträge in der
Wartezeitstaffel. Folgen:
  a) Nach mehr als ``hang_minutes`` Ruhe genügt eine neue Datei, deren
     erster Arbeitsschritt den nächsten Wächter-Takt überdauert, für
     „Übertragung hängt" – obwohl nichts hängt.
  b) Eine Datei in der Wartezeit (Fehlversuch, nächster Versuch erst
     in 1/5/30/120 min) hält den Zustand auf „Sicherung läuft"; nach
     ``hang_minutes`` meldet der Wächter einen Hänger.
  c) Eine Datei, in die länger als ``hang_minutes`` geschrieben wird
     (Download), wird bei jedem Durchgang als „noch nicht fertig"
     zurückgestellt – kein Fortschritt im Sinne des Wächters, also
     Alarm.
Ein echter Hänger (Zugriff auf das Ziel blockiert) muss weiterhin
erkannt werden – auch direkt nach einer Ruhephase.

Wächter-Frist in allen Tests: ``hang_minutes=0.05`` (3 s).

Beobachtung: snapshot() wird alle 10 ms gelesen; zusätzlich wird jeder
Aufruf von ``SyncEngine._set_state`` mitgeschrieben – ein Fehlalarm,
den der Arbeitsfaden sofort wieder mit „Sicherung läuft" überschreibt,
entginge der Abfrage sonst (in 0.3.5 beobachtet). ``_set_state(state,
error="")`` bleibt deshalb der einzige Weg, den Zustand zu ändern.

Öffentliche Schnittstellen:
  SyncEngine(config, state_db, logger), .start(), .stop(), .snapshot()
  snapshot(): "state" (EngineState), "pending", "last_error"
  StateDB(pfad).fehler_status(rel) -> dict | None ("attempts", "geparkt")
"""
from __future__ import annotations

import errno
import logging
import os
import threading
import time
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import EngineState, SyncEngine
from crosswalk.state import StateDB

LOG = logging.getLogger("abnahme-waechter")
FRIST = 3.0  # hang_minutes=0.05


def _config(tmp: Path, home: Path, ziel: Path, **extra) -> Config:
    cfg = Config(path=tmp / f"cfg_{time.time_ns()}.json")
    cfg.update({
        "source": str(home), "target": str(ziel),
        "selection_mode": "home_smart", "excluded_toplevel": [],
        "presets_enabled": [], "expected_mount": "",
        "settle_seconds": 1.0, "poll_seconds": 1.0,
        "delete_mode": "trash", "hang_minutes": 0.05,
    })
    cfg.update(extra)
    return cfg


class Beobachter(threading.Thread):
    """Liest snapshot() alle 10 ms mit; merkt Zustände und Fehlertexte."""

    def __init__(self, engine: SyncEngine):
        super().__init__(daemon=True)
        self.e = engine
        self.halt = threading.Event()
        self.zustaende: list = []
        self.fehler: list[str] = []

    def run(self):
        while not self.halt.is_set():
            s = self.e.snapshot()
            self.zustaende.append(s["state"])
            if s["state"] == EngineState.ERROR:
                self.fehler.append(str(s.get("last_error")))
            time.sleep(0.01)

    def vermerk(self, state, error: str = "") -> None:
        self.zustaende.append(state)
        if state == EngineState.ERROR:
            self.fehler.append(str(error))

    def zuruecksetzen(self) -> None:
        self.zustaende.clear()
        self.fehler.clear()


def _warte(bis, timeout: float, was: str, e: SyncEngine) -> None:
    ende = time.time() + timeout
    while time.time() < ende and not bis():
        time.sleep(0.05)
    assert bis(), f"Zeitüberschreitung ({was}), Zustand: {e.snapshot()}"


def _ruhig(e: SyncEngine) -> bool:
    s = e.snapshot()
    return s["state"] == EngineState.IDLE and s["pending"] == 0


@pytest.fixture
def heim(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    (home / "Dokumente").mkdir(parents=True)
    (home / "Dokumente" / "alt.txt").write_text("schon da")
    ziel.mkdir()
    return tmp_path, home, ziel


@pytest.fixture
def laeuft(heim, monkeypatch):
    """Engine gestartet, Erstabgleich fertig, Beobachter läuft.

    Liefert (tmp, home, ziel, engine, db, beobachter); stoppt am Ende."""
    tmp, home, ziel = heim
    db = StateDB(tmp / "s.db")
    e = SyncEngine(_config(tmp, home, ziel), db, LOG)
    b = Beobachter(e)
    original = SyncEngine._set_state

    def mitschreiben(self, state, error=""):
        original(self, state, error)
        if self is e:
            b.vermerk(state, error)

    monkeypatch.setattr(SyncEngine, "_set_state", mitschreiben)
    b.start()
    e.start()
    try:
        _warte(lambda: _ruhig(e)
               and (ziel / "Dokumente" / "alt.txt").exists(),
               60, "Erstabgleich", e)
        yield tmp, home, ziel, e, db, b
    finally:
        e.stop()
        b.halt.set()
        b.join(5)


def _ruhephase(b: Beobachter) -> None:
    """Länger still als die Wächter-Frist – wie das Notebook, das
    stundenlang ohne Änderung läuft."""
    time.sleep(FRIST + 2.0)
    assert EngineState.ERROR not in b.zustaende, (
        f"Fehler schon in der Ruhephase: {b.fehler[:1]}")
    b.zuruecksetzen()


def _neu(home: Path, name: str, inhalt: str = "neu") -> str:
    (home / "Dokumente" / name).write_text(inhalt)
    return f"Dokumente/{name}"


# ============================================================ a) Ruhephase
def test_neue_datei_nach_ruhephase_kein_fehlalarm(laeuft, monkeypatch):
    """Nach der Ruhephase kommt eine neue Datei; ihre Prüfung vor dem
    Kopieren dauert 2,5 s (kürzer als die Frist). Kein „Fehler"."""
    tmp, home, ziel, e, db, b = laeuft
    original = SyncEngine._is_stable

    def langsam_pruefen(self, path):
        if path.name == "neu.txt":
            time.sleep(2.5)
        return original(self, path)

    monkeypatch.setattr(SyncEngine, "_is_stable", langsam_pruefen)
    _ruhephase(b)
    _neu(home, "neu.txt")
    _warte(lambda: (ziel / "Dokumente" / "neu.txt").exists() and _ruhig(e),
           30, "neue Datei gesichert", e)
    assert EngineState.ERROR not in b.zustaende, (
        f"Fehlalarm nach Ruhephase: {b.fehler[:1]}")


def test_mehrere_neue_dateien_nach_ruhephase_kein_fehlalarm(laeuft,
                                                            monkeypatch):
    """Wie oben mit drei Dateien nacheinander (je 1,5 s Prüfung) – die
    Arbeit insgesamt dauert länger als die Frist, jeder einzelne
    Schritt aber nicht."""
    tmp, home, ziel, e, db, b = laeuft
    original = SyncEngine._is_stable

    def langsam_pruefen(self, path):
        if path.name.startswith("serie"):
            time.sleep(1.5)
        return original(self, path)

    monkeypatch.setattr(SyncEngine, "_is_stable", langsam_pruefen)
    _ruhephase(b)
    for i in range(3):
        _neu(home, f"serie{i}.txt", f"inhalt {i}")
    _warte(lambda: all((ziel / "Dokumente" / f"serie{i}.txt").exists()
                       for i in range(3)) and _ruhig(e),
           40, "drei Dateien gesichert", e)
    assert EngineState.ERROR not in b.zustaende, (
        f"Fehlalarm bei mehreren Dateien: {b.fehler[:1]}")


# ============================================================ b) Wartezeit
def test_datei_in_wartezeit_kein_fehlalarm(laeuft, monkeypatch):
    """Eine Datei scheitert mit „Keine Berechtigung" und wartet auf den
    nächsten Versuch (erste Stufe: 60 s). Während der Wartezeit – hier
    beobachtet über die dreifache Frist – kein „Fehler". Andere Dateien
    werden in dieser Zeit weiter gesichert."""
    tmp, home, ziel, e, db, b = laeuft
    original = SyncEngine._atomic_copy

    def gesperrt(self, source_file, target_file, rel, store, stamp=None):
        if rel.endswith("gesperrt.txt"):
            raise PermissionError(errno.EACCES, "Permission denied")
        return original(self, source_file, target_file, rel, store,
                        stamp=stamp)

    monkeypatch.setattr(SyncEngine, "_atomic_copy", gesperrt)
    _ruhephase(b)
    rel = _neu(home, "gesperrt.txt")
    _warte(lambda: (db.fehler_status(rel) or {}).get("attempts", 0) >= 1,
           30, "erster Fehlversuch", e)
    time.sleep(1.5)
    _neu(home, "danach.txt")
    _warte(lambda: (ziel / "Dokumente" / "danach.txt").exists(),
           30, "andere Datei gesichert", e)
    time.sleep(3 * FRIST)
    status = db.fehler_status(rel) or {}
    assert status.get("attempts") == 1 and not status.get("geparkt"), (
        f"Datei sollte in der Wartezeit stehen: {status}")
    assert EngineState.ERROR not in b.zustaende, (
        f"Fehlalarm während der Wartezeit: {b.fehler[:1]}")


# ====================================================== c) wird geschrieben
def test_datei_die_laenger_geschrieben_wird_kein_fehlalarm(laeuft,
                                                           monkeypatch):
    """Eine Datei gilt 9 s lang als „wird noch geschrieben" (dreifache
    Frist, wie ein laufender Download) und wird danach gesichert. Das
    Zurückstellen ist kein Hänger."""
    tmp, home, ziel, e, db, b = laeuft
    original = SyncEngine._is_stable
    fertig_ab = [0.0]

    def noch_offen(self, path):
        if path.name == "aufnahme.mkv" and time.time() < fertig_ab[0]:
            time.sleep(0.5)
            return False
        return original(self, path)

    monkeypatch.setattr(SyncEngine, "_is_stable", noch_offen)
    _ruhephase(b)
    fertig_ab[0] = time.time() + 3 * FRIST
    _neu(home, "aufnahme.mkv", "x" * 4096)
    _warte(lambda: (ziel / "Dokumente" / "aufnahme.mkv").exists()
           and _ruhig(e), 40, "Aufnahme gesichert", e)
    assert EngineState.ERROR not in b.zustaende, (
        f"Fehlalarm bei Datei im Schreiben: {b.fehler[:1]}")


# =========================================================== Gegenproben
class StehendesZiel:
    """Lässt das Leeren (fsync/fdatasync) einer Zieldatei einmal
    ``sekunden`` lang stehen – das Ziel antwortet nicht."""

    def __init__(self, ziel: Path, sekunden: float):
        self.ziel = str(ziel)
        self.rest = sekunden
        self._lock = threading.Lock()
        self._fsync = os.fsync
        self._fdatasync = os.fdatasync

    def _leeren(self, echt, fd):
        try:
            pfad = os.readlink(f"/proc/self/fd/{fd}")
        except OSError:
            pfad = ""
        if pfad.startswith(self.ziel) and "/.crosswalk/" not in pfad:
            with self._lock:
                stau, self.rest = self.rest, 0.0
            time.sleep(stau)
        return echt(fd)

    def einsetzen(self, monkeypatch) -> "StehendesZiel":
        monkeypatch.setattr(os, "fsync",
                            lambda fd: self._leeren(self._fsync, fd))
        monkeypatch.setattr(os, "fdatasync",
                            lambda fd: self._leeren(self._fdatasync, fd))
        return self


def test_echter_haenger_nach_ruhephase_wird_erkannt(laeuft, monkeypatch):
    """Nach der Ruhephase blockiert das Ziel 9 s beim Schreiben einer
    neuen Datei. Der Wächter meldet den Hänger spätestens 3 s nach
    Ablauf der Frist; danach hebt sich der Fehler von selbst auf."""
    tmp, home, ziel, e, db, b = laeuft
    _ruhephase(b)
    StehendesZiel(ziel, 3 * FRIST).einsetzen(monkeypatch)
    beginn = time.time()
    _neu(home, "haengt.txt")
    _warte(lambda: e.snapshot()["state"] == EngineState.ERROR,
           1.0 + 2 * FRIST + 3.0, "Hänger gemeldet", e)
    gemeldet_nach = time.time() - beginn
    _warte(lambda: (ziel / "Dokumente" / "haengt.txt").exists()
           and _ruhig(e), 40, "Fehler hebt sich auf", e)
    assert "häng" in " ".join(b.fehler).lower(), (
        f"Meldung nennt den Hänger nicht: {b.fehler[:1]}")
    assert gemeldet_nach < 3 * FRIST, (
        f"Hänger erst nach {gemeldet_nach:.1f} s gemeldet")


def test_haenger_bei_faelligem_neuversuch_wird_erkannt(laeuft, monkeypatch):
    """Eine Datei scheitert einmal, ihr Neuversuch wird (verkürzte
    Staffel) sofort fällig – und genau dabei blockiert das Ziel. Auch
    das ist ein echter Hänger und wird gemeldet."""
    tmp, home, ziel, e, db, b = laeuft
    import crosswalk.engine as engine_mod
    monkeypatch.setattr(engine_mod, "_STAFFEL_SEKUNDEN", (2, 2, 2, 2))
    original = SyncEngine._atomic_copy
    erster = [True]

    def einmal_gesperrt(self, source_file, target_file, rel, store,
                        stamp=None):
        if rel.endswith("zweiter.txt") and erster[0]:
            erster[0] = False
            StehendesZiel(ziel, 3 * FRIST).einsetzen(monkeypatch)
            raise PermissionError(errno.EACCES, "Permission denied")
        return original(self, source_file, target_file, rel, store,
                        stamp=stamp)

    monkeypatch.setattr(SyncEngine, "_atomic_copy", einmal_gesperrt)
    _ruhephase(b)
    _neu(home, "zweiter.txt")
    _warte(lambda: e.snapshot()["state"] == EngineState.ERROR,
           2 * FRIST + 10.0, "Hänger beim Neuversuch gemeldet", e)
    _warte(lambda: (ziel / "Dokumente" / "zweiter.txt").exists()
           and _ruhig(e), 40, "Fehler hebt sich auf", e)
