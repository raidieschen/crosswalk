"""GUI-Messung für Auftrag 0.3.5 (Nachweis 5.2): Zeit vom Klick auf den
Pfeil bis die Kinder in der Liste stehen.

Echtes Fenster, echte Engine, 9.000 Dateien (wie bei Stefan), alle
Bausteine aktiv. Gemessen werden ein Ordner mit ~50 Einträgen
(„Dokumente") und einer mit ~2.000 („Viele"), je drei Runden:
Runde 1 = erstes Aufklappen (Engine liest), Runde 2/3 = erneutes
Aufklappen nach Zuklappen (reiner Zeilenaufbau, Bestand liegt im
Modell). Dazu die Dauer des ersten Einlesens der Wurzel.

Aufruf (im jeweiligen Quellbaum, 0.3.4 bzw. 0.3.5):

    xvfb-run -a dbus-run-session -- python3 gui_messung.py

Das Skript ist Messinstrument und gehört nicht zur Anwendung.
"""
from __future__ import annotations

import logging
import random
import sys
import tempfile
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402,F401

from crosswalk import __version__  # noqa: E402
from crosswalk import i18n as _i18n  # noqa: E402
from crosswalk.config import Config  # noqa: E402
from crosswalk.engine import SyncEngine  # noqa: E402
from crosswalk.state import StateDB  # noqa: E402

_i18n.aktivieren("de")

ALLE_BAUSTEINE = ["thunderbird", "brave", "desktop", "flatpak_config",
                  "ssh_gpg", "keyrings"]
OBEN = ["Bilder", "Downloads", "Musik", "Projekte", "Schreibtisch"]
PROG = [".thunderbird/abc.default/Mail/Local Folders",
        ".config/BraveSoftware/Brave-Browser/Default",
        ".local/share/applications", ".var/app/org.beispiel.App/config",
        ".config/sonstwas", ".ssh"]

N_GESAMT = 9000
N_VIELE = 2000
N_DOK = 50


def _bestand():
    """9.000 Dateien, fest verteilt: „Dokumente" 50 direkte Kinder,
    „Viele" 2.000 direkte Kinder, der Rest verteilt (25 % Programm-
    pfade) – dazu Stände wie im Abnahmetest. Feste Saat, damit der
    Lauf gegen 0.3.4 und 0.3.5 denselben Bestand sieht."""
    rnd = random.Random(7)
    rels = {f"Dokumente/d{i:02d}.txt" for i in range(1, N_DOK + 1)}
    rels |= {f"Viele/f{i:04d}.jpg" for i in range(1, N_VIELE + 1)}
    while len(rels) < N_GESAMT:
        if rnd.random() < 0.25:
            rels.add(f"{rnd.choice(PROG)}/d{len(rels)}")
        else:
            tiefe = rnd.randint(0, 3)
            teile = [rnd.choice(OBEN)] + [f"o{rnd.randint(0, 25)}"
                                          for _ in range(tiefe)]
            rels.add("/".join(teile + [f"Datei_{len(rels)}.odt"]))
    rels = sorted(rels)
    staende = []
    probe = [r for r in rels if not r.startswith((".", "Viele/",
                                                  "Dokumente/"))]
    for i, rel in enumerate(rnd.sample(probe, N_GESAMT // 25)):
        art = "version" if i % 3 else "trash"
        staende.append((f".crosswalk/x/{i}", rel, art,
                        f"20261125-1{i % 10}0000", 1))
    for i in range(N_GESAMT // 100):
        staende.append((f".crosswalk/y/{i}", f"Bilder/geloescht_{i}.odt",
                        "trash", "20261124-100000", 1))
    return rels, staende


def _pump(milliseconds: int = 50) -> None:
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + milliseconds / 1000
    while time.monotonic() < deadline:
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.005)


def _zeilen(liste) -> list:
    aus, i = [], 0
    while (r := liste.get_row_at_index(i)) is not None:
        aus.append(r)
        i += 1
    return aus


def _name(row) -> str:
    box = row.get_child()
    texte = box.get_first_child().get_next_sibling().get_next_sibling()
    return texte.get_first_child().get_label()


def _warte_auf(liste, name: str, ms: int = 30000) -> None:
    deadline = time.monotonic() + ms / 1000
    while time.monotonic() < deadline:
        _pump(25)
        if any(_name(r) == name for r in _zeilen(liste)):
            return
    raise AssertionError(f"Zeile „{name}“ nicht erschienen")


def _warte_geladen(seite, schluessel, ms: int = 30000) -> None:
    deadline = time.monotonic() + ms / 1000
    while time.monotonic() < deadline:
        _pump(10)
        if schluessel in seite._modell._geladen:
            _pump(10)  # den Abgleich desselben Rückrufs mitnehmen
            return
    raise AssertionError(f"{schluessel} nicht geladen")


class GtkWaechter:
    def __init__(self) -> None:
        self.meldungen: list[str] = []
        self._handler = 0

    def __enter__(self):
        self._handler = GLib.log_set_handler(
            "Gtk", GLib.LogLevelFlags.LEVEL_MASK, self._behandle)
        return self

    def __exit__(self, *exc):
        GLib.log_remove_handler("Gtk", self._handler)
        return False

    def _behandle(self, domain, log_level, message):
        kritisch = log_level & (
            GLib.LogLevelFlags.LEVEL_CRITICAL
            | GLib.LogLevelFlags.LEVEL_WARNING
            | GLib.LogLevelFlags.LEVEL_ERROR)
        if kritisch:
            self.meldungen.append(str(message))
        else:
            GLib.log_default_handler(domain, log_level, message, None)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="crosswalk-guimess-"))
    home, ziel = tmp / "home", tmp / "ziel"
    home.mkdir()
    ziel.mkdir()
    db = StateDB(tmp / "state.db")
    rels, staende = _bestand()
    db.backup_files_ersetzen([(r, 1, 0.0) for r in rels])
    db.staende_ersetzen(staende)
    db.stat_set("timeline_index_built", "1")
    cfg = Config(tmp / "config.json")
    cfg.update({
        "source": str(home), "target": str(ziel),
        "selection_mode": "home_smart", "excluded_toplevel": [],
        "presets_enabled": list(ALLE_BAUSTEINE),
        "expected_mount": "", "delete_mode": "trash",
    })
    engine = SyncEngine(cfg, db, logging.getLogger("crosswalk-guimess"))

    from crosswalk.gui.app import CrosswalkApp
    from crosswalk.logger import ring_handler

    app = CrosswalkApp(engine, ring_handler, start_hidden=False)
    if not app.register(None):
        print("ÜBERSPRUNGEN: kein Session-Bus (dbus-run-session nötig)")
        return 2
    app.do_activate()
    _pump(200)

    print(f"Version unter Messung: {__version__}")
    print(f"Bestand: {len(rels)} Dateien, {len(staende)} Stände, "
          f"Bausteine: {len(ALLE_BAUSTEINE)}")
    with GtkWaechter() as waechter:
        seite = app.window.pages["zeitleiste"]
        t0 = time.monotonic()
        seite.refresh()
        _warte_auf(seite.file_list, "Dokumente")
        print(f"Erstes Einlesen der Wurzel: "
              f"{(time.monotonic() - t0) * 1000:.0f} ms")

        for ordner, erstes_kind in (("Dokumente", "d01.txt"),
                                    ("Viele", "f0001.jpg")):
            for runde in range(1, 4):
                t0 = time.monotonic()
                seite._on_umschalten(None, ("ordner", ordner))
                _warte_geladen(seite, ("ordner", ordner))
                dauer = time.monotonic() - t0
                assert any(_name(r) == erstes_kind
                           for r in _zeilen(seite.file_list)), \
                    f"{erstes_kind} steht nicht in der Liste"
                print(f"{ordner} (~{N_DOK if ordner == 'Dokumente' else N_VIELE}"
                      f" Einträge) Aufklappen Runde {runde}: "
                      f"{dauer * 1000:.0f} ms")
                seite._on_umschalten(None, ("ordner", ordner))  # zuklappen
                _pump(30)
        # Zum Schluss beide offen lassen und Liste/Modell abgleichen
        seite._on_umschalten(None, ("ordner", "Dokumente"))
        _warte_geladen(seite, ("ordner", "Dokumente"))
        seite._on_umschalten(None, ("ordner", "Viele"))
        _warte_geladen(seite, ("ordner", "Viele"))
        keys = [seite._zeile_by_row[r].schluessel
                for r in _zeilen(seite.file_list)]
        assert keys == seite._modell.sichtbar(), "Liste != sichtbar()"
        assert len(keys) == len(set(keys)), "Zeile doppelt"
        print(f"Liste == sichtbar(): {len(keys)} Zeilen, keine doppelt.")
    if waechter.meldungen:
        print("GTK-WARNUNGEN:")
        for m in waechter.meldungen[:10]:
            print("  ", m)
        return 1
    print("Keine Gtk-CRITICAL/WARNING im Lauf.")
    try:
        app.window.destroy()
    except Exception:
        pass
    engine.state_db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
