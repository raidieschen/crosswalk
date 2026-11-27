"""Abnahmetests Crosswalk 0.2.10 – Ruhe nach Änderungen (Befund F0) – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befund F0 (Praxistest 0.2.8, 23.11.2026): Nach EINER Änderung an
``~/.config/dconf/user`` schrieb der Baustein „Desktop-Einstellungen“
seinen Abzug ``dconf-sicherung.txt`` bei jedem Lauf neu in den
überwachten Ordner. Die Überwachung meldete das als Änderung, der
nächste Lauf schrieb wieder – alle ~2,5 s, ohne Ende. Nach Ablauf der
Drossel wurde jedes Mal übertragen und versioniert: 4.501 Stände von
``user`` und 2.251 vom Abzug, alle inhaltsgleich.

Diese Tests laufen mit ECHTER Überwachung (``start()``), ohne Attrappe
für ``_write_dconf_dump`` und – wo angegeben – mit eingeschalteter
Drossel. Für ``dconf`` liegt eine Attrappe im PATH: ``dconf dump /``
gibt den Inhalt von ``~/.config/dconf/user`` aus. Der Abzug ändert
sich also genau dann, wenn sich ``user`` inhaltlich ändert.

Öffentliche Schnittstellen, die genutzt werden:
  SyncEngine(config, state_db, logger), .start(), .stop(), .snapshot()
"""
from __future__ import annotations

import logging
import os
import re
import time
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import StateDB

SETTLE = 1.0


class Sammler(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.zeilen: list[tuple[float, str]] = []

    def emit(self, record):
        self.zeilen.append((time.monotonic(), record.getMessage()))

    def uebertragen_seit(self, t: float) -> int:
        """Summe der in „Übertragungslauf“-Zeilen gemeldeten Übertragungen."""
        summe = 0
        for zeit, text in self.zeilen:
            if zeit >= t and text.startswith("Übertragungslauf"):
                m = re.search(r"(\d+) übertragen", text)
                if m:
                    summe += int(m.group(1))
        return summe


def warte(bedingung, frist: float, text: str):
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        if bedingung():
            return
        time.sleep(0.2)
    raise AssertionError(f"Zeitüberschreitung ({frist:.0f} s): {text}")


@pytest.fixture()
def umgebung(tmp_path, monkeypatch):
    home = tmp_path / "home"
    ziel = tmp_path / "ziel"
    dconf = home / ".config" / "dconf"
    dconf.mkdir(parents=True)
    (home / "Dokumente").mkdir()
    ziel.mkdir()
    user = dconf / "user"
    user.write_bytes(b"[stand-1]\n" + b"a" * 4000)
    for i in range(3):
        (home / "Dokumente" / f"brief{i}.txt").write_text(f"Brief {i}\n")

    attrappe = tmp_path / "bin"
    attrappe.mkdir()
    skript = attrappe / "dconf"
    skript.write_text(
        '#!/bin/sh\n'
        'if [ "$1" = "dump" ]; then cat "$CW_ABNAHME_DCONF_USER"; exit $?; fi\n'
        'exit 0\n'
    )
    skript.chmod(0o755)
    monkeypatch.setenv("PATH", f"{attrappe}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("CW_ABNAHME_DCONF_USER", str(user))

    engines: list[SyncEngine] = []
    sammler = Sammler()

    def starte(drossel: float) -> SyncEngine:
        log = logging.getLogger(f"abnahme-ruhe-{time.time_ns()}")
        log.setLevel(logging.DEBUG)
        log.addHandler(sammler)
        cfg = Config(path=tmp_path / f"cfg_{time.time_ns()}.json")
        cfg.update({
            "source": str(home),
            "target": str(ziel),
            "settle_seconds": SETTLE,
            "poll_seconds": 0.5,
            "full_scan_minutes": 0,
            "expected_mount": "",
            "presets_enabled": ["desktop"],
            "preset_min_interval_seconds": drossel,
        })
        engine = SyncEngine(cfg, StateDB(tmp_path / f"s_{time.time_ns()}.db"), log)
        engines.append(engine)
        engine.start()
        # Erstsicherung abwarten: Baustein und Dokumente am Ziel.
        warte(lambda: (ziel / ".config" / "dconf" / "user").is_file()
              and (ziel / ".config" / "dconf" / "dconf-sicherung.txt").is_file()
              and (ziel / "Dokumente" / "brief2.txt").is_file(),
              30, "Erstsicherung")
        time.sleep(3 * SETTLE + 2)
        return engine

    class U:
        pass

    u = U()
    u.home, u.ziel, u.user, u.starte, u.log = home, ziel, user, starte, sammler
    u.abzug = dconf / "dconf-sicherung.txt"
    u.ziel_user = ziel / ".config" / "dconf" / "user"
    u.ziel_abzug = ziel / ".config" / "dconf" / "dconf-sicherung.txt"
    u.versionen = ziel / ".crosswalk" / "versionen" / ".config" / "dconf"
    yield u
    for engine in engines:
        engine.stop()


def staende(u) -> list[str]:
    if not u.versionen.is_dir():
        return []
    return sorted(p.name for p in u.versionen.iterdir())


def abzug_kennung(u):
    s = u.abzug.stat()
    return (s.st_ino, s.st_mtime_ns)


def pruefe_ruhe(u, engine, dauer: float, grund: str):
    """Über ``dauer`` Sekunden: Abzug nicht neu geschrieben, keine neuen
    Stände, keine gemeldeten Übertragungen, Gesamtzähler unverändert."""
    vorher_abzug = abzug_kennung(u)
    vorher_staende = staende(u)
    vorher_total = engine.snapshot()["synced_total"]
    t = time.monotonic()
    time.sleep(dauer)
    assert abzug_kennung(u) == vorher_abzug, (
        f"{grund}: dconf-sicherung.txt wurde in der Ruhephase neu geschrieben")
    neu = sorted(set(staende(u)) - set(vorher_staende))
    assert not neu, f"{grund}: neue ältere Stände in der Ruhephase: {neu[:6]}"
    assert u.log.uebertragen_seit(t) == 0, (
        f"{grund}: Übertragungen in der Ruhephase gemeldet")
    assert engine.snapshot()["synced_total"] == vorher_total, (
        f"{grund}: Zähler „übertragene Dateien“ stieg in der Ruhephase")


# ------------------------------------------------------------------ Tests
def test_ruhe_im_leerlauf(umgebung):
    """Ohne jede Änderung: 15 s lang nichts (Ruhetest, Drossel aus)."""
    engine = umgebung.starte(drossel=0)
    pruefe_ruhe(umgebung, engine, 15, "Leerlauf")


def test_ruhe_nach_einer_dconf_aenderung_ueber_das_drosselende_hinaus(umgebung):
    """Mit Drossel: auch NACH Ablauf des Intervalls keine Schleife
    (im Praxistest begann genau dann die sichtbare Schleife)."""
    u = umgebung
    drossel = 6.0
    engine = u.starte(drossel=drossel)
    u.user.write_bytes(b"[stand-2]\n" + b"c" * 4000)
    warte(lambda: u.ziel_user.read_bytes().startswith(b"[stand-2]")
          and u.ziel_abzug.read_bytes().startswith(b"[stand-2]"),
          drossel + 20, "Änderung am Ziel (spätestens am Drosselende)")
    time.sleep(3 * SETTLE + 2)
    pruefe_ruhe(u, engine, 3 * drossel + 4,
                "nach einer dconf-Änderung über das Drosselende hinaus")


def test_echte_aenderung_ergibt_genau_einen_gemeinsamen_stand(umgebung):
    """Gruppenregel bleibt: eine echte Änderung → je ein älterer Stand
    von user und Abzug mit DEMSELBEN Stempel – und nicht mehr."""
    u = umgebung
    u.starte(drossel=0)
    vorher = staende(u)
    u.user.write_bytes(b"[stand-2]\n" + b"d" * 4000)
    warte(lambda: u.ziel_user.read_bytes().startswith(b"[stand-2]")
          and u.ziel_abzug.read_bytes().startswith(b"[stand-2]"),
          20, "Änderung am Ziel")
    time.sleep(3 * SETTLE + 6)
    neu = sorted(set(staende(u)) - set(vorher))
    user_neu = [n for n in neu if n.startswith("user.v")]
    abzug_neu = [n for n in neu if n.startswith("dconf-sicherung.txt.v")]
    assert len(user_neu) == 1, f"user: {len(user_neu)} neue Stände statt 1: {user_neu[:6]}"
    assert len(abzug_neu) == 1, f"Abzug: {len(abzug_neu)} neue Stände statt 1: {abzug_neu[:6]}"
    assert user_neu[0].rsplit(".v", 1)[1] == abzug_neu[0].rsplit(".v", 1)[1], (
        "user und Abzug haben nicht denselben Stempel")
    assert (u.versionen / user_neu[0]).read_bytes().startswith(b"[stand-1]")


def test_unveraenderter_inhalt_wird_weder_neu_geschrieben_noch_versioniert(umgebung):
    """Nur der Zeitstempel von user ändert sich (Inhalt gleich): kein
    neuer Abzug, kein Stand, keine Übertragung."""
    u = umgebung
    engine = u.starte(drossel=0)
    vorher_abzug = abzug_kennung(u)
    vorher_staende = staende(u)
    t = time.monotonic()
    jetzt = time.time()
    os.utime(u.user, (jetzt, jetzt))
    time.sleep(3 * SETTLE + 4)
    assert abzug_kennung(u) == vorher_abzug, "Abzug trotz gleichem Inhalt neu geschrieben"
    assert staende(u) == vorher_staende, "Stand trotz gleichem Inhalt angelegt"
    assert u.log.uebertragen_seit(t) == 0, "Übertragung trotz gleichem Inhalt gemeldet"
    pruefe_ruhe(u, engine, 6, "nach reinem Zeitstempel-Wechsel")


def test_waehrend_der_drossel_kein_abzug(umgebung):
    """In der Wartezeit der Drossel wird der Abzug nicht geschrieben und
    nichts übertragen; am Intervallende kommt der LETZTE Stand – einmal."""
    u = umgebung
    drossel = 12.0
    engine = u.starte(drossel=drossel)
    vorher_abzug = abzug_kennung(u)
    t0 = time.monotonic()
    u.user.write_bytes(b"[stand-2]\n" + b"e" * 4000)
    time.sleep(SETTLE + 1.5)
    u.user.write_bytes(b"[stand-3]\n" + b"f" * 4000)
    # Bis kurz vor dem frühestmöglichen Intervallende: Ruhe.
    while time.monotonic() - t0 < drossel - 8:
        time.sleep(0.2)
    assert abzug_kennung(u) == vorher_abzug, "Abzug in der Drossel-Wartezeit geschrieben"
    assert u.ziel_user.read_bytes().startswith(b"[stand-1]"), (
        "Baustein in der Drossel-Wartezeit übertragen")
    warte(lambda: u.ziel_user.read_bytes().startswith(b"[stand-3]")
          and u.ziel_abzug.read_bytes().startswith(b"[stand-3]"),
          drossel + 20, "letzter Stand am Intervallende")
    time.sleep(3 * SETTLE + 2)
    pruefe_ruhe(u, engine, drossel + 6, "nach dem Nachlauf")


def test_protokoll_zaehlt_nur_echte_uebertragungen(umgebung):
    """„N übertragen“ nennt nur Dateien, die wirklich kopiert wurden."""
    u = umgebung
    u.starte(drossel=0)
    t = time.monotonic()
    jetzt = time.time()
    for i in range(3):
        os.utime(u.home / "Dokumente" / f"brief{i}.txt", (jetzt, jetzt))
    time.sleep(3 * SETTLE + 3)
    assert u.log.uebertragen_seit(t) == 0, (
        "Dateien mit gleichem Inhalt als „übertragen“ gezählt")
    t = time.monotonic()
    for i in range(2):
        (u.home / "Dokumente" / f"brief{i}.txt").write_text(f"Brief {i} – geändert\n")
    warte(lambda: all((u.ziel / "Dokumente" / f"brief{i}.txt").read_text().endswith("geändert\n")
                      for i in range(2)), 20, "zwei geänderte Briefe am Ziel")
    time.sleep(2)
    assert u.log.uebertragen_seit(t) == 2, (
        f"gemeldet {u.log.uebertragen_seit(t)} übertragen, erwartet 2")
