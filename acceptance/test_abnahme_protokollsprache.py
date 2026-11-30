"""Abnahmetests Crosswalk 1.0.3 – das Protokoll spricht die eingestellte
Sprache; Schlussmeldung von install.sh – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befund (Stefan, 27.11.2026): Die Oberfläche spricht seit 0.3.0 vier
Sprachen, das Protokoll (Reiter „Protokoll“, Logdatei) bleibt deutsch.
Wer Englisch, Französisch oder Spanisch eingestellt hat, liest im
Protokoll trotzdem Deutsch.

Soll: Jede Protokollmeldung läuft über die Kataloge (``_()``) und
erscheint in der aktiven Sprache. Die deutschen Texte bleiben wortgleich
(sie sind die msgids, und Abnahmetests werten sie aus). Platzhalter
bleiben positionell (``%s``/``%d``), in derselben Reihenfolge.
Die Sprache ist aktiv, bevor die erste Protokollzeile geschrieben wird.

Öffentliche Schnittstellen, die genutzt werden:
  crosswalk.i18n.aktivieren, SyncEngine(config, state_db, logger),
  .start(), .stop(), .snapshot(), .run_maintenance()
"""
from __future__ import annotations

import ast
import importlib
import logging
import re
import time
from pathlib import Path

import pytest

from test_abnahme_sprache import FREMD, _po

WURZEL = Path(__file__).resolve().parent.parent
PAKET = WURZEL / "crosswalk"
STUFEN = {"debug", "info", "warning", "error", "exception", "critical"}
MARKER = {"_", "ngettext"}
_PROZENT = re.compile(r"%(?:\([^)]*\))?[-#0 +]*\d*(?:\.\d+)?[sdifrx]")

#: Deutsche Protokolltexte aus 1.0.2 (Formatzeichenketten). Sie bleiben
#: als msgid wortgleich erhalten.
DEUTSCH_1_0_2 = [
    "%s als Problemdatei geparkt – kein automatischer Versuch mehr (Änderung, „Erneut versuchen“ oder der tägliche Pflegelauf holen sie zurück).",
    ".SynologyDrive gefunden – Arbeitsdaten des Synology-Drive-Clients werden grundsätzlich nicht gesichert.",
    "Abgleich: %d gesicherte Dateien haben keine Quelle mehr – als gelöscht vorgemerkt (Typ 2: Papierkorb).",
    "Abgleich: Quelldatei nicht lesbar – als erledigt verrechnet: %s",
    "Abweichende lokale Dateien aufbewahrt unter %s",
    "Aktion %s verworfen – App nicht am Bus.",
    "Am Ziel belassen (Typ 1): %s",
    "App am Bus gefunden – Tray aktiv.",
    "App noch nicht am Bus – Tray wartet weiter.",
    "App vom Bus verschwunden – Tray beendet sich.",
    "Arbeitsplatz-Einstellungen eingespielt (dconf load, Stand %s).",
    "Aufräumen abgeschlossen: %d nicht mehr ausgewählte Dateien in den Papierkorb verschoben.",
    "Aufräumen übersprungen: Netzlaufwerk fehlt.",
    "Aufräumen: %s nicht verschoben: %s",
    "AyatanaAppIndicator3 nicht verfügbar – kein Tray-Symbol. Das Fenster bleibt geöffnet.",
    "Baustein %s auf Stand %s zurückgespielt: %d Dateien.",
    "Baustein %s nicht zurückgespielt: %d Dateien fehlen im Sicherungsordner (%s).",
    "Baustein-Datei gedrosselt (nächste Sicherung in %.0f s): %s",
    "Baustein-Stände ausgedünnt: %d Dateien entfernt (Stichtage: letzte 24 h vollständig, davor 1 Stand pro Tag, %d Tage).",
    "Beende Crosswalk …",
    "Beobachtungspunkt %s nicht möglich: %s",
    "Bestehende Sicherung fortgeführt: %d identische Dateien übernommen.",
    "Bestehende Sicherung übernommen: %d identische Dateien bekannt, alles andere am Ziel bleibt unangetastet.",
    "Crosswalk wurde beim letzten Mal nicht ordnungsgemäß beendet (%s).",
    "Crosswalk-Engine gestartet.",
    "Crosswalk-Engine gestoppt.",
    "Datei-Ereignis fehlgeschlagen.",
    "Durchlauf des Sicherungsordners unvollständig (%d Lesefehler) – Übertragungsliste und Zeitleisten-Bestand bleiben unverändert, Ausdünnen entfällt in diesem Lauf. Erster Fehler: %s",
    "Durchlauf unvollständig – Datei nicht lesbar: %s (%s)",
    "Durchlauf unvollständig – Ordner nicht lesbar: %s (%s)",
    "Durchlauf unvollständig – Stand nicht lesbar: %s (%s)",
    "Echtzeit-Überwachung eingeschränkt: %d Beobachtungspunkte nicht möglich (Limit?). Diese Ordner werden alle 5 Minuten geprüft.",
    "Echtzeit-Überwachung ist unerwartet gestoppt – wird neu gestartet. Bis dahin sichert der regelmäßige Abgleich weiter.",
    "Echtzeit-Überwachung läuft wieder.",
    "Echtzeit-Überwachung nicht möglich (%s). Änderungen werden alle 5 Minuten über den Abgleich übernommen.",
    "Echtzeit-Überwachung: %d Beobachtungspunkte (vorher: gesamte Quelle rekursiv, inkl. aller versteckten Programm-Ordner).",
    "Echtzeit-Überwachung: Ereignis-Warteschlange übergelaufen – gleiche Quelle und Sicherung jetzt lokal ab.",
    "Echtzeit-Überwachung: neuer Aufbauversuch …",
    "Einmalige Übernahme der bestehenden Sicherung: %d identische Dateien in die Übertragungsliste aufgenommen.",
    "Ereignis-Verteilung fehlgeschlagen.",
    "Erster Abgleich abgeschlossen.",
    "Fehler beim Einreihen beruhigter Dateien.",
    "Fehler beim Verarbeiten der Ereignisse.",
    "Fortschrittsanzeige fehlgeschlagen.",
    "Grenzen nicht angehoben (rc=%d): %s",
    "Hinweis: Bei KDE/LXQT kann ein SNI-Öffner nötig sein.",
    "In Papierkorb verschoben: %s",
    "Lokal entfernt (Datenbank-Satz): %s",
    "Löschauftrag verworfen, Quelle nicht prüfbar: %s",
    "Löschauftrag verworfen, Quelle vorhanden: %s",
    "Markierungsdatei konnte nicht geschrieben werden.",
    "Massenlöschung gestoppt: %d wartende Löschaufträge verworfen.",
    "Massenlöschung vom Nutzer bestätigt – weiter geht's.",
    "Mount mitten im Lauf verloren: %s",
    "Neuer Ordner %s ist %.1f GB groß – Hinweis im Fenster.",
    "Neuer Ordner wird ab jetzt gesichert: %s",
    "Notbremse: %d Löschungen innerhalb von %d Minuten – Schwelle (%d) erreicht. Pausiert, bis im Fenster bestätigt oder verworfen wird.",
    "Ordner wird nicht gesichert: %s",
    "Overflow-Rückruf fehlgeschlagen.",
    "Papierkorb aufgeräumt: %d alte Dateien entfernt.",
    "Papierkorb-Eintrag ohne Datumsstempel wird nicht gelöscht: %s",
    "Pflegelauf fehlgeschlagen (Ursache: %s) – nächster Versuch frühestens in einer Stunde.",
    "Pflegelauf: %d Problemdatei(en) werden einmal erneut versucht.",
    "Pflegelauf: Problemdatei gesichert: %s",
    "Pflegelauf: Problemdatei weiterhin nicht übertragbar: %s (Fehler %s).",
    "Pflegelauf: Problemdatei-Versuche abgebrochen, Ziel gestört (%s): %s",
    "Quelle während der Übertragung verschwunden – als erledigt verrechnet: %s",
    "Quelle: %s | Zielordner: %s | Mount: %s",
    "Satz-Wiederherstellung: %s lokal nicht entfernt: %s",
    "Start im Hintergrund (Fenster bleibt verborgen).",
    "Starte %s %s",
    "Status-Signal nicht gesendet: %s",
    "Status-Signal unlesbar: %s",
    "Suche „%s“: %.2f s, %d Treffer",
    "Systemgrenzen angehoben: watches=%d, instanzen=%d",
    "Temp-Leiche entfernt: %s",
    "Tray-Symbol gestartet (PID %s).",
    "Tray-Symbol konnte nicht gestartet werden: %s",
    "Unerwarteter Fehler in der Sicherungsschleife.",
    "Versionen aufgeräumt: %d verwaiste Versionen entfernt.",
    "Vollabgleich: %d Dateien am Ziel haben keine Quelle mehr – als gelöscht vorgemerkt (Typ 2: Papierkorb).",
    "Vollabgleich: %d Dateien geprüft, %d zur Übertragung vorgemerkt.",
    "Vorherige Programmdaten aufbewahrt: %s → %s",
    "Wiederhergestellt: %s",
    "Wiederherstellen fehlgeschlagen (%s): %s",
    "Wiederherstellen von .config/dconf/user verweigert (nur über den Baustein, mit dconf-Abzug).",
    "Wiederherstellung aus dem Sicherungsordner: %d Dateien, %d Konflikte, %d Hinweise.",
    "Wiederherstellung: %s",
    "Wiederherstellung: Laden fehlgeschlagen.",
    "Wiederherstellung: Ordner lesen fehlgeschlagen.",
    "Wiederherstellung: Stände laden fehlgeschlagen.",
    "Wiederherstellung: Suche fehlgeschlagen.",
    "Zeitleisten-Datenbestand aufgebaut: %d Dateien im Sicherungsordner, %d ältere Stände/Papierkorb-Einträge.",
    "Zeitleisten-Vermerk fehlgeschlagen.",
    "Zeitüberschreitung beim Zugriff auf das Ziel – Mount klemmt (Netzwerk weg oder Synology im Standby?).",
    "Zielordner erreichbar: %s",
    "absturz.log konnte nicht geöffnet werden.",
    "dconf dump fehlgeschlagen (Code %s).",
    "dconf-Abzug nicht möglich: %s",
    "Ältere Stände ausgedünnt: %d Dateien entfernt (letzte 24 h vollständig, davor 1 Stand pro Tag, %d Tage; jüngster Stand bleibt als Mindestbestand).",
    "Übertragen (#%d): %s",
    "Übertragung abgebrochen: %d verschiedene Dateien sind hintereinander fehlgeschlagen, ohne dass dazwischen eine Übertragung gelang – das Ziel ist vermutlich gestört. Die Fehlversuche dieser Serie wurden zurückgenommen.",
    "Übertragung entfällt, Quelle verschwunden – als erledigt verrechnet: %s",
    "Übertragung fehlgeschlagen: %s (Fehler %s, Versuch %d/%d).",
    "Übertragung fehlgeschlagen: %s (Fehler %s, Versuch %d/%d, nächster Versuch %s).",
    "Übertragung hängt: %s",
    "Übertragung läuft wieder.",
    "Übertragung wegen Zielfehler abgebrochen (%s): %s",
    "Übertragungslauf: %s · %d ausstehend.",
    "Überwache Quelle: %s"
]


# ================================================================ Hilfen
def _protokollaufrufe():
    """→ [(Datei, Zeile, erstes Argument als AST-Knoten)] für jeden
    Aufruf ``<…log…>.info/warning/…(…)`` im Paket."""
    for datei in sorted(PAKET.rglob("*.py")):
        baum = ast.parse(datei.read_text(encoding="utf-8"))
        for n in ast.walk(baum):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and n.func.attr in STUFEN and n.args
                    and "log" in ast.unparse(n.func.value).lower()):
                yield datei.relative_to(WURZEL), n.lineno, n.args[0]


def _markierte_protokolltexte() -> set:
    texte = set()
    for _d, _z, a in _protokollaufrufe():
        if (isinstance(a, ast.Call) and isinstance(a.func, ast.Name)
                and a.func.id in MARKER):
            for arg in a.args[:2 if a.func.id == "ngettext" else 1]:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    texte.add(arg.value)
    return texte


def _platzhalter(text: str) -> list[str]:
    return [p for p in _PROZENT.findall(text.replace("%%", ""))]


# ============================================================ statisch
def test_jede_protokollmeldung_ist_markiert():
    """Erstes Argument jedes Protokollaufrufs: ``_(…)``/``ngettext(…)``
    oder eine Zeichenkette ohne Buchstaben (z. B. ``"%s"`` für einen
    schon übersetzten Text)."""
    roh = []
    for datei, zeile, a in _protokollaufrufe():
        if isinstance(a, ast.Call) and isinstance(a.func, ast.Name) \
                and a.func.id in MARKER:
            continue
        if isinstance(a, ast.Constant) and isinstance(a.value, str) \
                and not re.search(r"[A-Za-zÄÖÜäöüß]", a.value):
            continue
        roh.append(f"{datei}:{zeile}: {ast.unparse(a)[:70]}")
    assert not roh, (f"{len(roh)} Protokollmeldungen nicht übersetzbar:\n"
                     + "\n".join(roh[:15]))


def test_deutsche_protokolltexte_bleiben_wortgleich():
    vorhanden = _markierte_protokolltexte()
    fehlt = [t for t in DEUTSCH_1_0_2 if t not in vorhanden]
    assert not fehlt, (
        f"{len(fehlt)} deutsche Protokolltexte aus 1.0.2 fehlen oder sind "
        f"verändert (als markierte msgid), z. B.:\n" + "\n".join(fehlt[:8]))


@pytest.mark.parametrize("sprache", FREMD)
def test_protokolltexte_sind_uebersetzt(sprache):
    eintraege, _k, _f = _po(sprache)
    texte = _markierte_protokolltexte()
    assert len(texte) >= len(DEUTSCH_1_0_2), (
        f"nur {len(texte)} markierte Protokolltexte")
    fehlt, falsch = [], []
    for t in sorted(texte):
        e = eintraege.get(t)
        ue = e.get("msgstr") if e else None
        if not ue:
            fehlt.append(t)
        elif _platzhalter(ue) != _platzhalter(t):
            falsch.append(f"{t!r} → {ue!r}")
    assert not fehlt, f"{sprache}: {len(fehlt)} ohne Übersetzung: {fehlt[:5]}"
    assert not falsch, (f"{sprache}: Platzhalter abweichend (Art/Reihenfolge):"
                        "\n" + "\n".join(falsch[:5]))


def _startreihenfolge(datei: Path, funktion: str) -> tuple[int, int]:
    baum = ast.parse(datei.read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(baum)
              if isinstance(n, ast.FunctionDef) and n.name == funktion)
    aktiv = [n.lineno for n in ast.walk(fn) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "aktivieren"]
    logs = [n.lineno for n in ast.walk(fn) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute) and n.func.attr in STUFEN
            and "log" in ast.unparse(n.func.value).lower()]
    assert aktiv, f"{datei.name}:{funktion}() aktiviert keine Sprache"
    return min(aktiv), min(logs) if logs else 10**9


@pytest.mark.parametrize("rel, funktion", [
    ("crosswalk/__main__.py", "main"), ("crosswalk/gui/tray.py", "main")])
def test_sprache_aktiv_vor_der_ersten_protokollzeile(rel, funktion):
    aktiv, erste = _startreihenfolge(WURZEL / rel, funktion)
    assert aktiv < erste, (
        f"{rel}: erste Protokollzeile (Zeile {erste}) vor aktivieren() "
        f"(Zeile {aktiv}) – sie stünde immer auf Deutsch")


# ============================================================ Laufzeit
class Sammler(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record):
        self.records.append(record)


@pytest.fixture
def englisch(monkeypatch):
    i18n = importlib.import_module("crosswalk.i18n")
    monkeypatch.setenv("LANGUAGE", "en")
    i18n.aktivieren("en")
    yield
    i18n.aktivieren("de")


def _warte_bis_ruhe(e, frist: float = 120) -> None:
    from crosswalk.engine import EngineState
    ende = time.time() + frist
    while time.time() < ende:
        s = e.snapshot()
        if s["state"] == EngineState.IDLE and s["pending"] == 0:
            return
        time.sleep(0.3)
    raise AssertionError(f"Engine nicht zur Ruhe gekommen: {e.snapshot()}")


def test_protokoll_erscheint_auf_englisch(englisch, tmp_path, monkeypatch):
    """Echte Engine auf Englisch: Erstsicherung, ein verworfener
    Löschauftrag, eine Löschung in den Papierkorb, ein Pflegelauf. Keine
    Meldung und kein eingesetzter Text darf deutsch bleiben."""
    from crosswalk.config import Config
    from crosswalk.engine import SyncEngine
    from crosswalk.state import StateDB

    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    (home / "Dokumente").mkdir(parents=True)
    ziel.mkdir()
    for i in range(5):
        (home / "Dokumente" / f"brief{i}.odt").write_text(f"Brief {i}")
    cfg = Config(path=tmp_path / "cfg.json")
    cfg.update({"source": str(home), "target": str(ziel),
                "selection_mode": "home_smart", "excluded_toplevel": [],
                "presets_enabled": [], "expected_mount": "",
                "settle_seconds": 0.5, "poll_seconds": 0.5,
                "delete_mode": "trash", "version_days": 14,
                "trash_days": 30})
    db = StateDB(tmp_path / "s.db")
    logger = logging.getLogger("abnahme-protokollsprache")
    logger.setLevel(logging.DEBUG)
    sammler = Sammler()
    logger.addHandler(sammler)
    try:
        e = SyncEngine(cfg, db, logger)
        e.start()
        try:
            _warte_bis_ruhe(e)
            db.enqueue("Dokumente/brief0.odt", "delete")      # verworfen
            (home / "Dokumente" / "brief1.odt").unlink()       # Papierkorb
            time.sleep(1.5)
            _warte_bis_ruhe(e)
        finally:
            e.stop()
        e.run_maintenance()
    finally:
        logger.removeHandler(sammler)

    en, _k, _f = _po("en")
    englische = {v for e in en.values() for k, v in e.items()
                 if k.startswith("msgstr") and v}
    deutsch_mit_uebersetzung = {k for k, e in en.items()
                                if isinstance(k, str) and e.get("msgstr")
                                and e["msgstr"] != k}
    assert len(sammler.records) >= 5, (
        f"zu wenige Protokollzeilen: {len(sammler.records)}")
    deutsch, eingesetzt = [], []
    for r in sammler.records:
        if r.msg not in englische and re.search(r"[A-Za-z]", str(r.msg)):
            deutsch.append(str(r.msg))
        for arg in (r.args if isinstance(r.args, tuple) else ()):
            if isinstance(arg, str) and arg in deutsch_mit_uebersetzung:
                eingesetzt.append(f"{r.msg!r} ← {arg!r}")
    assert not deutsch, ("Meldungen nicht auf Englisch:\n"
                         + "\n".join(list(dict.fromkeys(deutsch))[:8]))
    assert not eingesetzt, ("Deutscher Text in eine englische Meldung "
                            "eingesetzt:\n" + "\n".join(eingesetzt[:8]))


def test_ohne_umschaltung_bleibt_das_protokoll_deutsch():
    """Grundsprache: Ohne aktivierte Fremdsprache gibt ``_()`` die
    deutschen Texte unverändert zurück – Abnahmetests und Nutzer mit
    deutscher Einstellung sehen dasselbe wie in 1.0.2."""
    i18n = importlib.import_module("crosswalk.i18n")
    i18n.aktivieren("de")
    for t in DEUTSCH_1_0_2[:20]:
        assert i18n._(t) == t


# ============================================================ Doku/Skript
def test_doku_sagt_nicht_mehr_protokoll_bleibt_deutsch():
    for rel in ("README.md", "crosswalk/i18n.py"):
        text = " ".join((WURZEL / rel).read_text(encoding="utf-8").split())
        treffer = re.search(
            r"Protokoll(?:zeilen)?(?: \(Logdatei\))?(?: und \w+)? bleib\w* deutsch",
            text)
        assert not treffer, f"{rel}: „{treffer.group(0)}“ stimmt nicht mehr"


def test_schlussmeldung_von_install_sh():
    text = (WURZEL / "install.sh").read_text(encoding="utf-8")
    assert "Reiter „Ordner“" not in text and "Quelle und Ziel eintragen" not in text, (
        "install.sh verweist noch auf den Reiter „Ordner“, den es nicht gibt")
    zeilen = [z for z in text.splitlines() if "Einrichten" in z and "echo" in z]
    assert zeilen, "Schlussmeldung: Zeile „Einrichten“ fehlt"
    z = zeilen[-1]
    assert "Assistent" in z and "Einstellungen" in z, (
        f"Schlussmeldung soll Assistent und Reiter „Einstellungen“ nennen: {z}")
