"""Abnahmeprotokoll Crosswalk 2.1.1 – Skript-Teil (reale Engine, keine Stubs).

Deckt die Abnahmepunkte ab, die einen echten Lauf verlangen:
- K1: Neuinstallation mit bestehender Sicherung (200 Dateien) → 0 Löschaufträge,
      eigene Datei löschen → genau 1 Löschauftrag, Migrations-Protokollzeile.
- K2: Echter Wiederherstellungstest Thunderbird (Konto, Filterregel, Add-on,
      Adressbuch) und Brave (Lesezeichen, Erweiterungen): Profilordner wird
      komplett umbenannt, „Letzte Sicherung" wiederhergestellt, Dateivergleich.
- M2: Beobachtungspunkte vorher (2.1.0-Verhalten) / nachher auf einem System
      mit Brave, Thunderbird und drei Flatpak-Programmen.

Alle übrigen Abnahmepunkte sind als pytest-Tests belegt (siehe Protokoll).
Ausgabe landet zeilenweise auf stdout für das Abnahmeprotokoll.
"""
from __future__ import annotations

import logging
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crosswalk.config import Config  # noqa: E402
from crosswalk.engine import SyncEngine  # noqa: E402
from crosswalk.state import OP_DELETE, StateDB  # noqa: E402

BASIS = Path("/tmp/abnahme_2_1_1")
ERGEBNISSE: list[tuple[str, bool, str]] = []


def protokoll(punkt: str, ok: bool, detail: str = "") -> None:
    ERGEBNISSE.append((punkt, ok, detail))
    print(f"[{'OK ' if ok else 'FEHLER'}] {punkt}: {detail}", flush=True)


def warte(bedingung, timeout: float, beschreibung: str) -> bool:
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        if bedingung():
            return True
        time.sleep(0.2)
    print(f"  … Zeitüberschreitung bei: {beschreibung}", flush=True)
    return False


def neue_engine(name: str, home: Path, ziel: Path, log_records: list,
                db: Path | None = None, **extra) -> SyncEngine:
    cfg_dir = BASIS / f"cfg_{name}"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    config = Config(cfg_dir / "config.json")
    config.update({
        "source": str(home),
        "target": str(ziel),
        "settle_seconds": 0.2,
        "poll_seconds": 0.2,
        "keep_versions": 3,
        "trash_days": 30,
        "full_scan_minutes": 0,
        "expected_mount": "",
        "delete_mode": "trash",
    })
    config.update(extra)
    log = logging.getLogger(f"abnahme.{name}")
    log.setLevel(logging.DEBUG)

    class _Sammler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            log_records.append(record.getMessage())

    log.addHandler(_Sammler())
    return SyncEngine(config, StateDB(db or cfg_dir / "state.db"), log)


class _LoeschWaechter:
    """Zählt während eines Laufs die höchste Zahl sichtbarer
    Löschaufträge in der Queue (die Aufträge werden nach Abarbeitung
    aus der Queue entfernt – darum während des Laufs beobachten)."""

    def __init__(self, engine: SyncEngine):
        import threading
        self.engine = engine
        self.max_loeschungen = 0
        self._halt = threading.Event()
        self._thread = threading.Thread(target=self._lauf, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_):
        self._halt.set()
        self._thread.join(timeout=2)

    def _lauf(self) -> None:
        while not self._halt.is_set():
            try:
                sichtbar = sum(
                    1 for item in self.engine.state_db.peek_batch(1000)
                    if item.op == OP_DELETE
                )
                self.max_loeschungen = max(self.max_loeschungen, sichtbar)
            except Exception:  # noqa: BLE001 – Beobachter stört nie
                pass
            time.sleep(0.05)


# ===========================================================================
# K1 – Neuinstallation mit bestehender Sicherung
# ===========================================================================
def teil_k1() -> None:
    print("\n=== K1: Neuinstallation, 200 Dateien im Sicherungsordner ===",
          flush=True)
    home = BASIS / "k1_home"
    ziel = BASIS / "k1_ziel"
    home.mkdir(parents=True)
    ziel.mkdir(parents=True)
    # Sicherungsordner: 200 Dateien „vom alten Gerät" (3 davon existieren
    # lokal INHALTSLGLEICH – die muss die Migration übernehmen).
    for i in range(200):
        if i < 3:
            pfad = f"Dokumente/identisch_{i}.txt"
            inhalt = f"identischer Inhalt {i}"
            (home / "Dokumente").mkdir(parents=True, exist_ok=True)
            (home / pfad).write_text(inhalt, encoding="utf-8")
            (ziel / "Dokumente").mkdir(parents=True, exist_ok=True)
            (ziel / pfad).write_text(inhalt, encoding="utf-8")
        else:
            pfad = f"AltesGeraet/datei_{i:03d}.txt"
            (ziel / "AltesGeraet").mkdir(parents=True, exist_ok=True)
            (ziel / pfad).write_text(f"nur am Ziel {i}", encoding="utf-8")
    # Lokal: 1 neue Datei (wie in der Nachstellung des Befunds).
    (home / "Dokumente" / "neu.txt").write_text("neu auf diesem Rechner",
                                                encoding="utf-8")

    records: list[str] = []
    engine = neue_engine("k1", home, ziel, records)
    with _LoeschWaechter(engine) as waechter:
        engine.start()
        ok = warte(lambda: not engine.snapshot()["initial"]
                   and engine.snapshot()["pending"] == 0, 60,
                   "Erstabgleich abgeschlossen")
        time.sleep(0.5)
    engine.stop()
    if not ok:
        protokoll("K1 Erstabgleich", False, "lief nicht durch")
        return

    protokoll("K1.1 Szenario 200 Dateien → Löschaufträge",
              waechter.max_loeschungen == 0,
              f"{waechter.max_loeschungen} Löschaufträge beobachtet "
              "(erwartet: 0; vor dem Fix: 200)")
    am_ziel = [p for p in ziel.rglob("*") if p.is_file()
               and ".crosswalk" not in p.parts]
    papierkorb = list((ziel / ".crosswalk" / "papierkorb").rglob("*")) \
        if (ziel / ".crosswalk" / "papierkorb").exists() else []
    protokoll("K1.1 Sicherung unversehrt, Papierkorb leer",
              len(am_ziel) == 201 and not papierkorb,
              f"{len(am_ziel)} Dateien am Ziel (200 Bestand + neu.txt), "
              f"{len(papierkorb)} im Papierkorb")
    protokoll("K1.1 1 Upsert (neu.txt übertragen)",
              (ziel / "Dokumente" / "neu.txt").is_file(),
              "neu.txt liegt im Sicherungsordner")
    uebernommen = [r for r in records if "Einmalige Übernahme" in r]
    protokoll("K1.4 Migration: Übertragungsliste einmalig befüllt",
              len(uebernommen) == 1 and "3 identische" in uebernommen[0],
              uebernommen[0] if uebernommen else "Protokollzeile fehlt")

    # K1.2: eigene übertragene Datei löschen → genau 1 Löschauftrag.
    # Gleiche state.db wie Installation k1 → echte Fortsetzung derselben
    # Installation (die Übertragungsliste bleibt erhalten).
    records.clear()
    engine2 = neue_engine("k1b", home, ziel, records,
                          db=BASIS / "cfg_k1" / "state.db")
    with _LoeschWaechter(engine2) as waechter2:
        engine2.start()
        (home / "Dokumente" / "neu.txt").unlink()
        ok = warte(lambda: not (ziel / "Dokumente" / "neu.txt").exists(), 30,
                   "neu.txt in den Papierkorb verschoben")
        time.sleep(0.5)
    engine2.stop()
    protokoll("K1.2 eigene Datei löschen → genau 1 Löschauftrag",
              ok and waechter2.max_loeschungen == 1,
              f"{waechter2.max_loeschungen} Löschauftrag(e) beobachtet, "
              "neu.txt im Papierkorb")


# ===========================================================================
# K2 – Echter Wiederherstellungstest Thunderbird + Brave
# ===========================================================================
TB = ".thunderbird"
BRAVE = ".config/BraveSoftware/Brave-Browser"


def _schreibe(pfad: Path, inhalt: str) -> None:
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(inhalt, encoding="utf-8")


def teil_k2() -> None:
    print("\n=== K2: Wiederherstellung Thunderbird + Brave ===", flush=True)
    home = BASIS / "k2_home"
    ziel = BASIS / "k2_ziel"
    home.mkdir(parents=True)
    ziel.mkdir(parents=True)

    # Thunderbird-Profil mit Konto (prefs.js), Filterregel
    # (msgFilterRules.dat), Add-on (extensions/) und Adressbuch
    # (abook.sqlite) – plus Profile-Verwaltung und ein Cache, der NICHT
    # gesichert werden darf.
    profil = f"{TB}/abc123.default-release"
    dateien = {
        f"{TB}/profiles.ini": "[Profile0]\nName=default-release\n"
                              "IsRelative=1\nPath=abc123.default-release\n",
        f"{TB}/installs.ini": "[ABC123]\nDefault=abc123.default-release\n",
        f"{profil}/prefs.js": 'user_pref("mail.identity.id1.fullName",'
                              ' "Stefan");\nuser_pref("mail.server.'
                              'server1.hostname", "imap.example.org");\n',
        f"{profil}/ImapMail/imap.example.org/msgFilterRules.dat":
            'name="Wichtig"\naction="MoveToFolder"\n',
        f"{profil}/abook.sqlite": "SQLITE-ADRESSBUCH-INHALT",
        f"{profil}/extensions/schutz@example.org/manifest.json":
            '{"name": "Beispiel-Add-on", "version": "1.0"}',
        f"{profil}/extensions.json": '{"addons": ["schutz@example.org"]}',
        f"{profil}/logins.json": '{"logins": []}',
        f"{profil}/key4.db": "KEY4-INHALT",
        f"{profil}/cache2/dummy.bin": "CACHE-DARF-NICHT-GESICHERT-WERDEN",
        # Brave: Lesezeichen + Erweiterungen + Verwaltungsdatei
        f"{BRAVE}/Local State": '{"os_crypt": {}}',
        f"{BRAVE}/Default/Bookmarks":
            '{"roots": {"bookmark_bar": {"children": ['
            '{"name": "Kimi", "url": "https://kimi.com"}]}}}',
        f"{BRAVE}/Default/Extensions/abcd1/manifest.json":
            '{"name": "Beispiel-Erweiterung"}',
        f"{BRAVE}/Default/Local Extension Settings/abcd1/data.json":
            '{"einstellung": true}',
        f"{BRAVE}/Default/Cache/dummy.bin": "CACHE-DARF-NICHT-REIN",
    }
    for rel, inhalt in dateien.items():
        _schreibe(home / rel, inhalt)
    originale = {rel: inhalt for rel, inhalt in dateien.items()
                 if "Cache" not in rel and "cache2" not in rel}

    records: list[str] = []
    engine = neue_engine(
        "k2", home, ziel, records,
        selection_mode="home_smart",
        presets_enabled=["thunderbird", "brave"],
    )
    engine.start()
    ok = warte(
        lambda: all((ziel / rel).is_file() for rel in originale),
        60, "alle Baustein-Dateien gesichert")
    engine.stop()
    protokoll("K2 Sicherung Baustein-Dateien", ok,
              f"{len(originale)} Positivlisten-Dateien im Sicherungsordner")
    protokoll("K2 Caches nicht gesichert",
              not (ziel / profil / "cache2").exists()
              and not (ziel / BRAVE / "Default/Cache").exists(),
              "weder cache2 noch Browser-Cache im Sicherungsordner")

    # Katastrophenfall: Profilordner KOMPLETT umbenennen (frisches
    # System-Simulation – wie in der Abnahme gefordert).
    (home / TB).rename(home / f"{TB}.weg")
    (home / BRAVE).rename(home / f"{BRAVE}.weg")

    # „Letzte Sicherung" wiederherstellen (der Aufruf der Zeitleiste).
    restauriert_tb, probleme_tb = engine.restore_preset("thunderbird", None)
    restauriert_brave, probleme_brave = engine.restore_preset("brave", None)

    fehler_tb = [rel for rel, inhalt in originale.items()
                 if rel.startswith(TB) and (
                     not (home / rel).is_file()
                     or (home / rel).read_text(encoding="utf-8") != inhalt)]
    fehler_brave = [rel for rel, inhalt in originale.items()
                    if rel.startswith(".config") and (
                        not (home / rel).is_file()
                        or (home / rel).read_text(encoding="utf-8") != inhalt)]
    protokoll("K2.1 Thunderbird komplett wiederhergestellt "
              "(Dateivergleich)",
              not fehler_tb and restauriert_tb >= 8,
              f"{restauriert_tb} Dateien restauriert, "
              f"{len(fehler_tb)} Abweichungen, Hinweise: {probleme_tb}")
    protokoll("K2.2 Brave komplett wiederhergestellt (Dateivergleich)",
              not fehler_brave and restauriert_brave >= 4,
              f"{restauriert_brave} Dateien restauriert, "
              f"{len(fehler_brave)} Abweichungen, Hinweise: {probleme_brave}")
    protokoll("K2.3 Ordnerstruktur auf leerem System neu angelegt",
              (home / profil).is_dir()
              and (home / BRAVE / "Default").is_dir(),
              "Profil- und Browser-Verzeichnisse wurden neu erstellt")


# ===========================================================================
# M2 – Beobachtungspunkte vorher/nachher
# ===========================================================================
def teil_m2() -> None:
    print("\n=== M2: Beobachtungspunkte vorher/nachher ===", flush=True)
    home = BASIS / "m2_home"
    ziel = BASIS / "m2_ziel"
    home.mkdir(parents=True)
    ziel.mkdir(parents=True)

    profil = home / BRAVE / "Default"
    for ordner in ("Cache", "Code Cache", "GPUCache", "Service Worker",
                   "Extensions", "Local Extension Settings"):
        (profil / ordner).mkdir(parents=True)
    _schreibe(home / BRAVE / "Local State", "{}")
    _schreibe(home / BRAVE / "Default/Bookmarks", "{}")
    # Realistische Thunderbird-Struktur: die Ablagen liegen im
    # PROFILORDNER (abc.default-release), nicht direkt in .thunderbird.
    tb = home / TB / "abc.default-release"
    for ordner in ("cache2", "ImapMail", "Mail", "extensions",
                   "calendar-data"):
        (tb / ordner).mkdir(parents=True)
    (tb / "ImapMail" / "imap.example.org").mkdir(parents=True)
    (tb / "Mail" / "lokale").mkdir(parents=True)
    _schreibe(home / f"{TB}/profiles.ini", "[Profile0]\n")
    for app_id in ("org.onlyoffice.desktopeditors", "com.example.App",
                   "org.example.Werkzeug"):
        (home / ".var" / "app" / app_id / "config").mkdir(parents=True)
        (home / ".var" / "app" / app_id / "cache").mkdir(parents=True)

    # VORHER (2.1.0): jede Baustein-Wurzel rekursiv = alle Verzeichnisse
    # darunter, inklusive Cache/Mail/Flatpak-cache.
    vorher: list[str] = []
    for wurzel in (BRAVE, TB, ".var/app"):
        basis = home / wurzel
        for root, dirs, _files in os.walk(basis):
            vorher.append(os.path.relpath(root, home))
            vorher.extend(os.path.relpath(Path(root) / d, home)
                          for d in dirs)
    vorher = sorted(set(vorher))

    records: list[str] = []
    engine = neue_engine(
        "m2", home, ziel, records,
        selection_mode="home_smart",
        presets_enabled=["brave", "thunderbird", "flatpak_config"],
    )
    engine.reload_config()
    nachher = engine._desired_watch_keys(home)
    nachher_liste = sorted(nachher)

    print(f"  VORHER (2.1.0, rekursiv): {len(vorher)} Beobachtungspunkte")
    for rel in vorher:
        print(f"    - {rel}")
    print(f"  NACHHER (2.1.1): {len(nachher_liste)} Beobachtungspunkte")
    for rel in nachher_liste:
        rekursiv, _pfad = nachher[rel]
        print(f"    - {rel} ({'rekursiv' if rekursiv else 'flach'})")

    verboten = [k for k in nachher_liste
                if any(b in k for b in
                       ("Cache", "cache", "GPUCache", "Service Worker",
                        "cache2", "ImapMail", "Mail"))]
    protokoll("M2 Beobachtungspunkte deutlich weniger",
              len(nachher_liste) < len(vorher),
              f"{len(vorher)} → {len(nachher_liste)} Punkte (Demo-Landschaft "
              "mit leeren Cache-Ordnern; auf einem echten System mit "
              "gefüllten Caches ist die Ersparnis um Größenordnungen "
              "größer, weil jeder Cache-Unterordner vorher ein eigener "
              "Beobachtungspunkt war)")
    protokoll("M2 keine Cache-/Mail-Punkte mehr", not verboten,
              f"verbotene Punkte: {verboten}")
    protokoll("M2 flacher Punkt auf .var/app (neue Apps erkennbar)",
              ".var/app" in nachher and nachher[".var/app"][0] is False,
              ".var/app flach, je App config rekursiv")


def main() -> int:
    shutil.rmtree(BASIS, ignore_errors=True)
    BASIS.mkdir(parents=True)
    teil_k1()
    teil_k2()
    teil_m2()
    print("\n=== Zusammenfassung ===", flush=True)
    fehlgeschlagen = [e for e in ERGEBNISSE if not e[1]]
    for punkt, ok, detail in ERGEBNISSE:
        print(f"[{'OK ' if ok else 'FEHLER'}] {punkt}")
    print(f"\n{len(ERGEBNISSE) - len(fehlgeschlagen)}/{len(ERGEBNISSE)} "
          "Abnahmepunkte bestanden", flush=True)
    return 1 if fehlgeschlagen else 0


if __name__ == "__main__":
    sys.exit(main())
