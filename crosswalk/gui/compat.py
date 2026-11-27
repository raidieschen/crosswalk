# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Kompatibilitätshilfen für verschiedene libadwaita-Versionen.

Zielsystem ist ZorinOS 18 (= Ubuntu 24.04) mit libadwaita 1.5 –
„AlertDialog“ heißt dort so. Auf älteren Versionen (< 1.4) fehlen
Adw.AlertDialog, Adw.SpinRow und Adw.SwitchRow; dafür gibt es hier
gleichwertige Fallbacks (Adw.MessageDialog bzw. ActionRow + Gtk-Widget).
"""
from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk
from ..i18n import _

HAS_ALERT_DIALOG = hasattr(Adw, "AlertDialog")
HAS_SPIN_ROW = hasattr(Adw, "SpinRow")
HAS_SWITCH_ROW = hasattr(Adw, "SwitchRow")
HAS_NAVIGATION_VIEW = hasattr(Adw, "NavigationView")  # ab libadwaita 1.4

# Antwort-Kennungen für show_alert
RESPONSE_CANCEL = "cancel"
RESPONSE_OK = "ok"
RESPONSE_APPLY = "apply"
RESPONSE_DESTRUCTIVE = "destructive"


def show_alert(
    parent,
    heading: str,
    body: str,
    buttons: list[tuple[str, str, str]],
    callback,
    default: str = RESPONSE_CANCEL,
    cancel: str = RESPONSE_CANCEL,
) -> None:
    """Modaler Hinweis/Frage-Dialog, versionssicher.

    ``buttons``: Liste von (Antwort-ID, Beschriftung, Stil) mit Stil
    "", "suggested" oder "destructive". ``callback(response_id)`` wird
    mit der gewählten Antwort-ID gerufen.
    """
    if HAS_ALERT_DIALOG:
        dialog = Adw.AlertDialog(heading=heading, body=body)
        for response_id, label, style in buttons:
            dialog.add_response(response_id, label)
            if style == "suggested":
                dialog.set_response_appearance(
                    response_id, Adw.ResponseAppearance.SUGGESTED
                )
            elif style == "destructive":
                dialog.set_response_appearance(
                    response_id, Adw.ResponseAppearance.DESTRUCTIVE
                )
        dialog.set_default_response(default)
        dialog.set_close_response(cancel)
        dialog.connect("response", lambda _d, r: callback(r))
        dialog.present(parent)
        return
    # Fallback für libadwaita < 1.5
    dialog = Adw.MessageDialog(heading=heading, body=body)
    for response_id, label, style in buttons:
        dialog.add_response(response_id, label)
        if style == "suggested":
            dialog.set_response_appearance(
                response_id, Adw.ResponseAppearance.SUGGESTED
            )
        elif style == "destructive":
            dialog.set_response_appearance(
                response_id, Adw.ResponseAppearance.DESTRUCTIVE
            )
    dialog.set_default_response(default)
    dialog.set_close_response(cancel)
    dialog.connect("response", lambda _d, r: callback(r))
    dialog.present()


# ---------------------------------------------------------------------------
# Navigation (Assistenten): Adw.NavigationView ab libadwaita 1.4,
# auf 1.2/1.3 ein gleichwertiger Stapel-Fallback (eine Seite sichtbar,
# Zurück-Pfeil von Hand – Nachbarseiten sind nie sichtbar, 2.1.2/B5).
# ---------------------------------------------------------------------------
if HAS_NAVIGATION_VIEW:
    NavigationView = Adw.NavigationView
    NavigationPage = Adw.NavigationPage
    ToolbarView = Adw.ToolbarView
else:

    class NavigationPage(Gtk.Box):
        """Fallback für Adw.NavigationPage: Behälter mit Titel."""

        def __init__(self, child=None, title: str = "", **_kw) -> None:
            super().__init__(orientation=Gtk.Orientation.VERTICAL)
            self._nav_title = title
            self._nav_child = None
            if child is not None:
                self.set_child(child)

        def set_child(self, child) -> None:
            if self._nav_child is not None:
                self.remove(self._nav_child)
            self._nav_child = child
            if child is not None:
                self.append(child)

        def get_child(self):
            return self._nav_child

        def get_title(self) -> str:
            return self._nav_title

    class NavigationView(Gtk.Stack):
        """Fallback für Adw.NavigationView: Stapel mit push/pop."""

        def __init__(self, **_kw) -> None:
            super().__init__()
            self.set_transition_type(
                Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
            self._seiten: list = []

        def add(self, seite) -> None:  # Wurzelseite
            self._seiten.append(seite)
            self.add_named(seite, f"nav-{id(seite)}")
            self.set_visible_child(seite)

        def push(self, seite) -> None:
            if seite in self._seiten:
                self.set_visible_child(seite)
                return
            self._seiten.append(seite)
            if seite.get_parent() is None:
                self.add_named(seite, f"nav-{id(seite)}")
            self.set_visible_child(seite)

        def pop(self) -> bool:
            if len(self._seiten) <= 1:
                return False
            seite = self._seiten.pop()
            self.set_visible_child(self._seiten[-1])

            def aufrauemen() -> bool:
                # Entfernen erst nach der Übergangsanimation – und nur,
                # wenn die Seite nicht zwischenzeitlich erneut gepusht
                # wurde.
                if seite not in self._seiten and seite.get_parent() is self:
                    self.remove(seite)
                return False

            GLib.timeout_add(400, aufrauemen)
            return True

        def get_previous_page(self, seite=None):
            if seite is None:
                seite = self._seiten[-1] if self._seiten else None
            if seite in self._seiten:
                idx = self._seiten.index(seite)
                return self._seiten[idx - 1] if idx > 0 else None
            return None

    class ToolbarView(Gtk.Box):
        """Fallback für Adw.ToolbarView: Leisten oben + Inhalt."""

        def __init__(self, **_kw) -> None:
            super().__init__(orientation=Gtk.Orientation.VERTICAL)
            self._inhalt = None

        def add_top_bar(self, leiste) -> None:
            self.prepend(leiste)

        def set_content(self, inhalt) -> None:
            if self._inhalt is not None:
                self.remove(self._inhalt)
            self._inhalt = inhalt
            if inhalt is not None:
                inhalt.set_vexpand(True)
                self.append(inhalt)


def nav_page(nav, titel: str, inhalt, mit_zurueck: bool):
    """Navigationsseite mit Kopfleiste bauen (versionssicher).

    Auf libadwaita ≥ 1.4 liefert die NavigationView den Zurück-Pfeil
    automatisch; im Fallback wird er von Hand gesetzt und ruft
    ``nav.pop()``. Gibt die fertige Seite zurück.
    """
    kopf = Adw.HeaderBar()
    kopf.set_show_end_title_buttons(False)
    kopf.set_show_start_title_buttons(False)
    if not HAS_NAVIGATION_VIEW:
        # Fallback: Kein automatischer Seitentitel und kein
        # automatischer Zurück-Pfeil – beides von Hand setzen.
        titel_label = Gtk.Label(label=titel)
        titel_label.add_css_class("title")
        kopf.set_title_widget(titel_label)
        if mit_zurueck:
            zurueck = Gtk.Button(icon_name="go-previous-symbolic")
            zurueck.set_tooltip_text(_("Zurück"))
            zurueck.connect("clicked", lambda _b: nav.pop())
            kopf.pack_start(zurueck)
    ansicht = ToolbarView()
    ansicht.add_top_bar(kopf)
    ansicht.set_content(inhalt)
    seite = NavigationPage(child=ansicht, title=titel)
    # Eigener Zurück-Pfeil im Fallback: der automatische fehlt dort.
    seite._crosswalk_kopf = kopf  # noqa: SLF001 – für Tests erreichbar
    return seite


def make_spin_row(
    title: str, subtitle: str, minimum: int, maximum: int, value: int
) -> tuple[Adw.ActionRow, Gtk.Adjustment]:
    """Zahlen-Auswahlzeile. Nutzt Adw.SpinRow, wo verfügbar (≥ 1.4)."""
    adjustment = Gtk.Adjustment(
        value=value, lower=minimum, upper=maximum, step_increment=1,
        page_increment=5,
    )
    if HAS_SPIN_ROW:
        row = Adw.SpinRow(title=title, subtitle=subtitle)
        row.set_adjustment(adjustment)
        row.set_numeric(True)
        return row, adjustment
    row = Adw.ActionRow(title=title, subtitle=subtitle)
    spin = Gtk.SpinButton(adjustment=adjustment, numeric=True, valign=Gtk.Align.CENTER)
    row.add_suffix(spin)
    row.set_activatable_widget(spin)
    return row, adjustment


def make_switch_row(
    title: str, subtitle: str, active: bool
) -> tuple[Adw.ActionRow, Gtk.Switch]:
    """Schalterzeile (ActionRow + Schalter – auf jeder Adw-Version gleich)."""
    row = Adw.ActionRow(title=title, subtitle=subtitle)
    switch = Gtk.Switch(active=active, valign=Gtk.Align.CENTER)
    row.add_suffix(switch)
    row.set_activatable_widget(switch)
    return row, switch


def set_subtitle_lines(row, lines: int) -> None:
    """subtitle-lines versionssicher setzen.

    Adw.ExpanderRow kennt die Eigenschaft erst ab libadwaita 1.3 –
    auf 1.2 (Sandbox/ältere Systeme) fehlt sie; dann wird einfach
    nicht begrenzt."""
    if hasattr(row, "set_subtitle_lines"):
        row.set_subtitle_lines(lines)


def make_info_toggle_row(
    title: str, subtitle: str, info_text: str, active: bool
) -> tuple[list, Gtk.Switch]:
    """Baustein-Zeile mit Schalter und „Mehr erfahren"-Text.

    Ab libadwaita 1.4: Adw.ExpanderRow mit Schalter rechts und
    aufklappbarem Infotext. Auf 1.2/1.3 (kein add_suffix am
    ExpanderRow): ActionRow mit Schalter + eigene Infozeile darunter.
    Rückgabe: (Liste der Zeilen, Schalter).
    """
    if hasattr(Adw.ExpanderRow, "add_suffix"):
        row = Adw.ExpanderRow(title=title, subtitle=subtitle)
        set_subtitle_lines(row, 3)
        switch = Gtk.Switch(active=active, valign=Gtk.Align.CENTER)
        row.add_suffix(switch)
        if info_text:
            info = Adw.ActionRow(title=_("Mehr erfahren"), subtitle=info_text)
            info.set_subtitle_lines(5)
            row.add_row(info)
        return [row], switch
    row = Adw.ActionRow(title=title, subtitle=subtitle)
    row.set_subtitle_lines(3)
    switch = Gtk.Switch(active=active, valign=Gtk.Align.CENTER)
    row.add_suffix(switch)
    row.set_activatable_widget(switch)
    rows: list = [row]
    if info_text:
        info = Adw.ActionRow(title=_("Mehr erfahren"), subtitle=info_text)
        info.set_subtitle_lines(5)
        rows.append(info)
    return rows, switch
