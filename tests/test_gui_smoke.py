"""GUI-Smoke-Test für die GTK4/libadwaita-Oberfläche (2.0).

Läuft NICHT im normalen Testlauf mit: Er braucht PyGObject, GTK4 und
libadwaita (Systempakete) sowie ein Display. Ausführen z. B. so:

    sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
    xvfb-run -a dbus-run-session -- python3 -m pytest tests/test_gui_smoke.py -v

Auf Systemen ohne gi wird der Test sauber übersprungen.
"""
from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

import pytest

# Robuster Wächter: Bei fehlender ODER kaputter PyGObject-Installation
# (ImportError irgendwo innerhalb von gi, fehlende Typelibs → ValueError)
# wird der gesamte Test übersprungen statt mit Sammelfehler abzubrechen.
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
from crosswalk.engine import EngineState, SyncEngine  # noqa: E402
from crosswalk.state import StateDB  # noqa: E402

# 0.3.0 (A4): Sprach-Nachweis – die Suite lässt sich je Sprache fahren:
#     CROSSWALK_TEST_SPRACHE=fr xvfb-run -a dbus-run-session -- \
#         python3 -m pytest tests/test_gui_smoke.py
# Ohne die Variable läuft alles wie bisher auf Deutsch (NullTranslations).
import os as _os  # noqa: E402

from crosswalk import i18n as _i18n  # noqa: E402

_i18n.aktivieren(_os.environ.get("CROSSWALK_TEST_SPRACHE", "de"))


def _pump(milliseconds: int = 100) -> None:
    """GTK-Hauptschleife kurz laufen lassen (idle_add-Callbacks abarbeiten)."""
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + milliseconds / 1000
    while time.monotonic() < deadline:
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.005)


@pytest.fixture(scope="module")
def gui_app(tmp_path_factory):
    """App + Fenster gegen temporäre Config/DB, ohne Engine-Threads.

    Modul-weit: Eine GApplication kann pro Prozess nur einmal auf dem
    Bus registriert werden – ein zweites register() scheitert mit
    „object already exported". Daher eine App für alle Tests.
    """
    tmp_path = tmp_path_factory.mktemp("crosswalk-gui")
    config = Config(tmp_path / "config.json")
    config.set("source", str(tmp_path / "quelle"))
    config.set("target", str(tmp_path / "ziel"))
    (tmp_path / "quelle").mkdir()
    (tmp_path / "ziel").mkdir()
    state_db = StateDB(tmp_path / "state.db")
    log = logging.getLogger("crosswalk-test")
    engine = SyncEngine(config, state_db, log)

    from crosswalk.gui.app import CrosswalkApp
    from crosswalk.logger import ring_handler

    app = CrosswalkApp(engine, ring_handler, start_hidden=False)
    if not app.register(None):
        engine.state_db.close()
        pytest.skip("Kein Session-Bus verfügbar (dbus-run-session nötig)")
    yield app, engine
    # Aufräumen ohne do_shutdown (Engine läuft nicht) – nur DB schließen.
    try:
        if app.window is not None:
            app.window.destroy()
    except Exception:
        pass
    engine.state_db.close()


def test_window_builds_and_pages_exist(gui_app):
    app, engine = gui_app
    app.do_activate()
    _pump()
    window = app.window
    assert window is not None, "Fenster wurde nicht erstellt"
    assert set(window.pages) == {
        "status", "auswahl", "zeitleiste", "einstellungen", "log",
    }
    # Alle Seiten-Widgets sind im Stapel:
    for name in window.pages:
        assert window.stack.get_child_by_name(name) is not None


def test_status_updates_from_snapshot(gui_app):
    app, engine = gui_app
    app.do_activate()
    _pump()
    snap = engine.snapshot()
    app.window.update_status(snap)
    _pump()
    status = app.window.pages["status"]
    assert snap["state"].value in (
        status.status_big.get_label(),
        EngineState.IDLE.value,
        EngineState.NO_CONFIG.value,
    )
    assert status.stat_pending.get_label() is not None
    assert status.stat_total.get_label() is not None


def test_status_gerade_eben_bereich(gui_app):
    """M4: Bereich „Gerade eben" – fünf Zeilen (0.2.13/C10: statt acht),
    neueste oben, Ruhezeile. 0.2.11 (C6): Ungenutzte Zeilen bleiben
    sichtbar, aber leer (feste Höhe); das Tempo steht in einem eigenen
    Label am rechten Rand."""
    app, engine = gui_app
    app.do_activate()
    _pump()
    status = app.window.pages["status"]
    assert len(status.activity_rows) == 5
    snap = engine.snapshot()
    snap["recent_actions"] = [
        ("12:31:05", "gesichert", "Dokumente/Bewerbung.odt", 2_200_000),
        ("12:31:02", "älterer Stand angelegt",
         "Dokumente/Bewerbung.odt", 2_100_000),
        ("12:30:58", "in den Papierkorb", "Bilder/alt.jpg", 0),
    ]
    snap["state"] = EngineState.IDLE
    app.window.update_status(snap)
    _pump()
    erste = status.activity_rows[0].get_label()
    assert erste.startswith("12:31:05 · gesichert · Dokumente/Bewerbung.odt")
    assert "2,2 MB" in erste  # dezimal /1000, deutsches Komma (2.1.2/B5)
    assert status.activity_rows[1].get_label().startswith(
        "12:31:02 · älterer Stand angelegt · "
    )
    assert "alt.jpg" in status.activity_rows[2].get_label()
    # C6: Zeile vier belegt ihren Platz – sichtbar, aber ohne Text.
    assert status.activity_rows[3].get_visible()
    assert status.activity_rows[3].get_label() == ""
    # Ruhezustand: „Alles aktuell. Zuletzt gesichert: … um 12:31"
    assert status.activity_current.get_label() == (
        "Alles aktuell. Zuletzt gesichert: "
        "Dokumente/Bewerbung.odt um 12:31"
    )
    # Laufender Vorgang verdrängt die Ruhezeile; das Tempo steht seit
    # 0.2.11 (C6) in einem eigenen Label am rechten Rand.
    snap["current_operation"] = "Übertrage: Musik/Album"
    snap["throughput"] = {"files_per_min": 84, "mb_per_s": 12.4}
    app.window.update_status(snap)
    _pump()
    assert status.activity_current.get_label() == "Übertrage: Musik/Album"
    assert status.activity_tempo.get_label() == (
        "84 Dateien/Minute · 12,4 MB/s"
    )


def test_tab_switching(gui_app):
    app, engine = gui_app
    app.do_activate()
    _pump()
    for name in ("auswahl", "zeitleiste", "einstellungen", "log",
                 "status"):
        app.window.show_tab(name)
        _pump(30)
        assert app.window.stack.get_visible_child_name() == name


def test_theme_switching(gui_app):
    app, engine = gui_app
    app.do_activate()
    manager = Adw.StyleManager.get_default()
    app.apply_theme("dark")
    assert manager.get_color_scheme() == Adw.ColorScheme.FORCE_DARK
    app.apply_theme("light")
    assert manager.get_color_scheme() == Adw.ColorScheme.FORCE_LIGHT
    app.apply_theme("system")
    assert manager.get_color_scheme() == Adw.ColorScheme.DEFAULT


def test_delete_guard_dialog_flow(gui_app, monkeypatch):
    """Notbremse: Guard im Snapshot → Dialog → Antwort steuert die Engine."""
    app, engine = gui_app
    app.do_activate()
    _pump()
    from crosswalk.gui import compat

    captured: dict = {}

    def spy(parent, heading, body, buttons, callback,
            default="cancel", cancel="cancel"):
        captured.update(heading=heading, buttons=buttons, callback=callback)

    monkeypatch.setattr(compat, "show_alert", spy)
    engine._delete_guard = True
    app.window.update_status(engine.snapshot())
    _pump()
    assert app.window._guard_dialog_open, "Notbremse-Dialog nicht geöffnet"
    assert "Lösch" in captured["heading"]
    assert any(b[0] == "drop" for b in captured["buttons"])
    assert any(b[0] == "allow" for b in captured["buttons"])
    # Nutzer verwirft die Löschaufträge:
    captured["callback"]("drop")
    assert app.window._guard_dialog_open is False
    assert engine.snapshot()["delete_guard"] is False
    # Erneuter Auslöser → Dialog kommt wieder:
    engine._delete_guard = True
    app.window.update_status(engine.snapshot())
    _pump()
    assert app.window._guard_dialog_open
    captured["callback"]("allow")
    assert engine.snapshot()["delete_guard"] is False


def test_selection_page_lists_home_folders(gui_app):
    """„Was wird gesichert“ zeigt sichtbare Home-Ordner mit Schaltern."""
    app, engine = gui_app
    app.do_activate()
    _pump()
    seite = app.window.pages["auswahl"]
    seite.refresh()
    _pump()
    # Die Test-Quelle ist leer → keine Ordner-Schalter, aber die
    # Programmdaten-Gruppe existiert und die Seite ist im Modus home_smart.
    assert engine.config.get("selection_mode") == "home_smart"
    assert seite.group_ordner.get_visible()
    assert seite.group_bausteine.get_visible()


def test_wizard_builds_three_steps(gui_app):
    """Der Einrichtungs-Assistent hat drei Seiten (Navigation, B5):
    immer nur EINE sichtbar, Schrittanzeige „Schritt n von 3", der
    Extra-Knopf „Verbindung testen" ist entfallen."""
    from crosswalk.gui import compat
    from crosswalk.gui.wizard import SetupWizard

    app, engine = gui_app
    app.do_activate()
    _pump()
    fertig = []
    wizard = SetupWizard(app, engine, on_finished=lambda: fertig.append(1))
    _pump()
    assert wizard._seite1.get_title() == "Schritt 1 von 3"
    assert wizard._seite2.get_title() == "Schritt 2 von 3"
    assert wizard._seite3.get_title() == "Schritt 3 von 3"
    # Es ist genau eine Seite sichtbar – die erste:
    if compat.HAS_NAVIGATION_VIEW:
        assert wizard.nav.get_visible_page() is wizard._seite1
    else:
        assert wizard.nav.get_visible_child() is wizard._seite1
    # B5: „Weiter" prüft und speichert – der separate Testknopf ist weg.
    assert wizard.ziel.btn_test is None
    assert wizard.ziel.btn_save is None
    wizard.destroy()


def test_wizard_shows_existing_backup_options(gui_app):
    """K1.2 (Abnahme): Assistent mit nicht-leerem Ziel zeigt die drei
    Optionen; ‚Fortführen' merkt die Fortführung seit 1.0.5 nur vor –
    die Konfiguration bleibt bis „Fertig" unangetastet."""
    from crosswalk.gui.wizard import SetupWizard

    app, engine = gui_app
    app.do_activate()
    _pump()
    ziel = Path(engine.config.get("target"))
    (ziel / "Dokumente").mkdir(exist_ok=True)
    (ziel / "Dokumente" / "alt.txt").write_text("alt", encoding="utf-8")
    wizard = SetupWizard(app, engine, on_finished=lambda: None)
    wizard.present()
    _pump()
    # Der Scan läuft normalerweise asynchron – hier direkt anzeigen:
    wizard._bestand_anzeigen(3, 1024, time.time())
    _pump()
    assert wizard._bestand_karte is not None
    beschreibung = wizard._bestand_karte.get_description()
    assert "bereits eine Sicherung" in beschreibung
    assert "3 Dateien" in beschreibung
    beschriftungen = [b.get_label() for b in wizard._bestand_knoepfe]
    assert beschriftungen == [
        "Daten auf diesen Rechner zurückholen",
        "Sicherung auf diesem Rechner fortführen",
        "Anderen Ordner wählen",
    ]
    # „Fortführen" → nur vormerken (1.0.5), Karte weg, weiter zu 2.
    wizard._bestand_knoepfe[1].emit("clicked")
    _pump(600)  # Übergangsanimation abwarten
    assert not engine.config.get("adopt_existing_on_start")
    assert wizard.einrichtung._fortfuehren is True
    assert wizard._bestand_karte is None
    from crosswalk.gui import compat
    if compat.HAS_NAVIGATION_VIEW:
        assert wizard.nav.get_visible_page() is wizard._seite2
    else:
        assert wizard.nav.get_visible_child() is wizard._seite2
    wizard.destroy()


def test_wizard_zaehlt_bestand_ohne_zu_speichern(gui_app, tmp_path):
    """1.0.5 (A1/A2): „Weiter" mit befülltem Ziel zeigt während der
    Suche eine laufende Zahl in der Statuszeile, und das Ziel bleibt
    bis zur Entscheidung aus der Konfiguration heraus (nichts wird
    vor „Fertig" geschrieben)."""
    from crosswalk.gui.wizard import SetupWizard

    app, engine = gui_app
    app.do_activate()
    _pump()
    ziel = tmp_path / "bestand"
    ziel.mkdir()
    for i in range(250):
        (ziel / f"datei-{i:03d}.txt").write_text("x", encoding="utf-8")
    altes_ziel = engine.config.get("target")
    alter_mount = engine.config.get("expected_mount", "")
    engine.config.update({"target": "", "expected_mount": ""})
    try:
        wizard = SetupWizard(app, engine, on_finished=lambda: None)
        wizard.present()
        _pump()
        wizard.ziel.edit_target.set_text(str(ziel))
        _pump()
        gemeldet = []
        original = wizard._status_setzen

        def aufzeichnen(lauf, text):
            gemeldet.append(text)
            return original(lauf, text)

        wizard._status_setzen = aufzeichnen
        wizard.knopf_weiter1.emit("clicked")
        # Prüfung und Suche laufen in Hintergrund-Threads – abwarten,
        # bis die Bestandskarte erscheint (großzügig bemessen).
        for _ in range(200):
            _pump(100)
            if wizard._bestand_karte is not None:
                break
        assert wizard._bestand_karte is not None
        # Während der Suche stand eine Zahl in der Statuszeile.
        assert any("Datei" in t and any(z.isdigit() for z in t)
                   for t in gemeldet)
        # Noch ist nichts in der Konfiguration angekommen:
        assert engine.config.get("target") == ""
        # Entscheidung „Fortführen" – weiterhin nur vorgemerkt.
        wizard._bestand_knoepfe[1].emit("clicked")
        _pump(600)
        assert engine.config.get("target") == ""
        assert not engine.config.get("adopt_existing_on_start")
        assert wizard.einrichtung._fortfuehren is True
        wizard.destroy()
    finally:
        engine.config.update(
            {"target": altes_ziel, "expected_mount": alter_mount})


def test_wizard_abbrechen_auf_allen_seiten(gui_app, monkeypatch):
    """1.0.6: Jede Seite hat „Abbrechen" (unauffällig); der Klick ruft
    einrichtung.abbrechen() und beendet Crosswalk ganz (app.quit) –
    ohne Rückfrage. Nach abgeschlossenem „Zurückholen" kommt erst der
    Dialog; „Weiter einrichten" lässt alles offen, „Beenden" beendet."""
    from crosswalk.gui import compat
    from crosswalk.gui.wizard import SetupWizard

    app, engine = gui_app
    app.do_activate()
    _pump()
    wizard = SetupWizard(app, engine, on_finished=lambda: None)
    wizard.present()
    _pump()
    # Drei Seiten → drei Abbrechen-Knöpfe, keiner hervorgehoben.
    assert len(wizard._abbruch_knoepfe) == 3
    for knopf in wizard._abbruch_knoepfe:
        assert knopf.get_label() == "Abbrechen"
        assert "suggested-action" not in knopf.get_css_classes()
    beendet = []
    abgebrochen = []
    dialoge = []
    monkeypatch.setattr(wizard.app_, "quit", lambda: beendet.append(1))
    original = wizard.einrichtung.abbrechen
    wizard.einrichtung.abbrechen = (
        lambda: (abgebrochen.append(1), original())[1])
    monkeypatch.setattr(
        compat, "show_alert", lambda *a, **kw: dialoge.append((a, kw)))
    wizard._abbruch_knoepfe[0].emit("clicked")
    _pump()
    assert abgebrochen == [1]
    assert beendet == [1]
    assert dialoge == []
    wizard.destroy()

    # Nach „Zurückholen": erst der Dialog.
    wizard2 = SetupWizard(app, engine, on_finished=lambda: None)
    wizard2.present()
    _pump()
    wizard2._zurueckgeholt = True
    monkeypatch.setattr(wizard2.app_, "quit", lambda: beendet.append(2))
    aufrufe = []

    def dialog_weiter(*args, **_kw):
        aufrufe.append(args)
        args[4]("weiter")  # „Weiter einrichten" – Abbruch des Dialogs

    monkeypatch.setattr(compat, "show_alert", dialog_weiter)
    wizard2._abbruch_knoepfe[1].emit("clicked")
    _pump()
    assert len(aufrufe) == 1
    assert aufrufe[0][1] == "Einrichtung abbrechen?"
    assert ("zurückgeholten Dateien bleiben auf diesem Rechner"
            in aufrufe[0][2])
    assert [b[1] for b in aufrufe[0][3]] == ["Weiter einrichten", "Beenden"]
    assert beendet == [1]  # nichts beendet, Assistent bleibt
    # Dieselbe Rückfrage, diesmal „Beenden" gewählt:
    def dialog_beenden(*args, **_kw):
        args[4]("beenden")

    monkeypatch.setattr(compat, "show_alert", dialog_beenden)
    wizard2._abbruch_knoepfe[1].emit("clicked")
    _pump()
    assert beendet == [1, 2]
    wizard2.destroy()


def test_restore_wizard_flow(gui_app):
    """K2.4 (Abnahme): Assistent zeigt Ordner + Bausteine mit Häkchen
    und stellt wieder her; Konflikt → ‚(wiederhergestellt)' daneben."""
    from crosswalk.gui.restore_wizard import RestoreWizard

    app, engine = gui_app
    app.do_activate()
    _pump()
    ziel = Path(engine.config.get("target"))
    quelle = Path(engine.config.get("source"))
    (ziel / "Dokumente").mkdir(exist_ok=True)
    (ziel / "Dokumente" / "bericht.txt").write_text(
        "sicherung", encoding="utf-8")
    profil = ziel / ".thunderbird" / "abc.default-release"
    profil.mkdir(parents=True, exist_ok=True)
    (ziel / ".thunderbird" / "profiles.ini").write_text(
        "[Profile0]\n", encoding="utf-8")
    (profil / "prefs.js").write_text("prefs", encoding="utf-8")
    (quelle / "Dokumente").mkdir(exist_ok=True)
    (quelle / "Dokumente" / "bericht.txt").write_text(
        "lokal", encoding="utf-8")

    # 0.2.2 (Befund 3a/3b): Der Assistent liest die Programmdaten aus
    # der Zeitleisten-Datenbank. Die hier direkt auf dem Sicherungs-
    # ordner angelegten Dateien gleicht der Pflegelauf ab – in der
    # Anwendung kommen Inhalte über die Engine bzw. den Pflegelauf an.
    engine.run_maintenance()

    wizard = RestoreWizard(app.window, engine)
    _pump()
    # Schritt 1 + 2: Häkchen vorhanden und voreingestellt.
    assert "Dokumente" in wizard._ordner_checks
    assert wizard._ordner_checks["Dokumente"].get_active()
    assert "thunderbird" in wizard._baustein_checks
    assert wizard._baustein_checks["thunderbird"].get_active()
    # Schritt 3: Lauf starten und auf das Ende warten.
    wizard._starten(None)
    deadline = time.time() + 15
    while time.time() < deadline and not wizard.fertig_knopf.get_sensitive():
        _pump(50)
    assert wizard.fertig_knopf.get_sensitive(), "Wiederherstellung hängt"
    assert (quelle / "Dokumente" / "bericht (wiederhergestellt).txt"
            ).read_text(encoding="utf-8") == "sicherung"
    assert (quelle / "Dokumente" / "bericht.txt").read_text(
        encoding="utf-8") == "lokal"
    assert (quelle / ".thunderbird" / "abc.default-release" / "prefs.js"
            ).read_text(encoding="utf-8") == "prefs"
    wizard.destroy()


def test_excludes_hint_accept_flow(gui_app):
    """M3: Hinweis unter Einstellungen → Erweitert; ‚Übernehmen'
    ersetzt die Liste und lässt den Hinweis nicht wiederkommen."""
    from crosswalk.config import DEFAULT_EXCLUDES
    from crosswalk.gui.pages import ExcludesSection

    app, engine = gui_app
    app.do_activate()
    _pump()
    engine.config.set("excludes", ["*/.git/*", "*/Cache/*", "eigenes/*"])
    engine.config.set("excludes_hint_pending", True)

    sektion = ExcludesSection(engine, app.window)
    _pump()
    assert sektion.hint_group is not None, "Hinweis fehlt"
    sektion._on_hint_accept(None)
    _pump()
    assert engine.config.get("excludes") == DEFAULT_EXCLUDES
    assert engine.config.get("excludes_hint_pending") is False
    assert sektion.hint_group is None
    # Und er bleibt weg:
    sektion2 = ExcludesSection(engine, app.window)
    assert sektion2.hint_group is None


def test_human_size_deutsch_dezimal(gui_app):
    """2.1.2/B5 (Abnahme): einheitliche Größenangabe dezimal (/1000)
    mit deutschem Komma – dieselbe Funktion überall."""
    from crosswalk.gui.pages import human_size

    assert human_size(999) == "999 Bytes"
    assert human_size(1_234_567) == "1,2 MB"
    assert human_size(8_900_000_000) == "8,9 GB"


def test_einstellungen_refresh_laedt_neues_ziel(gui_app):
    """2.1.2/B6 (Abnahme): Wird das Ziel außerhalb der Einstellungen
    gespeichert (z. B. vom Assistenten), zeigt refresh() den neuen
    Wert – ohne ungespeicherte Eingaben zu überschreiben."""
    app, engine = gui_app
    app.do_activate()
    _pump()
    seite = app.window.pages["einstellungen"]
    feld = seite.target_section.edit_target
    alter_wert = feld.get_text()
    # 1. Neuer Konfigurationswert → refresh() zeigt ihn an.
    engine.config.set("target", "/tmp/crosswalk-neu-vom-assistenten")
    seite.refresh()
    _pump()
    assert feld.get_text() == "/tmp/crosswalk-neu-vom-assistenten"
    # 2. Ungespeicherte Eingabe bleibt beim refresh() stehen.
    feld.set_text("/tmp/vom-nutzer-getippt")
    engine.config.set("target", "/tmp/noch-ein-anderes")
    seite.refresh()
    _pump()
    assert feld.get_text() == "/tmp/vom-nutzer-getippt"
    # Aufräumen: Konfiguration und Anzeige zurücksetzen.
    engine.config.set("target", alter_wert)
    seite.target_section._geladen = "/tmp/vom-nutzer-getippt"
    seite.refresh()


def test_einstellungen_zeigt_aufbewahrte_daten(gui_app):
    """2.1.2/B1: Erweitert zeigt Anzahl+Größe der Aufbewahrungen und
    bietet „Aufbewahrte Daten löschen …" an."""
    app, engine = gui_app
    app.do_activate()
    _pump()
    # Aufbewahrungslandschaft im Datenordner (vorher leer ausgehen):
    import shutil

    from crosswalk.config import DATA_DIR

    shutil.rmtree(DATA_DIR / "vor-wiederherstellung", ignore_errors=True)
    ort = (DATA_DIR / "vor-wiederherstellung" / "20260101-120000"
           / ".thunderbird")
    ort.mkdir(parents=True, exist_ok=True)
    (ort / "prefs.js").write_text("daten", encoding="utf-8")
    try:
        seite = app.window.pages["einstellungen"]
        seite._refresh_aufbewahrungen()
        _pump()
        assert "prefs.js" not in seite.row_aufbewahrt.get_subtitle()
        assert "1 Datei" in seite.row_aufbewahrt.get_subtitle()
        assert "5 Bytes" in seite.row_aufbewahrt.get_subtitle()
        assert seite.btn_aufbewahrt_loeschen.get_sensitive()
        # Löschen (ohne Dialog) räumt auf und aktualisiert die Zeile:
        engine.aufbewahrungen_loeschen()
        seite._refresh_aufbewahrungen()
        assert seite.row_aufbewahrt.get_subtitle() == "Keine vorhanden"
        assert not seite.btn_aufbewahrt_loeschen.get_sensitive()
    finally:
        import shutil

        shutil.rmtree(DATA_DIR / "vor-wiederherstellung",
                      ignore_errors=True)


def test_kein_sichtbarer_synology_hinweis_mehr(gui_app):
    """2.1.2/B7: „(Synology)" steht in keinem sichtbaren Text mehr –
    weder in den Einstellungen noch im Assistenten."""
    from crosswalk.gui.wizard import SetupWizard

    app, engine = gui_app
    app.do_activate()
    _pump()
    seite = app.window.pages["einstellungen"]
    assert "Synology" not in seite.target_section.group.get_description()
    wizard = SetupWizard(app, engine, on_finished=lambda: None)
    _pump()
    assert "Synology" not in wizard.ziel.group.get_description()
    wizard.destroy()


def test_no_qt_anywhere():
    """Die 2.0 darf keinerlei Qt-Abhängigkeit mehr enthalten."""
    root = Path(__file__).resolve().parents[1]
    offenders = []
    for path in (root / "crosswalk").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "PySide" in text or "PyQt" in text or "from qtpy" in text:
            offenders.append(str(path))
    assert not offenders, f"Qt-Referenzen gefunden: {offenders}"
    assert "PySide6" not in (root / "requirements.txt").read_text("utf-8")
    assert "PySide6" not in sys.modules


def test_status_eingeschraenkte_ueberwachung_ehrlich(gui_app):
    """2.1.3 (Befund 0c): Bei (Teil-)Ausfall der Echtzeit-Überwachung
    zeigt der Status NIE nur „Alles aktuell" – Titel, Unterzeile,
    „Mehr erfahren" und (über publish_status) Tray-Gelb."""
    app, engine = gui_app
    app.do_activate()
    _pump()
    status = app.window.pages["status"]
    snap = engine.snapshot()
    snap["state"] = EngineState.IDLE
    snap["watch_status"] = "eingeschraenkt"
    snap["watch_unbeobachtet"] = 3
    app.window.update_status(snap)
    _pump()
    assert "Echtzeit-Überwachung eingeschränkt" in \
        status.status_big.get_label()
    assert "Alles aktuell" not in status.status_big.get_label()
    assert "5 Minuten" in status.status_hint.get_label()
    assert status.watch_more_row.get_visible()
    assert status.activity_current.get_label() == (
        "Alles gesichert – Überwachung eingeschränkt.")
    # Totalausfall: eigene, ehrliche Zeile
    snap["watch_status"] = "ausgefallen"
    app.window.update_status(snap)
    _pump()
    assert "ausgefallen" in status.status_big.get_label()
    # Und zurück: normale Anzeige, Hinweis verschwindet
    snap["watch_status"] = "ok"
    app.window.update_status(snap)
    _pump()
    assert status.status_big.get_label() == "Alles aktuell"
    assert not status.watch_more_row.get_visible()


# ---------------------------------------------------------------------------
# 0.2.5 (Arbeitsauftrag „Wiederherstellung", Abschnitt 6): eigene
# GUI-Tests zum neuen Reiter.
# ---------------------------------------------------------------------------
def _wh_engine(tmp_path):
    """Engine mit gesicherter Welt: veränderte Datei, gelöschte Datei,
    versteckte Datei (→ Programmdaten-Knoten)."""
    from datetime import datetime, timedelta

    src = tmp_path / "quelle"
    dst = tmp_path / "ziel"
    (src / "Dokumente").mkdir(parents=True)
    (dst / "Dokumente").mkdir(parents=True)
    for seite in (src, dst):
        (seite / "Dokumente" / "brief.odt").write_text("neu", "utf-8")
        (seite / ".bashrc").write_text("alias x=1", "utf-8")
    alt = JETZT = datetime.now().replace(microsecond=0) - timedelta(days=1)
    stand = dst / ".crosswalk" / "versionen" / (
        f"Dokumente/brief.odt.v{alt:%Y%m%d-%H%M%S}")
    stand.parent.mkdir(parents=True, exist_ok=True)
    stand.write_text("alt", "utf-8")
    papier = dst / ".crosswalk" / "papierkorb" / (
        f"Dokumente/weg.odt.d{alt:%Y%m%d-%H%M%S}")
    papier.parent.mkdir(parents=True, exist_ok=True)
    papier.write_text("weg", "utf-8")

    config = Config(tmp_path / "config.json")
    config.set("source", str(src))
    config.set("target", str(dst))
    config.set("version_days", 0)
    log = logging.getLogger("crosswalk-test-wh")
    engine = SyncEngine(config, StateDB(tmp_path / "wh.db"), log)
    engine.run_maintenance()
    return engine, src, dst


def test_reiter_heisst_wiederherstellung(gui_app):
    """Abschnitt 1a: Der Reiter heißt „Wiederherstellung“ (interner
    Schlüssel bleibt „zeitleiste")."""
    app, engine = gui_app
    app.do_activate()
    _pump()
    seite = app.window.pages["zeitleiste"]
    page = app.window.stack.get_page(seite.widget)
    assert page.get_title() == "Wiederherstellung"


def test_ladeanzeige_sichtbar_waehrend_ladens(gui_app, tmp_path):
    """Abschnitt 4a: Während des Einlesens steht die große
    Ladeanzeige (Spinner), keine leeren Listen."""
    from crosswalk.gui.pages import TimelinePage

    app, _ = gui_app
    app.do_activate()
    _pump()
    engine, _src, _dst = _wh_engine(tmp_path)
    seite = TimelinePage(engine, app.window)
    seite.refresh()
    # Sofort nach dem Aufruf, ohne die Hauptschleife laufen zu lassen:
    assert seite.zustand_stack.get_visible_child_name() == "laden"
    assert seite.lade_spinner.get_property("spinning")
    _pump(400)
    assert seite.zustand_stack.get_visible_child_name() == "inhalt"
    engine.state_db.close()


def test_programmdaten_knoten_zugeklappt(gui_app, tmp_path):
    """Abschnitt 1b: Genau ein Knoten „Programmdaten“ am Ende der
    Wurzel – zugeklappt; versteckte Dateien tauchen in der Wurzel
    nicht auf."""
    from crosswalk.gui.pages import TimelinePage

    app, _ = gui_app
    app.do_activate()
    _pump()
    engine, _src, _dst = _wh_engine(tmp_path)
    seite = TimelinePage(engine, app.window)
    seite.refresh()
    _pump(400)
    namen = [z.eintrag.name for z in _wurzel_zeilen(seite)]
    assert namen.count("Programmdaten") == 1
    assert namen[-1] == "Programmdaten", "Programmdaten steht nicht am Ende"
    assert ".bashrc" not in namen, "Versteckte Datei in der Wurzel sichtbar"
    pd = _wurzel_zeilen(seite)[-1]
    assert pd.eintrag.typ == "programmdaten"
    assert not seite._modell.ist_aufgeklappt(pd.schluessel), "Programmdaten ist aufgeklappt"
    assert pd.schluessel not in seite._modell._geladen, "Programmdaten wurde vorschnell geladen"
    engine.state_db.close()


def test_wiederherstellen_ohne_zielort_dialog(gui_app, tmp_path, monkeypatch):
    """Abschnitt 1e: Wiederherstellen geht immer an den Originalort –
    der Bestätigungsdialog fragt keinen Zielort ab (Variante „lokal
    vorhanden" und Variante „lokal fehlt")."""
    from crosswalk.gui import compat
    from crosswalk.gui.pages import TimelinePage

    app, _ = gui_app
    app.do_activate()
    _pump()
    engine, src, _dst = _wh_engine(tmp_path)
    seite = TimelinePage(engine, app.window)
    seite.refresh()
    _pump(400)
    # Sicherheitsnetz: Jede Zielort-Auswahl (Dateidialog) wäre ein
    # Verstoß gegen 1e und muss den Test scheitern lassen.
    def _kein_dateidialog(*_a, **_kw):
        raise AssertionError("Zielort-Dialog geöffnet – verboten (1e)")

    monkeypatch.setattr(Gtk, "FileDialog", _kein_dateidialog,
                        raising=False)  # FileDialog gibt es erst ab GTK 4.10
    monkeypatch.setattr(Gtk, "FileChooserNative", _kein_dateidialog)

    captured: dict = {}

    def spy(parent, heading, body, buttons, callback,
            default="cancel", cancel="cancel"):
        captured.update(heading=heading, body=body, buttons=buttons,
                        callback=callback)

    monkeypatch.setattr(compat, "show_alert", spy)

    dok = next(z for z in _wurzel_zeilen(seite) if z.eintrag.name == "Dokumente")
    seite._on_umschalten(None, dok.schluessel)
    _pump(400)
    brief = next(z for z in _kind_zeilen(seite, dok) if z.eintrag.name == "brief.odt")
    seite._zeige_auswahl(brief.eintrag)
    _pump(400)
    # Älteren Stand (zweite Zeile, erste = aktueller Stand) wählen:
    seite.version_list.select_row(
        seite.version_list.get_row_at_index(1))
    _pump(50)
    assert seite.btn_restore.get_label() == "Wiederherstellen"
    assert seite.btn_restore.get_sensitive()
    seite._on_restore(None)
    # Variante 1: Datei ist lokal vorhanden.
    assert "ersetzt" in captured["body"]
    assert "älterer Stand erhalten" in captured["body"]
    assert "Ziel" not in captured["body"]
    assert all("Durchsuchen" not in b[1] for b in captured["buttons"])
    captured["callback"]("ok")
    assert (src / "Dokumente" / "brief.odt").read_text("utf-8") == "alt"

    # Variante 2: Datei fehlt lokal → „ursprünglicher Ort".
    _pump(400)
    (src / "Dokumente" / "brief.odt").unlink()
    dok = next(z for z in _wurzel_zeilen(seite) if z.eintrag.name == "Dokumente")
    seite._on_umschalten(None, dok.schluessel)
    _pump(400)
    brief = next(z for z in _kind_zeilen(seite, dok) if z.eintrag.name == "brief.odt")
    seite._zeige_auswahl(brief.eintrag)
    _pump(400)
    seite.version_list.select_row(
        seite.version_list.get_row_at_index(1))
    _pump(50)
    captured.clear()
    seite._on_restore(None)
    assert "ursprünglichen Ort wiederhergestellt" in captured["body"]
    assert "Ziel" not in captured["body"]
    captured["callback"]("ok")
    assert (src / "Dokumente" / "brief.odt").read_text("utf-8") == "alt"
    engine.state_db.close()


# ------------------------------------------------------------------ 0.2.6
def _wh_engine_0_2_6(tmp_path, n_rechnungen: int = 0, mit_db: bool = False):
    """Wie _wh_engine, zusätzlich optional viele gleichnamige Dateien
    (Treffer-Flut) und eine Programm-Datenbank als Satz – ohne aktive
    Bausteine, damit die Datenbank als normale Datei erscheint."""
    from datetime import datetime, timedelta

    src = tmp_path / "quelle"
    dst = tmp_path / "ziel"
    (src / "Dokumente").mkdir(parents=True)
    (dst / "Dokumente").mkdir(parents=True)
    for seite in (src, dst):
        (seite / "Dokumente" / "brief.odt").write_text("neu", "utf-8")
        (seite / ".bashrc").write_text("alias x=1", "utf-8")
        for i in range(n_rechnungen):
            (seite / "Dokumente" / f"rechnung-{i:03d}.odt").write_text(
                "x", "utf-8")
        if mit_db:
            dbdir = seite / ".var" / "app" / "org.beispiel.App" / "sql"
            dbdir.mkdir(parents=True, exist_ok=True)
            (dbdir / "db.sqlite").write_text("db", "utf-8")
            (dbdir / "db.sqlite-wal").write_text("wal", "utf-8")
            (dbdir / "db.sqlite-shm").write_text("shm", "utf-8")
    alt = datetime.now().replace(microsecond=0) - timedelta(days=1)
    stand = dst / ".crosswalk" / "versionen" / (
        f"Dokumente/brief.odt.v{alt:%Y%m%d-%H%M%S}")
    stand.parent.mkdir(parents=True, exist_ok=True)
    stand.write_text("alt", "utf-8")
    papier = dst / ".crosswalk" / "papierkorb" / (
        f"Dokumente/weg.odt.d{alt:%Y%m%d-%H%M%S}")
    papier.parent.mkdir(parents=True, exist_ok=True)
    papier.write_text("weg", "utf-8")

    config = Config(tmp_path / "config.json")
    config.set("source", str(src))
    config.set("target", str(dst))
    config.set("version_days", 0)
    config.set("presets_enabled", [])
    log = logging.getLogger("crosswalk-test-wh-026")
    engine = SyncEngine(config, StateDB(tmp_path / "wh.db"), log)
    engine.run_maintenance()
    return engine, src, dst


def _neue_wh_seite(app, engine):
    from crosswalk.gui.pages import TimelinePage

    seite = TimelinePage(engine, app.window)
    seite.refresh()
    _pump(400)
    return seite


def _wurzel_zeilen(seite) -> list:
    """Wurzel-Zeilen aus dem Modell (0.3.4: es gibt kein _wurzeln
    mehr, die Oberfläche hält nur noch Zeilen je Schlüssel)."""
    return [seite._zeilen[s] for s in seite._modell._wurzel]


def _kind_zeilen(seite, z) -> list:
    """Geladene Kinder einer Zeile – Reihenfolge aus dem Modell."""
    return [seite._zeilen[s]
            for s in seite._modell._ordnung.get(z.schluessel, [])]


def _zeilen(liste) -> list:
    zeilen = []
    i = 0
    while (row := liste.get_row_at_index(i)) is not None:
        zeilen.append(row)
        i += 1
    return zeilen


def test_tipp_pause_kein_suchlauf_je_tastendruck(gui_app, tmp_path,
                                                 monkeypatch):
    """Abschnitt 1b: Die Suche startet erst nach der Tipp-Pause – nicht
    bei jedem Tastendruck; angefragt wird mit grenze=201. Bei einem
    Zeichen kommt ein Hinweis statt einer Suche. Seit 0.2.7 (C3)
    übernimmt die Verzögerung das Suchfeld selbst (search-delay)."""
    app, _ = gui_app
    app.do_activate()
    _pump()
    engine, _src, _dst = _wh_engine_0_2_6(tmp_path)
    seite = _neue_wh_seite(app, engine)
    aufrufe: list = []
    orig = engine.wiederherstellung_suche

    def spy(begriff, grenze=200):
        aufrufe.append((begriff, grenze))
        return orig(begriff, grenze)

    monkeypatch.setattr(engine, "wiederherstellung_suche", spy)
    seite.search.set_text("r")
    seite.search.set_text("re")
    seite.search.set_text("rec")
    _pump(100)
    assert aufrufe == [], "Suche lief vor Ablauf der Tipp-Pause"
    _pump(450)
    assert aufrufe == [("rec", 201)], (
        "genau ein Suchlauf mit dem letzten Text und grenze=201")
    # Ein Zeichen: Hinweis statt Suche.
    aufrufe.clear()
    seite.search.set_text("r")
    _pump(500)
    assert aufrufe == [], "ein Zeichen darf nicht suchen"
    zeilen = _zeilen(seite.search_list)
    assert zeilen, "keine Hinweiszeile bei einem Zeichen"
    assert "Mindestens zwei Zeichen" in zeilen[0].get_child().get_label()
    engine.state_db.close()


def test_hinweis_mehr_als_200_treffer(gui_app, tmp_path):
    """Abschnitt 1b: Mehr als 200 Treffer → 200 Zeilen plus Hinweis
    „Mehr als 200 Treffer – bitte genauer suchen." darunter."""
    app, _ = gui_app
    app.do_activate()
    _pump()
    engine, _src, _dst = _wh_engine_0_2_6(tmp_path, n_rechnungen=220)
    seite = _neue_wh_seite(app, engine)
    seite.search.set_text("rechnung")
    _pump(600)
    assert len(seite._such_eintraege) == 200
    zeilen = _zeilen(seite.search_list)
    assert len(zeilen) == 201, "200 Treffer + 1 Hinweiszeile erwartet"
    letzte = zeilen[-1].get_child().get_label()
    assert "Mehr als 200 Treffer" in letzte
    assert "genauer suchen" in letzte
    engine.state_db.close()


def test_satz_hinweis_bei_suchtreffer(gui_app, tmp_path, monkeypatch):
    """Abschnitt 2a/3c + 0.2.7/C2: Eine über die Suche gefundene
    Datenbank zeigt denselben Satz-Hinweis wie im Baum; Hinweis und
    Bestätigungsdialog nennen das Programm beim lesbaren Namen aus
    seiner .desktop-Datei (bevorzugt Name[de]) – nicht mehr die
    Flatpak-Kennung."""
    from crosswalk.gui import compat

    app, _ = gui_app
    app.do_activate()
    _pump()
    engine, src, _dst = _wh_engine_0_2_6(tmp_path, mit_db=True)
    # C2: .desktop-Datei des Flatpaks im gesicherten Home.
    desktop_ordner = (src / ".local" / "share" / "flatpak" / "exports"
                      / "share" / "applications")
    desktop_ordner.mkdir(parents=True)
    (desktop_ordner / "org.beispiel.App.desktop").write_text(
        "[Desktop Entry]\nType=Application\n"
        "Name=Example Program\nName[de]=Beispielprogramm\n"
        "Exec=org.beispiel.App\n", "utf-8")
    seite = _neue_wh_seite(app, engine)
    seite.search.set_text("db.sqlite")
    _pump(600)
    assert len(seite._such_eintraege) == 1, (
        "Begleitdateien tauchen nicht als eigene Treffer auf")
    treffer = seite._such_eintraege[0]
    assert set(treffer.satz) == {"db.sqlite-wal", "db.sqlite-shm"}
    seite.search_list.select_row(seite.search_list.get_row_at_index(0))
    _pump(400)
    assert seite.satz_hinweis.get_visible(), (
        "Satz-Hinweis fehlt bei einem Suchtreffer")
    assert "Beispielprogramm" in seite.satz_text.get_label(), (
        "Hinweis nennt den lesbaren Namen aus der .desktop-Datei nicht")
    assert "org.beispiel.App" not in seite.satz_text.get_label(), (
        "Hinweis zeigt noch die Flatpak-Kennung")
    captured: dict = {}

    def spy(parent, heading, body, buttons, callback,
            default="cancel", cancel="cancel"):
        captured.update(body=body, callback=callback)

    monkeypatch.setattr(compat, "show_alert", spy)
    seite._on_restore(None)
    assert "Beispielprogramm" in captured["body"], (
        "Dialog nennt den lesbaren Namen aus der .desktop-Datei nicht")
    assert "org.beispiel.App" not in captured["body"], (
        "Dialog zeigt noch die Flatpak-Kennung")
    assert "Beende" in captured["body"], (
        "Dialog sagt nicht, dass das Programm geschlossen sein muss")
    engine.state_db.close()


def test_programmname_ausweichweg_ohne_desktop_datei(gui_app, tmp_path,
                                                     monkeypatch):
    """0.2.7/C2: Ohne auffindbare .desktop-Datei bleibt der letzte
    Teil der Kennung („App" statt „org.beispiel.App")."""
    from crosswalk.gui import compat

    app, _ = gui_app
    app.do_activate()
    _pump()
    engine, _src, _dst = _wh_engine_0_2_6(tmp_path, mit_db=True)
    seite = _neue_wh_seite(app, engine)
    seite.search.set_text("db.sqlite")
    _pump(600)
    assert len(seite._such_eintraege) == 1
    seite.search_list.select_row(seite.search_list.get_row_at_index(0))
    _pump(400)
    assert "„App“" in seite.satz_text.get_label(), (
        "Ausweichweg: letzter Teil der Kennung")
    assert "org.beispiel.App" not in seite.satz_text.get_label()
    captured: dict = {}

    def spy(parent, heading, body, buttons, callback,
            default="cancel", cancel="cancel"):
        captured.update(body=body, callback=callback)

    monkeypatch.setattr(compat, "show_alert", spy)
    seite._on_restore(None)
    assert "„App“" in captured["body"], (
        "Dialog-Ausweichweg: letzter Teil der Kennung")
    engine.state_db.close()


def test_rechte_seite_reset_bei_wechsel_suche_baum(gui_app, tmp_path):
    """0.2.7/C1: Beim Wechsel zwischen Suche und Baum zeigt die rechte
    Seite wieder die Aufforderung – nicht die alte Auswahl mit aktivem
    Knopf (in 0.2.6 blieb z. B. db.sqlite samt Knopf stehen)."""
    app, _ = gui_app
    app.do_activate()
    _pump()
    engine, _src, _dst = _wh_engine_0_2_6(tmp_path, mit_db=True)
    seite = _neue_wh_seite(app, engine)
    # Über die Suche eine Datei wählen → rechte Seite gefüllt.
    seite.search.set_text("db.sqlite")
    _pump(600)
    seite.search_list.select_row(seite.search_list.get_row_at_index(0))
    _pump(400)
    assert seite._auswahl is not None
    assert seite.btn_restore.get_sensitive(), "Vorbedingung: Knopf aktiv"
    assert seite.satz_hinweis.get_visible(), "Vorbedingung: Hinweis da"
    # Wechsel zurück zum Baum (Suchfeld leeren) → rechte Seite leer.
    seite.search.set_text("")
    _pump(200)
    assert seite.links_stack.get_visible_child_name() == "baum"
    assert seite._auswahl is None
    assert not seite.btn_restore.get_sensitive(), (
        "Knopf darf nach dem Wechsel nicht mehr aktiv sein")
    assert not seite.btn_show.get_sensitive()
    assert seite.rechts_titel.get_label() == "Stände"
    assert not seite.satz_hinweis.get_visible(), (
        "Satz-Hinweis darf nach dem Wechsel nicht stehen bleiben")
    zeilen = _zeilen(seite.version_list)
    assert len(zeilen) == 1
    assert "Wähle links eine Datei" in zeilen[0].get_child().get_label()
    # Umgekehrt: Auswahl im Baum, dann suchen → ebenfalls Reset.
    dok = next(z for z in _wurzel_zeilen(seite) if z.eintrag.name == "Dokumente")
    seite._on_umschalten(None, dok.schluessel)
    _pump(400)
    brief = next(z for z in _kind_zeilen(seite, dok) if z.eintrag.name == "brief.odt")
    seite._zeige_auswahl(brief.eintrag)
    _pump(400)
    assert seite._auswahl is not None
    seite.search.set_text("rechnung")
    _pump(600)
    assert seite.links_stack.get_visible_child_name() == "suche"
    assert seite._auswahl is None
    assert not seite.btn_restore.get_sensitive()
    zeilen = _zeilen(seite.version_list)
    assert len(zeilen) == 1
    assert "Wähle links eine Datei" in zeilen[0].get_child().get_label()
    engine.state_db.close()


def test_vorauswahl_neuester_stand(gui_app, tmp_path):
    """Abschnitt 4c: Beim Wählen einer Datei ist rechts sofort ein
    Stand vorgewählt – neuester älterer Stand; ohne ältere Stände der
    aktuelle; bei gelöschten Dateien der neueste Papierkorb-Eintrag."""
    app, _ = gui_app
    app.do_activate()
    _pump()
    engine, _src, _dst = _wh_engine_0_2_6(tmp_path)
    seite = _neue_wh_seite(app, engine)

    dok = next(z for z in _wurzel_zeilen(seite) if z.eintrag.name == "Dokumente")
    seite._on_umschalten(None, dok.schluessel)
    _pump(400)
    brief = next(z for z in _kind_zeilen(seite, dok) if z.eintrag.name == "brief.odt")
    seite._zeige_auswahl(brief.eintrag)
    _pump(400)
    gewaehlt, stand = seite._selected_stand()
    assert gewaehlt and stand.kind == "version", (
        "neuester älterer Stand muss vorgewählt sein")
    assert seite.btn_restore.get_sensitive(), (
        "Wiederherstellen muss sofort bedienbar sein")

    pd = _wurzel_zeilen(seite)[-1]
    seite._on_umschalten(None, pd.schluessel)
    _pump(400)
    bashrc = next(z for z in _kind_zeilen(seite, pd) if z.eintrag.name == ".bashrc")
    seite._zeige_auswahl(bashrc.eintrag)
    _pump(400)
    gewaehlt, stand = seite._selected_stand()
    assert gewaehlt and stand.kind == "aktuell", (
        "ohne ältere Stände ist der aktuelle Stand vorgewählt")

    weg = next(z for z in _kind_zeilen(seite, dok) if z.eintrag.name == "weg.odt")
    seite._zeige_auswahl(weg.eintrag)
    _pump(400)
    gewaehlt, stand = seite._selected_stand()
    assert gewaehlt and stand.kind == "trash", (
        "bei gelöschten Dateien ist der Papierkorb-Eintrag vorgewählt")
    engine.state_db.close()


def test_hinweiszustand_problemdateien(gui_app, monkeypatch):
    """0.2.9 (2.5): Problemdateien ohne globalen Fehler lösen den
    Hinweis-Zustand aus – eigene Meldung (weder „Alles aktuell" noch
    „Fehler"), Karte mit Klartext-Grund und „Erneut versuchen" je
    Zeile sowie für alle. Bei globalem Fehler bleibt „Fehler" führend.
    """
    app, engine = gui_app
    app.do_activate()
    _pump()
    status = app.window.pages["status"]
    snap = engine.snapshot()
    snap["state"] = EngineState.IDLE
    snap["problemdateien"] = [
        {"rel_path": "Dokumente/geheim.txt", "op": "upsert",
         "grund": "Keine Leseberechtigung", "errno": 13,
         "versuche": 5, "letzter_versuch": 1_700_000_000.0},
        {"rel_path": "Bilder/sonder_zeichen.dat", "op": "upsert",
         "grund": "Name vom Netzlaufwerk abgelehnt", "errno": 22,
         "versuche": 5, "letzter_versuch": None},
    ]
    app.window.update_status(snap)
    _pump()
    assert status.status_big.get_label() == (
        "2 Dateien konnten nicht gesichert werden")
    assert status.status_hint.get_label().startswith(
        "Alles andere ist gesichert")
    assert status.problem_card.get_visible()
    assert status.problem_title.get_label() == (
        "2 Dateien konnten nicht gesichert werden")

    def knoepfe(widget):
        gefunden = []
        kind = widget.get_first_child()
        while kind is not None:
            gefunden.extend(knoepfe(kind))
            kind = kind.get_next_sibling()
        if isinstance(widget, Gtk.Button):
            gefunden.append(widget)
        return gefunden

    einzel = [b for b in knoepfe(status.problem_liste)
              if b.get_label() == "Erneut versuchen"]
    assert len(einzel) == 2, "je Problemdatei ein Knopf"

    aufrufe = []
    monkeypatch.setattr(engine, "retry_problemdatei",
                        lambda rel: aufrufe.append(rel))
    einzel[0].emit("clicked")
    assert aufrufe == ["Dokumente/geheim.txt"]

    monkeypatch.setattr(engine, "retry_alle_problemdateien",
                        lambda: aufrufe.append("alle"))
    status.btn_retry_alle.emit("clicked")
    assert aufrufe[-1] == "alle"

    # Singular-Form.
    snap["problemdateien"] = snap["problemdateien"][:1]
    app.window.update_status(snap)
    _pump()
    assert status.status_big.get_label() == (
        "1 Datei konnte nicht gesichert werden")

    # Bei globalem Fehler bleibt „Fehler" führend (Karte bleibt sichtbar).
    snap["state"] = EngineState.ERROR
    snap["last_error"] = "Netzlaufwerk voll"
    app.window.update_status(snap)
    _pump()
    assert status.status_big.get_label() == EngineState.ERROR.value
    assert status.problem_card.get_visible()

    # Ohne Problemdateien: Karte weg, normale Anzeige zurück.
    snap["state"] = EngineState.IDLE
    snap["last_error"] = ""
    snap["problemdateien"] = []
    app.window.update_status(snap)
    _pump()
    assert not status.problem_card.get_visible()
    assert status.status_big.get_label() == EngineState.IDLE.value


def test_leistensymbol_zeigt_hinweiszustand(gui_app, monkeypatch):
    """0.2.9 (2.5): Auch das Leistensymbol zeigt den Hinweis-Zustand –
    gelb (unterscheidbar von „Fehler" und „Alles gesichert") und mit
    der Meldung als Text, weil Familienmitglieder das Fenster nicht
    selbst öffnen."""
    app, engine = gui_app
    gesendet = []

    class FakeVerbindung:
        def emit_signal(self, _ziel, _pfad, _iface, _signal, payload):
            gesendet.append(payload.unpack())

    monkeypatch.setattr(
        app, "get_dbus_connection", lambda: FakeVerbindung())
    snap = engine.snapshot()
    snap["state"] = EngineState.IDLE
    snap["problemdateien"] = [
        {"rel_path": "a.txt", "op": "upsert",
         "grund": "Keine Leseberechtigung", "errno": 13,
         "versuche": 5, "letzter_versuch": None},
        {"rel_path": "b.txt", "op": "upsert",
         "grund": "Lesefehler auf dem Datenträger", "errno": 5,
         "versuche": 5, "letzter_versuch": None},
    ]
    app.publish_status(snap)
    from crosswalk.gui.icons import COLOR_BUSY, COLOR_ERROR, COLOR_OK
    text, farbe, _pending, _pausiert, _fehler = gesendet[-1]
    assert text == "2 Dateien konnten nicht gesichert werden"
    assert farbe == COLOR_BUSY
    assert farbe not in (COLOR_ERROR, COLOR_OK)

    # Globaler Fehler bleibt rot mit dem Fehlertext.
    snap["state"] = EngineState.ERROR
    snap["last_error"] = "Netzlaufwerk voll"
    app.publish_status(snap)
    text, farbe, *_ = gesendet[-1]
    assert farbe == COLOR_ERROR

    # Ohne Problemdateien: grün und „Alles aktuell".
    snap["state"] = EngineState.IDLE
    snap["last_error"] = ""
    snap["problemdateien"] = []
    app.publish_status(snap)
    text, farbe, *_ = gesendet[-1]
    assert text == EngineState.IDLE.value
    assert farbe == COLOR_OK



# ------------------------------------------------------------------ 0.2.11
def _wh_engine_0_2_11(tmp_path):
    """0.2.11 (C5): Eine gelöschte Datei mit Papierkorb-Eintrag UND
    älteren Ständen (der Praxistest-Fall: Papierkorb 15:04 ist der
    letzte Inhalt, Stände 15:02/15:01 liegen davor) sowie eine
    vorhandene Datei mit einem älteren Stand."""
    from datetime import datetime

    src = tmp_path / "quelle"
    dst = tmp_path / "ziel"
    (src / "Dokumente").mkdir(parents=True)
    (dst / "Dokumente").mkdir(parents=True)
    for seite in (src, dst):
        (seite / "Dokumente" / "brief.odt").write_text("neu", "utf-8")
    vb = datetime(2026, 11, 24, 14, 0)
    stand = dst / ".crosswalk" / "versionen" / (
        f"Dokumente/brief.odt.v{vb:%Y%m%d-%H%M%S}")
    stand.parent.mkdir(parents=True, exist_ok=True)
    stand.write_text("alt", "utf-8")
    v1 = datetime(2026, 11, 24, 15, 1)
    v2 = datetime(2026, 11, 24, 15, 2)
    pk = datetime(2026, 11, 24, 15, 4)
    for zeitpunkt, inhalt in ((v1, "fassung-1"), (v2, "fassung-2")):
        st = dst / ".crosswalk" / "versionen" / (
            f"Dokumente/weg.odt.v{zeitpunkt:%Y%m%d-%H%M%S}")
        st.parent.mkdir(parents=True, exist_ok=True)
        st.write_text(inhalt, "utf-8")
    papier = dst / ".crosswalk" / "papierkorb" / (
        f"Dokumente/weg.odt.d{pk:%Y%m%d-%H%M%S}")
    papier.parent.mkdir(parents=True, exist_ok=True)
    papier.write_text("fassung-3-letzte", "utf-8")

    config = Config(tmp_path / "config.json")
    config.set("source", str(src))
    config.set("target", str(dst))
    config.set("version_days", 0)
    config.set("presets_enabled", [])
    log = logging.getLogger("crosswalk-test-wh-0211")
    engine = SyncEngine(config, StateDB(tmp_path / "wh.db"), log)
    engine.run_maintenance()
    return engine, pk


def _zeilen_texte(liste) -> list:
    """(links, rechts) je Stände-Zeile – 0.2.11 (C5): Zeitpunkt links,
    „<Art> · <Größe>" rechts."""
    texte = []
    i = 0
    while (row := liste.get_row_at_index(i)) is not None:
        box = row.get_child()
        links = box.get_first_child()
        rechts = links.get_next_sibling()
        texte.append((links.get_label(), rechts.get_label()))
        i += 1
    return texte


def test_vorauswahl_geloescht_letzter_stand_vor_loeschen(gui_app,
                                                         tmp_path):
    """0.2.11 (C5, Pflicht-GUI-Test): Bei einer gelöschten Datei ist
    der jüngste Papierkorb-Eintrag vorgewählt und heißt „Letzter Stand
    vor dem Löschen" – nicht der neueste „Ältere Stand". Eine
    vorhandene Datei bleibt unverändert (neuester älterer Stand)."""
    from crosswalk.gui.pages import TimelinePage

    app, _ = gui_app
    app.do_activate()
    _pump()
    engine, pk = _wh_engine_0_2_11(tmp_path)
    seite = TimelinePage(engine, app.window)
    seite.refresh()
    _pump(400)
    dok = next(z for z in _wurzel_zeilen(seite) if z.eintrag.name == "Dokumente")
    seite._on_umschalten(None, dok.schluessel)
    _pump(400)
    weg = next(z for z in _kind_zeilen(seite, dok) if z.eintrag.name == "weg.odt")
    seite._zeige_auswahl(weg.eintrag)
    _pump(400)

    # Vorauswahl: der jüngste Papierkorb-Eintrag (15:04) – die letzte
    # Fassung vor dem Löschen, nicht ein älterer Stand.
    gewaehlt, stand = seite._selected_stand()
    assert gewaehlt and stand.kind == "trash", (
        "gelöschte Datei: Papierkorb-Eintrag muss vorgewählt sein")
    assert stand.timestamp == pk
    zeilen = _zeilen(seite.version_list)
    assert seite.version_list.get_selected_row() is zeilen[0]
    texte = _zeilen_texte(seite.version_list)
    # Neueste zuerst: Papierkorb 15:04, dann die Stände 15:02/15:01.
    assert texte[0] == ("24.11.2026 15:04",
                        "Letzter Stand vor dem Löschen · 16 Bytes")
    assert texte[1] == ("24.11.2026 15:02", "Älterer Stand · 9 Bytes")
    assert texte[2] == ("24.11.2026 15:01", "Älterer Stand · 9 Bytes")

    # Vorhandene Datei: unverändert der neueste ältere Stand;
    # der aktuelle Stand heißt rechts „Aktueller Stand auf dem NAS",
    # links steht der Zeitpunkt.
    brief = next(z for z in _kind_zeilen(seite, dok) if z.eintrag.name == "brief.odt")
    seite._zeige_auswahl(brief.eintrag)
    _pump(400)
    gewaehlt, stand = seite._selected_stand()
    assert gewaehlt and stand.kind == "version", (
        "vorhandene Datei: neuester älterer Stand bleibt vorgewählt")
    texte = _zeilen_texte(seite.version_list)
    assert texte[0][1] == "Aktueller Stand auf dem NAS · 3 Bytes"
    assert texte[0][0] != "Aktueller Stand auf dem NAS", (
        "links steht der Zeitpunkt, nicht die Art")
    assert texte[1] == ("24.11.2026 14:00", "Älterer Stand · 3 Bytes")
    engine.state_db.close()


def test_gerade_eben_hoehe_in_allen_zustaenden_gleich(gui_app):
    """0.2.11 (C6, Pflicht-GUI-Test): Der Bereich „Gerade eben" hat in
    allen Zuständen dieselbe Höhe – a) Ruhe ohne Einträge, b) kurzer
    Pfad, c) 300-Zeichen-Pfad, d) fünf Einträge + Programmdaten-Zeile
    (0.2.13/C10: fünf statt acht), e) wie c bei halber Fensterbreite.
    Die erste Zeile bleibt einzeilig (mittig gekürzt); das Tempo-Label
    rechts wird nie gekürzt oder umgebrochen; alle Zeilen belegen
    ihren Platz immer."""
    from gi.repository import Pango

    app, engine = gui_app
    app.do_activate()
    _pump()
    status = app.window.pages["status"]
    basis = engine.snapshot()
    basis["state"] = EngineState.IDLE
    basis["watch_status"] = "ok"
    basis["current_operation"] = ""
    basis["recent_actions"] = []
    basis["preset_next_sync"] = ""

    langer_weg = ("Dokumente/" + "Sehr-langer-Ordnername/" * 11
                  + "Abschlussbericht-Endfassung-final.odt")
    assert len(langer_weg) >= 300, "Zustand c verlangt ≥300 Zeichen"

    aktionen5 = [
        (f"12:3{i}:05", "gesichert", f"Dokumente/datei-{i}.odt",
         100_000 + i * 1000)
        for i in range(5)
    ]
    aktionen5[0] = ("12:39:05", "gesichert", langer_weg, 2_200_000)

    def snap_fuer(**extra):
        snap = dict(basis)
        snap.update(extra)
        return snap

    zustaende = {
        "a": snap_fuer(),  # Ruhe ohne Einträge
        "b": snap_fuer(    # kurzer Pfad
            state=EngineState.SYNCING,
            current_operation="Übertrage: Dokumente/Notiz.odt",
            throughput={"files_per_min": 84, "mb_per_s": 12.4}),
        "c": snap_fuer(    # 300-Zeichen-Pfad
            state=EngineState.SYNCING,
            current_operation=f"Übertrage: {langer_weg}",
            throughput={"files_per_min": 84, "mb_per_s": 12.4}),
        "d": snap_fuer(    # 5 Einträge + Programmdaten-Zeile (0.2.13)
            recent_actions=aktionen5,
            preset_next_sync="18:30"),
    }

    def hoehe(breite: int) -> int:
        _min, nat, _mb, _nb = status.activity_card.measure(
            Gtk.Orientation.VERTICAL, breite)
        return nat

    breite_normal = 688
    breite_halb = breite_normal // 2
    gemessen = {}
    for name, snap in zustaende.items():
        app.window.update_status(snap)
        _pump()
        # Jeder Zustand bei normaler UND halber Fensterbreite –
        # Zustand e ist c bei halber Breite.
        gemessen[name] = (hoehe(breite_normal), hoehe(breite_halb))

    alle = sorted({h for paar in gemessen.values() for h in paar})
    assert len(alle) == 1, (
        f"„Gerade eben“ wechselt die Höhe: {gemessen}")

    # Zusätzlich an der echten Zuteilung im realisierten Fenster:
    # Ruhe und Vollbelegung zeigen dieselbe Höhe (get_height misst
    # ohne Außenränder – Vergleich daher untereinander, nicht mit
    # den measure()-Werten).
    app.window.update_status(zustaende["a"])
    _pump()
    zugeteilt_a = status.activity_card.get_height()
    app.window.update_status(zustaende["d"])
    _pump()
    zugeteilt_d = status.activity_card.get_height()
    if zugeteilt_a > 0:  # ohne Fenster-Manager bleibt sie 0 – measure() gilt
        assert zugeteilt_a == zugeteilt_d, (
            f"Zuteilung wechselt: Ruhe {zugeteilt_a} ≠ voll {zugeteilt_d}")

    # Invarianten des Aufbaus (C6):
    assert status.activity_current.get_ellipsize() == (
        Pango.EllipsizeMode.MIDDLE)
    assert not status.activity_current.get_wrap()
    assert status.activity_tempo.get_ellipsize() == (
        Pango.EllipsizeMode.NONE)
    assert not status.activity_tempo.get_wrap()
    for zeile in status.activity_rows:
        assert zeile.get_visible(), "Eintragszeile ausgeblendet (C6)"
    assert status.activity_preset_line.get_visible(), (
        "Programmdaten-Zeile ausgeblendet (C6)")


# ---------------------------------------------------------------------------
# 0.2.13 (C10): Die Knopfleiste steht in der Statuskarte oben und liegt
# bei der Standard-Fensterhöhe (680 px) vollständig im sichtbaren Bereich.
# ---------------------------------------------------------------------------
def test_knoepfe_oben_immer_sichtbar(gui_app):
    """0.2.13 (C10, Pflicht-GUI-Test): Bei 980 × 680 liegen die Knöpfe
    „Jetzt synchronisieren", „Pausieren" und „Sicherungsordner öffnen"
    vollständig im sichtbaren Bereich des Scrollfensters – in Ruhe,
    während einer Übertragung mit langem Pfad und mit fünf Einträgen
    plus Programmdaten-Zeile. Zusätzlich: Die Mindesthöhe der Seite
    plus Fenster-Dekoration passt in 680 px (sonst wäre Scrollen bei
    Standardhöhe nötig – genau der C10-Befund)."""
    app, engine = gui_app
    app.do_activate()
    _pump(600)
    fenster = app.window
    fenster.show_tab("status")
    fenster.set_default_size(980, 680)
    _pump(600)
    status = fenster.pages["status"]
    scrolled = status.widget  # das Scrollfenster der Seite

    basis = engine.snapshot()
    basis["state"] = EngineState.IDLE
    basis["watch_status"] = "ok"
    basis["current_operation"] = ""
    basis["recent_actions"] = []
    basis["preset_next_sync"] = ""
    langer_weg = ("Dokumente/" + "Sehr-langer-Ordnername/" * 11
                  + "Abschlussbericht-Endfassung-final.odt")
    zustaende = {
        "ruhe": dict(basis),
        "uebertragung": dict(
            basis, state=EngineState.SYNCING,
            current_operation=f"Übertrage: {langer_weg}",
            throughput={"files_per_min": 84, "mb_per_s": 12.4}),
        "voll": dict(
            basis,
            recent_actions=[
                (f"12:3{i}:05", "gesichert", f"Dokumente/datei-{i}.odt",
                 100_000 + i * 1000)
                for i in range(5)
            ],
            preset_next_sync="18:30"),
    }

    knoepfe = [status.btn_sync, status.btn_pause, status.btn_open_target]
    for name, snap in zustaende.items():
        fenster.update_status(snap)
        _pump(400)
        sichtbar = scrolled.get_height()
        assert sichtbar > 0, f"Zustand {name}: Scrollfenster ohne Höhe"
        for knopf in knoepfe:
            ok, rect = knopf.compute_bounds(scrolled)
            assert ok, f"Zustand {name}: Knopf nicht im Scrollfenster"
            oben = rect.origin.y
            unten = rect.origin.y + rect.size.height
            assert oben >= 0 and unten <= sichtbar, (
                f"Zustand {name}: Knopf „{knopf.get_label()}“ ragt aus "
                f"dem sichtbaren Bereich (y {oben:.0f}–{unten:.0f} von "
                f"{sichtbar} px)")

    # Höhenforderung messbar ohne Fenster-Manager: Mindesthöhe des
    # Seiteninhalts (das ScrolledWindow darf selbst „klein" messen,
    # weil es scrollen kann – gefragt ist der Inhalt) plus
    # Fenster-Dekoration (Fensterhöhe minus Scrollfensterhöhe) darf
    # 680 px nicht überschreiten.
    fenster.update_status(zustaende["voll"])
    _pump(400)
    deko = fenster.get_height() - scrolled.get_height()
    inhalt = scrolled.get_child()  # Adw.Clamp um die Karten-Spalte
    min_hoehe, _nat, _mb, _nb = inhalt.measure(
        Gtk.Orientation.VERTICAL, scrolled.get_width())
    assert deko >= 0
    assert min_hoehe + deko <= 680, (
        f"Statusseite passt nicht in 680 px: Inhalt min {min_hoehe} + "
        f"Dekoration {deko} = {min_hoehe + deko}")


# ---------------------------------------------------------------------------
# 0.2.13 (C11): Sofortige Rückmeldung bei der Suche (Spinner + Text),
# ehrlicher Text beim einmaligen Bestandsaufbau, kein Flackern beim
# Überholen, kein Spinner bei einem Zeichen.
# ---------------------------------------------------------------------------
def _zeilen_inhalt(row) -> dict:
    """Texte und Spinner-Vorkommen einer Listenzeile aufsammeln."""
    acc = {"texte": [], "spinner": False}

    def sammeln(widget) -> None:
        if isinstance(widget, Gtk.Spinner):
            acc["spinner"] = True
        if isinstance(widget, Gtk.Label):
            acc["texte"].append(widget.get_label())
        kind = widget.get_first_child()
        while kind is not None:
            sammeln(kind)
            kind = kind.get_next_sibling()

    if row is not None and row.get_child() is not None:
        sammeln(row.get_child())
    return acc


def _erste_listenzeile(seite):
    return seite.search_list.get_first_child()


def test_suche_meldet_sich_sofort(gui_app, monkeypatch):
    """0.2.13 (C11, Pflicht-GUI-Test): Die Suche wird über eine Attrappe
    künstlich auf 2 s verlangsamt. Unmittelbar nach dem Start zeigt die
    Liste den Spinner mit „Suche läuft …" (nicht den alten Hinweis und
    keine alten Treffer); danach erscheinen die Treffer. Bei einem
    Zeichen kommt kein Spinner, sondern sofort der Hinweis. Beim
    einmaligen Bestandsaufbau lautet der Text „Sicherung wird
    eingelesen …". Eine überholte Suche hinterlässt genau eine
    Wartezeile, und am Ende stehen die Treffer der NEUEN Suche."""
    app, engine = gui_app
    app.do_activate()
    _pump()
    fenster = app.window
    fenster.show_tab("zeitleiste")
    seite = fenster.pages["zeitleiste"]
    # Hinweis zur Umgebung (kein Produktiv-Code): Stapel-Übergänge sind
    # animiert; ohne Fenster-Manager/Compositor kann ein Übergang die
    # Hauptschleifen-Iteration blockieren. Für diesen Test sind die
    # Animationen aus – geprüft wird der Zustand der Liste, nicht die
    # Bewegung.
    einstellungen = Gtk.Settings.get_default()
    vorher = einstellungen.get_property("gtk-enable-animations")
    einstellungen.set_property("gtk-enable-animations", False)

    # Welt der Modul-Fixture um eine auffindbare Datei ergänzen und
    # den Bestand einmal aufbauen (damit „Suche läuft …" drankommt).
    # Der Baum-Lauf darf dabei nicht mehr im Hintergrund arbeiten –
    # sonst konkurrieren Laden und Suche um dieselbe Anzeige.
    ziel = Path(engine.config.get("target"))
    (ziel / "Dokumente").mkdir(exist_ok=True)
    (ziel / "Dokumente" / "keepass-notiz.odt").write_text(
        "geheim", "utf-8")
    seite.refresh()
    for _ in range(100):
        _pump(100)
        if seite.zustand_stack.get_visible_child_name() in (
                "inhalt", "leer"):
            break
    # Der Bestand kann durch frühere Tests der Modul-Fixture schon
    # aufgebaut sein (ohne die neue Datei) – darum frisch aufbauen,
    # damit die Suche sie kennt.
    engine.state_db.stat_set("timeline_index_built", "")
    engine._ensure_timeline_index()
    assert engine.zeitleiste_bestand_vorhanden()

    original = engine.wiederherstellung_suche

    def langsam(begriff, grenze=200):
        time.sleep(2)
        return original(begriff, grenze)

    monkeypatch.setattr(engine, "wiederherstellung_suche", langsam)

    # --- 1. Sofort nach dem Start: Spinner + „Suche läuft …" --------
    seite._suche_starten("keepass")
    _pump(80)
    zeile = _erste_listenzeile(seite)
    assert zeile is not None, "keine Wartezeile sichtbar"
    inhalt = _zeilen_inhalt(zeile)
    assert inhalt["spinner"], "kein Spinner in der Wartezeile"
    assert inhalt["texte"] == ["Suche läuft …"], inhalt["texte"]
    assert zeile.get_next_sibling() is None, (
        "alte Treffer/Hinweise stehen noch unter der Wartezeile")

    # --- 2. Überholen: neue Suche ersetzt die Wartezeile, keine zwei -
    time.sleep(0.2)
    seite._suche_starten("keepass-notiz")
    _pump(80)
    zeile = _erste_listenzeile(seite)
    assert zeile is not None
    assert _zeilen_inhalt(zeile)["spinner"]
    assert zeile.get_next_sibling() is None, (
        "zwei Wartezeilen/Flackern beim Überholen")

    # --- 3. Nach dem Ende: Treffer statt Spinner --------------------
    _pump(2600)
    zeile = _erste_listenzeile(seite)
    assert zeile is not None, "keine Trefferzeile nach der Suche"
    inhalt = _zeilen_inhalt(zeile)
    assert not inhalt["spinner"], "Spinner bleibt nach dem Ende stehen"
    assert any("keepass-notiz.odt" in t for t in inhalt["texte"]), (
        f"Treffer fehlt: {inhalt['texte']}")

    # --- 4. Ein Zeichen: Hinweis sofort, ohne Spinner ---------------
    seite._suche_starten("k")
    _pump(80)
    zeile = _erste_listenzeile(seite)
    inhalt = _zeilen_inhalt(zeile)
    assert inhalt["texte"] == ["Mindestens zwei Zeichen eingeben."]
    assert not inhalt["spinner"], "Spinner bei nur einem Zeichen"

    # --- 5. Erstaufbau: „Sicherung wird eingelesen …" ---------------
    engine.state_db.stat_set("timeline_index_built", "")
    seite._suche_starten("keepass")
    _pump(80)
    zeile = _erste_listenzeile(seite)
    inhalt = _zeilen_inhalt(zeile)
    assert inhalt["spinner"], "kein Spinner beim Bestandsaufbau"
    assert inhalt["texte"] == ["Sicherung wird eingelesen …"], (
        inhalt["texte"])
    _pump(2600)  # aufräumen: Suche zu Ende laufen lassen
    zeile = _erste_listenzeile(seite)
    assert not _zeilen_inhalt(zeile)["spinner"]
    einstellungen.set_property("gtk-enable-animations", vorher)


# ---------------------------------------------------------------------------
# 0.3.3: Über-Fenster auf einer Seite – Link-Nachweis (Pflicht).
# ---------------------------------------------------------------------------
def test_ueber_fenster_auf_einer_seite_mit_klickbaren_links(gui_app):
    """0.3.3: Das Über-Fenster steht auf einer Seite (kein
    Adw.AboutWindow mehr). Jedes Label mit Link trägt ein <a href=…>
    im Markup, und kein activate-link-Handler blockiert das
    Standardverhalten (Link öffnet im Browser)."""
    from gi.repository import GObject

    app, engine = gui_app
    app.do_activate()
    _pump(600)
    fenster = app.window
    fenster.show_about()
    _pump(500)
    ueber = None
    for w in Gtk.Window.get_toplevels():
        if (isinstance(w, Adw.Window) and w is not fenster
                and w.get_visible()):
            ueber = w
    assert ueber is not None, "Über-Fenster nicht gefunden"
    assert not isinstance(ueber, Adw.AboutWindow)

    labels = []

    def sammeln(widget):
        if isinstance(widget, Gtk.Label):
            labels.append(widget)
        kind = widget.get_first_child()
        while kind is not None:
            sammeln(kind)
            kind = kind.get_next_sibling()

    sammeln(ueber.get_content())
    assert len(labels) >= 7, f"{len(labels)} Labels statt mindestens 7"
    mit_link = [l for l in labels if "<a href=" in (l.get_label() or "")]
    # Absätze 3 (GPL), 4 (neun Projektlinks), 5 (Quelltext), 7 (Zorin)
    assert len(mit_link) == 4, [l.get_label()[:60] for l in labels]
    anzahl = sum(l.get_label().count("<a href=") for l in mit_link)
    assert anzahl == 12, anzahl
    sid = GObject.signal_lookup("activate-link", Gtk.Label)
    for l in mit_link:
        assert not GObject.signal_has_handler_pending(l, sid, 0, False), (
            "activate-link ist blockiert – das Standardverhalten "
            "(Browser) würde nicht greifen")
    ueber.destroy()
    _pump(200)
