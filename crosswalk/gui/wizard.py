# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Einrichtungs-Assistent (erster Start, Abschnitt 6.1; 2.1.2/Befund 5).

Drei Seiten in einer Navigation (Adw.NavigationView, auf libadwaita
< 1.4 ein gleichwertiger Stapel aus compat): immer genau EINE Seite
sichtbar – bei jeder Fenstergröße, auch maximiert oder halbiert.
Zurück-Pfeil in der Kopfleiste, Schrittanzeige „Schritt n von 3",
unten rechts der primäre Knopf der Seite:

1. Sicherungsordner auf dem Netzlaufwerk eintragen – „Weiter" prüft
   die Verbindung (mit Statuszeile und Spinner); bei Problemen bleibt
   der Assistent auf der Seite und erklärt in Klartext, was nicht
   passt. Liegt im Ziel bereits eine Sicherung, zählt eine Suche mit
   laufender Zahl den Bestand und bietet drei Wege an.
2. Deine Ordner: Was du im Dateimanager siehst – alles angeschaltet.
3. Programmdaten: erkannte Bausteine mit Schaltern und Erklärung.

1.0.5: Gesammelt wird in allen Schritten nur – gespeichert und
gestartet wird ausschließlich über :class:`einrichtung.Einrichtung`
bei „Fertig" (Befund A1–A3: vorher lief die Sicherung schon nach
Schritt 1 mit der Standardauswahl an).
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
from ..einrichtung import Einrichtung, bestand_zaehlen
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
        # 1.0.5: sammelt alle Angaben, führt erst bei „Fertig" aus
        self.einrichtung = Einrichtung(engine)
        # Laufnummer: Ergebnisse überholter Prüfungen/Suchen (Ordner
        # zwischenzeitlich geändert) werden verworfen
        self._lauf = 0
        self._suche_abbruch: threading.Event | None = None
        # Auswahl-Zwischenstand (wird erst am Ende gespeichert)
        self._excluded: set[str] = set(
            engine.config.get("excluded_toplevel", []))
        self._presets_on: set[str] = set(
            engine.config.get("presets_enabled", []))
        # 1.0.6: „Abbrechen" auf jeder Seite (Liste fürs Sperren,
        # solange „Fertig" läuft); merkt, ob bereits zurückgeholt
        # wurde – nur dann gibt es vor dem Beenden eine Rückfrage.
        self._abbruch_knoepfe: list[Gtk.Button] = []
        self._zurueckgeholt = False

        self.set_default_size(720, 560)
        self.set_modal(True)
        self.set_deletable(False)  # Einrichtung nicht wegklicken

        self.toast_overlay = Adw.ToastOverlay()
        self.nav = compat.NavigationView()
        self.toast_overlay.set_child(self.nav)
        self.set_content(self.toast_overlay)

        # Escape wirkt wie „Abbrechen" (1.0.6).
        kuerzel = Gtk.ShortcutController()
        kuerzel.add_shortcut(Gtk.Shortcut(
            trigger=Gtk.ShortcutTrigger.parse_string("Escape"),
            action=Gtk.CallbackAction.new(self._escape),
        ))
        self.add_controller(kuerzel)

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
        fuss.set_margin_top(6)
        fuss.set_margin_bottom(16)
        fuss.set_margin_start(20)
        fuss.set_margin_end(20)
        # 1.0.6: „Abbrechen" sitzt auf jeder Seite unten links,
        # bewusst unauffällig (kein suggested-action).
        abbruch = Gtk.Button(label=_("Abbrechen"))
        abbruch.add_css_class("pill")
        abbruch.connect("clicked", self._abbrechen)
        fuss.append(abbruch)
        self._abbruch_knoepfe.append(abbruch)
        mitte = Gtk.Box()
        mitte.set_hexpand(True)
        fuss.append(mitte)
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

    # ------------------------------------------------------- Abbrechen
    def _escape(self, *_args) -> bool:
        """Escape-Taste: wirkt wie der Knopf „Abbrechen" (1.0.6) –
        außer er ist gerade gesperrt („Fertig" läuft schon)."""
        if self._abbruch_knoepfe and self._abbruch_knoepfe[0].get_sensitive():
            self._abbrechen()
        return True

    def _abbrechen(self, *_args) -> None:
        """„Abbrechen" auf jeder Seite: ohne Rückfrage beenden –
        verloren gehen nur die Eingaben im Assistenten. Ausnahme: Es
        wurde schon zurückgeholt – dann liegt erklärungsbedürftig
        etwas auf dem Rechner, also erst fragen (1.0.6)."""
        if self._zurueckgeholt:
            self._abbruch_nach_zurueckholen_fragen()
            return
        self._beenden_ohne_einrichtung()

    def _abbruch_nach_zurueckholen_fragen(self) -> None:
        """Rückfrage nach abgeschlossenem „Zurückholen" (1.0.6)."""
        def antwort(antwort_id: str) -> None:
            if antwort_id == "beenden":
                self._beenden_ohne_einrichtung()

        compat.show_alert(
            self,
            _("Einrichtung abbrechen?"),
            _("Die zurückgeholten Dateien bleiben auf diesem Rechner. "
            "Eingerichtet wird nichts; beim nächsten Start fragt "
            "Crosswalk erneut."),
            [
                ("weiter", _("Weiter einrichten"), ""),
                ("beenden", _("Beenden"), "destructive"),
            ],
            antwort,
            default="weiter",
            cancel="weiter",
        )

    def _beenden_ohne_einrichtung(self) -> None:
        """Ende ohne Einrichtung: laufende Suche abbrechen (spätere
        Ergebnisse gehen über die Laufnummer ins Leere), Vormerkungen
        zurücknehmen – ohne zu speichern oder etwas zu starten –,
        Fenster zu, Crosswalk ganz beenden (wie „Beenden" in der
        Leiste). Beim nächsten Start kommt der Assistent wieder, das
        Ziel fehlt ja in der Konfiguration (1.0.6)."""
        self._lauf += 1
        if self._suche_abbruch is not None:
            self._suche_abbruch.set()
            self._suche_abbruch = None
        self.einrichtung.abbrechen()
        self.close()
        self.app_.quit()

    def _abbruch_sperren(self) -> None:
        """Sperrt „Abbrechen", solange der Abschluss läuft (1.0.6):
        Zwischen Systemgrenze-Prüfung und `abschliessen()` darf kein
        Abbruch mehr dazwischenfahren."""
        for knopf in self._abbruch_knoepfe:
            knopf.set_sensitive(False)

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
        self.ziel = TargetSection(self.engine, self, kompakt=True)
        for gruppe in self.ziel.groups:
            inhalt.append(gruppe)
        # Statuszeile mit Spinner (1.0.5/A1): Prüfung und Suche sagen
        # sichtbar, was gerade läuft – kein Eindruck von Stillstand.
        status = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        status.set_margin_top(4)
        self._status_spinner = Gtk.Spinner()
        self._status_label = Gtk.Label(label="", xalign=0.0)
        self._status_label.add_css_class("dim-label")
        status.append(self._status_spinner)
        status.append(self._status_label)
        status.set_visible(False)
        self._status_box = status
        inhalt.append(status)
        self.ziel.edit_target.connect("changed", self._ziel_geaendert)
        knopf.connect("clicked", self._weiter1_geklickt)

    # -------------------------------------------------- Statuszeile
    def _status_anzeigen(self, text: str) -> None:
        self._status_label.set_label(text)
        self._status_box.set_visible(True)
        self._status_spinner.start()

    def _status_setzen(self, lauf: int, text: str) -> bool:
        if lauf != self._lauf:
            return False  # Meldung eines überholten Laufs
        self._status_label.set_label(text)
        return False

    def _status_verbergen(self) -> None:
        self._status_spinner.stop()
        self._status_box.set_visible(False)

    def _weiter1_geklickt(self, _btn) -> None:
        """„Weiter" auf Seite 1: Verbindung prüfen (ohne zu speichern,
        1.0.5), dann nach einer vorhandenen Sicherung suchen – erst
        danach blättern. Bei Problemen bleibt der Assistent stehen und
        erklärt in Klartext, was nicht passt (Ergebniszeile)."""
        self.knopf_weiter1.set_sensitive(False)
        self.knopf_weiter1.set_label(_("Prüfe …"))
        self._bestand_karte_entfernen()
        self._status_anzeigen(_("Prüfe Verbindung …"))
        self._lauf += 1
        lauf = self._lauf

        def fertig(ok: bool, ziel: str, mount: str) -> None:
            if lauf != self._lauf:
                return  # überholte Prüfung – Ordner wurde geändert
            if not ok:
                # Klartext steht bereits in der Ergebniszeile der
                # TargetSection – Seite bleibt.
                self._status_verbergen()
                self.knopf_weiter1.set_sensitive(True)
                self.knopf_weiter1.set_label(_("Weiter"))
                return
            self.einrichtung.ziel_vormerken(ziel, mount)
            self._bestand_suchen(lauf, ziel)

        self.ziel.pruefen(fertig)

    def _ziel_geaendert(self, *_args) -> None:
        """Ordner im Eingabefeld geändert: laufende Suche abbrechen,
        Vormerkung und Karte verwerfen, „Weiter" wieder anbieten.
        Ergebnisse des überholten Laufs gehen über die Laufnummer ins
        Leere."""
        self._lauf += 1
        if self._suche_abbruch is not None:
            self._suche_abbruch.set()
            self._suche_abbruch = None
        self.einrichtung.ziel_verwerfen()
        self._bestand_karte_entfernen()
        self._status_verbergen()
        self.knopf_weiter1.set_sensitive(True)
        self.knopf_weiter1.set_label(_("Weiter"))

    # ------------------------------------------------ K1.2: Bestand?
    def _bestand_suchen(self, lauf: int, ziel: str) -> None:
        """Liegt im gewählten Sicherungsordner bereits eine Sicherung?
        Zählt im Hintergrund mit laufender Zahl in der Statuszeile
        (1.0.5/A1 – früher minutenlang ohne jede Rückmeldung)."""
        self._status_anzeigen(_("Suche vorhandene Sicherung …"))
        abbruch = threading.Event()
        self._suche_abbruch = abbruch

        def melden(n: int) -> None:
            text = ngettext(
                "Suche vorhandene Sicherung … ({anzahl} Datei)",
                "Suche vorhandene Sicherung … ({anzahl} Dateien)",
                n).format(anzahl=fmt_count(n))
            GLib.idle_add(self._status_setzen, lauf, text)

        def work() -> None:
            bestand = bestand_zaehlen(
                ziel, fortschritt=melden, abbruch=abbruch)
            GLib.idle_add(self._bestand_fertig, lauf, bestand)

        threading.Thread(target=work, daemon=True).start()

    def _bestand_fertig(self, lauf: int, bestand) -> bool:
        if lauf != self._lauf:
            return False  # überholte Suche – Ordner wurde geändert
        self._suche_abbruch = None
        self._status_verbergen()
        self.knopf_weiter1.set_label(_("Weiter"))
        if bestand.abgebrochen:
            self.knopf_weiter1.set_sensitive(True)
            return False
        if bestand.anzahl == 0:
            # Leerer Ordner – ganz normal weiter zu Schritt 2.
            self.knopf_weiter1.set_sensitive(True)
            self._weiter_zu(2)
            return False
        # Karte mit den drei Wegen – bis zur Entscheidung bleibt
        # „Weiter" aus.
        self._bestand_anzeigen(
            bestand.anzahl, bestand.groesse, bestand.neueste)
        return False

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
        # Die Entscheidung muss sichtbar werden: Fokus auf den ersten
        # Knopf und die Knopfreihe in den sichtbaren Ausschnitt holen –
        # GTK4 rollt bei rein programmatischem Fokus nicht von allein
        # nach (1.0.5/A1).
        zurueck.grab_focus()

        def _sichtbar_scrollen() -> bool:
            eltern = knoepfe.get_parent()
            while (eltern is not None
                   and not isinstance(eltern, Gtk.ScrolledWindow)):
                eltern = eltern.get_parent()
            if eltern is not None:
                einstellung = eltern.get_vadjustment()
                einstellung.set_value(
                    einstellung.get_upper() - einstellung.get_page_size())
            return False

        GLib.idle_add(_sichtbar_scrollen)
        return False

    def _bestand_karte_entfernen(self) -> None:
        if self._bestand_karte is not None:
            knoepfe = getattr(self._bestand_karte, "_crosswalk_knoepfe", None)
            if knoepfe is not None:
                self._step1_inhalt.remove(knoepfe)
            self._step1_inhalt.remove(self._bestand_karte)
            self._bestand_karte = None

    def _bestand_fortfuehren(self, _btn) -> None:
        """Bestehende Sicherung weiterführen (K1.2): vormerken – die
        Übernahme identischer Dateien in die Übertragungsliste wird
        erst mit „Fertig" wirksam, alles andere bleibt unangetastet."""
        self.einrichtung.fortfuehren_vormerken()
        self._bestand_karte_entfernen()
        self._weiter_zu(2)

    def _bestand_anderer_ordner(self, _btn) -> None:
        self.einrichtung.ziel_verwerfen()
        self._bestand_karte_entfernen()
        self.knopf_weiter1.set_sensitive(True)
        self.ziel.edit_target.grab_focus()

    def _bestand_zurueckholen(self, _btn) -> None:
        """Wiederherstellungs-Assistent (K2.4) über der Einrichtung.
        Vorher hält die Sicherung an und das Ziel steht im Speicher
        bereit (1.0.5/A3 – sonst legte die laufende Sicherung frische
        Programmdaten über die gesicherten)."""
        from .restore_wizard import RestoreWizard

        self.einrichtung.zurueckholen_vorbereiten()

        def fertig() -> None:
            # Nach dem Zurückholen sind Quelle und Sicherung identisch –
            # Übernahme vormerken und normal weiter. 1.0.6: merken, dass
            # Dateien auf diesem Rechner liegen – „Abbrechen" fragt dann
            # vor dem Beenden einmal nach.
            self._zurueckgeholt = True
            self.einrichtung.fortfuehren_vormerken()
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
        self._abbruch_sperren()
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
        # 1.0.5: Erst hier wird gespeichert und die Sicherung gestartet
        # – alles in einem Zug über die Einrichtung.
        self.knopf_fertig.set_sensitive(False)
        self.knopf_fertig.set_label(_("Richte Sicherung ein …"))
        self._abbruch_sperren()
        self.einrichtung.abschliessen(
            sorted(self._excluded), sorted(self._presets_on))
        self.close()
        if self._on_finished is not None:
            self._on_finished()
