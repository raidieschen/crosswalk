# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Einrichtungs-Assistent (erster Start, Abschnitt 6.1; 2.1.2/Befund 5).

Drei Seiten in einer Navigation (Adw.NavigationView, auf libadwaita
< 1.4 ein gleichwertiger Stapel aus compat): immer genau EINE Seite
sichtbar – bei jeder Fenstergröße, auch maximiert oder halbiert.
Zurück-Pfeil in der Kopfleiste, Schrittanzeige „Schritt n von 3",
unten rechts der primäre Knopf der Seite:

1. Sicherungsordner auf dem Netzlaufwerk eintragen – „Weiter" prüft
   die Verbindung und speichert; bei Problemen bleibt der Assistent
   auf der Seite und erklärt in Klartext, was nicht passt.
2. Deine Ordner: Was du im Dateimanager siehst – alles angeschaltet.
3. Programmdaten: erkannte Bausteine mit Schaltern und Erklärung.
"""
from __future__ import annotations

import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from ..i18n import _, ngettext
from .. import presets as _presets
from ..anzeige import systemgrenze_angebot
from ..engine import SyncEngine
from ..selection import SelectionModel
from . import compat
from .pages import TargetSection, fmt_count, human_size


class SetupWizard(Adw.Window):
    """Modales Einrichtungsfenster mit drei Seiten (Navigation)."""

    def __init__(self, app, engine: SyncEngine, on_finished):
        super().__init__(title=_("Crosswalk einrichten"))
        self.app_ = app
        self.engine = engine
        self._on_finished = on_finished
        self._aufbau = False
        # Auswahl-Zwischenstand (wird erst am Ende gespeichert)
        self._excluded: set[str] = set(
            engine.config.get("excluded_toplevel", []))
        self._presets_on: set[str] = set(
            engine.config.get("presets_enabled", []))

        self.set_default_size(720, 560)
        self.set_modal(True)
        self.set_deletable(False)  # Einrichtung nicht wegklicken

        self.toast_overlay = Adw.ToastOverlay()
        self.nav = compat.NavigationView()
        self.toast_overlay.set_child(self.nav)
        self.set_content(self.toast_overlay)

        self._build_step1()
        self._build_step2()
        self._build_step3()
        self.nav.add(self._seite1)
        self._aktuelle_seite = 1

    # ------------------------------------------------------------ Host-API
    def show_toast(self, text: str) -> None:
        self.toast_overlay.add_toast(Adw.Toast(title=text, timeout=4))

    def show_tab(self, _name: str) -> None:  # TargetSection-Kompatibilität
        pass

    # ------------------------------------------------------- Seitenrümpfe
    def _seite(self, schritt: int, titel: str, untertitel: str,
               knopf_text: str):
        """Eine Navigationsseite: Kopf „Schritt n von 3", Inhalt in der
        Mitte (Adw.Clamp), primärer Knopf unten rechts."""
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        clamp = Adw.Clamp(maximum_size=640)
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

        aussen = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        aussen.append(scroll)
        fuss = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        fuss.set_halign(Gtk.Align.END)
        fuss.set_margin_top(6)
        fuss.set_margin_bottom(16)
        fuss.set_margin_end(20)
        knopf = Gtk.Button(label=knopf_text)
        knopf.add_css_class("suggested-action")
        knopf.add_css_class("pill")
        fuss.append(knopf)
        aussen.append(fuss)

        seite = compat.nav_page(
            self.nav, _("Schritt {schritt} von 3").format(schritt=schritt),
            aussen,
            mit_zurueck=schritt > 1)
        return seite, inhalt, knopf

    def _weiter_zu(self, schritt: int) -> None:
        seiten = {1: self._seite1, 2: self._seite2, 3: self._seite3}
        ziel = seiten[schritt]
        if self._sichtbare_seite() is ziel:
            return  # z. B. erneutes „Weiter" nach Zurück-Pfeil
        self.nav.push(ziel)
        self._aktuelle_seite = schritt

    def _sichtbare_seite(self):
        if compat.HAS_NAVIGATION_VIEW:
            return self.nav.get_visible_page()
        return self.nav.get_visible_child()

    # ------------------------------------------------------------ Schritt 1
    def _build_step1(self) -> None:
        seite, inhalt, knopf = self._seite(
            1,
            _("Willkommen bei Crosswalk"),
            _("Crosswalk sichert deine Dateien automatisch auf dein "
            "Netzlaufwerk. Zuerst: Wohin soll gesichert werden?"),
            _("Weiter"),
        )
        self._seite1 = seite
        self._step1_inhalt = inhalt
        self.knopf_weiter1 = knopf
        self._bestand_karte: Adw.PreferencesGroup | None = None
        self.ziel = TargetSection(
            self.engine, self, on_saved=self._ziel_gespeichert,
            kompakt=True)
        for gruppe in self.ziel.groups:
            inhalt.append(gruppe)
        knopf.connect("clicked", self._weiter1_geklickt)

    def _weiter1_geklickt(self, _btn) -> None:
        """„Weiter" auf Seite 1: Verbindung prüfen, speichern – erst
        dann blättern. Bei Problemen bleibt der Assistent stehen und
        erklärt in Klartext, was nicht passt (Ergebniszeile)."""
        self.knopf_weiter1.set_sensitive(False)
        self.knopf_weiter1.set_label(_("Prüfe …"))

        def fertig(ok: bool) -> None:
            self.knopf_weiter1.set_sensitive(True)
            self.knopf_weiter1.set_label(_("Weiter"))
            # Bei ok=False steht der Klartext bereits in der
            # Ergebniszeile der TargetSection – Seite bleibt.
            # Bei ok=True hat _ziel_gespeichert die Bestandsprüfung
            # gestartet; sie blättert selbst weiter.

        self.ziel.pruefen_speichern(fertig)

    def _ziel_gespeichert(self) -> None:
        self.show_toast(_("Sicherungsordner gespeichert."))
        self._bestand_pruefen()

    # ------------------------------------------------ K1.2: Bestand?
    def _bestand_pruefen(self) -> None:
        """Liegt im gewählten Sicherungsordner bereits eine Sicherung?"""
        import os

        ziel = Path(self.engine.config.get("target") or "")
        if self._bestand_karte is not None:
            self._step1_inhalt.remove(self._bestand_karte)
            self._bestand_karte = None

        def work() -> None:
            anzahl = 0
            groesse = 0
            neueste = 0.0
            try:
                for root, dirs, files in os.walk(ziel):
                    dirs[:] = [d for d in dirs if d != ".crosswalk"]
                    for name in files:
                        try:
                            st = os.stat(os.path.join(root, name))
                        except OSError:
                            continue
                        anzahl += 1
                        groesse += st.st_size
                        neueste = max(neueste, st.st_mtime)
            except OSError:
                pass
            GLib.idle_add(self._bestand_anzeigen, anzahl, groesse, neueste)

        threading.Thread(target=work, daemon=True).start()

    def _bestand_anzeigen(self, anzahl: int, groesse: int,
                          neueste: float) -> bool:
        if anzahl == 0:
            # Leerer Ordner – ganz normal weiter zu Schritt 2.
            self._weiter_zu(2)
            return False
        from datetime import datetime

        zuletzt = (
            datetime.fromtimestamp(neueste).strftime(_("%d.%m.%Y"))
            if neueste
            else _("unbekannt")
        )
        karte = Adw.PreferencesGroup(
            title=_("Es liegt bereits eine Sicherung vor"),
            # 0.3.0: Satz für die Übersetzung neu gebaut – das bisherige
            # .replace(",", ".") auf dem ganzen Satz machte aus den
            # Satz-Kommas Punkte und aus „5,6 MB“ ein „5.6 MB“.
            description=ngettext(
                "In diesem Sicherungsordner liegt bereits eine Sicherung "
                "({anzahl} Datei, {groesse}, zuletzt geändert am "
                "{zuletzt}).",
                "In diesem Sicherungsordner liegt bereits eine Sicherung "
                "({anzahl} Dateien, {groesse}, zuletzt geändert am "
                "{zuletzt}).",
                anzahl).format(
                anzahl=fmt_count(anzahl), groesse=human_size(groesse),
                zuletzt=zuletzt),
        )
        erklaerung = Adw.ActionRow(
            title=_("Wie möchtest du weitermachen?"),
            subtitle=(
                _("„Zurückholen“ legt die gesicherten Dateien auf diesem "
                "Rechner ab. „Fortführen“ nutzt die Sicherung weiter – "
                "alles bleibt erhalten, nichts wird gelöscht.")
            ),
        )
        erklaerung.set_subtitle_lines(4)
        karte.add(erklaerung)
        self._step1_inhalt.append(karte)
        self._bestand_karte = karte

        knoepfe = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        knoepfe.set_margin_top(4)
        zurueck = Gtk.Button(label=_("Daten auf diesen Rechner zurückholen"))
        zurueck.add_css_class("suggested-action")
        zurueck.connect("clicked", self._bestand_zurueckholen)
        weiter = Gtk.Button(label=_("Sicherung auf diesem Rechner fortführen"))
        weiter.connect("clicked", self._bestand_fortfuehren)
        anderer = Gtk.Button(label=_("Anderen Ordner wählen"))
        anderer.connect("clicked", self._bestand_anderer_ordner)
        knoepfe.append(zurueck)
        knoepfe.append(weiter)
        knoepfe.append(anderer)
        self._step1_inhalt.append(knoepfe)
        # Die Knöpfe gehören zur Karte – beim Umbau gemeinsam entfernen.
        karte._crosswalk_knoepfe = knoepfe  # noqa: SLF001
        self._bestand_knoepfe = [zurueck, weiter, anderer]
        return False

    def _bestand_karte_entfernen(self) -> None:
        if self._bestand_karte is not None:
            knoepfe = getattr(self._bestand_karte, "_crosswalk_knoepfe", None)
            if knoepfe is not None:
                self._step1_inhalt.remove(knoepfe)
            self._step1_inhalt.remove(self._bestand_karte)
            self._bestand_karte = None

    def _bestand_fortfuehren(self, _btn) -> None:
        """Bestehende Sicherung weiterführen (K1.2): identische Dateien
        werden beim ersten Abgleich in die Übertragungsliste aufgenommen,
        alles andere bleibt unangetastet."""
        self.engine.config.set("adopt_existing_on_start", True)
        self.engine.config.save()
        self._bestand_karte_entfernen()
        self.show_toast(
            _("Sicherung wird fortgeführt – vorhandene Daten bleiben "
            "erhalten."))
        self._weiter_zu(2)

    def _bestand_anderer_ordner(self, _btn) -> None:
        self._bestand_karte_entfernen()
        self.ziel.edit_target.grab_focus()

    def _bestand_zurueckholen(self, _btn) -> None:
        """Wiederherstellungs-Assistent (K2.4) über der Einrichtung."""
        from .restore_wizard import RestoreWizard

        def fertig() -> None:
            # Nach dem Zurückholen sind Quelle und Sicherung identisch –
            # Übernahme einplanen und normal weiter.
            self.engine.config.set("adopt_existing_on_start", True)
            self.engine.config.save()
            self._bestand_karte_entfernen()
            self._weiter_zu(2)

        RestoreWizard(self, self.engine, on_finished=fertig).present()

    # ------------------------------------------------------------ Schritt 2
    def _home_selection(self) -> SelectionModel:
        return SelectionModel(
            source=Path(self.engine.config.get("source") or Path.home()),
            excluded_toplevel=sorted(self._excluded),
            enabled_presets=sorted(self._presets_on),
            respect_nobackup=bool(
                self.engine.config.get("respect_nobackup", True)),
        )

    def _build_step2(self) -> None:
        seite, inhalt, knopf = self._seite(
            2,
            _("Deine Ordner"),
            _("Alles, was du im Dateimanager siehst, wird gesichert. "
            "Neue Ordner werden später automatisch mitgesichert. "
            "Schalte ab, was nicht dabei sein soll."),
            _("Weiter"),
        )
        self._seite2 = seite
        self.knopf_weiter2 = knopf
        gruppe = Adw.PreferencesGroup(title=_("Sichtbare Ordner"))
        inhalt.append(gruppe)
        sel = self._home_selection()
        gefunden = False
        for name, ist_ordner in sel.sichtbare_eintraege():
            if not ist_ordner:
                continue
            gefunden = True
            row, switch = compat.make_switch_row(
                name, _("Größe wird ermittelt …"), name not in self._excluded)
            switch.connect("notify::active", self._ordner_umgelegt, name)
            gruppe.add(row)
            self._groesse_async(row, sel.source / name)
        if not gefunden:
            gruppe.add(Adw.ActionRow(title=_("Keine Ordner gefunden.")))
        knopf.connect("clicked", lambda _b: self._weiter_zu(3))

    def _ordner_umgelegt(self, switch, _param, name: str) -> None:
        if switch.get_active():
            self._excluded.discard(name)
        else:
            self._excluded.add(name)

    def _groesse_async(self, row: Adw.ActionRow, ordner: Path) -> None:
        import os

        def work() -> None:
            groesse = 0
            try:
                for root, _dirs, files in os.walk(ordner):
                    for datei in files:
                        try:
                            groesse += os.path.getsize(
                                os.path.join(root, datei))
                        except OSError:
                            pass
            except OSError:
                pass

            def fertig() -> bool:
                row.set_subtitle(human_size(groesse))
                return False

            GLib.idle_add(fertig)

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ Schritt 3
    def _build_step3(self) -> None:
        seite, inhalt, knopf = self._seite(
            3,
            _("Programmdaten"),
            _("Versteckte Arbeitsdaten der Programme bleiben außen vor – "
            "bis auf diese Bausteine. Kreuze an, was gesichert werden "
            "soll."),
            _("Fertig"),
        )
        self._seite3 = seite
        self.knopf_fertig = knopf
        gruppe = Adw.PreferencesGroup(title=_("Erkannte Programme"))
        inhalt.append(gruppe)
        sel = self._home_selection()
        gefunden = 0
        for preset in _presets.PRESETS:
            if not _presets.ist_erkannt(preset, sel.source):
                continue
            gefunden += 1
            hinweis = (preset.get("mehr_erfahren")
                       or preset["wiederherstellen_hinweis"])
            rows, switch = compat.make_info_toggle_row(
                _(preset["name"]),
                _(preset["beschreibung"]),
                _(hinweis) if hinweis else "",
                preset["id"] in self._presets_on,
            )
            switch.connect(
                "notify::active", self._preset_umgelegt, preset["id"])
            for row in rows:
                gruppe.add(row)
        if gefunden == 0:
            gruppe.add(Adw.ActionRow(
                title=_("Keine unterstützten Programme gefunden"),
                subtitle=(
                    _("Sobald z. B. Thunderbird oder Brave eingerichtet "
                    "ist, erscheinen ihre Bausteine unter "
                    "„Auswahl“.")
                ),
            ))
        knopf.connect("clicked", self._fertigstellen)

    def _preset_umgelegt(self, switch, _param, preset_id: str) -> None:
        if switch.get_active():
            self._presets_on.add(preset_id)
        else:
            self._presets_on.discard(preset_id)

    # ------------------------------------------------------------ Abschluss
    def _fertigstellen(self, _btn) -> None:
        # 2.1.3 (Befund 0d): Vor dem Abschluss prüfen, ob die
        # Systemgrenzen für die Dateiüberwachung zur Auswahl passen.
        # Das Zählen läuft im Hintergrund (Ordnerstruktur kann groß
        # sein); gegebenenfalls wird das Anheben angeboten – Ablehnen
        # ist möglich, dann gelten 0b/0c.
        self.knopf_fertig.set_sensitive(False)
        self.knopf_fertig.set_label(_("Prüfe Systemeinstellung …"))
        sel = self._home_selection()

        def work() -> None:
            from .. import syslimits

            ordner = syslimits.ordner_in_auswahl_zaehlen(sel)
            ergebnis = syslimits.bedarf_pruefen(ordner)

            def fertig() -> bool:
                self.knopf_fertig.set_sensitive(True)
                self.knopf_fertig.set_label(_("Fertig"))
                if ergebnis["ok"]:
                    self._abschliessen()
                else:
                    self._limit_anbieten(ordner, ergebnis)
                return False

            GLib.idle_add(fertig)

        threading.Thread(target=work, daemon=True).start()

    def _limit_anbieten(self, ordner: int, ergebnis: dict) -> None:
        """Klartext-Angebot, die Systemgrenze einmalig anzuheben (0d)."""
        from .. import syslimits

        # 0.3.1 (P2): das Angebot ist ein ganzer Katalogeintrag.
        body = systemgrenze_angebot(ordner)

        def antwort(antwort_id: str) -> None:
            if antwort_id == compat.RESPONSE_APPLY:
                watches, instanzen = syslimits.vorschlag(ordner)

                def work() -> None:
                    ok, _meldung = syslimits.erhoehen(watches, instanzen)

                    def fertig() -> bool:
                        self.show_toast(
                            _("Systemeinstellung erhöht – Crosswalk "
                            "bemerkt jetzt jede Änderung sofort.")
                            if ok else
                            _("Nicht erhöht – Crosswalk prüft Änderungen "
                            "alle 5 Minuten.")
                        )
                        self._abschliessen()
                        return False

                    GLib.idle_add(fertig)

                threading.Thread(target=work, daemon=True).start()
            else:
                # Abgelehnt: Teilausfall-Sicherung (0b) und ehrliche
                # Anzeige (0c) greifen.
                self._abschliessen()

        compat.show_alert(
            self,
            _("Systemeinstellung für die Dateiüberwachung erhöhen?"),
            body,
            [
                (compat.RESPONSE_CANCEL, _("Nein, später"), ""),
                (compat.RESPONSE_APPLY, _("Jetzt erhöhen …"), "suggested"),
            ],
            antwort,
            default=compat.RESPONSE_APPLY,
        )

    def _abschliessen(self) -> None:
        cfg = self.engine.config
        cfg.set("excluded_toplevel", sorted(self._excluded))
        cfg.set("presets_enabled", sorted(self._presets_on))
        cfg.save()
        # Zeitpunkt der Einrichtung merken – steuert u. a. den
        # entschärften Notbremse-Dialog in den ersten 24 Stunden (K1.3).
        import time as _time

        self.engine.state_db.stat_set("setup_ts", str(_time.time()))
        self.engine.reload_config()
        self.close()
        if self._on_finished is not None:
            self._on_finished()
