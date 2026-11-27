"""Abnahmetests Crosswalk – Echtzeit, Bausteine und Zeitleiste (Basis 0.2.2) – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Netzlaufwerk-Simulation: Jeder Dateisystem-Zugriff (stat, lstat,
scandir) auf Pfade im Sicherungsordner kostet eine feste Verzögerung –
wie eine SMB-Rundreise. Die Simulation hängt NICHT an internen
Methoden der Engine, sondern an os.stat/os.lstat/os.scandir.

Öffentliche Schnittstellen, die genutzt werden:
  SyncEngine(config, state_db, logger), .start(), .stop(), .snapshot(),
  .run_full_scan(), .run_maintenance(), .preset_versions(),
  .preset_backup_files(), .timeline_files()
  EngineState
"""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from crosswalk.config import Config
from crosswalk.engine import EngineState, SyncEngine
from crosswalk.state import StateDB

LOG = logging.getLogger("abnahme-echtzeit")
DATEIEN = 6000          # Bestand im Home-Verzeichnis
LATENZ = 0.008          # 8 ms je Zugriff auf das Netzlaufwerk


# ------------------------------------------------------------- Hilfen
class LangsamesNetzlaufwerk:
    """Verzögert stat/lstat/scandir für Pfade unterhalb von ``ziel``."""

    def __init__(self, monkeypatch, ziel: Path, latenz: float):
        self.ziel = str(ziel)
        self.latenz = latenz
        self.aktiv = False
        self.zugriffe = 0
        self.grenze: int | None = None   # Abbruch statt endlosem Warten
        for name in ("stat", "lstat", "scandir"):
            original = getattr(os, name)
            monkeypatch.setattr(os, name, self._wrap(original))

    def _betrifft(self, pfad) -> bool:
        try:
            return os.fspath(pfad).startswith(self.ziel)
        except TypeError:
            return False  # Dateideskriptor o. Ä.

    def _wrap(self, original):
        def verzoegert(pfad=".", *args, **kwargs):
            if self.aktiv and self._betrifft(pfad):
                self.zugriffe += 1
                if self.grenze is not None and self.zugriffe > self.grenze:
                    raise AssertionError(
                        f"Mehr als {self.grenze} Zugriffe auf das "
                        "Netzlaufwerk – Abbruch")
                time.sleep(self.latenz)
            return original(pfad, *args, **kwargs)
        return verzoegert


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


def _warte_bis_alles_aktuell(e: SyncEngine, timeout: float = 600) -> None:
    ende = time.time() + timeout
    while time.time() < ende:
        s = e.snapshot()
        if s["state"] == EngineState.IDLE and s["pending"] == 0:
            return
        time.sleep(0.5)
    raise AssertionError(f"Erstlauf nicht fertig: {e.snapshot()['state']}")


@pytest.fixture()
def gesichertes_home(tmp_path, monkeypatch):
    """Rechner mit vollständig gesichertem Home-Verzeichnis (Erstlauf
    ist durch, Crosswalk wurde danach beendet). Liefert Pfade, eine
    Fabrik für eine NEUE Engine (= Programmneustart) und die
    Netzlaufwerk-Simulation (zunächst aus)."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home = tmp_path / "home"
    ziel = tmp_path / "ziel"
    ziel.mkdir()
    for i in range(DATEIEN):
        f = home / "Bilder" / f"album{i // 500}" / f"foto{i}.jpg"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x" * 64)
    (home / "Dokumente").mkdir()
    db_pfad = tmp_path / "state.db"
    netz = LangsamesNetzlaufwerk(monkeypatch, ziel, LATENZ)

    erst = SyncEngine(_config(tmp_path, home, ziel), StateDB(db_pfad), LOG)
    erst.start()
    _warte_bis_alles_aktuell(erst)
    erst.stop()
    erst.state_db.close()

    engines: list[SyncEngine] = []

    def neustart(**extra) -> SyncEngine:
        e = SyncEngine(_config(tmp_path, home, ziel, **extra),
                       StateDB(db_pfad), LOG)
        engines.append(e)
        return e

    yield home, ziel, neustart, netz
    netz.aktiv = False
    for e in engines:
        try:
            e.stop()
        except Exception:
            pass


# ===================================================== Befund 1 (KRITISCH)
def test_neue_datei_kommt_auch_waehrend_des_abgleichs_schnell_an(gesichertes_home):
    """Kernfunktion: Programm wird gestartet, der Abgleich nach dem Start
    läuft über ein langsames Netzlaufwerk. Eine in dieser Zeit neu
    angelegte Notiz muss trotzdem binnen 15 Sekunden gesichert sein."""
    home, ziel, neustart, netz = gesichertes_home
    netz.aktiv = True
    e = neustart()
    e.start()
    time.sleep(3)  # Abgleich nach dem Start läuft jetzt
    notiz = home / "Dokumente" / "notiz.txt"
    notiz.write_text("Einkaufsliste")
    t0 = time.time()
    ziel_notiz = ziel / "Dokumente" / "notiz.txt"
    while time.time() - t0 < 15:
        netz.aktiv = False  # eigene Prüfung soll nicht gebremst sein
        da = ziel_notiz.is_file()
        netz.aktiv = True
        if da:
            break
        time.sleep(0.5)
    netz.aktiv = False
    assert ziel_notiz.is_file(), (
        "Die neue Notiz ist nach 15 s nicht gesichert – Echtzeit-"
        "Änderungen warten auf das Ende des Abgleichs.")
    assert ziel_notiz.read_text() == "Einkaufsliste"


def test_stuendlicher_abgleich_ist_auch_ueber_netzlaufwerk_schnell(gesichertes_home):
    """Der regelmäßige Abgleich eines unveränderten Bestands darf nicht
    jede Datei einzeln auf dem Netzlaufwerk anfragen: 6.000 unveränderte
    Dateien bei 8 ms je Zugriff in höchstens 10 Sekunden."""
    _home, _ziel, neustart, netz = gesichertes_home
    e = neustart()
    netz.aktiv = True
    t0 = time.time()
    assert e.run_full_scan() is True
    dauer = time.time() - t0
    netz.aktiv = False
    assert dauer <= 10, (
        f"Abgleich dauerte {dauer:.0f} s bei {netz.zugriffe} Zugriffen "
        "auf das Netzlaufwerk.")


# ===================================================== Befund 2 (HOCH)
def test_anzeige_zeigt_nie_gestoppt_solange_crosswalk_arbeitet(gesichertes_home):
    """Nach einem Programmstart darf die Anzeige nicht „Gestoppt“
    lauten, während Crosswalk den Abgleich ausführt."""
    _home, _ziel, neustart, netz = gesichertes_home
    netz.aktiv = True
    e = neustart()
    e.start()
    gesehen = set()
    ende = time.time() + 8
    while time.time() < ende:
        gesehen.add(e.snapshot()["state"])
        time.sleep(0.1)
    netz.aktiv = False
    assert EngineState.STOPPED not in gesehen, (
        f"Während der Arbeit angezeigt: {[z.value for z in gesehen]}")


def test_letzte_uebertragung_bleibt_nach_neustart_sichtbar(gesichertes_home):
    """„Letzte Übertragung“ springt nach einem Neustart nicht auf „–“."""
    _home, _ziel, neustart, _netz = gesichertes_home
    e = neustart()
    assert e.snapshot()["last_sync"], (
        "Nach dem Neustart fehlt der Zeitpunkt der letzten Übertragung.")


# ===================================================== Befund 3 (HOCH)
def _stempel(tage_zurueck: int, stunde: int) -> str:
    return (datetime.now() - timedelta(days=tage_zurueck)).replace(
        hour=stunde, minute=0, second=0, microsecond=0
    ).strftime("%Y%m%d-%H%M%S")


def test_zeitleiste_daten_in_wenigen_sekunden(tmp_path, monkeypatch):
    """Frische Datenbank (z. B. neues Gerät): Der erste Aufbau der
    Zeitleisten-Daten bei 20.000 älteren Ständen normaler Dateien im
    Versionsordner dauert höchstens 3 Sekunden (gemessen in 2.1.2: 26,7 s
    lokal, über das Netzlaufwerk ein Vielfaches)."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    p = ".thunderbird/abc.default-release"
    (home / p).mkdir(parents=True)
    (ziel / p).mkdir(parents=True)
    (ziel / ".thunderbird" / "profiles.ini").write_text("[Profile0]\nPath=abc.default-release\n")
    for name in ("prefs.js", "logins.json", "key4.db"):
        (ziel / p / name).write_text("aktuell")
    vd = ziel / ".crosswalk" / "versionen" / p
    vd.mkdir(parents=True)
    for tag in range(2, 14):
        for stunde in (6, 12, 18):
            s = _stempel(tag, stunde)
            (vd / f"prefs.js.v{s}").write_text(s)
    dd = ziel / ".crosswalk" / "versionen" / "Dokumente"
    dd.mkdir(parents=True)
    for i in range(20000):
        (dd / f"brief{i}.odt.v20261110-120000").write_text("x")

    e = SyncEngine(_config(tmp_path, home, ziel,
                           presets_enabled=["thunderbird"]),
                   StateDB(tmp_path / "s.db"), LOG)
    t0 = time.time()
    staende = e.preset_versions("thunderbird")
    dateien = e.preset_backup_files("thunderbird")
    dauer = time.time() - t0
    assert len(staende) == 12, f"erwartet 12 Stichtage, erhalten {len(staende)}"
    assert dateien
    assert dauer <= 3, f"Zeitleisten-Daten brauchten {dauer:.1f} s"


SIGNAL_APP = ".var/app/org.signal.Signal/config/Signal"


def test_zeitleiste_ohne_netzlaufwerk_auch_nach_neustart(tmp_path, monkeypatch):
    """Praxistest 2.1.3: Baustein mit 6.000 gesicherten Dateien (Signal)
    und 20 Ständen der letzten 24 h → „Stände werden geladen …“ rund
    5 Minuten, nach jedem Programmneustart erneut.

    Erwartung: Nach Abgleich (Pflegelauf) und Neustart der Engine kommen
    Stände und Dateiliste aus der Datenbank – in höchstens 2 s und ohne
    nennenswerte Zugriffe auf das Netzlaufwerk."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    ziel.mkdir()
    sig = home / SIGNAL_APP
    (sig / "sql").mkdir(parents=True)
    (sig / "config.json").write_text("{}")
    (sig / "sql" / "db.sqlite").write_text("aktuell")
    for i in range(6000):
        d = sig / "attachments.noindex" / f"{i % 64:02x}"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"anhang{i:05d}").write_text("x")

    db = tmp_path / "s.db"
    cfg = _config(tmp_path, home, ziel, presets_enabled=["flatpak_config"])
    e1 = SyncEngine(cfg, StateDB(db), LOG)
    e1.start()
    try:
        _warte_bis_alles_aktuell(e1, timeout=300)
    finally:
        e1.stop()
    assert (ziel / SIGNAL_APP / "sql" / "db.sqlite").is_file()

    # 20 ältere Stände der Datenbank-Datei innerhalb der letzten 24 h
    # (alle sind Stichtage). Sie liegen bereits im Versionsordner, z. B.
    # aus der Zeit vor dem Update – der Pflegelauf gleicht sie ab.
    vd = ziel / ".crosswalk" / "versionen" / SIGNAL_APP / "sql"
    vd.mkdir(parents=True)
    jetzt = datetime.now().replace(microsecond=0)
    for k in range(1, 21):
        s = (jetzt - timedelta(minutes=55 * k)).strftime("%Y%m%d-%H%M%S")
        (vd / f"db.sqlite.v{s}").write_text(s)
    e1.run_maintenance()

    netz = LangsamesNetzlaufwerk(monkeypatch, ziel, LATENZ)
    netz.grenze = 200
    netz.aktiv = True
    e2 = SyncEngine(_config(tmp_path, home, ziel,
                            presets_enabled=["flatpak_config"]),
                    StateDB(db), LOG)          # = Programmneustart
    t0 = time.time()
    staende = e2.preset_versions("flatpak_config")
    dateien = e2.preset_backup_files("flatpak_config")
    dauer = time.time() - t0
    assert len(staende) == 20, f"erwartet 20 Stände, erhalten {len(staende)}"
    assert len(dateien) >= 6002, f"nur {len(dateien)} Dateien im Baustein"
    assert dauer <= 2, f"Zeitleisten-Daten brauchten {dauer:.1f} s"
    assert netz.zugriffe <= 10, (
        f"{netz.zugriffe} Zugriffe auf das Netzlaufwerk – die Zeitleiste "
        "soll aus der Datenbank lesen")


def test_neuer_stand_erscheint_ohne_durchsuchen_des_netzlaufwerks(tmp_path, monkeypatch):
    """Ein von Crosswalk selbst angelegter älterer Stand und ein
    Papierkorb-Eintrag stehen sofort (ohne Pflegelauf) und auch nach
    einem Neustart in der Zeitleiste – ohne den Sicherungsordner zu
    durchsuchen. Viele weitere gesicherte Dateien dürfen daran nichts
    ändern."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    ziel.mkdir()
    doku = home / "Dokumente"
    doku.mkdir(parents=True)
    (doku / "brief.odt").write_text("erste Fassung")
    (doku / "notiz.txt").write_text("wird gelöscht")
    for i in range(3000):
        d = doku / "archiv" / f"{i % 30:02d}"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"alt{i:04d}.txt").write_text("x")

    db = tmp_path / "s.db"
    erst = SyncEngine(_config(tmp_path, home, ziel), StateDB(db), LOG)
    erst.start()
    try:
        _warte_bis_alles_aktuell(erst, timeout=300)
    finally:
        erst.stop()
    time.sleep(1.1)
    (doku / "brief.odt").write_text("zweite, längere Fassung")
    (doku / "notiz.txt").unlink()
    e1 = SyncEngine(_config(tmp_path, home, ziel), StateDB(db), LOG)
    e1.start()
    try:
        ende = time.time() + 120
        while time.time() < ende:
            fertig = (
                any((ziel / ".crosswalk" / "versionen" / "Dokumente").glob("brief.odt.v*"))
                and any((ziel / ".crosswalk" / "papierkorb" / "Dokumente").glob("notiz.txt.d*"))
            )
            if fertig:
                break
            time.sleep(0.5)
        assert fertig, "Vorbedingung: älterer Stand / Papierkorb-Eintrag nicht angelegt"
        _warte_bis_alles_aktuell(e1, timeout=120)
    finally:
        e1.stop()

    netz = LangsamesNetzlaufwerk(monkeypatch, ziel, LATENZ)
    netz.grenze = 200
    netz.aktiv = True
    for name, engine in (
        ("ohne Neustart", e1),
        ("nach Neustart", SyncEngine(_config(tmp_path, home, ziel),
                                     StateDB(db), LOG)),
    ):
        netz.zugriffe = 0
        t0 = time.time()
        eintraege = engine.timeline_files()
        dauer = time.time() - t0
        assert "Dokumente/brief.odt" in eintraege, (
            f"{name}: älterer Stand von brief.odt fehlt")
        assert "Dokumente/notiz.txt" in eintraege, (
            f"{name}: gelöschte notiz.txt fehlt (Papierkorb)")
        assert not any("alt0" in r for r in eintraege), (
            f"{name}: Dateien ohne älteren Stand gehören nicht in die Liste")
        assert dauer <= 1, f"{name}: {dauer:.1f} s"
        assert netz.zugriffe <= 10, (
            f"{name}: {netz.zugriffe} Zugriffe auf das Netzlaufwerk")


# ===================================================== Befund 0 (KRITISCH)
def _inotify_instanzen() -> int:
    """Anzahl offener inotify-Instanzen dieses Prozesses."""
    n = 0
    for fd in Path("/proc/self/fd").iterdir():
        try:
            if os.readlink(fd) == "anon_inode:inotify":
                n += 1
        except OSError:
            pass
    return n


def test_echtzeit_ueberwachung_braucht_nur_wenige_inotify_instanzen(tmp_path, monkeypatch):
    """Praxistest: 152 Beobachtungspunkte → „inotify instance
    limit reached“ (Linux-Standard: 128 Instanzen je Benutzer, geteilt mit
    allen anderen Programmen) → Echtzeit-Überwachung komplett aus.
    Die Zahl der inotify-Instanzen darf NICHT mit der Zahl der
    Beobachtungspunkte wachsen: höchstens 4, egal wie viele Ordner und
    Programme. Und neue Dateien kommen in Echtzeit an."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    ziel.mkdir()
    for ordner in ("Dokumente", "Bilder", "Downloads", "Musik", "Videos",
                   "Schreibtisch", "Vorlagen", "Notizen", "Archiv", "Projekte"):
        for u in range(15):
            (home / ordner / f"unter{u}").mkdir(parents=True)
    for app in range(60):  # viele Flatpak-Programme mit Einstellungen
        cfgdir = home / ".var" / "app" / f"org.example.App{app}" / "config"
        cfgdir.mkdir(parents=True)
        (cfgdir / "settings.ini").write_text("x")
    vorher = _inotify_instanzen()
    e = SyncEngine(_config(tmp_path, home, ziel,
                           presets_enabled=["flatpak_config", "desktop"]),
                   StateDB(tmp_path / "s.db"), LOG)
    e.start()
    try:
        _warte_bis_alles_aktuell(e, timeout=180)
        time.sleep(3)  # Aufbau der Überwachung läuft asynchron
        instanzen = _inotify_instanzen() - vorher
        assert instanzen <= 4, (
            f"{instanzen} inotify-Instanzen für die Überwachung – wächst mit "
            "der Zahl der Beobachtungspunkte und stößt an das Linux-Limit.")
        neu = home / "Dokumente" / "unter3" / "Test_text.txt"
        neu.write_text("Echtzeit")
        t0 = time.time()
        while time.time() - t0 < 10:
            if (ziel / "Dokumente" / "unter3" / "Test_text.txt").is_file():
                break
            time.sleep(0.5)
        assert (ziel / "Dokumente" / "unter3" / "Test_text.txt").is_file(), (
            "Neue Datei ist nach 10 s nicht gesichert (Echtzeit-Überwachung).")
    finally:
        e.stop()


# ===================================================== Befund 7 (MITTEL)
BRAVE = ".config/BraveSoftware/Brave-Browser"
EXT = f"{BRAVE}/Default/Local Extension Settings/cfnpidifppmenkapgihekkeednfoenal"
SIGNAL = ".var/app/org.signal.Signal/config/Signal"


def _programmdaten_home(home: Path) -> None:
    def schreibe(rel: str, inhalt: str = "x") -> None:
        p = home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(inhalt)
    schreibe(f"{BRAVE}/Local State")
    schreibe(f"{BRAVE}/Default/Bookmarks", "lesezeichen")
    schreibe(f"{BRAVE}/Default/Bookmarks.bak", "alt")
    schreibe(f"{BRAVE}/Default/Preferences", "{}")
    for name in ("000108.ldb", "MANIFEST-000001", "CURRENT"):
        schreibe(f"{EXT}/{name}")
    for name in ("000107.log", "LOG", "LOG.old", "LOCK"):
        schreibe(f"{EXT}/{name}")
    schreibe(f"{SIGNAL}/config.json")
    schreibe(f"{SIGNAL}/logs/app.log", "protokoll")
    tb = home / ".thunderbird" / "abc.default-release"
    (tb / "ImapMail" / "imap.example.org").mkdir(parents=True)
    (home / ".thunderbird" / "profiles.ini").write_text("[Profile0]\nPath=abc.default-release\n")
    (tb / "prefs.js").write_text("//")
    (tb / "ImapMail" / "imap.example.org" / "msgFilterRules.dat").write_text("filter")
    (tb / "ImapMail" / "imap.example.org" / "INBOX").write_text("mails")
    (home / "Dokumente").mkdir(exist_ok=True)


def test_journale_und_protokolle_werden_in_bausteinen_nicht_gesichert(tmp_path, monkeypatch):
    """Ständig geschriebene Datenbank-Journale und Programm-Protokolle
    gehören nicht ins Backup; die eigentlichen Datenbank-Dateien schon."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    ziel.mkdir()
    _programmdaten_home(home)
    e = SyncEngine(_config(tmp_path, home, ziel,
                           presets_enabled=["brave", "flatpak_config", "thunderbird"]),
                   StateDB(tmp_path / "s.db"), LOG)
    e.start()
    try:
        _warte_bis_alles_aktuell(e, timeout=120)
    finally:
        e.stop()
    for name in ("000108.ldb", "MANIFEST-000001", "CURRENT"):
        assert (ziel / EXT / name).is_file(), f"{name} fehlt in der Sicherung"
    for name in ("000107.log", "LOG", "LOG.old", "LOCK"):
        assert not (ziel / EXT / name).exists(), f"Journal/Sperre {name} wurde gesichert"
    assert (ziel / SIGNAL / "config.json").is_file()
    assert not (ziel / SIGNAL / "logs" / "app.log").exists(), "Programm-Protokoll wurde gesichert"
    assert (ziel / f"{BRAVE}/Default/Bookmarks").is_file()


def test_eigene_ausschluesse_gelten_auch_in_bausteinen(tmp_path, monkeypatch):
    """Was der Nutzer selbst unter „Erweitert“ ausschließt, gilt auch
    innerhalb von Bausteinen. Die mitgelieferte Standardliste darf
    Baustein-Dateien dagegen NICHT wegnehmen (z. B. Thunderbird-Filter
    trotz Standard-Ausschluss für ImapMail)."""
    from crosswalk.config import DEFAULT_EXCLUDES
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    ziel.mkdir()
    _programmdaten_home(home)
    eigene = list(DEFAULT_EXCLUDES) + ["*/Bookmarks.bak"]
    e = SyncEngine(_config(tmp_path, home, ziel, excludes=eigene,
                           presets_enabled=["brave", "thunderbird"]),
                   StateDB(tmp_path / "s.db"), LOG)
    e.start()
    try:
        _warte_bis_alles_aktuell(e, timeout=120)
    finally:
        e.stop()
    assert (ziel / f"{BRAVE}/Default/Bookmarks").is_file()
    assert not (ziel / f"{BRAVE}/Default/Bookmarks.bak").exists(), (
        "Eigener Ausschluss wurde innerhalb des Bausteins ignoriert.")
    flt = ziel / ".thunderbird/abc.default-release/ImapMail/imap.example.org/msgFilterRules.dat"
    assert flt.is_file(), "Standardliste nimmt dem Baustein die Thunderbird-Filter weg."
    assert not (ziel / ".thunderbird/abc.default-release/ImapMail/imap.example.org/INBOX").exists()


def test_baustein_dateien_werden_gedrosselt_aber_nie_verloren(tmp_path, monkeypatch):
    """Eine ständig neu geschriebene Baustein-Datei (Brave „Preferences“)
    wird höchstens im eingestellten Abstand gesichert – der LETZTE Stand
    kommt trotzdem an (nachlaufende Übertragung)."""
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    home, ziel = tmp_path / "home", tmp_path / "ziel"
    ziel.mkdir()
    _programmdaten_home(home)
    e = SyncEngine(_config(tmp_path, home, ziel, presets_enabled=["brave"],
                           settle_seconds=0.5, preset_min_interval_seconds=20),
                   StateDB(tmp_path / "s.db"), LOG)
    e.start()
    try:
        _warte_bis_alles_aktuell(e, timeout=120)
        pref = home / BRAVE / "Default" / "Preferences"
        for i in range(12):           # 12 s lang jede Sekunde neu geschrieben
            pref.write_text(f'{{"stand": {i}}}')
            time.sleep(1)
        letzter = pref.read_text()
        versionen = ziel / ".crosswalk" / "versionen" / BRAVE / "Default"
        anzahl = len(list(versionen.glob("Preferences.v*"))) if versionen.is_dir() else 0
        assert anzahl <= 1, (
            f"{anzahl} Übertragungen in 12 s – Baustein-Dateien werden nicht gedrosselt.")
        t0 = time.time()
        while time.time() - t0 < 40:
            if (ziel / BRAVE / "Default" / "Preferences").read_text() == letzter:
                break
            time.sleep(1)
        assert (ziel / BRAVE / "Default" / "Preferences").read_text() == letzter, (
            "Der letzte Stand ist nach Ablauf der Drosselung nicht angekommen.")
    finally:
        e.stop()
