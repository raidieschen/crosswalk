# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Hauptfenster von Crosswalk (GTK4 + libadwaita).

Adw.ApplicationWindow mit HeaderBar, ViewStack + ViewSwitcher (sechs
Seiten), ToastOverlay und allen Abläufen, die im Qt-Vorgänger in
MainWindow lebten. Jede Rückmeldung aus dem Engine-Thread geht über
GLib.idle_add in den GUI-Thread.
"""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from ..i18n import _
from .. import APP_NAME, __version__
from ..engine import EngineState, SyncEngine
from . import compat
from .icons import APP_ICON
from .pages import (
    LogPage,
    SelectionPage,
    SettingsPage,
    StatusPage,
    TimelinePage,
    find_doc,
    open_path_async,
)


class CrosswalkWindow(Adw.ApplicationWindow):
    """Das eine Fenster der App – fünf Seiten, eine Kopfzeile."""

    def __init__(self, app, engine: SyncEngine, ring_handler):
        super().__init__(application=app, title=f"{APP_NAME} {__version__}")
        self.app_ = app
        self.engine = engine
        self._guard_dialog_open = False

        self.set_default_size(980, 680)
        self.set_icon_name("de.f43.Crosswalk")

        # ------------------------------------------------ Seiten & Stapel
        self.stack = Adw.ViewStack()
        self.pages = {
            "status": StatusPage(engine, self),
            "auswahl": SelectionPage(engine, self),
            "zeitleiste": TimelinePage(engine, self),
            "einstellungen": SettingsPage(engine, self),
            "log": LogPage(engine, self, ring_handler),
        }
        self.stack.add_titled_with_icon(
            self.pages["status"].widget, "status", _("Status"),
            "emblem-ok-symbolic")
        self.stack.add_titled_with_icon(
            self.pages["auswahl"].widget, "auswahl", _("Auswahl"),
            "folder-symbolic")
        self.stack.add_titled_with_icon(
            self.pages["zeitleiste"].widget, "zeitleiste", _("Wiederherstellung"),
            "document-open-recent-symbolic")
        self.stack.add_titled_with_icon(
            self.pages["einstellungen"].widget, "einstellungen",
            _("Einstellungen"), "emblem-system-symbolic")
        self.stack.add_titled_with_icon(
            self.pages["log"].widget, "log", _("Protokoll"),
            "text-x-generic-symbolic")

        # ------------------------------------------------ Kopfzeile
        switcher = Adw.ViewSwitcher(stack=self.stack,
                                    policy=Adw.ViewSwitcherPolicy.WIDE)
        squeezer = Adw.Squeezer(hexpand=True)
        squeezer.add(switcher)
        header = Adw.HeaderBar()

        menu_button = Gtk.MenuButton(icon_name="open-menu-symbolic")
        menu_button.set_tooltip_text(_("Menü"))
        menu_button.set_menu_model(self._build_menu())
        header.pack_end(menu_button)
        header.set_title_widget(squeezer)

        # Schmal: Umschalter unten als Leiste
        switcher_bar = Adw.ViewSwitcherBar(stack=self.stack)
        squeezer.connect(
            "notify::visible-child",
            lambda sq, _p: switcher_bar.set_reveal(
                sq.get_visible_child() is not switcher),
        )

        self.toast_overlay = Adw.ToastOverlay()
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(self.stack)
        self.stack.set_vexpand(True)
        content.append(switcher_bar)
        self.toast_overlay.set_child(content)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.append(header)
        outer.append(self.toast_overlay)
        self.set_content(outer)

        # ------------------------------------------------ Engine-Verdrahtung
        self.engine.add_listener(self._on_engine_snapshot)
        self.stack.connect("notify::visible-child", self._on_tab_changed)

        # Fenster schließen = nur ausblenden (App lebt im Hintergrund weiter)
        self.connect("close-request", self._on_close_request)

        self.update_status(self.engine.snapshot())

    # ------------------------------------------------------------ Menü
    @staticmethod
    def _build_menu() -> Gio.Menu:
        menu = Gio.Menu()
        menu.append(_("Dokumentation öffnen"), "app.show-docs")
        menu.append(_("Änderungsprotokoll"), "app.show-changelog")
        menu.append(_("Über Crosswalk"), "app.about")
        return menu

    # ------------------------------------------------------------ Tabs
    def show_tab(self, name: str) -> None:
        if name in self.pages:
            self.stack.set_visible_child_name(name)

    def _on_tab_changed(self, *_args) -> None:
        name = self.stack.get_visible_child_name()
        if name == "zeitleiste":
            self.pages["zeitleiste"].refresh()
        elif name == "auswahl":
            self.pages["auswahl"].refresh()
        elif name == "einstellungen":
            # 2.1.2/B6: Jeder Reiter zeigt beim Anzeigen den Stand der
            # Konfiguration (z. B. nach dem Einrichtungs-Assistenten).
            self.pages["einstellungen"].refresh()

    # ------------------------------------------------------------ Engine
    def _on_engine_snapshot(self, snap: dict) -> None:
        """Läuft im Engine-Thread → Übergabe an den GUI-Thread."""
        GLib.idle_add(self.update_status, snap)

    def update_status(self, snap: dict) -> bool:
        self.pages["status"].update_status(snap)
        self.app_.publish_status(snap)
        if snap.get("delete_guard") and not self._guard_dialog_open:
            self._show_delete_guard()
        return False

    # ------------------------------------------------------------ Toasts & Co.
    def show_toast(self, text: str) -> None:
        self.toast_overlay.add_toast(Adw.Toast(title=text, timeout=4))

    def apply_theme(self, theme: str) -> None:
        self.app_.apply_theme(theme)

    # ------------------------------------------------------------ Notbremse
    def _show_delete_guard(self) -> None:
        self._guard_dialog_open = True

        def on_answer(response: str) -> None:
            self._guard_dialog_open = False
            if response == "allow":
                self.engine.allow_deletes()
                self.show_toast(
                    _("Löschungen freigegeben – die Sicherung läuft "
                    "weiter.")
                )
            else:
                self.engine.cancel_pending_deletes()
                self.show_toast(
                    _("Löschaufträge verworfen – nichts wurde gelöscht."))

        # K1.3: In den ersten 24 Stunden nach der Einrichtung ist die
        # wahrscheinlichste Ursache ein NEUER Rechner mit bestehender
        # Sicherung – dann ist „verwerfen“ der hervorgehobene Standard.
        alter = self.engine.setup_age_hours()
        frisch = alter is not None and alter < 24
        if frisch:
            compat.show_alert(
                self,
                _("Ungewöhnlich viele Löschungen"),
                _("Crosswalk sollte gerade sehr viele Dateien auf einmal "
                "löschen. Das passiert meist, wenn Crosswalk auf einem "
                "neuen Rechner eingerichtet wurde.\n\n"
                "Im Zweifel: verwerfen – es geht nichts verloren. Alle "
                "Dateien bleiben auf dem Netzlaufwerk erhalten.\n\n"
                "„Löschaufträge verwerfen“ (empfohlen): Nichts wird "
                "gelöscht, Crosswalk sichert weiter.\n"
                "„Löschungen zulassen“: Die Dateien werden wirklich "
                "entfernt."),
                [
                    ("drop", _("Löschaufträge verwerfen"), "suggested"),
                    ("allow", _("Löschungen zulassen"), ""),
                ],
                on_answer,
                default="drop",
                cancel="drop",
            )
            return
        compat.show_alert(
            self,
            _("Ungewöhnlich viele Löschungen"),
            _("Crosswalk sollte gerade sehr viele Dateien auf einmal "
            "löschen. Das passiert auch, wenn das Netzlaufwerk nicht richtig "
            "verbunden ist oder ein Ordner versehentlich umbenannt "
            "wurde.\n\n"
            "Zur Sicherheit wurden die Löschaufträge gestoppt.\n\n"
            "„Löschaufträge verwerfen“: Nichts wird gelöscht, Crosswalk "
            "sichert weiter.\n"
            "„Löschungen zulassen“: Die Dateien werden wirklich entfernt."),
            [
                ("drop", _("Löschaufträge verwerfen"), ""),
                ("allow", _("Löschungen zulassen"), "suggested"),
            ],
            on_answer,
            default="drop",
            cancel="drop",
        )

    # ------------------------------------------------------------ Dokumente
    def _open_doc(self, filename: str, missing_hint: str) -> None:
        path = find_doc(filename)
        if path is None:
            self.show_toast(missing_hint)
            return
        open_path_async(self, path, fail_hint=missing_hint)

    def show_readme(self) -> None:
        self._open_doc("README.md", _("Dokumentation nicht gefunden."))

    def show_changelog(self) -> None:
        self._open_doc("CHANGELOG.md", _("Änderungsprotokoll nicht gefunden."))

    def show_about(self) -> None:
        """0.3.3: Eigenes Über-Fenster auf EINER Seite – keine
        libadwaita-Vorlage mit Unterseiten mehr. Jeder Absatz ist ein
        umbrechendes Label mit Markup aus ueber.als_pango; Links öffnet
        Gtk.Label per Standardverhalten im Browser."""
        from ..ueber import als_pango, ueber_absaetze

        fenster = Adw.Window(
            transient_for=self,
            modal=True,
            title=_("Über Crosswalk"),
            default_width=460,
            default_height=680,
        )
        inhalt = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=14,
            margin_start=20, margin_end=20, margin_top=16,
            margin_bottom=20)
        symbol = Gtk.Image.new_from_icon_name("de.f43.Crosswalk")
        symbol.set_pixel_size(64)
        inhalt.append(symbol)
        for nummer, absatz in enumerate(ueber_absaetze()):
            label = Gtk.Label(xalign=0)
            label.set_wrap(True)
            markup = als_pango(absatz)
            if nummer == 0:
                label.set_halign(Gtk.Align.CENTER)
                markup = ('<span size="xx-large" weight="bold">'
                          f'{markup}</span>')
            label.set_markup(markup)
            inhalt.append(label)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_child(inhalt)
        kasten = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        kasten.append(Adw.HeaderBar())
        kasten.append(scroll)
        fenster.set_content(kasten)
        fenster.present()

    # ------------------------------------------------------------ Schließen
    def _on_close_request(self, _window) -> bool:
        """Fenster-X: nur ausblenden, App bleibt im Hintergrund erreichbar."""
        self.set_visible(False)
        return True  # Standardverhalten (zerstören) unterbinden
