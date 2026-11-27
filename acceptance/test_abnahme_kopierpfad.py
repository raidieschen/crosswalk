"""Abnahmetests Crosswalk 0.2.8 – Kopierpfad und Fortschritt –
gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befunde (Auftraggeber, Praxistest 22.11.2026; im Code 0.2.7 bestätigt):
1. Eine große Datei (ISO, mehrere GB) wird mit ``shutil.copy2`` am Stück
   kopiert, ``fsync`` erst am Ende. Bis dahin staut sich die ganze Datei
   als ungeschriebene Daten im Arbeitsspeicher; der Kernel bremst dann
   alle schreibenden Programme auf WLAN-Tempo – das Notebook ist kaum
   bedienbar. Der Hänge-Wächter sieht bis zum Dateiende keinen
   Fortschritt und meldet fälschlich „Zugriff hängt“; die Rate zeigt
   „0,0 MB/s“.
2. Der Fortschrittsbalken rechnet ``übertragen / (übertragen +
   vorgemerkt)``, vorgemerkt ist nur, was der Abgleich bisher gefunden
   hat – er läuft auf ~100 % und fällt dann zurück.

Simulation des langsamen Netzlaufwerks: ``os.fsync``/``os.fdatasync``
schlafen proportional zur Menge, die seit dem letzten Leeren in die
Datei geschrieben wurde (so verhält sich ein SMB-Ziel über WLAN).

Öffentliche Schnittstellen:
  SyncEngine(config, state_db, logger), .start(), .stop(), .snapshot()
  snapshot()["fortschritt"]: None oder dict mit
      phase ("zaehlen" | "abgleich" | "fertig"),
      bytes_gesamt, bytes_erledigt, dateien_gesamt, dateien_erledigt
  EngineState
"""
from __future__ import annotations

import hashlib
import logging
import os
import random
import shutil
import threading
import time
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import EngineState, SyncEngine
from crosswalk.state import StateDB

LOG = logging.getLogger("abnahme-kopierpfad")
MIB = 1024 * 1024


def _config(tmp: Path, home: Path, ziel: Path, **extra) -> Config:
    cfg = Config(path=tmp / f"cfg_{time.time_ns()}.json")
    cfg.update({
        "source": str(home), "target": str(ziel),
        "selection_mode": "home_smart", "excluded_toplevel": [],
        "presets_enabled": [], "expected_mount": "",
        "settle_seconds": 1.0, "poll_seconds": 1.0,
        "delete_mode": "trash",
    })
    cfg.update(extra)
    return cfg


def _hash(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(MIB), b""):
            h.update(b)
    return h.hexdigest()


class LangsamesNAS:
    """Ersetzt os.fsync/os.fdatasync für Dateien unter ``ziel``.

    Jeder Aufruf schläft ``sek_pro_32mib`` je 32 MiB, die seit dem
    letzten Leeren dieser Datei hinzugekommen sind, und protokolliert
    die Dateigröße zum Zeitpunkt des Leerens.
    """

    def __init__(self, ziel: Path, sek_pro_32mib: float,
                 stau_einmal: float = 0.0):
        self.ziel = str(ziel)
        self.faktor = sek_pro_32mib
        self.stau_einmal = stau_einmal
        self.groessen: dict[str, list[int]] = {}
        self._lock = threading.Lock()
        self._echt_fsync = os.fsync
        self._echt_fdatasync = os.fdatasync

    def _pfad(self, fd: int) -> str:
        try:
            return os.readlink(f"/proc/self/fd/{fd}")
        except OSError:
            return ""

    def _leeren(self, echt, fd: int) -> None:
        pfad = self._pfad(fd)
        if not pfad.startswith(self.ziel) or "/.crosswalk/" in pfad:
            return echt(fd)
        groesse = os.fstat(fd).st_size
        with self._lock:
            liste = self.groessen.setdefault(pfad, [])
            vorher = liste[-1] if liste else 0
            liste.append(groesse)
            stau, self.stau_einmal = self.stau_einmal, 0.0
        time.sleep(stau + self.faktor * max(0, groesse - vorher) / (32 * MIB))
        return echt(fd)

    def fsync(self, fd):
        return self._leeren(self._echt_fsync, fd)

    def fdatasync(self, fd):
        return self._leeren(self._echt_fdatasync, fd)

    def einsetzen(self, monkeypatch) -> "LangsamesNAS":
        monkeypatch.setattr(os, "fsync", self.fsync)
        monkeypatch.setattr(os, "fdatasync", self.fdatasync)
        return self

    def verlauf_der_datei(self, endgroesse: int) -> list[int]:
        """Größen beim Leeren für die (Temp-)Datei, die am Ende
        ``endgroesse`` erreicht hat."""
        kandidaten = [v for v in self.groessen.values()
                      if v and v[-1] == endgroesse]
        assert kandidaten, (
            f"Kein Leeren einer Datei mit {endgroesse} Bytes am Ziel "
            f"beobachtet: {self.groessen}")
        return max(kandidaten, key=len)


class Beobachter(threading.Thread):
    """Liest snapshot() alle 10 ms mit."""

    def __init__(self, engine: SyncEngine):
        super().__init__(daemon=True)
        self.e = engine
        self.halt = threading.Event()
        self.zustaende: list = []
        self.fortschritt: list[dict] = []

    def run(self):
        while not self.halt.is_set():
            s = self.e.snapshot()
            self.zustaende.append(s["state"])
            f = s.get("fortschritt")
            if f:
                self.fortschritt.append(dict(f))
            time.sleep(0.01)


def _laufen_lassen(e: SyncEngine, bis, timeout: float = 120) -> Beobachter:
    b = Beobachter(e)
    b.start()
    e.start()
    try:
        ende = time.time() + timeout
        while time.time() < ende and not bis():
            time.sleep(0.1)
        assert bis(), f"Zeitüberschreitung, Zustand: {e.snapshot()}"
    finally:
        b.halt.set()
        b.join(5)
    return b


def _fertig(e: SyncEngine) -> bool:
    s = e.snapshot()
    f = s.get("fortschritt") or {}
    return (s["state"] == EngineState.IDLE and s["pending"] == 0
            and f.get("phase") == "fertig")


def _fertig_oder_ohne_fortschritt(e: SyncEngine, seit: list) -> bool:
    """Wie _fertig – bricht aber nach 5 s Ruhe ohne Fortschrittsangabe
    ab (Basislauf gegen Vorversionen soll nicht minutenlang warten)."""
    if _fertig(e):
        return True
    s = e.snapshot()
    if s["state"] == EngineState.IDLE and s["pending"] == 0 \
            and not s.get("fortschritt"):
        seit.append(time.time())
        return seit[-1] - seit[0] > 5
    seit.clear()
    return False


@pytest.fixture
def heim(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    (home / "Dokumente").mkdir(parents=True)
    ziel.mkdir()
    return tmp_path, home, ziel


def _grosse_datei(home: Path, mib: int) -> Path:
    p = home / "Dokumente" / "gross.iso"
    rnd = random.Random(42)
    with open(p, "wb") as f:
        for _ in range(mib):
            f.write(rnd.randbytes(MIB))
    return p


# ======================================================== Teil 1 Kopierpfad
def test_puffer_wird_spaetestens_alle_32_mib_geleert(heim, monkeypatch):
    """Höchstens 32 MiB (+ ein Block ≤ 4 MiB) ungeschrieben im
    Arbeitsspeicher – danach wird geleert, nicht erst am Dateiende."""
    tmp, home, ziel = heim
    quelle = _grosse_datei(home, 100)
    nas = LangsamesNAS(ziel, sek_pro_32mib=0.0).einsetzen(monkeypatch)
    e = SyncEngine(_config(tmp, home, ziel), StateDB(tmp / "s.db"), LOG)
    try:
        _laufen_lassen(e, lambda: (ziel / "Dokumente" / "gross.iso").exists()
                       and e.snapshot()["pending"] == 0)
    finally:
        e.stop()
    verlauf = nas.verlauf_der_datei(100 * MIB)
    schritte = [b - a for a, b in zip([0] + verlauf, verlauf)]
    assert max(schritte) <= 36 * MIB, (
        f"Zu viel ungeleert: Größen beim Leeren {verlauf}")
    assert len(verlauf) >= 3


def test_kopie_ist_bytegleich_mit_zeitstempel(heim, monkeypatch):
    tmp, home, ziel = heim
    quelle = _grosse_datei(home, 40)
    os.utime(quelle, (1_700_000_000, 1_700_000_000.5))
    (home / "Dokumente" / "klein.txt").write_text("klein")
    e = SyncEngine(_config(tmp, home, ziel), StateDB(tmp / "s.db"), LOG)
    try:
        _laufen_lassen(e, lambda: (ziel / "Dokumente" / "gross.iso").exists()
                       and e.snapshot()["pending"] == 0)
    finally:
        e.stop()
    kopie = ziel / "Dokumente" / "gross.iso"
    assert _hash(kopie) == _hash(quelle)
    assert abs(kopie.stat().st_mtime - quelle.stat().st_mtime) < 0.01
    assert (ziel / "Dokumente" / "klein.txt").read_text() == "klein"
    assert not list((ziel / "Dokumente").glob(".crosswalk-tmp-*")), (
        "Temp-Datei liegen geblieben")


def test_grosse_datei_loest_keinen_haenger_alarm_aus(heim, monkeypatch):
    """Langsames NAS (1 s je 32 MiB), Wächter-Frist 3 s, Datei braucht
    ~6 s. Solange Bytes fließen, darf kein Fehlerzustand entstehen.
    In 0.2.7 staut sich alles bis zum einen fsync am Ende (~6 s am
    Stück) → Fehlalarm."""
    tmp, home, ziel = heim
    _grosse_datei(home, 192)
    LangsamesNAS(ziel, sek_pro_32mib=1.0).einsetzen(monkeypatch)
    e = SyncEngine(_config(tmp, home, ziel, hang_minutes=0.05),
                   StateDB(tmp / "s.db"), LOG)
    try:
        b = _laufen_lassen(e, lambda: (ziel / "Dokumente" / "gross.iso").exists()
                           and e.snapshot()["pending"] == 0)
    finally:
        e.stop()
    assert EngineState.ERROR not in b.zustaende, (
        f"Fehlalarm während laufender Übertragung: {e.snapshot()['last_error']}")


def test_echter_haenger_wird_weiter_erkannt(heim, monkeypatch):
    """Gegenprobe: Fließen 6 s lang keine Bytes (NAS steht), meldet der
    Wächter den Hänger (Frist 3 s). Fließen danach wieder Bytes, hebt
    sich der Fehler von selbst auf."""
    tmp, home, ziel = heim
    _grosse_datei(home, 64)
    LangsamesNAS(ziel, sek_pro_32mib=0.0, stau_einmal=6.0).einsetzen(monkeypatch)
    e = SyncEngine(_config(tmp, home, ziel, hang_minutes=0.05),
                   StateDB(tmp / "s.db"), LOG)
    try:
        b = _laufen_lassen(e, lambda: (ziel / "Dokumente" / "gross.iso").exists()
                           and e.snapshot()["pending"] == 0
                           and e.snapshot()["state"] != EngineState.ERROR,
                           timeout=60)
    finally:
        e.stop()
    assert EngineState.ERROR in b.zustaende, "Echter Hänger nicht erkannt"


def test_rate_und_fortschritt_waehrend_der_kopie(heim, monkeypatch):
    """Während eine große Datei läuft, zeigt der Fortschritt bereits
    übertragene Bytes dieser Datei (nicht erst nach Dateiende)."""
    tmp, home, ziel = heim
    _grosse_datei(home, 128)
    LangsamesNAS(ziel, sek_pro_32mib=0.8).einsetzen(monkeypatch)
    e = SyncEngine(_config(tmp, home, ziel), StateDB(tmp / "s.db"), LOG)
    try:
        ruhe: list = []
        b = _laufen_lassen(e, lambda: _fertig_oder_ohne_fortschritt(e, ruhe))
    finally:
        e.stop()
    zwischen = [f["bytes_erledigt"] for f in b.fortschritt
                if f["phase"] == "abgleich"
                and 0 < f["bytes_erledigt"] < f["bytes_gesamt"]]
    assert len(set(zwischen)) >= 3, (
        f"Kein laufender Fortschritt innerhalb der Datei: {sorted(set(zwischen))}")


# ====================================================== Teil 2 Fortschritt
def _bestand(home: Path, n_klein: int = 300, n_gross: int = 30) -> tuple[int, int]:
    rnd = random.Random(7)
    summe = 0
    anzahl = 0
    for i in range(n_klein):
        ordner = home / ("Dokumente", "Bilder", "Musik")[i % 3] / f"o{i % 7}"
        ordner.mkdir(parents=True, exist_ok=True)
        daten = rnd.randbytes(rnd.randint(10, 4000))
        (ordner / f"k{i}.txt").write_bytes(daten)
        summe += len(daten)
        anzahl += 1
    for i in range(n_gross):
        ordner = home / ("Bilder", "Musik")[i % 2]
        daten = rnd.randbytes(rnd.randint(1, 3) * MIB)
        (ordner / f"g{i}.bin").write_bytes(daten)
        summe += len(daten)
        anzahl += 1
    return summe, anzahl


def _pruefe_verlauf(b: Beobachter, summe: int, anzahl: int) -> None:
    phasen = [f["phase"] for f in b.fortschritt]
    assert phasen, "snapshot()['fortschritt'] nie gesetzt"
    reihenfolge = {"zaehlen": 0, "abgleich": 1, "fertig": 2}
    stufen = [reihenfolge[p] for p in phasen]
    assert stufen == sorted(stufen), "Phasen springen zurück"
    abgleich = [f for f in b.fortschritt if f["phase"] == "abgleich"]
    assert abgleich, "Phase „abgleich“ nie beobachtet"
    erster = abgleich[0]
    assert (erster["bytes_gesamt"], erster["dateien_gesamt"]) == (summe, anzahl), (
        "Beim Beginn des Abgleichs muss der Gesamtbestand (100 %) "
        f"feststehen: {erster}, erwartet {summe} Bytes / {anzahl} Dateien")
    anteile = [f["bytes_erledigt"] / f["bytes_gesamt"] for f in abgleich]
    rueck = [(a, c) for a, c in zip(anteile, anteile[1:]) if c < a - 1e-12]
    assert not rueck, f"Fortschritt fällt zurück: {rueck[:5]}"


def test_fortschritt_steht_vor_dem_abgleich_fest_und_faellt_nie(heim):
    tmp, home, ziel = heim
    summe, anzahl = _bestand(home)
    e = SyncEngine(_config(tmp, home, ziel), StateDB(tmp / "s.db"), LOG)
    try:
        ruhe: list = []
        b = _laufen_lassen(e, lambda: _fertig_oder_ohne_fortschritt(e, ruhe))
        schluss = e.snapshot().get("fortschritt") or {}
    finally:
        e.stop()
    _pruefe_verlauf(b, summe, anzahl)
    assert schluss["bytes_erledigt"] == schluss["bytes_gesamt"] == summe
    assert schluss["dateien_erledigt"] == schluss["dateien_gesamt"] == anzahl


def test_schon_identische_dateien_zaehlen_als_erledigt(heim):
    """Liegt die Hälfte schon identisch am Ziel, zählt sie als erledigt
    – der Lauf endet bei genau 100 %, ohne zurückzufallen."""
    tmp, home, ziel = heim
    summe, anzahl = _bestand(home)
    for i, p in enumerate(sorted(x for x in home.rglob("*") if x.is_file())):
        if i % 2 == 0:
            z = ziel / p.relative_to(home)
            z.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, z)
    e = SyncEngine(_config(tmp, home, ziel), StateDB(tmp / "s.db"), LOG)
    try:
        ruhe: list = []
        b = _laufen_lassen(e, lambda: _fertig_oder_ohne_fortschritt(e, ruhe))
        schluss = e.snapshot().get("fortschritt") or {}
    finally:
        e.stop()
    _pruefe_verlauf(b, summe, anzahl)
    assert schluss["bytes_erledigt"] == schluss["bytes_gesamt"] == summe
