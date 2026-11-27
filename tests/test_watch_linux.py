"""Tests für die eigene Linux-Überwachungsschicht (2.1.3, Befund 0a).

Kern der Abnahme: EINE inotify-Instanz für beliebig viele Punkte,
selbstverwaltete Rekursion, Umbenennungs-Paarung, Teilausfall statt
Totalausfall, Overflow-Rückruf.
"""
from __future__ import annotations

import os
import struct
import threading
import time
from pathlib import Path

import pytest

from crosswalk import watch_linux
from crosswalk.watch_linux import LinuxObserver


def _inotify_instanzen() -> int:
    n = 0
    for fd in Path("/proc/self/fd").iterdir():
        try:
            if os.readlink(fd) == "anon_inode:inotify":
                n += 1
        except OSError:
            pass
    return n


class Sammler:
    """Handler, der alle Ereignisse als Tupel protokolliert."""

    def __init__(self) -> None:
        self.ereignisse: list[tuple] = []
        self._lock = threading.Lock()

    def _leg_ab(self, art: str, event) -> None:
        with self._lock:
            self.ereignisse.append(
                (art, event.src_path, event.dest_path, event.is_directory))

    def on_created(self, event) -> None:
        self._leg_ab("neu", event)

    def on_modified(self, event) -> None:
        self._leg_ab("geaendert", event)

    def on_deleted(self, event) -> None:
        self._leg_ab("geloescht", event)

    def on_moved(self, event) -> None:
        self._leg_ab("verschoben", event)

    def warteschlange(self) -> list[tuple]:
        with self._lock:
            return list(self.ereignisse)

    def warte_auf(self, praedikat, timeout: float = 5.0) -> list[tuple]:
        ende = time.time() + timeout
        while time.time() < ende:
            treffer = [e for e in self.warteschlange() if praedikat(e)]
            if treffer:
                return treffer
            time.sleep(0.05)
        return []


@pytest.fixture()
def beobachter(tmp_path):
    obs = LinuxObserver()
    sammler = Sammler()
    yield obs, sammler
    obs.stop()
    obs.join(timeout=5)


def test_eine_instanz_fuer_viele_punkte(tmp_path):
    """50 Beobachtungspunkte (teils rekursiv) → genau 1 Instanz."""
    vorher = _inotify_instanzen()
    obs = LinuxObserver()
    sammler = Sammler()
    for i in range(25):
        flach = tmp_path / f"flach{i}"
        flach.mkdir()
        obs.schedule(sammler, str(flach), recursive=False)
    for i in range(25):
        tief = tmp_path / f"tief{i}"
        for u in range(5):
            (tief / f"unter{u}").mkdir(parents=True)
        obs.schedule(sammler, str(tief), recursive=True)
    obs.start()
    assert _inotify_instanzen() - vorher == 1
    # 25 flach + 25 Wurzeln + 25×5 Unterordner
    assert obs.watch_anzahl == 25 + 25 + 125
    obs.stop()
    obs.join(timeout=5)
    assert _inotify_instanzen() - vorher == 0


def test_datei_ereignisse(tmp_path, beobachter):
    obs, sammler = beobachter
    obs.schedule(sammler, str(tmp_path), recursive=True)
    obs.start()
    ziel = tmp_path / "datei.txt"
    ziel.write_text("hallo")
    assert sammler.warte_auf(
        lambda e: e[0] == "neu" and e[1] == str(ziel)), \
        f"kein create-Ereignis: {sammler.warteschlange()}"
    ziel.write_text("mehr Inhalt")
    assert sammler.warte_auf(
        lambda e: e[0] == "geaendert" and e[1] == str(ziel)), \
        f"kein modify-Ereignis: {sammler.warteschlange()}"
    ziel.unlink()
    assert sammler.warte_auf(
        lambda e: e[0] == "geloescht" and e[1] == str(ziel)), \
        f"kein delete-Ereignis: {sammler.warteschlange()}"


def test_umbenennung_wird_gepaart(tmp_path, beobachter):
    obs, sammler = beobachter
    obs.schedule(sammler, str(tmp_path), recursive=True)
    obs.start()
    alt = tmp_path / "alt.txt"
    neu = tmp_path / "neu.txt"
    alt.write_text("x")
    sammler.warte_auf(lambda e: e[0] == "neu" and e[1] == str(alt))
    alt.rename(neu)
    assert sammler.warte_auf(
        lambda e: e[0] == "verschoben" and e[1] == str(alt)
        and e[2] == str(neu)), \
        f"Umbenennung nicht gepaart: {sammler.warteschlange()}"


def test_ungepaarte_verschiebungen(tmp_path, beobachter):
    """Hinausgeschoben = gelöscht, hereingeschoben = neu."""
    obs, sammler = beobachter
    beobachtet = tmp_path / "drin"
    beobachtet.mkdir()
    draussen = tmp_path / "draussen"
    draussen.mkdir()
    obs.schedule(sammler, str(beobachtet), recursive=True)
    obs.start()
    # Herausbewegen → gelöscht
    f = beobachtet / "weg.txt"
    f.write_text("x")
    sammler.warte_auf(lambda e: e[0] == "neu" and e[1] == str(f))
    f.rename(draussen / "weg.txt")
    assert sammler.warte_auf(
        lambda e: e[0] == "geloescht" and e[1] == str(f)), \
        f"Herausbewegung nicht als Löschung: {sammler.warteschlange()}"
    # Hereinbewegen → neu
    g = draussen / "her.txt"
    g.write_text("y")
    g.rename(beobachtet / "her.txt")
    assert sammler.warte_auf(
        lambda e: e[0] == "neu" and e[1] == str(beobachtet / "her.txt")), \
        f"Hereinbewegung nicht als neu: {sammler.warteschlange()}"


def test_neue_unterordner_werden_sofort_beobachtet(tmp_path, beobachter):
    """Rekursion-Verwaltung: neuer Unterordner + Datei darin direkt
    danach muss ankommen (IN_CREATE|IN_ISDIR-Nachmeldung)."""
    obs, sammler = beobachter
    obs.schedule(sammler, str(tmp_path), recursive=True)
    obs.start()
    unter = tmp_path / "frisch"
    unter.mkdir()
    datei = unter / "drin.txt"
    datei.write_text("x")
    assert sammler.warte_auf(
        lambda e: e[0] == "neu" and e[1] == str(unter) and e[3]), \
        f"Ordner-create fehlt: {sammler.warteschlange()}"
    assert sammler.warte_auf(
        lambda e: e[0] == "neu" and e[1] == str(datei)), \
        f"Datei im neuen Unterordner nicht erkannt: {sammler.warteschlange()}"


def test_hineinverschobener_baum_wird_rekursiv_angemeldet(
        tmp_path, beobachter):
    """IN_MOVED_TO|IN_ISDIR: ganzer Baum (mit Bestands-Unterordnern)
    muss sofort beobachtet werden."""
    obs, sammler = beobachter
    quelle = tmp_path / "quelle"
    ziel_wurzel = tmp_path / "ziel"
    ziel_wurzel.mkdir()
    (quelle / "unter" / "tiefer").mkdir(parents=True)
    (quelle / "unter" / "tiefer" / "d.txt").write_text("x")
    obs.schedule(sammler, str(ziel_wurzel), recursive=True)
    obs.start()
    quelle.rename(ziel_wurzel / "quelle")
    # Hineinverschoben aus unbeobachtetem Bereich = ungepaart → „neu"
    # (so verlangt es der Arbeitsauftrag: nicht gepaarte Fälle gelten
    # als gelöscht/neu).
    assert sammler.warte_auf(
        lambda e: e[0] == "neu" and e[1] == str(ziel_wurzel / "quelle")
        and e[3]), \
        f"Baum-Ankunft fehlt: {sammler.warteschlange()}"
    # Watches des Baums müssen registriert sein – neue Datei tief drin:
    neu = ziel_wurzel / "quelle" / "unter" / "tiefer" / "neu.txt"
    neu.write_text("y")
    assert sammler.warte_auf(
        lambda e: e[0] == "neu" and e[1] == str(neu)), \
        f"Unterwatches des Baums fehlen: {sammler.warteschlange()}"


def test_geloeschter_ordner_traegt_watches_aus(tmp_path, beobachter):
    obs, sammler = beobachter
    unter = tmp_path / "unter"
    unter.mkdir()
    obs.schedule(sammler, str(tmp_path), recursive=True)
    obs.start()
    vorher = obs.watch_anzahl
    assert vorher == 2  # Wurzel + Unterordner
    unter.rmdir()
    ende = time.time() + 5
    while time.time() < ende and obs.watch_anzahl != 1:
        time.sleep(0.05)
    assert obs.watch_anzahl == 1  # IN_IGNORED hat ausgetragen


def test_ordner_umbenennen_behhaelt_watches(tmp_path, beobachter):
    """Umbenannter Teilbaum: Pfade werden aktualisiert, die Watches
    laufen weiter (Kernel hält sie) – Ereignisse unter dem neuen Namen
    müssen weiter ankommen."""
    obs, sammler = beobachter
    alt = tmp_path / "alt"
    (alt / "tief").mkdir(parents=True)
    obs.schedule(sammler, str(tmp_path), recursive=True)
    obs.start()
    alt.rename(tmp_path / "neu")
    assert sammler.warte_auf(
        lambda e: e[0] == "verschoben" and e[1] == str(alt)), \
        f"Ordner-Umbenennung fehlt: {sammler.warteschlange()}"
    datei = tmp_path / "neu" / "tief" / "d.txt"
    datei.write_text("x")
    assert sammler.warte_auf(
        lambda e: e[0] == "neu" and e[1] == str(datei)), \
        f"Watch nach Umbenennung verloren: {sammler.warteschlange()}"


def test_overflow_rueckruf(tmp_path):
    """IN_Q_OVERFLOW stößt den hinterlegten Rückruf an (Befund 0a)."""
    obs = LinuxObserver()
    try:
        ausgeloest = threading.Event()
        obs.on_overflow = ausgeloest.set
        # Handgebauter Puffer: ein Q_OVERFLOW-Ereignis (wd -1).
        puffer = struct.Struct("iIII").pack(-1, watch_linux.IN_Q_OVERFLOW,
                                            0, 0)
        obs._verarbeite(puffer)
        assert ausgeloest.is_set()
    finally:
        obs.stop()
        obs.join(timeout=5)


def test_teilausfall_statt_totalausfall(tmp_path, monkeypatch):
    """ENOSPC bei einzelnen Punkten: der Rest bleibt aktiv (0b)."""
    obs = LinuxObserver()
    sammler = Sammler()
    try:
        echtes_add = obs._libc.inotify_add_watch

        def manchmal_kaputt(fd, pfad, maske):
            if b"kaputt" in os.fsencode(pfad):
                import ctypes
                ctypes.set_errno(28)  # ENOSPC
                return -1
            return echtes_add(fd, pfad, maske)

        monkeypatch.setattr(obs._libc, "inotify_add_watch",
                            manchmal_kaputt)
        gut = tmp_path / "gut"
        kaputt = tmp_path / "kaputt"
        gut.mkdir()
        kaputt.mkdir()
        obs.schedule(sammler, str(gut), recursive=False)  # geht
        with pytest.raises(OSError):
            obs.schedule(sammler, str(kaputt), recursive=False)
        # Rekursiv: Unterordner-Fehlstelle landet in fehlstellen
        wurzel = tmp_path / "wurzel"
        (wurzel / "ok").mkdir(parents=True)
        (wurzel / "kaputt").mkdir()
        obs.schedule(sammler, str(wurzel), recursive=True)
        assert any("kaputt" in f for f in obs.fehlstellen)
        obs.start()
        datei = gut / "d.txt"
        datei.write_text("x")
        assert sammler.warte_auf(
            lambda e: e[0] == "neu" and e[1] == str(datei)), \
            "Intakter Punkt liefert trotz Teilausfall keine Ereignisse"
    finally:
        obs.stop()
        obs.join(timeout=5)


def test_instanz_limit_fehler_ist_oserror(monkeypatch):
    """EMFILE beim Anlegen der Instanz → OSError (Engine-Fallback 0b)."""
    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    monkeypatch.setattr(libc, "inotify_init1", lambda _f: -1)
    monkeypatch.setattr(ctypes, "CDLL", lambda *a, **k: libc)
    monkeypatch.setattr(ctypes, "get_errno", lambda: 24)  # EMFILE
    with pytest.raises(OSError):
        LinuxObserver()
