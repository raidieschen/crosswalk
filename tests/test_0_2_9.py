"""0.2.9: Fehlerbehandlung bei dauerhaft nicht übertragbaren Dateien (F1).

Ein scheiternder Auftrag darf den Durchgang nicht mehr stoppen:
Dateifehler → Wartezeitstaffel (1/5/30/120 min) bis zum Parken nach
dem 5. Versuch; globale Zielfehler (Ziel voll, Mount weg, 10er-Serie)
→ Durchgang endet mit „Fehler" OHNE angerechnete Fehlversuche.
Geparkte Problemdateien kommen über Änderung, „Erneut versuchen" oder
den täglichen Pflegelauf zurück – nie über eine Dauerschleife.

Die Tests folgen den 14 Abnahmepunkten des Arbeitsauftrags 0.2.9.
Wo Zeit im Spiel ist, arbeitet eine Uhr-Attrappe (time.time gepatcht)
oder die verkürzte Staffel (0, 0, 0, 0) – niemals echtes Warten.
"""
from __future__ import annotations

import errno
import logging
import os
import sqlite3
import time
from pathlib import Path

import pytest

import crosswalk.engine as engine_mod
from crosswalk.config import Config
from crosswalk.engine import EngineState, SyncEngine
from crosswalk.state import OP_UPSERT, StateDB

log = logging.getLogger("test")

ALT_SEKUNDEN = 100  # Dateien „altern" lassen, damit _is_stable nicht wartet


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
                "selection_mode": "folder",
            }
        )
        cfg.update(overrides)
        engine = SyncEngine(
            cfg, StateDB(tmp_path / f"s_{time.time_ns()}.db"), log)
        engines.append(engine)
        return engine

    yield src, dst, make
    for engine in engines:
        engine.stop()


def schreibe(src: Path, rel: str, inhalt: str = "x", alter: float | None = None):
    """Datei anlegen und altern, damit die Stabilitätsprüfung nicht wartet."""
    p = src / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(inhalt, encoding="utf-8")
    alt = (alter if alter is not None else time.time()) - ALT_SEKUNDEN
    os.utime(p, (alt, alt))
    return p


@pytest.fixture()
def defekt(monkeypatch):
    """_atomic_copy wirft EACCES für die Dateien in diesem Set.

    Das Set ist mutierbar: defekt.update({...}) macht Dateien kaputt,
    defekt.clear() „heilt" sie – OHNE Patches zu stapeln."""
    namen: set[str] = set()
    original = SyncEngine._atomic_copy

    def boom(self, source_file, target_file, rel, store, stamp=None):
        if rel in namen:
            raise PermissionError(errno.EACCES, "Permission denied")
        return original(self, source_file, target_file, rel, store, stamp=stamp)

    monkeypatch.setattr(SyncEngine, "_atomic_copy", boom)
    return namen


def staffel_null(monkeypatch):
    """Wartezeitstaffel auf 0 – Wiederholversuche sind sofort fällig."""
    monkeypatch.setattr(engine_mod, "_STAFFEL_SEKUNDEN", (0, 0, 0, 0))


def parke_durch(engine, rel: str, dst: Path) -> None:
    """Lässt eine Datei bis zum Parken durchlaufen (Staffel 0 aktiv)."""
    engine.state_db.enqueue(rel, OP_UPSERT)
    engine._flush_queue()
    eintrag = engine.state_db.fehler_status(rel)
    assert eintrag is not None and eintrag["geparkt"] == 1, (
        f"{rel} sollte geparkt sein: {eintrag}")


# ------------------------------------------------------------ Prüfung 1
def test_eine_abgelehnte_datei_blockiert_den_rest_nicht(setup, monkeypatch, defekt):
    """20 Dateien, eine ohne Leserecht: 19 landen, 1 wird geparkt –
    Hinweis-Zustand statt „Fehler"."""
    src, dst, make = setup
    staffel_null(monkeypatch)
    for i in range(20):
        schreibe(src, f"datei_{i:02d}.txt", f"inhalt {i}")
    defekt.add("datei_07.txt")
    engine = make()

    engine._full_scan()  # Erstabgleich reiht alles ein
    engine._flush_queue()

    gelandet = sorted(p.name for p in dst.glob("*.txt"))
    assert gelandet == [f"datei_{i:02d}.txt" for i in range(20) if i != 7]
    fehler = engine.state_db.fehler_status("datei_07.txt")
    assert fehler is not None and fehler["geparkt"] == 1
    assert fehler["attempts"] == 5
    # Hinweis-Zustand: KEIN globaler Fehler, Problemdatei im Snapshot.
    assert engine.snapshot()["state"] != EngineState.ERROR
    probleme = engine.snapshot()["problemdateien"]
    assert len(probleme) == 1
    assert probleme[0]["rel_path"] == "datei_07.txt"
    assert probleme[0]["grund"] == "Keine Leseberechtigung"
    # Geparkte zählen nicht als ausstehend (2.5).
    assert engine.snapshot()["pending"] == 0
    assert engine.state_db.pending_count() == 1  # Zeile bleibt erhalten


# ------------------------------------------------------------ Prüfung 2
def test_wartezeitstaffel_und_protokollbegrenzung(setup, monkeypatch, caplog, defekt):
    """Staffel 0/+1/+5/+30/+120 min bis zum Parken; höchstens 6
    Protokollzeilen (5 Versuche + 1 Parkzeile); keine Versuche
    vor Fälligkeit."""
    src, dst, make = setup
    jetzt = [1_700_000_000.0]
    monkeypatch.setattr(time, "time", lambda: jetzt[0])
    schreibe(src, "blocker.txt", "geheim", alter=jetzt[0])
    defekt.add("blocker.txt")
    engine = make()
    engine.state_db.enqueue("blocker.txt", OP_UPSERT)

    erwartete_pausen = [60, 300, 1800, 7200]
    t = jetzt[0]
    with caplog.at_level(logging.WARNING):
        for versuch, pause in enumerate(erwartete_pausen, start=1):
            engine._flush_queue()
            status = engine.state_db.fehler_status("blocker.txt")
            assert status is not None
            assert status["attempts"] == versuch
            assert status["geparkt"] == 0
            assert status["naechster_versuch"] == pytest.approx(t + pause)
            # Eine Sekunde VOR Fälligkeit: kein neuer Versuch.
            jetzt[0] = t + pause - 1
            engine._flush_queue()
            status = engine.state_db.fehler_status("blocker.txt")
            assert status["attempts"] == versuch
            # Fällig: nächster Versuch.
            t += pause
            jetzt[0] = t
        # Fällig: 5. Versuch → parken.
        engine._flush_queue()
        status = engine.state_db.fehler_status("blocker.txt")
        assert status["geparkt"] == 1
        assert status["naechster_versuch"] is None

    zeilen = [
        z for z in caplog.text.splitlines() if "blocker.txt" in z
    ]
    assert len(zeilen) <= 6, f"zu viele Protokollzeilen: {len(zeilen)}"
    assert any("Versuch 1/5" in z for z in zeilen)
    assert any("Versuch 5/5" in z for z in zeilen)
    assert any("als Problemdatei geparkt" in z for z in zeilen)
    assert any("nächster Versuch" in z for z in zeilen)


# ------------------------------------------------------------ Prüfung 3
def test_geparkte_datei_aenderung_setzt_zurueck_ereignis(setup, monkeypatch, defekt):
    """Geparkte Datei wird geändert (Ereignis) → Zähler 0, sofort
    versucht; bei Erfolg ist sie raus."""
    src, dst, make = setup
    staffel_null(monkeypatch)
    schreibe(src, "klemmt.txt", "alt")
    defekt.add("klemmt.txt")
    engine = make()
    parke_durch(engine, "klemmt.txt", dst)

    # Ereignis-Pfad (Settler) – ohne echte Dateisystem-Überwachung
    # direkt über notify_changed ausgelöst.
    schreibe(src, "klemmt.txt", "neu und länger")
    defekt.clear()  # Fehler aufgehoben
    engine.notify_changed(str(src / "klemmt.txt"))
    # Settler manuell ausführen: due-Eintrag steht nach notify_changed.
    due = [rel for rel, _ in list(engine._settle_due.items())]
    engine._settle_due.clear()
    engine.state_db.enqueue_many(
        [(rel, OP_UPSERT) for rel in due], reset_fehler=True)
    status = engine.state_db.fehler_status("klemmt.txt")
    assert status is None or status["attempts"] == 0, \
        "Änderung muss den Zähler auf 0 setzen"
    engine._flush_queue()
    assert (dst / "klemmt.txt").read_text() == "neu und länger"
    assert engine.state_db.fehler_status("klemmt.txt") is None
    assert engine.snapshot()["problemdateien"] == []


def test_geparkte_datei_aenderung_ueber_abgleich(setup, monkeypatch, defekt):
    """Der Abgleich stellt eine geänderte Größe/Zeit fest → Zähler 0;
    UNVERÄNDERTE Problemdateien werden dagegen nicht neu eingereiht."""
    src, dst, make = setup
    staffel_null(monkeypatch)
    schreibe(src, "aendert.txt", "alt")
    schreibe(src, "bleibt.txt", "unveraendert")
    defekt.update({"aendert.txt", "bleibt.txt"})
    engine = make()
    parke_durch(engine, "aendert.txt", dst)
    parke_durch(engine, "bleibt.txt", dst)

    schreibe(src, "aendert.txt", "jetzt anders und laenger")
    defekt.clear()  # Fehler aufgehoben
    engine._full_scan()  # Abgleich erkennt die Änderung
    # „bleibt.txt" darf NICHT neu eingereiht worden sein (Parken bleibt).
    status = engine.state_db.fehler_status("bleibt.txt")
    assert status is not None and status["geparkt"] == 1
    assert status["attempts"] == 5  # kein Reset
    # „aendert.txt" wurde zurückgesetzt und ist sofort fällig.
    status = engine.state_db.fehler_status("aendert.txt")
    assert status is None or status["attempts"] == 0
    engine._flush_queue()
    assert (dst / "aendert.txt").read_text() == "jetzt anders und laenger"


# ------------------------------------------------------------ Prüfung 4
def test_erneut_versuchen_einzeln_und_alle(setup, monkeypatch, defekt):
    """„Erneut versuchen" setzt den Zähler auf 0 – einzeln und für alle."""
    src, dst, make = setup
    staffel_null(monkeypatch)
    schreibe(src, "eins.txt", "1")
    schreibe(src, "zwei.txt", "2")
    defekt.update({"eins.txt", "zwei.txt"})
    engine = make()
    parke_durch(engine, "eins.txt", dst)
    parke_durch(engine, "zwei.txt", dst)
    assert len(engine.snapshot()["problemdateien"]) == 2

    defekt.clear()  # Fehler aufgehoben
    engine.retry_problemdatei("eins.txt")
    status = engine.state_db.fehler_status("eins.txt")
    assert status is None or (status["attempts"] == 0
                              and status["geparkt"] == 0)
    engine._flush_queue()
    assert (dst / "eins.txt").is_file()
    assert len(engine.snapshot()["problemdateien"]) == 1

    engine.retry_alle_problemdateien()
    engine._flush_queue()
    assert (dst / "zwei.txt").is_file()
    assert engine.snapshot()["problemdateien"] == []


# ------------------------------------------------------------ Prüfung 5
def test_pflegelauf_versucht_genau_einmal_ohne_neue_staffel(
        setup, monkeypatch, caplog, defekt):
    """Der Pflegelauf versucht jede Problemdatei genau einmal:
    Erfolg → raus; Misserfolg → bleibt geparkt, KEINE neue Staffel."""
    src, dst, make = setup
    staffel_null(monkeypatch)
    schreibe(src, "pflege_kaputt.txt", "a")
    schreibe(src, "pflege_heil.txt", "b")
    defekt.update({"pflege_kaputt.txt", "pflege_heil.txt"})
    engine = make()
    parke_durch(engine, "pflege_kaputt.txt", dst)
    parke_durch(engine, "pflege_heil.txt", dst)

    # Nur eine der beiden wird „geheilt".
    defekt.clear()
    defekt.add("pflege_kaputt.txt")
    with caplog.at_level(logging.WARNING):
        engine.run_maintenance()

    heil = engine.state_db.fehler_status("pflege_heil.txt")
    assert heil is None, "Erfolg im Pflegelauf muss die Datei lösen"
    assert (dst / "pflege_heil.txt").is_file()

    kaputt = engine.state_db.fehler_status("pflege_kaputt.txt")
    assert kaputt is not None and kaputt["geparkt"] == 1
    assert kaputt["attempts"] == 5, "kein zusätzlicher Versuchszähler"
    assert kaputt["naechster_versuch"] is None, "keine neue Staffel"
    assert kaputt["letzter_versuch"] is not None
    pflege_zeilen = [
        z for z in caplog.text.splitlines()
        if "Pflegelauf: Problemdatei" in z and "pflege_kaputt.txt" in z
    ]
    assert len(pflege_zeilen) == 1


# ------------------------------------------------------------ Prüfung 6
def test_ziel_ungesund_globaler_fehler_ohne_fehlversuche(setup, monkeypatch):
    """Ziel-Fehlernummer (ENOSPC) → globaler Fehler: Durchgang endet,
    KEIN Fehlversuch angerechnet, Queue vollständig; nach Erholung
    läuft alles durch."""
    src, dst, make = setup
    for i in range(5):
        schreibe(src, f"f{i}.txt", f"{i}")
    original = SyncEngine._atomic_copy

    def voll(self, source_file, target_file, rel, store, stamp=None):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(SyncEngine, "_atomic_copy", voll)
    engine = make()
    engine.state_db.enqueue("f0.txt", OP_UPSERT)
    engine._flush_queue()
    assert engine.snapshot()["state"] == EngineState.ERROR
    # Kein Fehlversuch angerechnet, Auftrag vollständig erhalten.
    status = engine.state_db.fehler_status("f0.txt")
    assert status is None, f"globaler Fehler darf nichts anrechnen: {status}"
    assert engine.state_db.pending_count() == 1

    # Nach Erholung läuft alles.
    monkeypatch.setattr(SyncEngine, "_atomic_copy", original)
    engine._set_state(EngineState.IDLE)
    engine._flush_queue()
    assert (dst / "f0.txt").is_file()
    assert engine.state_db.pending_count() == 0


def test_fehler_einstufen_prueft_zielgesundheit(setup, monkeypatch):
    """Unbekannte Fehler: Ziel gesund → Dateifehler; Ziel krank →
    global. Und: ENOENT bei verschwundener Quelle → kein Fehler."""
    src, dst, make = setup
    engine = make()
    quelle = schreibe(src, "q.txt", "x")

    monkeypatch.setattr(engine, "target_available", lambda: True)
    eio = OSError(errno.EIO, "Input/output error")
    assert engine._fehler_einstufen(eio, quelle) == "datei"
    monkeypatch.setattr(engine, "target_available", lambda: False)
    assert engine._fehler_einstufen(eio, quelle) == "global"
    # Bekannte Ziel-Fehlernummern sind immer global.
    for nr in (errno.ENOSPC, errno.EDQUOT, errno.ESTALE, errno.ENOTCONN,
               errno.EHOSTDOWN, errno.ETIMEDOUT, errno.EROFS):
        assert engine._fehler_einstufen(OSError(nr, "x"), quelle) == "global"
    # Quelle während der Übertragung verschwunden → kein Fehler.
    quelle.unlink()
    enoent = FileNotFoundError(errno.ENOENT, "No such file or directory")
    assert engine._fehler_einstufen(enoent, quelle) == "quelle_weg"
    # Kein Dateisystemfehler → lieber global stoppen als falsch parken.
    assert engine._fehler_einstufen(ValueError("bug"), quelle) == "global"


# ------------------------------------------------------------ Prüfung 7
def test_sicherheitsnetz_zehn_verschiedene_ohne_erfolg(setup, monkeypatch, defekt):
    """10 verschiedene Dateien hintereinander ohne Erfolg → globaler
    Fehler; die angerechneten Fehlversuche der Serie werden
    zurückgenommen. Ein Erfolg dazwischen unterbricht die Serie."""
    src, dst, make = setup
    namen = [f"s{i:02d}.txt" for i in range(10)]
    for n in namen:
        schreibe(src, n, "x")
    defekt.update(namen)
    engine = make()
    for n in namen:
        engine.state_db.enqueue(n, OP_UPSERT)
    engine._flush_queue()

    assert engine.snapshot()["state"] == EngineState.ERROR
    assert engine.state_db.pending_count() == 10, "Queue bleibt vollständig"
    for n in namen:
        status = engine.state_db.fehler_status(n)
        assert status is None or (
            status["attempts"] == 0 and status["geparkt"] == 0
            and status["naechster_versuch"] is None
        ), f"Fehlversuch nicht zurückgenommen: {n}: {status}"


def test_sicherheitsnetz_erfolg_unterbricht_serie(setup, monkeypatch, defekt):
    """9 Fehler + 1 Erfolg + 9 Fehler → das Netz löst NICHT aus."""
    src, dst, make = setup
    fehler_namen = [f"bad{i:02d}.txt" for i in range(9)]
    for n in fehler_namen:
        schreibe(src, n, "x")
    schreibe(src, "gut.txt", "ok")
    defekt.update(fehler_namen)
    engine = make()
    for n in fehler_namen + ["gut.txt"]:
        engine.state_db.enqueue(n, OP_UPSERT)
    engine._flush_queue()
    assert engine.snapshot()["state"] != EngineState.ERROR
    assert (dst / "gut.txt").is_file()
    # Und die Serie beginnt nach dem Erfolg neu: noch 9 Fehler ohne
    # Erfolg → immer noch kein Auslösen (erst 10 in Folge).
    for n in fehler_namen:
        engine.state_db.enqueue(n, OP_UPSERT, reset_fehler=True)
    engine._flush_queue()
    assert engine.snapshot()["state"] != EngineState.ERROR


def test_sicherheitsnetz_nimmt_serien_parken_zurueck(setup, monkeypatch, defekt):
    """Erreicht eine Datei mitten in einer 10er-Serie ihren 5. Versuch
    und parkt, hebt das Netz dieses Parken wieder auf: Das Parken
    beruhte auf Fehlversuchen, die bei gestörtem Ziel ungerecht waren.
    Der Zählerstand von vor der Serie (hier 4) bleibt erhalten."""
    src, dst, make = setup
    engine = make()
    schreibe(src, "spaet.txt", "x")
    engine.state_db.enqueue("spaet.txt", OP_UPSERT)
    # Vier frühere Fehlversuche ohne Serie vorgeben (direkter Eingriff
    # in die Zustandsdatenbank erspart vier Durchgänge mit Uhr-Attrappe).
    item_id = engine.state_db.peek_batch(1)[0].id
    for _ in range(4):
        assert engine.state_db.fail_datei(item_id, "13: Permission denied", 0) < 5

    namen = [f"s{i:02d}.txt" for i in range(9)]
    for n in namen:
        schreibe(src, n, "x")
        engine.state_db.enqueue(n, OP_UPSERT)
    defekt.update(namen + ["spaet.txt"])
    engine._flush_queue()  # 9× 1 Fehler, dann der 5. von spaet.txt

    assert engine.snapshot()["state"] == EngineState.ERROR
    status = engine.state_db.fehler_status("spaet.txt")
    assert status is not None
    assert status["geparkt"] == 0, "Serien-Parken wurde nicht aufgehoben"
    assert status["attempts"] == 4, (
        f"nur der Serien-Versuch darf zurückgenommen werden: {status}")


# ------------------------------------------------------------ Prüfung 8
def test_quelle_verschwindet_waehrend_uebertragung(setup, monkeypatch):
    """Verschwindet die Quelle mitten in der Übertragung (ENOENT),
    ist das KEIN Fehler: kein Fehlversuch, keine Problemdatei, der
    Auftrag wird über den bestehenden Weg erledigt."""
    src, dst, make = setup
    schreibe(src, "fluechtig.txt", "weg")

    def weg(self, source_file, target_file, rel, store, stamp=None):
        source_file.unlink()
        raise FileNotFoundError(errno.ENOENT, "No such file or directory")

    monkeypatch.setattr(SyncEngine, "_atomic_copy", weg)
    engine = make()
    engine.state_db.enqueue("fluechtig.txt", OP_UPSERT)
    engine._flush_queue()
    assert engine.state_db.fehler_status("fluechtig.txt") is None
    assert engine.state_db.pending_count() == 0, "Auftrag erledigt (ack)"
    assert engine.snapshot()["state"] != EngineState.ERROR
    assert engine.snapshot()["problemdateien"] == []


# ------------------------------------------------------------ Prüfung 9
def test_fortschritt_hundert_prozent_bei_problemdatei(setup, monkeypatch, defekt):
    """Geparkte Dateien fallen aus Zähler UND Nenner: Der Balken
    erreicht 100 %, sobald alles andere gelandet ist – und fällt
    nie zurück."""
    src, dst, make = setup
    staffel_null(monkeypatch)
    schreibe(src, "ok1.bin", "1" * 1000)
    schreibe(src, "ok2.bin", "2" * 2000)
    schreibe(src, "kaputt.bin", "3" * 3000)
    defekt.add("kaputt.bin")
    engine = make()

    anteile: list[float] = []

    def beobachter(snap):
        f = snap.get("fortschritt")
        if f and f["phase"] == "abgleich" and f["bytes_gesamt"]:
            anteile.append(f["bytes_erledigt"] / f["bytes_gesamt"])

    engine.add_listener(beobachter)
    engine._lauf_beginnen()
    assert engine._lauf_zaehlen(src)
    engine._lauf_abgleich_beginnen()
    for rel in ("ok1.bin", "ok2.bin", "kaputt.bin"):
        engine.state_db.enqueue(rel, OP_UPSERT)
    # Staffel 0: der Lauf treibt die Problemdatei in einem Rutsch bis
    # zum Parken (5 Versuche), die beiden gesunden landen sofort.
    engine._flush_queue()
    f = engine.snapshot()["fortschritt"]
    assert f is not None and f["phase"] == "fertig"
    assert f["bytes_erledigt"] == f["bytes_gesamt"] == 3000
    assert f["dateien_erledigt"] == f["dateien_gesamt"] == 2
    # Nie zurück: die gesammelten Anteile steigen monoton, und
    # zwischendurch war der Balken unter 100 % (Problemdatei offen).
    assert anteile, "keine Zwischenstände beobachtet"
    assert all(b >= a for a, b in zip(anteile, anteile[1:]))
    assert anteile[0] < 1.0


# ----------------------------------------------------------- Prüfung 10
def test_neustart_erhaelt_zaehler_wartezeit_parkstatus(
        setup, monkeypatch, tmp_path, defekt):
    """Nach einem Neustart gelten Zähler, Wartezeit und Parkstatus
    weiter – es gibt KEINEN Sofortversuch aller Aufträge."""
    src, dst, make = setup
    jetzt = [time.time()]
    monkeypatch.setattr(time, "time", lambda: jetzt[0])
    schreibe(src, "wartet.txt", "w")
    schreibe(src, "geparkt.txt", "g")
    defekt.update({"wartet.txt", "geparkt.txt"})
    engine = make()
    db_path = engine.state_db._db_path

    # „wartet.txt": genau 1 Fehlversuch (Staffel 60 s).
    engine.state_db.enqueue("wartet.txt", OP_UPSERT)
    engine._flush_queue()
    status = engine.state_db.fehler_status("wartet.txt")
    assert status["attempts"] == 1
    assert status["naechster_versuch"] == pytest.approx(jetzt[0] + 60)

    # „geparkt.txt": bis zum Parken treiben.
    monkeypatch.setattr(engine_mod, "_STAFFEL_SEKUNDEN", (0, 0, 0, 0))
    engine.state_db.enqueue("geparkt.txt", OP_UPSERT)
    engine._flush_queue()
    assert engine.state_db.fehler_status("geparkt.txt")["geparkt"] == 1

    engine.stop()
    engine.state_db.close()

    # Neustart: neue Engine mit derselben Datenbank.
    cfg2 = Config(path=tmp_path / "cfg_neustart.json")
    cfg2.update(engine.config._data)
    engine2 = SyncEngine(cfg2, StateDB(db_path), log)
    try:
        # Kein Sofortversuch: die Wartefrist läuft noch, geparkt bleibt.
        assert engine2.state_db.peek_batch(50) == []
        engine2._flush_queue()
        assert engine2.state_db.fehler_status("wartet.txt")["attempts"] == 1
        geparkt = engine2.state_db.fehler_status("geparkt.txt")
        assert geparkt["geparkt"] == 1 and geparkt["attempts"] == 5
        assert engine2.snapshot()["problemdateien"]
    finally:
        engine2.stop()
        engine2.state_db.close()


# ----------------------------------------------------------- Prüfung 11
def test_nas_kopie_und_aeltere_staende_bleiben_unberuehrt(setup, monkeypatch, defekt):
    """Die vorhandene Kopie und ältere Stände einer Problemdatei
    bleiben unangetastet – kein Löschen, kein Papierkorb, kein
    Ausdünnen unter den Mindestbestand."""
    src, dst, make = setup
    staffel_null(monkeypatch)
    schreibe(src, "wichtig.txt", "stand eins")
    engine = make()
    engine.state_db.enqueue("wichtig.txt", OP_UPSERT)
    engine._flush_queue()
    assert (dst / "wichtig.txt").read_text() == "stand eins"

    # Zweite Version → der erste Stand wird als älterer Stand abgelegt.
    schreibe(src, "wichtig.txt", "stand zwei")
    engine.state_db.enqueue("wichtig.txt", OP_UPSERT)
    engine._flush_queue()
    assert (dst / "wichtig.txt").read_text() == "stand zwei"
    staende_vorher = engine.state_db.staende_alle()
    assert any(s["rel_path"] == "wichtig.txt" for s in staende_vorher)

    # Jetzt wird die Datei zur Problemdatei (dritter Stand scheitert).
    schreibe(src, "wichtig.txt", "stand drei")
    defekt.add("wichtig.txt")
    parke_durch(engine, "wichtig.txt", dst)

    # Kopie und ältere Stände unverändert, Papierkorb leer.
    assert (dst / "wichtig.txt").read_text() == "stand zwei"
    assert engine.state_db.staende_alle() == staende_vorher
    assert not any(
        s["art"] == "papierkorb" for s in engine.state_db.staende_alle()
    )
    # Auch der Pflegelauf (mit Ausdünnung) rührt nichts an.
    engine.run_maintenance()
    assert (dst / "wichtig.txt").read_text() == "stand zwei"
    assert engine.state_db.staende_alle() == staende_vorher


# ----------------------------------------------------------- Prüfung 12
def test_migration_einer_0_2_8_datenbank(tmp_path):
    """Eine Datenbank aus 0.2.8 (queue ohne die neuen Spalten) wird
    verlustfrei nachgerüstet; Alt-Aufträge sind sofort fällig."""
    db_path = tmp_path / "alt.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE queue ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " rel_path TEXT NOT NULL,"
        " op TEXT NOT NULL,"
        " queued_at REAL NOT NULL,"
        " attempts INTEGER NOT NULL DEFAULT 0)"
    )
    conn.execute(
        "INSERT INTO queue (rel_path, op, queued_at, attempts)"
        " VALUES ('alt.txt', 'upsert', 1.0, 3)"
    )
    conn.commit()
    conn.close()

    db = StateDB(db_path)
    try:
        spalten = {
            row[1]
            for row in db._conn.execute("PRAGMA table_info(queue)").fetchall()
        }
        for neu in ("naechster_versuch", "geparkt", "letzter_fehler",
                    "letzter_versuch", "src_size", "src_mtime"):
            assert neu in spalten, f"Spalte {neu} fehlt nach Migration"
        batch = db.peek_batch(10)
        assert len(batch) == 1
        assert batch[0].rel_path == "alt.txt"
        assert batch[0].attempts == 3, "alter Zähler bleibt erhalten"
        assert batch[0].geparkt == 0
        assert batch[0].naechster_versuch is None  # sofort fällig
    finally:
        db.close()


# ----------------------------------------------------------- Prüfung 13
@pytest.mark.slow
def test_last_erstsicherung_mit_50_problemdateien(setup, monkeypatch, defekt):
    """Lastnachweis: Erstsicherung von 10.000 Dateien mit 50
    Problemdateien – alle anderen landen, das Protokoll bleibt
    begrenzt, der Lauf endet ohne Dauerschleife."""
    src, dst, make = setup
    staffel_null(monkeypatch)
    kaputt = {f"ordner_{i % 10}/kaputt_{i}.txt" for i in range(50)}
    for i in range(10_000):
        schreibe(src, f"ordner_{i % 10}/datei_{i}.txt", f"{i}")
    for rel in kaputt:
        schreibe(src, rel, "kaputt")
    defekt.update(kaputt)
    engine = make()

    engine._full_scan()
    engine._flush_queue()  # Staffel 0 → alle Versuche in einem Lauf

    gelandet = sum(1 for _ in dst.rglob("*.txt"))
    assert gelandet == 10_000, "alle gesunden Dateien müssen landen"
    probleme = engine.snapshot()["problemdateien"]
    assert len(probleme) == 50
    assert engine.snapshot()["state"] != EngineState.ERROR
    assert engine.snapshot()["pending"] == 0
    # Durchgang ist zu Ende: kein fälliger Auftrag mehr in der Queue.
    assert engine.state_db.peek_batch(10) == []
