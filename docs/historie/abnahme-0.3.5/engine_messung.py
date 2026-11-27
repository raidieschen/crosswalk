"""Engine-Messung für Auftrag 0.3.5 (Nachweis 5.1): erster Aufruf und
Median der folgenden Aufrufe bei 9.000 und 100.000 Dateien.

Spiegelt die Messung des Abnahmetests (gleicher Bestandsaufbau,
gleiche Ordnerliste, gleiche Suchbegriffe), damit die Zahlen mit der
Prüfer-Referenz vergleichbar sind. Aufruf im jeweiligen Quellbaum:

    python3 engine_messung.py 9000
    python3 engine_messung.py 100000
"""
from __future__ import annotations

import logging
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

from crosswalk import __version__
from crosswalk.config import Config
from crosswalk.engine import SyncEngine
from crosswalk.state import StateDB

LOG = logging.getLogger("engine-messung")
ALLE_BAUSTEINE = ["thunderbird", "brave", "desktop", "flatpak_config",
                  "ssh_gpg", "keyrings"]
OBEN = ["Dokumente", "Bilder", "Downloads", "Musik", "Projekte",
        "Schreibtisch"]
PROG = [".thunderbird/abc.default/Mail/Local Folders",
        ".config/BraveSoftware/Brave-Browser/Default",
        ".local/share/applications", ".var/app/org.beispiel.App/config",
        ".config/sonstwas", ".ssh"]
ORDNER = ["", "Dokumente", "Bilder", "Downloads/o3", "Projekte/o1/o2",
          "Musik/o7", "Schreibtisch", "Dokumente/o12", "Bilder/o4/o9"]


def _bestand(n: int, saat: int = 7):
    rnd = random.Random(saat)
    rels = set()
    while len(rels) < n:
        if rnd.random() < 0.25:
            rels.add(f"{rnd.choice(PROG)}/d{len(rels)}")
        else:
            tiefe = rnd.randint(0, 3)
            teile = [rnd.choice(OBEN)] + [f"o{rnd.randint(0, 25)}"
                                          for _ in range(tiefe)]
            rels.add("/".join(teile + [f"Datei_{len(rels)}.odt"]))
    rels = sorted(rels)
    staende = []
    for i, rel in enumerate(rnd.sample(rels, n // 25)):
        art = "version" if i % 3 else "trash"
        staende.append((f".crosswalk/x/{i}", rel, art,
                        f"20261125-1{i % 10}0000", 1))
    for i in range(n // 100):
        staende.append((f".crosswalk/y/{i}", f"Dokumente/geloescht_{i}.odt",
                        "trash", "20261124-100000", 1))
    return rels, staende


def main() -> int:
    n = int(sys.argv[1])
    tmp = Path(tempfile.mkdtemp(prefix=f"crosswalk-engmess-{n}-"))
    home, ziel = tmp / "home", tmp / "ziel"
    home.mkdir()
    ziel.mkdir()
    db = StateDB(tmp / "s.db")
    rels, staende = _bestand(n)
    db.backup_files_ersetzen([(r, 1, 0.0) for r in rels])
    db.staende_ersetzen(staende)
    db.stat_set("timeline_index_built", "1")
    cfg = Config(tmp / "cfg.json")
    cfg.update({
        "source": str(home), "target": str(ziel),
        "selection_mode": "home_smart", "excluded_toplevel": [],
        "presets_enabled": list(ALLE_BAUSTEINE),
        "expected_mount": "", "delete_mode": "trash",
    })
    e = SyncEngine(cfg, db, LOG)

    t0 = time.perf_counter()
    e.wiederherstellung_inhalt("")
    kalt = time.perf_counter() - t0

    zeiten = []
    for _runde in range(3):
        for ordner in ORDNER[1:]:
            t0 = time.perf_counter()
            e.wiederherstellung_inhalt(ordner)
            zeiten.append(time.perf_counter() - t0)
        t0 = time.perf_counter()
        e.wiederherstellung_programmdaten()
        zeiten.append(time.perf_counter() - t0)
    warm = statistics.median(zeiten)

    # Suche: erster Suchaufruf nach dem Aufbau, dann Median
    zeiten_suche = []
    for begriff in ("datei_1", "o12", "geloescht", "thunder", "xyz"):
        t0 = time.perf_counter()
        e.wiederherstellung_suche(begriff, grenze=201)
        zeiten_suche.append(time.perf_counter() - t0)
    suche_warm = statistics.median(zeiten_suche)

    print(f"Version {__version__}, {n} Dateien "
          f"({len(rels)} Pfade, {len(staende)} Stände):")
    print(f"  erster Aufruf (Wurzel):        {kalt:8.3f} s")
    print(f"  Aufklappen/Programmdaten, Median über {len(zeiten)} "
          f"Aufrufe: {warm * 1000:8.1f} ms")
    print(f"  Suche, Median über 5 Begriffe: {suche_warm * 1000:8.1f} ms")
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
