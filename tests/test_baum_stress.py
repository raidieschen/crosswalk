"""Stresstest für den Wiederherstellungs-Baum (0.3.4, Auftrag §5.1).

Läuft wie test_gui_smoke.py nur mit GTK4/libadwaita und Display:

    xvfb-run -a dbus-run-session -- python3 -m pytest tests/test_baum_stress.py -v

Zwei Prüfungen gegen ein echtes Fenster mit künstlich verzögertem
Laden (50–300 ms, zufällig):

1. Stefans Absturzfolge aus Auftrag 0.3.4 Abschnitt 2 als eigener
   Test (Ordner A auf, Unterordner B auf – lädt –, A zu, Ergebnis
   für B kommt an, A wieder auf).
2. 500 zufällige Aktionen: Pfeil auf/zu, Zeile wählen, Reiter
   wechseln und zurück, Neu einlesen.

Danach gilt: kein Absturz, keine Gtk-CRITICAL/Gtk-WARNING im Lauf
(Log-Handler sammelt sie und macht sie zum Fehler) und die Liste
entspricht ``sichtbar()`` – gleiche Reihenfolge, jede Zeile genau
einmal. Auf Systemen ohne gi wird der Test sauber übersprungen.
"""
from __future__ import annotations

import logging
import random
import time
from pathlib import Path

import pytest

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk
except (ImportError, ValueError) as exc:
    pytest.skip(
        f"PyGObject/GTK4/libadwaita nicht nutzbar: {exc}",
        allow_module_level=True,
    )

from crosswalk.config import Config  # noqa: E402
from crosswalk.engine import SyncEngine  # noqa: E402
from crosswalk.state import StateDB  # noqa: E402
from crosswalk.wiederherstellung import BaumEintrag  # noqa: E402

from crosswalk import i18n as _i18n  # noqa: E402

_i18n.aktivieren("de")

# ------------------------------------------------------------ Baumdaten
# Vier Ebenen tief an einer Stelle, ein leerer Ordner (Infozeile),
# Dateien mit und ohne ältere Stände.
_DATEN = {
    "": [("Fotos", "ordner"), ("Dokumente", "ordner"),
         ("Musik", "ordner"), ("notizen.txt", "datei")],
    "Fotos": [("2024", "ordner"), ("2025", "ordner"),
              ("readme.txt", "datei")],
    "Fotos/2024": [("Sommer", "ordner"), ("IMG_1.jpg", "datei")],
    "Fotos/2024/Sommer": [("strand.jpg", "datei"), ("meer.jpg", "datei")],
    "Fotos/2025": [("silvester.jpg", "datei")],
    "Dokumente": [("Rechnungen", "ordner"), ("brief.txt", "datei")],
    "Dokumente/Rechnungen": [],
    "Musik": [("song.mp3", "datei")],
}

_verzoegerung = random.Random(20261126)  # nur die Wartezeiten


def _faelschung(engine) -> None:
    """Ersetzt das Ordner-Lesen durch einen verzögerten Kunstbestand
    (50–300 ms, wie im Auftrag). Alles andere bleibt die echte
    Engine."""
    def inhalt(rel: str):
        time.sleep(_verzoegerung.uniform(0.05, 0.3))
        aus = []
        for name, typ in _DATEN.get(rel, []):
            kind_rel = f"{rel}/{name}" if rel else name
            aus.append(BaumEintrag(
                name=name, rel=kind_rel, typ=typ, gesichert=True,
                staende=2 if typ == "datei" else 0))
        return aus

    engine.wiederherstellung_inhalt = inhalt


# ------------------------------------------------------------ Helfer
def _pump(milliseconds: int = 100) -> None:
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


def _pfeil(row):
    erstes = row.get_child().get_first_child()
    return erstes if isinstance(erstes, Gtk.Button) else None


def _ordner_zeile(liste, name: str):
    for r in _zeilen(liste):
        if _pfeil(r) is not None and _name(r) == name:
            return r
    return None


def _warte_auf(liste, name: str, ms: int = 5000) -> None:
    """Pumpt, bis eine Zeile mit diesem Namen sichtbar ist."""
    deadline = time.monotonic() + ms / 1000
    while time.monotonic() < deadline:
        _pump(25)
        if any(_name(r) == name for r in _zeilen(liste)):
            return
    raise AssertionError(f"Zeile „{name}“ nicht erschienen")


class GtkWaechter:
    """Log-Handler, der Gtk-CRITICAL/Gtk-WARNING sammelt (Auftrag:
    „der Kritisches zum Fehler macht")."""

    def __init__(self) -> None:
        self.meldungen: list[str] = []
        self._handler = 0

    def __enter__(self):
        self._handler = GLib.log_set_handler(
            "Gtk",
            GLib.LogLevelFlags.LEVEL_MASK,
            self._behandle)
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


def _liste_entspricht_modell(seite) -> None:
    modell = getattr(seite, "_modell", None)
    if modell is None:
        return  # 0.3.3-Gegenprobe: kein Modell – dort zählen die Warnungen
    keys = [seite._zeile_by_row[r].schluessel for r in _zeilen(seite.file_list)]
    assert keys == modell.sichtbar(), (
        f"Liste != sichtbar():\n{keys}\n{modell.sichtbar()}")
    assert len(keys) == len(set(keys)), f"Zeile doppelt: {keys}"


# ------------------------------------------------------------ Gerüst
@pytest.fixture(scope="module")
def stress_app(tmp_path_factory):
    """App + echtes Fenster, Engine mit verzögertem Kunstbestand."""
    tmp_path = tmp_path_factory.mktemp("crosswalk-stress")
    config = Config(tmp_path / "config.json")
    config.set("source", str(tmp_path / "quelle"))
    config.set("target", str(tmp_path / "ziel"))
    (tmp_path / "quelle").mkdir()
    (tmp_path / "ziel").mkdir()
    state_db = StateDB(tmp_path / "state.db")
    log = logging.getLogger("crosswalk-stress")
    engine = SyncEngine(config, state_db, log)
    _faelschung(engine)

    from crosswalk.gui.app import CrosswalkApp
    from crosswalk.logger import ring_handler

    app = CrosswalkApp(engine, ring_handler, start_hidden=False)
    if not app.register(None):
        engine.state_db.close()
        pytest.skip("Kein Session-Bus verfügbar (dbus-run-session nötig)")
    app.do_activate()
    _pump()
    yield app, engine
    try:
        if app.window is not None:
            app.window.destroy()
    except Exception:
        pass
    engine.state_db.close()


def _baum_laden(window, wurzel: str = "Fotos"):
    """Neu einlesen und warten, bis der Baum steht."""
    seite = window.pages["zeitleiste"]
    seite.refresh()
    _warte_auf(seite.file_list, wurzel)
    return seite


# ------------------------------------------------------------ Tests
def test_absturzfolge_aus_dem_befund(stress_app):
    """Auftrag §2: A auf, B (in A) auf – lädt –, A zu, Ergebnis für B
    kommt an, A wieder auf. Früher: Zeilen doppelt → Segfault."""
    app, _engine = stress_app
    with GtkWaechter() as waechter:
        seite = _baum_laden(app.window)
        liste = seite.file_list
        _pfeil(_ordner_zeile(liste, "Fotos")).emit("clicked")
        _warte_auf(liste, "2024")
        _pfeil(_ordner_zeile(liste, "2024")).emit("clicked")
        # Sofort zuklappen, bevor das Ergebnis für „2024" da ist –
        # ohne Pumpen dazwischen, das Ergebnis schlägt später auf.
        _pfeil(_ordner_zeile(liste, "Fotos")).emit("clicked")
        _pump(600)  # jetzt kommt das verspätete Ergebnis an
        _pfeil(_ordner_zeile(liste, "Fotos")).emit("clicked")
        _warte_auf(liste, "2024")
        _pump(400)
        _liste_entspricht_modell(seite)
    assert not waechter.meldungen, (
        f"Gtk-Meldungen im Lauf: {waechter.meldungen}")


def test_500_zufaellige_aktionen(stress_app):
    app, _engine = stress_app
    rnd = random.Random(2026)
    with GtkWaechter() as waechter:
        seite = _baum_laden(app.window)
        liste = seite.file_list
        for schritt in range(500):
            rows = _zeilen(liste)
            pfeile = [r for r in rows if _pfeil(r) is not None]
            wahl = rnd.random()
            if wahl < 0.45 and pfeile:
                _pfeil(rnd.choice(pfeile)).emit("clicked")
            elif wahl < 0.70 and rows:
                liste.select_row(rnd.choice(rows))
            elif wahl < 0.85:
                app.window.stack.set_visible_child_name("status")
                _pump(rnd.randint(5, 30))
                app.window.stack.set_visible_child_name("zeitleiste")
            else:
                seite.refresh()
            _pump(rnd.randint(10, 60))
        _pump(800)  # alle verspäteten Ergebnisse einsammeln
        _liste_entspricht_modell(seite)
    assert not waechter.meldungen, (
        f"Gtk-Meldungen im Lauf: {waechter.meldungen[:10]}")


def test_abgleich_laufzeit_bei_2000_zeilen(stress_app, capsys):
    """Größenordnung des Abgleichs fürs Protokoll (Auftrag §5.3):
    ein flacher Ordner mit 2.000 sichtbaren Zeilen."""
    app, engine = stress_app
    viele = [BaumEintrag(name=f"datei-{i:04d}.txt", rel=f"Viele/d-{i}",
                         typ="datei", gesichert=True) for i in range(2000)]
    alt = engine.wiederherstellung_inhalt

    def inhalt(rel: str):
        if rel == "":
            return [BaumEintrag(name="Viele", rel="Viele", typ="ordner",
                                gesichert=True)]
        return viele

    engine.wiederherstellung_inhalt = inhalt
    try:
        seite = _baum_laden(app.window, "Viele")
        _pfeil(_ordner_zeile(seite.file_list, "Viele")).emit("clicked")
        _warte_auf(seite.file_list, "datei-1999.txt")
        # Ehrlich messen: Modell direkt ändern, dann der eine Abgleich.
        modell = seite._modell
        k = ("ordner", "Viele")
        t0 = time.perf_counter()
        seite._baum_abgleichen()
        unveraendert = time.perf_counter() - t0
        modell.zuklappen(k)
        t0 = time.perf_counter()
        seite._baum_abgleichen()
        entfernen = time.perf_counter() - t0
        modell.aufklappen(k)  # False – Kinder liegen schon vor
        t0 = time.perf_counter()
        seite._baum_abgleichen()
        aufbau = time.perf_counter() - t0
        print(f"\nABGLEICH-MESSUNG (2000 Zeilen): unveraendert="
              f"{unveraendert * 1000:.1f} ms, entfernen="
              f"{entfernen * 1000:.1f} ms, aufbau={aufbau * 1000:.1f} ms")
        _liste_entspricht_modell(seite)
    finally:
        engine.wiederherstellung_inhalt = alt
