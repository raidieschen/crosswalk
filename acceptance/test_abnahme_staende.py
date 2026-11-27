"""Abnahmetests Crosswalk – ältere Stände normaler Dateien (0.2.2
Nachtrag 1, erweitert für 0.2.3: Mindestbestand, Stände gelöschter
Dateien, Kollisions-Stempel, Pflegelauf nach Fehler) – gestellt vom
Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Öffentliche Schnittstellen, die genutzt werden:
  SyncEngine(config, state_db, logger), .start(), .stop(), .snapshot(),
  .run_maintenance(), .datei_staende(rel)
  StateDB.stat_set(key, value)
  EngineState
Geprüft wird am Dateisystem: Was liegt nach dem Lauf im Versionsordner
``<Ziel>/.crosswalk/versionen``?
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

from crosswalk.config import Config
from crosswalk.engine import EngineState, SyncEngine
from crosswalk.state import StateDB

LOG = logging.getLogger("abnahme-staende")
STEMPEL = re.compile(r"\.v(\d{8}-\d{6})(?:-\d+)?$")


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
    })
    cfg.update(extra)
    return cfg


def _warte_bis_alles_aktuell(e: SyncEngine, timeout: float = 120) -> None:
    ende = time.time() + timeout
    while time.time() < ende:
        s = e.snapshot()
        if s["state"] == EngineState.IDLE and s["pending"] == 0:
            return
        time.sleep(0.5)
    raise AssertionError(f"Erstlauf nicht fertig: {e.snapshot()['state']}")


def _warte_auf_inhalt(datei: Path, inhalt: str, timeout: float = 30) -> None:
    ende = time.time() + timeout
    while time.time() < ende:
        try:
            if datei.read_text() == inhalt:
                return
        except OSError:
            pass
        time.sleep(0.3)
    raise AssertionError(f"„{inhalt}“ ist nicht am Ziel angekommen")


def _stand_inhalte(versionsordner: Path, name: str) -> list[str]:
    return sorted(
        f.read_text() for f in versionsordner.glob(f"{name}.v*") if f.is_file()
    )


def _stempel(zeitpunkt: datetime) -> str:
    return zeitpunkt.strftime("%Y%m%d-%H%M%S")


# ===================================================== Nachtrag 1, Punkt 1
def test_neuere_staende_werden_nicht_geloescht(tmp_path, monkeypatch):
    """Befund (2.1.2, nachgestellt): prune_versions() löscht die NEUESTEN
    Stände und behält die drei ältesten – ab der vierten Änderung wird
    jeder neue Stand sofort wieder entfernt.

    Erwartung: Eine Datei wird fünfmal geändert. Alle vier dabei
    entstandenen älteren Stände liegen innerhalb der letzten 24 h und
    müssen erhalten bleiben – insbesondere der jüngste."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    ziel.mkdir()
    (home / "Dokumente").mkdir(parents=True)
    quelle = home / "Dokumente" / "brief.odt"
    am_ziel = ziel / "Dokumente" / "brief.odt"
    quelle.write_text("Fassung 0")

    e = SyncEngine(_config(tmp_path, home, ziel), StateDB(tmp_path / "s.db"), LOG)
    e.start()
    try:
        _warte_bis_alles_aktuell(e)
        _warte_auf_inhalt(am_ziel, "Fassung 0")
        for n in range(1, 6):
            time.sleep(1.2)          # eigener Zeitstempel je Stand
            quelle.write_text(f"Fassung {n}")
            _warte_auf_inhalt(am_ziel, f"Fassung {n}")
        time.sleep(2)
    finally:
        e.stop()

    inhalte = _stand_inhalte(ziel / ".crosswalk" / "versionen" / "Dokumente",
                             "brief.odt")
    assert "Fassung 4" in inhalte, (
        f"Der jüngste ältere Stand fehlt. Vorhanden: {inhalte}")
    assert inhalte == [f"Fassung {n}" for n in range(5)], (
        f"Erwartet Fassung 0–4 als ältere Stände, vorhanden: {inhalte}")


# ===================================================== Nachtrag 1, Punkt 2
def test_aeltere_staende_werden_zeitgestaffelt_ausgeduennt(tmp_path, monkeypatch):
    """Normale Dateien: alle Stände der letzten 24 h bleiben; ältere
    Kalendertage innerhalb der Aufbewahrung (Standard 14 Tage) behalten
    je genau einen Stand – den jüngsten des Tages; ältere Stände
    entfallen. Ausgedünnt wird beim Pflegelauf (run_maintenance)."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    (home / "Dokumente").mkdir(parents=True)
    (ziel / "Dokumente").mkdir(parents=True)
    (home / "Dokumente" / "brief.odt").write_text("aktuell")
    (ziel / "Dokumente" / "brief.odt").write_text("aktuell")
    vd = ziel / ".crosswalk" / "versionen" / "Dokumente"
    vd.mkdir(parents=True)

    jetzt = datetime.now().replace(microsecond=0)
    letzte_24h = [jetzt - timedelta(hours=h) for h in (1, 3, 6, 12, 20)]
    tag2 = (jetzt - timedelta(days=2)).replace(minute=0, second=0)
    tag2 = [tag2.replace(hour=h) for h in (8, 12, 18)]
    tag5 = (jetzt - timedelta(days=5)).replace(minute=0, second=0)
    tag5 = [tag5.replace(hour=h) for h in (9, 17)]
    tag20 = [(jetzt - timedelta(days=20)).replace(hour=10, minute=0, second=0)]
    for zp in letzte_24h + tag2 + tag5 + tag20:
        (vd / f"brief.odt.v{_stempel(zp)}").write_text(_stempel(zp))

    e = SyncEngine(_config(tmp_path, home, ziel), StateDB(tmp_path / "s.db"), LOG)
    e.run_maintenance()

    uebrig = sorted(
        m.group(1) for f in vd.glob("brief.odt.v*")
        if (m := STEMPEL.search(f.name))
    )
    erwartet = sorted(
        [_stempel(z) for z in letzte_24h]
        + [_stempel(max(tag2)), _stempel(max(tag5))]
    )
    assert uebrig == erwartet, (
        "Ausdünnung falsch.\n"
        f"  erwartet: {erwartet}\n"
        f"  vorhanden: {uebrig}")


# ========================================================= 0.2.3 – Hilfen
def _engine_ohne_lauf(tmp_path, monkeypatch, **extra):
    """Quelle/Ziel mit einer Datei Dokumente/<name> an beiden Seiten."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    (home / "Dokumente").mkdir(parents=True)
    (ziel / "Dokumente").mkdir(parents=True)
    vd = ziel / ".crosswalk" / "versionen" / "Dokumente"
    vd.mkdir(parents=True)
    e = SyncEngine(_config(tmp_path, home, ziel, **extra),
                   StateDB(tmp_path / "s.db"), LOG)
    return e, home, ziel, vd


def _uebrig(ordner: Path, name: str) -> list[str]:
    return sorted(f.name for f in ordner.glob(f"{name}.v*") if f.is_file())


# ================================================ 0.2.3, Abschnitt 1 (M1)
def test_juengster_aelterer_stand_bleibt_immer(tmp_path, monkeypatch):
    """Mindestbestand: Für jede Datei, die am Ziel noch existiert, bleibt
    ihr jüngster älterer Stand erhalten – egal wie alt. Ein vor drei
    Wochen versehentlich überschriebenes Dokument muss zurückholbar
    bleiben."""
    e, home, ziel, vd = _engine_ohne_lauf(tmp_path, monkeypatch)
    for seite in (home, ziel):
        (seite / "Dokumente" / "steuer.ods").write_text("aktuell")
    jetzt = datetime.now().replace(microsecond=0)
    alt = [jetzt - timedelta(days=d) for d in (20, 25, 40)]
    for zp in alt:
        (vd / f"steuer.ods.v{_stempel(zp)}").write_text(_stempel(zp))

    e.run_maintenance()

    assert _uebrig(vd, "steuer.ods") == [f"steuer.ods.v{_stempel(alt[0])}"], (
        "Genau der jüngste ältere Stand (vor 20 Tagen) muss bleiben, "
        f"vorhanden: {_uebrig(vd, 'steuer.ods')}")


def test_mindestbestand_haelt_keine_zusaetzlichen_staende_fest(
        tmp_path, monkeypatch):
    """Gegenprobe: Liegt ein jüngerer Stand innerhalb der Frist vor,
    gilt die gewöhnliche Tages-Regel – der Mindestbestand hält dann
    KEINE zusätzlichen alten Stände fest."""
    e, home, ziel, vd = _engine_ohne_lauf(tmp_path, monkeypatch)
    for seite in (home, ziel):
        (seite / "Dokumente" / "brief.odt").write_text("aktuell")
    jetzt = datetime.now().replace(microsecond=0)
    neu = jetzt - timedelta(days=3)
    alt = jetzt - timedelta(days=30)
    for zp in (neu, alt):
        (vd / f"brief.odt.v{_stempel(zp)}").write_text(_stempel(zp))

    e.run_maintenance()

    assert _uebrig(vd, "brief.odt") == [f"brief.odt.v{_stempel(neu)}"]


# ================================================ 0.2.3, Abschnitt 1 (M2)
def test_staende_geloeschter_dateien_folgen_der_papierkorbfrist(
        tmp_path, monkeypatch):
    """Ist die Datei am Ziel gelöscht, gilt der Mindestbestand NICHT
    unbegrenzt: Ihr jüngster älterer Stand bleibt bis zum Ende der
    Papierkorb-Frist (trash_days) – auch wenn er älter als version_days
    ist –, danach entfällt er. Weitere Stände folgen der Tages-Regel."""
    e, home, ziel, vd = _engine_ohne_lauf(
        tmp_path, monkeypatch, version_days=14, trash_days=30)
    jetzt = datetime.now().replace(microsecond=0)
    g20, g22 = (jetzt - timedelta(days=d) for d in (20, 22))
    for zp in (g20, g22):
        (vd / f"geloescht.odt.v{_stempel(zp)}").write_text(_stempel(zp))
    g35 = jetzt - timedelta(days=35)
    (vd / f"uralt.odt.v{_stempel(g35)}").write_text("x")

    e.run_maintenance()

    assert _uebrig(vd, "geloescht.odt") == [f"geloescht.odt.v{_stempel(g20)}"], (
        f"vorhanden: {_uebrig(vd, 'geloescht.odt')}")
    assert _uebrig(vd, "uralt.odt") == [], (
        "Stand einer gelöschten Datei jenseits der Papierkorb-Frist muss weg")


# ================================================ 0.2.3, Abschnitt 2
def test_kollisions_stempel_werden_erkannt(tmp_path, monkeypatch):
    """Zwei Stände in derselben Sekunde heißen …vSTEMPEL und
    …vSTEMPEL-1. Beide sind vollwertige Stände: Sie erscheinen in der
    Zeitleiste, werden ausgedünnt und laufen ab. Bei gleichem Stempel
    ist das höhere Suffix der jüngere Stand."""
    e, home, ziel, vd = _engine_ohne_lauf(tmp_path, monkeypatch)
    for seite in (home, ziel):
        (seite / "Dokumente" / "a.odt").write_text("aktuell")
    jetzt = datetime.now().replace(microsecond=0)
    frisch = _stempel(jetzt - timedelta(hours=2))
    t5 = _stempel(jetzt - timedelta(days=5, hours=1))
    t40 = _stempel(jetzt - timedelta(days=40))
    namen = [f"a.odt.v{frisch}", f"a.odt.v{frisch}-1",
             f"a.odt.v{t5}", f"a.odt.v{t5}-1", f"a.odt.v{t40}-1"]
    for n in namen:
        (vd / n).write_text(n)

    e.run_maintenance()

    assert _uebrig(vd, "a.odt") == sorted(
        [f"a.odt.v{frisch}", f"a.odt.v{frisch}-1", f"a.odt.v{t5}-1"]), (
        f"vorhanden: {_uebrig(vd, 'a.odt')}")
    angeboten = sorted(s.file.name for s in e.datei_staende("Dokumente/a.odt"))
    assert angeboten == _uebrig(vd, "a.odt"), (
        f"Zeitleiste bietet {angeboten}, im Ordner liegt {_uebrig(vd, 'a.odt')}")


def test_kollisions_stempel_im_papierkorb_laufen_ab(tmp_path, monkeypatch):
    e, home, ziel, vd = _engine_ohne_lauf(tmp_path, monkeypatch, trash_days=30)
    pk = ziel / ".crosswalk" / "papierkorb" / "Dokumente"
    pk.mkdir(parents=True)
    jetzt = datetime.now().replace(microsecond=0)
    alt = _stempel(jetzt - timedelta(days=40))
    neu = _stempel(jetzt - timedelta(days=2))
    for n in (f"x.odt.d{alt}", f"x.odt.d{alt}-1", f"y.odt.d{neu}-1"):
        (pk / n).write_text(n)

    e.run_maintenance()

    assert sorted(f.name for f in pk.glob("*")) == [f"y.odt.d{neu}-1"]


# ================================================ 0.2.3, Abschnitt 3
def test_fehlgeschlagener_pflegelauf_laeuft_nicht_im_dauerlauf(
        tmp_path, monkeypatch):
    """Scheitert der tägliche Pflegelauf, darf er nicht bei jedem
    Schleifendurchlauf neu starten (jeder Versuch durchläuft das ganze
    Netzlaufwerk). Erwartung: höchstens ein Versuch in 15 s; die
    Sicherung neuer Dateien läuft trotzdem weiter."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    (home / "Dokumente").mkdir(parents=True)
    ziel.mkdir()
    db = StateDB(tmp_path / "s.db")
    db.stat_set("last_maintenance", str(time.time() - 25 * 3600))
    e = SyncEngine(_config(tmp_path, home, ziel), db, LOG)
    versuche = []

    def kaputt():
        versuche.append(time.time())
        raise OSError("Netzlaufwerk-Fehler (simuliert)")

    monkeypatch.setattr(e, "run_maintenance", kaputt)
    e.start()
    try:
        time.sleep(15)
        (home / "Dokumente" / "neu.txt").write_text("neu")
        _warte_auf_inhalt(ziel / "Dokumente" / "neu.txt", "neu")
    finally:
        e.stop()
    assert len(versuche) == 1, (
        f"{len(versuche)} Pflegelauf-Versuche in 15 s – erwartet genau 1")
