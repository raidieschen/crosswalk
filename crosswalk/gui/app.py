# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Anwendungsklasse (Adw.Application) von Crosswalk.

Kümmert sich um:
- Fenster-Lebenszyklus (--hidden/--show, Einzelinstanz über GApplication)
- App-Aktionen (show, show-tab, sync-now, toggle-pause, Doku, Beenden …)
  – dieselben Aktionen nutzt das Tray-Symbol über D-Bus
- Theming über Adw.StyleManager (folgt Hell/Dunkel des Systems live)
- Start des Tray-Prozesses (separater Prozess: GTK3+AppIndicator und
  GTK4 dürfen nie im selben Prozess laufen)
- Status-Signal auf dem Session-Bus für das Tray-Symbol
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from ..i18n import _
from .. import APP_NAME, __version__, aktualisierung, autostart
from ..anzeige import problemdateien_text
from ..engine import EngineState, SyncEngine
from .pages import STATE_COLORS
from .window import CrosswalkWindow

log = logging.getLogger("crosswalk")

APP_ID = "de.f43.Crosswalk"
STATUS_IFACE = "de.f43.Crosswalk.Status"


def appindicator_available() -> bool:
    """Prüft, ob das AppIndicator-Typelib verfügbar ist (ohne es zu laden)."""
    try:
        gi.require_version("GIRepository", "2.0")
        from gi.repository import GIRepository

        repo = GIRepository.Repository.get_default()
        return bool(repo.enumerate_versions("AyatanaAppIndicator3"))
    except Exception:  # noqa: BLE001
        return False


class CrosswalkApp(Adw.Application):
    def __init__(self, engine: SyncEngine, ring_handler, start_hidden: bool):
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self.engine = engine
        self.ring = ring_handler
        self.start_hidden = start_hidden
        self._first_activation = True
        self.window: CrosswalkWindow | None = None
        self._tray_proc: subprocess.Popen | None = None
        self._tray_failed = False
        # 1.0.7: gemerkter Neustart-Befehl nach einem Paket-Update
        self._neustart_befehl: list[str] | None = None

    # ------------------------------------------------------------ Lebenszyklus
    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        self.apply_theme(self.engine.config.get("theme", "system"))
        self._register_actions()
        # 1.0.7: Nur aus dem Paket heraus auf Updates prüfen – Quelltext-
        # und Heimordner-Installationen starten wir nicht selbst neu.
        if autostart.laeuft_aus_paket():
            GLib.timeout_add_seconds(
                aktualisierung.PRUEF_TAKT, self._update_pruefen)
            # 1.0.8: Autostart nachholen – etwa beim Umstieg von
            # install.sh (Einrichtung vorhanden, Eintrag fehlt).
            autostart.einmal_einrichten(self.engine)
        # Theme-Wechsel des Systems folgt automatisch (StyleManager).

    def _update_pruefen(self) -> bool:
        """Regelmäßige Prüfung: Wurde das Paket aktualisiert, merken wir
        den Neustart-Befehl und beenden die App – der eigentliche Neustart
        folgt in run_app erst nach dem sauberen Ende der Sicherung."""
        installiert = aktualisierung.installierte_version()
        if not aktualisierung.neustart_noetig(__version__, installiert):
            return True  # weiter prüfen
        # Offene Assistenten/Dialoge (alles außer dem Hauptfenster)
        # abwarten – nicht mitten in einem Dialog neu starten.
        for fenster in self.get_windows():
            if fenster is not self.window and fenster.is_visible():
                return True  # weiter prüfen
        self._neustart_befehl = aktualisierung.neustart_befehl(
            self.window is not None and self.window.is_visible())
        log.info(
            _("Crosswalk wurde auf Version %s aktualisiert – starte neu."),
            installiert)
        self.quit()
        return False  # Prüfung endet hier

    def do_activate(self) -> None:
        if self.window is None:
            self.window = CrosswalkWindow(self, self.engine, self.ring)
            self._start_tray()
        hidden = self.start_hidden and self._first_activation
        self._first_activation = False
        erstkonfiguration = not (
            self.engine.config.get("source") and self.engine.config.get("target")
        )
        if hidden:
            log.info(_("Start im Hintergrund (Fenster bleibt verborgen)."))
            if erstkonfiguration:
                hidden = False  # Erstkonfiguration braucht den Assistenten
        if not hidden:
            if erstkonfiguration:
                self._show_wizard()
            else:
                self.window.present()

    def _show_wizard(self) -> None:
        """Einrichtungs-Assistent beim ersten Start (Abschnitt 6.1)."""
        from .wizard import SetupWizard

        def fertig() -> None:
            if self.window is not None:
                # 2.1.2/B6: Die Einstellungen zeigen ab sofort das im
                # Assistenten gespeicherte Ziel – nicht den Stand von
                # vor der Einrichtung.
                self.window.pages["einstellungen"].refresh()
                self.window.show_tab("status")
                self.window.present()
                self.window.show_toast(
                    _("Einrichtung abgeschlossen – der erste Abgleich läuft. "
                    "Das kann bei vielen Dateien dauern.")
                )

        wizard = SetupWizard(self, self.engine, on_finished=fertig)
        wizard.set_transient_for(self.window)
        wizard.present()

    def do_shutdown(self) -> None:
        log.info(_("Beende Crosswalk …"))
        self.engine.stop()
        self.engine.state_db.close()
        self._stop_tray()
        Adw.Application.do_shutdown(self)

    # ------------------------------------------------------------ Theming
    def apply_theme(self, theme: str) -> None:
        manager = Adw.StyleManager.get_default()
        schemes = {
            "system": Adw.ColorScheme.DEFAULT,
            "light": Adw.ColorScheme.FORCE_LIGHT,
            "dark": Adw.ColorScheme.FORCE_DARK,
        }
        manager.set_color_scheme(schemes.get(theme, Adw.ColorScheme.DEFAULT))

    # ------------------------------------------------------------ Aktionen
    def _register_actions(self) -> None:
        simple = {
            "show": self._act_show,
            "sync-now": self._act_sync_now,
            "toggle-pause": self._act_toggle_pause,
            "show-docs": self._act_show_docs,
            "show-changelog": self._act_show_changelog,
            "about": self._act_about,
            "quit": self._act_quit,
        }
        for name, handler in simple.items():
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda a, _p, h=handler: h())
            self.add_action(action)
        show_tab = Gio.SimpleAction.new("show-tab", GLib.VariantType.new("s"))
        show_tab.connect(
            "activate", lambda _a, param: self._act_show_tab(param.get_string()))
        self.add_action(show_tab)
        self.set_accels_for_action("app.quit", ["<Ctrl>q"])

    def _ensure_window(self) -> CrosswalkWindow:
        if self.window is None:
            self.do_activate()
        return self.window

    def _act_show(self) -> None:
        window = self._ensure_window()
        window.present()

    def _act_show_tab(self, name: str) -> None:
        window = self._ensure_window()
        window.show_tab(name)
        window.present()

    def _act_sync_now(self) -> None:
        if self.engine.config.get("source") and self.engine.config.get("target"):
            self.engine.sync_now()
        else:
            self._act_show_tab("einstellungen")

    def _act_toggle_pause(self) -> None:
        self.engine.set_paused(not self.engine.paused)

    def _act_show_docs(self) -> None:
        self._ensure_window().show_readme()

    def _act_show_changelog(self) -> None:
        self._ensure_window().show_changelog()

    def _act_about(self) -> None:
        self._ensure_window().show_about()

    def _act_quit(self) -> None:
        self.quit()

    # ------------------------------------------------------------ Status → D-Bus
    def publish_status(self, snap: dict) -> None:
        """Signalisiert den aktuellen Status auf dem Session-Bus (Tray).

        Läuft bereits im GUI-Thread (vom Fenster via idle_add gerufen).
        """
        try:
            conn = self.get_dbus_connection()
            if conn is None:
                return
            color = STATE_COLORS.get(snap["state"], "#8a8f98")
            # 2.1.3 (Befund 0c): eingeschränkte Echtzeit-Überwachung
            # zeigt im Tray gelb statt grün – ehrliche Anzeige.
            if (
                snap["state"] == EngineState.IDLE
                and snap.get("watch_status", "ok") != "ok"
            ):
                color = STATE_COLORS.get(EngineState.CHECKING, color)
            state_text = snap["state"].value
            # 0.2.9 (2.5): Problemdateien ohne globalen Fehler zeigt
            # auch das Leistensymbol als Hinweis (gelb + Meldung) –
            # Familienmitglieder öffnen das Fenster nicht selbst.
            probleme = snap.get("problemdateien") or []
            if probleme and snap["state"] != EngineState.ERROR:
                color = STATE_COLORS.get(EngineState.SYNCING, color)
                # 0.3.1 (P2): Text kommt schon übersetzt aus anzeige.py –
                # im Leisten-Prozess ist das dann die Identität.
                state_text = problemdateien_text(len(probleme))
            payload = GLib.Variant(
                "(ssibs)",
                (
                    state_text,
                    color,
                    int(snap.get("pending", 0)),
                    bool(snap.get("paused", False)),
                    str(snap.get("last_error") or ""),
                ),
            )
            conn.emit_signal(
                None,
                self.get_dbus_object_path(),
                STATUS_IFACE,
                "Changed",
                payload,
            )
        except GLib.Error as exc:
            log.debug(_("Status-Signal nicht gesendet: %s"), exc)

    # ------------------------------------------------------------ Tray-Prozess
    def _start_tray(self) -> None:
        if self._tray_failed or self._tray_proc is not None:
            return
        if not appindicator_available():
            log.warning(
                _("AyatanaAppIndicator3 nicht verfügbar – kein Tray-Symbol. "
                "Das Fenster bleibt geöffnet.")
            )
            self._tray_failed = True
            if self.window is not None:
                self.window.present()
            return
        try:
            env = os.environ.copy()
            self._tray_proc = subprocess.Popen(
                [sys.executable, "-m", "crosswalk.gui.tray"],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            log.info(_("Tray-Symbol gestartet (PID %s)."), self._tray_proc.pid)
        except OSError as exc:
            log.warning(_("Tray-Symbol konnte nicht gestartet werden: %s"), exc)
            self._tray_failed = True
            if self.window is not None:
                self.window.present()

    def _stop_tray(self) -> None:
        if self._tray_proc is None:
            return
        try:
            self._tray_proc.terminate()
            self._tray_proc.wait(timeout=3)
        except Exception:  # noqa: BLE001
            try:
                self._tray_proc.kill()
            except Exception:  # noqa: BLE001
                pass
        self._tray_proc = None


def run_app(engine: SyncEngine, ring_handler, start_hidden: bool) -> int:
    """Einstieg: App bauen, Engine starten, GTK-Hauptschleife laufen lassen."""
    Adw.init()
    app = CrosswalkApp(engine, ring_handler, start_hidden)
    engine.start()
    try:
        ergebnis = app.run(sys.argv[:1])  # eigene argparse-Flags nicht an GTK
    finally:
        # engine.stop() ist idempotent (Threads sind None, wenn nie gestartet)
        engine.stop()
    # 1.0.7: Selbst-Neustart nach einem Paket-Update – bewusst erst hier,
    # nach dem sauberen Ende der Sicherung. os.execv ersetzt den Prozess
    # und kehrt nicht zurück.
    if app._neustart_befehl is not None:
        aktualisierung.neustart_ausfuehren(app._neustart_befehl)
    return ergebnis
