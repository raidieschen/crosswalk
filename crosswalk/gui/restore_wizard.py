# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Wiederherstellungs-Assistent (K2.4, Arbeitsauftrag 2.1.1).

Drei Schritte, keine Fachbegriffe:
1. Deine Ordner: sichtbare Ordner im Sicherungsordner mit Häkchen.
2. Programmdaten: erkannte Bausteine mit Häkchen und dem Hinweis
   „Programm vorher installieren, aber nicht starten".
3. Fortschritt.

Konflikt-Regel (in der Engine): Eine vorhandene lokale Datei bleibt
unangetastet, die gesicherte Datei wird als „Name (wiederhergestellt).ext"
danebengelegt – es wird nichts überschrieben.
"""
from __future__ import annotations

import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from ..i18n import _
from .. import presets as _presets
from ..anzeige import wiederherstellung_ergebnis
from ..engine import SyncEngine


class RestoreWizard(Adw.Window):
    """Modaler Assistent „Daten auf diesen Rechner zurückholen"."""

    def __init__(self, parent, engine: SyncEngine, on_finished=None):
        super().__init__(title=_("Daten zurückholen"))
        self.engine = engine
        self._on_finished = on_finished
        self._ordner_checks: dict[str, Gtk.CheckButton] = {}
        self._baustein_checks: dict[str, Gtk.CheckButton] = {}
        self._laeuft = False

        self.set_default_size(640, 520)
        self.set_modal(True)
        if parent is not None:
            self.set_transient_for(parent)

        self.toast_overlay = Adw.ToastOverlay()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(Adw.HeaderBar())
        self.carousel = Adw.Carousel()
        self.carousel.set_vexpand(True)
        self.carousel.set_interactive(False)
        box.append(self.carousel)
        dots = Adw.CarouselIndicatorDots(carousel=self.carousel)
        dots.set_margin_bottom(10)
        box.append(dots)
        self.toast_overlay.set_child(box)
        self.set_content(self.toast_overlay)

        self._build_step1()
        self._build_step2()
        self._build_step3()

    # ------------------------------------------------------------ Host-API
    def show_toast(self, text: str) -> None:
        self.toast_overlay.add_toast(Adw.Toast(title=text, timeout=4))

    def _seite(self, titel: str, untertitel: str):
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        clamp = Adw.Clamp(maximum_size=560)
        inhalt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        inhalt.set_margin_top(20)
        inhalt.set_margin_bottom(20)
        inhalt.set_margin_start(24)
        inhalt.set_margin_end(24)
        ueberschrift = Gtk.Label(label=titel, xalign=0.0)
        ueberschrift.add_css_class("title-1")
        inhalt.append(ueberschrift)
        erklaerung = Gtk.Label(label=untertitel, xalign=0.0, wrap=True)
        erklaerung.add_css_class("dim-label")
        inhalt.append(erklaerung)
        clamp.set_child(inhalt)
        scroll.set_child(clamp)
        return scroll, inhalt

    @staticmethod
    def _häkchen_reihe(titel: str, untertitel: str = ""):
        """ActionRow mit Häkchen; Klick auf die Reihe schaltet um."""
        row = Adw.ActionRow(title=titel)
        if untertitel:
            row.set_subtitle(untertitel)
            row.set_subtitle_lines(3)
        check = Gtk.CheckButton()
        check.set_active(True)
        row.add_prefix(check)
        row.set_activatable_widget(check)
        return row, check

    # ------------------------------------------------------------ Schritt 1
    def _build_step1(self) -> None:
        seite, inhalt = self._seite(
            _("Deine Ordner"),
            _("Diese Ordner liegen in deiner Sicherung. Hake ab, was du "
            "auf diesen Rechner zurückholen möchtest. Dateien, die es "
            "hier schon gibt, bleiben liegen – die Sicherung wird "
            "danebengelegt, nichts wird überschrieben."),
        )
        gruppe = Adw.PreferencesGroup(title=_("Ordner in der Sicherung"))
        inhalt.append(gruppe)
        ordner = self.engine.backup_ordner()
        for name in ordner:
            row, check = self._häkchen_reihe(name)
            gruppe.add(row)
            self._ordner_checks[name] = check
        if not ordner:
            gruppe.add(Adw.ActionRow(
                title=_("Keine Ordner in der Sicherung gefunden.")))
        weiter = Gtk.Button(label=_("Weiter"))
        weiter.add_css_class("suggested-action")
        weiter.set_margin_top(8)
        weiter.connect(
            "clicked",
            lambda _b: self.carousel.scroll_to(
                self.carousel.get_nth_page(1), True),
        )
        inhalt.append(weiter)
        self.carousel.append(seite)

    # ------------------------------------------------------------ Schritt 2
    def _build_step2(self) -> None:
        seite, inhalt = self._seite(
            _("Programmdaten"),
            _("Diese Programme haben Daten in deiner Sicherung. Wichtig: "
            "das Programm vorher installieren, aber nicht starten – "
            "sonst überschreibt es die zurückgeholten Daten wieder."),
        )
        gruppe = Adw.PreferencesGroup(title=_("Gefundene Programmdaten"))
        inhalt.append(gruppe)
        bausteine = self.engine.backup_bausteine()
        for preset_id in bausteine:
            preset = _presets.get_preset(preset_id) or {}
            beschreibung = preset.get("beschreibung", "")
            row, check = self._häkchen_reihe(
                _(preset.get("name", preset_id)),
                _(beschreibung) if beschreibung else "",
            )
            gruppe.add(row)
            self._baustein_checks[preset_id] = check
        if not bausteine:
            gruppe.add(Adw.ActionRow(
                title=_("Keine Programmdaten in der Sicherung gefunden.")))
        starten = Gtk.Button(label=_("Wiederherstellen"))
        starten.add_css_class("suggested-action")
        starten.set_margin_top(8)
        starten.connect("clicked", self._starten)
        inhalt.append(starten)
        self.carousel.append(seite)

    # ------------------------------------------------------------ Schritt 3
    def _build_step3(self) -> None:
        seite, inhalt = self._seite(
            _("Wird wiederhergestellt …"),
            _("Die Dateien werden aus dem Sicherungsordner kopiert. "
            "Das Fenster bitte offen lassen."),
        )
        self.fortschritt = Gtk.ProgressBar()
        self.fortschritt.set_show_text(True)
        self.fortschritt.set_margin_top(12)
        inhalt.append(self.fortschritt)
        self.fortschritt_datei = Gtk.Label(label="", xalign=0.0)
        self.fortschritt_datei.add_css_class("dim-label")
        self.fortschritt_datei.set_ellipsize(3)  # Pango.EllipsizeMode.END
        inhalt.append(self.fortschritt_datei)
        self.fertig_knopf = Gtk.Button(label=_("Fertig"))
        self.fertig_knopf.add_css_class("suggested-action")
        self.fertig_knopf.set_margin_top(12)
        self.fertig_knopf.set_sensitive(False)
        self.fertig_knopf.connect("clicked", self._schliessen)
        inhalt.append(self.fertig_knopf)
        self.carousel.append(seite)

    # ------------------------------------------------------------ Ablauf
    def _starten(self, _btn) -> None:
        if self._laeuft:
            return
        self._laeuft = True
        ordner = [name for name, check in self._ordner_checks.items()
                  if check.get_active()]
        bausteine = [pid for pid, check in self._baustein_checks.items()
                     if check.get_active()]
        if not ordner and not bausteine:
            self.show_toast(_("Nichts ausgewählt – bitte Häkchen setzen."))
            self._laeuft = False
            return
        self.carousel.scroll_to(self.carousel.get_nth_page(2), True)

        def work() -> None:
            def fortschritt(anteil: float, rel: str) -> None:
                GLib.idle_add(self._fortschritt_anzeigen, anteil, rel)

            bericht = self.engine.restore_full(
                ordner, bausteine, fortschritt=fortschritt)
            GLib.idle_add(self._fertig_anzeigen, bericht)

        threading.Thread(target=work, daemon=True).start()

    def _fortschritt_anzeigen(self, anteil: float, rel: str) -> bool:
        self.fortschritt.set_fraction(anteil)
        self.fortschritt.set_text(f"{int(anteil * 100)} %")
        self.fortschritt_datei.set_label(rel)
        return False

    def _fertig_anzeigen(self, bericht: dict) -> bool:
        from . import compat
        from .pages import open_path_async

        self.fortschritt.set_fraction(1.0)
        self.fortschritt.set_text(_("Fertig"))
        # 0.3.1 (P2): Ergebniszeile aus anzeige.py – je Teil ein
        # ngettext; der Dateinamenszusatz „(wiederhergestellt)" bleibt
        # in allen Sprachen deutsch (echter Dateiname).
        if bericht["probleme"]:
            for problem in bericht["probleme"][:5]:
                self.engine.log.warning(_("Wiederherstellung: %s"), problem)
        self.fortschritt_datei.set_label(wiederherstellung_ergebnis(
            bericht["dateien"], bericht["konflikte"],
            len(bericht["probleme"])))
        self.fertig_knopf.set_sensitive(True)
        self.fertig_knopf.grab_focus()

        # 2.1.2/B1: Ein laufendes Programm hat eine Wiederherstellung
        # verhindert → Klartext mit „Erneut prüfen".
        blockiert = [p for p in bericht["probleme"] if "läuft gerade" in p]
        if blockiert:
            self._laeuft = False

            def erneut(response: str) -> None:
                if response == "retry":
                    self._starten(None)

            compat.show_alert(
                self,
                _("Programm noch geöffnet"),
                "\n\n".join(blockiert[:3]),
                [
                    (compat.RESPONSE_CANCEL, _("Später"), ""),
                    ("retry", _("Erneut prüfen"), "suggested"),
                ],
                erneut,
                default="retry",
            )
            return False

        # 2.1.2/B1: Beiseitegelegte bisherige Daten melden.
        orte = list(self.engine.last_restore_aufbewahrt)
        if orte:

            def on_answer(response: str) -> None:
                if response == "open":
                    open_path_async(
                        self, orte[0],
                        fail_hint=_("Der Aufbewahrungsordner ließ sich "
                                    "nicht öffnen."))

            compat.show_alert(
                self,
                _("Bisherige Daten wurden aufbewahrt"),
                _("Deine bisherigen Programmdaten auf diesem Rechner "
                  "wurden nicht gelöscht, sondern aufbewahrt unter:\n"
                  "{orte}").format(
                    orte="\n".join(str(ort) for ort in orte[:3])),
                [
                    (compat.RESPONSE_CANCEL, _("OK"), ""),
                    ("open", _("Ordner öffnen"), "suggested"),
                ],
                on_answer,
            )
        return False

    def _schliessen(self, _btn) -> None:
        if self._on_finished is not None:
            self._on_finished()
        self.close()
