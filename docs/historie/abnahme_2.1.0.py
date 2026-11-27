"""Abnahmeprotokoll Crosswalk 2.1.0 gemäß Arbeitsauftrag Abschnitt 10.

Prüft mit der echten Engine (keine Stubs):
1.  Dateianzahlen vorher/nachher (Erstabgleich)
2.  inotify-Beobachtungspunkte vorher (2.0.0-Verhalten) / nachher (2.1.0)
3.  Wiederherstellung Thunderbird + Brave (Baustein-Ebene)
4.  Hinweis bei neuem Ordner über 5 GB (reale Sparse-Datei, 6 GB)
5.  .cache löst keinerlei Ereignis aus (Abschnitt 3)
"""
from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

HOME = Path("/tmp/akz_home")
TARGET = Path("/tmp/akz_ziel")

sys.path.insert(0, "/mnt/agents/output/Crosswalk")

from crosswalk.config import CONFIG_DIR, DATA_DIR, Config  # noqa: E402
from crosswalk.state import StateDB  # noqa: E402
from crosswalk.engine import SyncEngine  # noqa: E402
from crosswalk.versioning import VersionStore  # noqa: E402

ERGEBNISSE: list[tuple[str, bool, str]] = []


def protokoll(punkt: str, ok: bool, detail: str = "") -> None:
    ERGEBNISSE.append((punkt, ok, detail))
    print(f"[{'OK ' if ok else 'FEHLER'}] {punkt}: {detail}")


def warte(bedingung, timeout: float, beschreibung: str) -> bool:
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        if bedingung():
            return True
        time.sleep(0.3)
    print(f"  … Zeitüberschreitung bei: {beschreibung}")
    return False


def zaehle_zieldateien() -> dict[str, int]:
    """Dateien im Sicherungsordner (ohne Crosswalk-Metadaten)."""
    zaehlung: dict[str, int] = {}
    if not TARGET.is_dir():
        return zaehlung
    for root, _dirs, files in os.walk(TARGET):
        rel_root = os.path.relpath(root, TARGET)
        if rel_root.split(os.sep)[0] == ".crosswalk":
            continue
        for datei in files:
            rel = os.path.normpath(os.path.join(rel_root, datei))
            zaehlung[rel.replace(os.sep, "/")] = os.path.getsize(
                os.path.join(root, datei)
            )
    return zaehlung


def verzeichnisse_gesamt() -> int:
    """So viele Kernel-Watches bräuchte 2.0.0 (gesamtes Home rekursiv)."""
    anzahl = 0
    for _root, dirs, _files in os.walk(HOME):
        anzahl += 1 + len(dirs)
    return anzahl


def main() -> int:
    # ------------------------------------------------ Aufbau Demoumgebung
    import shutil
    shutil.rmtree(HOME, ignore_errors=True)
    shutil.rmtree(TARGET, ignore_errors=True)
    TARGET.mkdir(parents=True)  # Sicherungsordner existiert (wie das Netzlaufwerk)
    (HOME / "Dokumente").mkdir(parents=True)
    (HOME / "Bilder").mkdir(parents=True)
    (HOME / "snap").mkdir(parents=True)
    (HOME / ".cache").mkdir(parents=True)
    profil = HOME / ".thunderbird" / "abc.default-release"
    profil.mkdir(parents=True)
    brave = HOME / ".config" / "BraveSoftware" / "Brave-Browser"
    (brave / "Default").mkdir(parents=True)
    (HOME / ".config" / "dconf").mkdir(parents=True)

    (HOME / "Dokumente" / "bericht.txt").write_text("Bericht v1\n")
    (HOME / "Bilder" / "foto.jpg").write_bytes(b"\xff\xd8foto" * 10)
    (HOME / "snap" / "kram.txt").write_text("gehört nicht gesichert\n")
    (HOME / ".cache" / "muell.bin").write_bytes(b"x" * 5000)
    (profil / "prefs.js").write_text("// prefs v1\n")
    (profil / "logins.json").write_text("LOGIN-V1")
    (profil / "key4.db").write_text("SCHLUESSEL-V1")
    (HOME / ".thunderbird" / "profiles.ini").write_text(
        "[Profile0]\nName=default-release\nPath=abc.default-release\n"
    )
    (brave / "Local State").write_text('{"os_crypt": {}}')
    (brave / "Default" / "Bookmarks").write_text("LESEZEICHEN-V1")
    (brave / "Default" / "Preferences").write_text('{"homepage": "about:blank"}')
    (HOME / ".config" / "dconf" / "user").write_bytes(b"DCONF-BINARY-1")

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    import json
    (CONFIG_DIR / "config.json").write_text(json.dumps({
        "source": str(HOME),
        "target": str(TARGET),
        "expected_mount": "",
        "settle_seconds": 0.5,
        "poll_seconds": 0.3,
        "full_scan_minutes": 60,
        "new_folder_notify_gb": 5,
    }, indent=2))

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        stream=sys.stdout,
    )
    log = logging.getLogger("crosswalk-abnahme")

    # VORHER: Zählerstände
    ziel_vorher = zaehle_zieldateien()
    watches_vorher = verzeichnisse_gesamt()
    print(f"\n=== VORHER: Dateien im Sicherungsordner: {len(ziel_vorher)} "
          f"| Kernel-Watches bei 2.0.0-Verhalten (Home rekursiv): "
          f"{watches_vorher}\n")

    engine = SyncEngine(Config(), StateDB(DATA_DIR / "state.db"), log)
    engine.start()
    try:
        # -------------------------------------------- 1. Erstabgleich
        ok = warte(
            lambda: (not engine.snapshot()["initial"]
                     and engine.snapshot()["pending"] == 0),
            120, "Erstabgleich abgeschlossen",
        )
        warte(lambda: engine._observer is not None and engine._watches,
              60, "Beobachtungspunkte registriert")
        ziel_nachher = zaehle_zieldateien()
        erwartet = {
            "Dokumente/bericht.txt",
            "Bilder/foto.jpg",
            ".thunderbird/profiles.ini",
            ".thunderbird/abc.default-release/prefs.js",
            ".thunderbird/abc.default-release/logins.json",
            ".thunderbird/abc.default-release/key4.db",
            ".config/BraveSoftware/Brave-Browser/Local State",
            ".config/BraveSoftware/Brave-Browser/Default/Bookmarks",
            ".config/BraveSoftware/Brave-Browser/Default/Preferences",
            ".config/dconf/user",
        }
        protokoll("1 Erstabgleich läuft durch", ok,
                  f"initial={engine.snapshot()['initial']}")
        protokoll("1 Dateianzahlen vorher/nachher",
                  len(ziel_vorher) == 0
                  and set(ziel_nachher) == erwartet,
                  f"vorher: {len(ziel_vorher)} Dateien, nachher: "
                  f"{len(ziel_nachher)} Dateien "
                  f"(erwartet: {len(erwartet)}); fehlend/zuviel: "
                  f"{sorted(erwartet ^ set(ziel_nachher))}")
        protokoll("1 Verstecktes bleibt außen vor",
                  not any(r.startswith(".cache") or r.startswith("snap")
                          for r in ziel_nachher),
                  ".cache und snap nicht im Sicherungsordner")

        # -------------------------------------------- 2. Watches
        schluessel = set(engine._watches)
        erwartete_watches = {
            "", "Dokumente", "Bilder",
            ".thunderbird",
            ".config/BraveSoftware/Brave-Browser",
            ".config/dconf",
        }
        protokoll("2 inotify-Watches vorher/nachher",
                  schluessel == erwartete_watches,
                  f"vorher (2.0.0): {watches_vorher} Kernel-Watches "
                  f"(Home rekursiv) → nachher (2.1.0): "
                  f"{len(schluessel)} Beobachtungspunkte "
                  f"{sorted(schluessel)}")
        protokoll("2 kein Watch auf .cache",
                  not any(".cache" in s for s in schluessel)
                  and engine._watches[""].is_recursive is False,
                  "Quellwurzel nicht rekursiv, .cache ohne Watch")

        # -------------------------------------------- 5. .cache-Ereignis
        (HOME / ".cache" / "muell2.bin").write_bytes(b"y" * 1000)
        time.sleep(3)
        snap5 = engine.snapshot()
        protokoll("5 .cache löst kein Ereignis aus",
                  snap5["pending"] == 0
                  and ".cache/muell2.bin" not in zaehle_zieldateien(),
                  "Queue leer, nichts übertragen")

        # -------------------------------------------- 3. Thunderbird
        store = VersionStore(str(TARGET))
        (profil / "key4.db").write_text("SCHLUESSEL-V2")
        ok = warte(
            lambda: store.list_versions(
                ".thunderbird/abc.default-release/key4.db"),
            30, "Version von key4.db angelegt",
        )
        v_key = store.list_versions(".thunderbird/abc.default-release/key4.db")
        v_login = store.list_versions(
            ".thunderbird/abc.default-release/logins.json")
        stamp_key = v_key[0].file.name.rsplit(".v", 1)[1] if v_key else ""
        stamp_login = v_login[0].file.name.rsplit(".v", 1)[1] if v_login else ""
        protokoll("3 Thunderbird-Gruppe: identischer Stand",
                  ok and bool(v_login) and stamp_key == stamp_login,
                  f"key4.db und logins.json mit Stand {stamp_key} "
                  f"gesichert (Gruppen-Konsistenz §4.3)")
        # Programm „läuft nicht" (pgrep thunderbird → nichts) – die GUI
        # würde direkt wiederherstellen; hier Engine-Ebene:
        (profil / "logins.json").write_text("LOGIN-KAPUTT")
        (profil / "key4.db").write_text("SCHLUESSEL-KAPUTT")
        warte(lambda: engine.snapshot()["pending"] == 0
              and not engine.snapshot()["initial"], 30, "Kaputt-Stand übertragen")
        anzahl, fehler = engine.restore_preset("thunderbird", stamp_login)
        ok = ((profil / "logins.json").read_text() == "LOGIN-V1"
              and (profil / "key4.db").read_text() == "SCHLUESSEL-V1")
        protokoll("3 Thunderbird-Wiederherstellung",
                  ok and not fehler and anzahl == 2,
                  f"{anzahl} Dateien auf Stand {stamp_login} "
                  f"zurückgeholt, Inhalte stimmen")

        # -------------------------------------------- 3. Brave
        lese = brave / "Default" / "Bookmarks"
        lese.write_text("LESEZEICHEN-V2")
        warte(lambda: store.list_versions(
            ".config/BraveSoftware/Brave-Browser/Default/Bookmarks"),
            30, "Version von Bookmarks angelegt")
        v_bm = store.list_versions(
            ".config/BraveSoftware/Brave-Browser/Default/Bookmarks")
        lese.write_text("LESEZEICHEN-KAPUTT")
        warte(lambda: engine.snapshot()["pending"] == 0, 30,
              "Kaputt-Stand übertragen")
        stamp_bm = v_bm[0].file.name.rsplit(".v", 1)[1]
        anzahl, fehler = engine.restore_preset("brave", stamp_bm)
        ok = lese.read_text() == "LESEZEICHEN-V1"
        protokoll("3 Brave-Wiederherstellung", ok and not fehler,
                  f"Bookmarks auf Stand {stamp_bm} "
                  f"zurückgeholt, Inhalt stimmt")

        # -------------------------------------------- 4. Neuer Ordner > 5 GB
        neu = HOME / "Urlaubsfilme"
        neu.mkdir()
        film = neu / "sommer.mp4"
        with open(film, "wb") as f:
            f.truncate(6 * 1024**3)  # 6 GB Sparse-Datei
        hinweise: list[dict] = []
        ok = warte(
            lambda: bool(engine.snapshot()["new_folder_notice"]),
            60, "Hinweis auf neuen Ordner",
        )
        if ok:
            hinweise.append(engine.snapshot()["new_folder_notice"])
        notice = hinweise[0] if hinweise else {}
        protokoll("4 Hinweis bei neuem Ordner > 5 GB",
                  ok and notice.get("name") == "Urlaubsfilme"
                  and notice.get("size", 0) >= 5 * 1024**3,
                  f"Hinweis: {notice.get('name')}, "
                  f"{notice.get('size', 0) / 1024**3:.1f} GB")
        # Datei wird trotzdem übertragen (Abschnitt 5: „In Ordnung" ist
        # die Voreinstellung – Gesichert wird sofort)
        ok = warte(
            lambda: (TARGET / "Urlaubsfilme" / "sommer.mp4").is_file()
            and os.path.getsize(TARGET / "Urlaubsfilme" / "sommer.mp4")
            == 6 * 1024**3,
            600, "6-GB-Datei übertragen",
        )
        protokoll("4 Datei wird trotz Hinweis gesichert", ok,
                  "sommer.mp4 (6 GB) vollständig im Sicherungsordner")
        engine.accept_new_folder()
        time.sleep(2)
        protokoll("4 Hinweis erscheint nur einmal",
                  len(hinweise) == 1
                  and engine.snapshot()["new_folder_notice"] is None,
                  "nach ‚In Ordnung' kein erneuter Hinweis")
    finally:
        engine.stop()

    print("\n=== Zusammenfassung ===")
    fehler = [p for p, ok, _ in ERGEBNISSE if not ok]
    for punkt, ok, detail in ERGEBNISSE:
        print(f"  [{'OK ' if ok else 'FEHLER'}] {punkt}")
    print(f"{len(ERGEBNISSE) - len(fehler)}/{len(ERGEBNISSE)} Prüfpunkte bestanden")
    return 1 if fehler else 0


if __name__ == "__main__":
    raise SystemExit(main())
