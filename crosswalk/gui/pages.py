# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Die fünf Seiten des Crosswalk-Fensters (GTK4 + libadwaita).

Seiten: Status · Was wird gesichert · Wiederherstellung · Einstellungen · Protokoll
"""
from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

log = logging.getLogger("crosswalk.gui")

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango

from ..i18n import SPRACH_NAMEN, SPRACHEN, _, N_, ngettext
from .. import APP_NAME, __version__, autostart
from ..anzeige import (
    datenbank_hinweis,
    dezimal,
    fortschritt_groessen,
    gesichert_werden_text,
    groesse as _groesse,
    ordner_oeffnen_fehler,
    ueberwachung_erklaerung,
    zahl,
)
from .. import presets as _presets
from ..baum import BaumModell, leer_schluessel
from ..config import (
    DEFAULT_EXCLUDES,
    DELETE_MODE_KEEP,
    DELETE_MODE_TRASH,
)
from ..engine import EngineState, SyncEngine
from ..selection import SelectionModel
from ..versioning import parse_stempel
from ..wiederherstellung import stand_art_text, vorauswahl_index
from . import compat
from .icons import (
    APP_ICON,
    COLOR_BUSY,
    COLOR_ERROR,
    COLOR_OFF,
    COLOR_OK,
    status_icon_path,
)


def fmt_count(n: int) -> str:
    """Tausendertrennzeichen der aktiven Sprache (0.3.2: delegiert an
    :func:`crosswalk.anzeige.zahl`)."""
    return zahl(n)


STATE_COLORS = {
    EngineState.IDLE: COLOR_OK,
    EngineState.SYNCING: COLOR_BUSY,
    EngineState.INDEXING: COLOR_BUSY,
    # 2.1.3 (Befund 2): „Prüfe Dateien" zeigt dieselbe Farbe wie
    # „Synchronisiere" – Crosswalk arbeitet.
    EngineState.CHECKING: COLOR_BUSY,
    EngineState.ERROR: COLOR_ERROR,
    EngineState.OFFLINE: COLOR_OFF,
    EngineState.PAUSED: COLOR_OFF,
    EngineState.STOPPED: COLOR_OFF,
    EngineState.NO_CONFIG: COLOR_OFF,
}

STATE_HINTS = {
    EngineState.IDLE: N_("Alle Dateien sind auf dem neuesten Stand."),
    EngineState.SYNCING: N_("Dateien werden gerade übertragen …"),
    EngineState.INDEXING: N_("Dateien werden erfasst …"),
    EngineState.CHECKING: N_(
        "Crosswalk vergleicht deine Dateien mit der Sicherung. "
        "Neue Änderungen werden trotzdem sofort gesichert."
    ),
    EngineState.ERROR: N_("Es gab ein Problem – bitte Protokoll ansehen."),
    EngineState.OFFLINE: N_(
        "Das Netzlaufwerk ist nicht erreichbar. Änderungen werden "
        "gesammelt und automatisch nachgeholt, sobald es wieder da ist."
    ),
    EngineState.PAUSED: N_("Die Sicherung ist pausiert."),
    EngineState.STOPPED: N_("Die Sicherung läuft nicht."),
    EngineState.NO_CONFIG: N_(
        "Bitte zuerst unter „Einstellungen“ den Sicherungsordner eintragen."
    ),
}


# ---------------------------------------------------------------------------
# Gemeinsame Helfer
# ---------------------------------------------------------------------------
def human_size(size: int) -> str:
    """Größenangabe für Menschen (2.1.2, Befund 5): dezimal (/1000),
    1_234_567 → „1,2 MB“. 0.3.2: delegiert an
    :func:`crosswalk.anzeige.groesse` – Dezimalzeichen und Byte-Formen
    folgen jetzt der aktiven Sprache, KB/MB/GB bleiben überall gleich."""
    return _groesse(size)


def _vorgang_anzeige(vorgang: str) -> str:
    """0.3.0 (A4): Der aktuelle Vorgang kommt aus der Engine auf Deutsch
    (so steht er auch im Protokoll). Für die Anzeige werden die festen
    Vorspann-Wörter übersetzt; der Dateiname dahinter bleibt unangetastet."""
    for praefix, muster in (
        ("Übertrage: ", _("Übertrage: {name}")),
        ("Verschiebe in den Papierkorb: ",
         _("Verschiebe in den Papierkorb: {name}")),
        ("Prüfe Ordner: ", _("Prüfe Ordner: {name}")),
    ):
        if vorgang.startswith(praefix):
            return muster.format(name=vorgang[len(praefix):])
    return vorgang


def open_path_async(window, path: Path, on_done=None,
                    fail_hint: str | None = None) -> None:
    """Öffnet einen Pfad im Dateimanager (Hintergrund-Thread!).

    Die Öffner (xdg-open/gio) können bei einem hängenden Netzlaufwerk
    blockieren – deshalb nie direkt aus dem GUI-Thread. ``on_done(ok)``
    wird anschließend wieder im GUI-Thread gerufen.

    0.3.1 (P2): ``fail_hint=None`` – der Standard-Hinweis wird erst
    beim Anzeigen ausgewertet (aktive Sprache), nicht beim Verpacken.
    """
    window.show_toast(_("Öffne im Dateimanager …"))

    def work() -> None:
        ok = SyncEngine.reveal_in_file_manager(path)

        def finish() -> bool:
            if not ok:
                window.show_toast(
                    fail_hint if fail_hint is not None
                    else ordner_oeffnen_fehler())
            if on_done is not None:
                on_done(ok)
            return False

        GLib.idle_add(finish)

    threading.Thread(target=work, name="crosswalk-open-path", daemon=True).start()


def find_doc(filename: str) -> Path | None:
    """Sucht README.md/CHANGELOG.md – im Installations-, Quell- und
    Paketordner (/usr/share/crosswalk, Debian-Paket ab 1.0.4)."""
    from ..config import DATA_DIR

    candidates = [
        DATA_DIR / filename,
        Path(__file__).resolve().parents[2] / filename,
        Path("/usr/share/crosswalk") / filename,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def find_mountpoint(path: str) -> str:
    """Ermittelt den tatsächlichen Einhängepunkt eines Pfades."""
    try:
        current = Path(path).resolve(strict=False)
    except OSError:
        current = Path(path)
    for candidate in (current, *current.parents):
        try:
            if os.path.ismount(candidate):
                return str(candidate)
        except OSError:
            return ""
    return ""


def check_paths(values: dict) -> list[str]:
    """Prüft Quelle/Ziel/Mount gründlich. BLOCKIERT ggf. (Netzlaufwerk!)

    Darf niemals im GUI-Thread laufen – Aufruf nur aus einem
    Hintergrund-Thread (siehe TargetSection).
    """
    problems: list[str] = []
    src = Path(values["source"]) if values["source"] else None
    dst = Path(values["target"]) if values["target"] else None
    if not src or not src.is_dir():
        problems.append(_("Der zu sichernde Ordner ist nicht erreichbar."))
    if not dst or not dst.is_dir():
        problems.append(
            _("Der Sicherungsordner ist nicht erreichbar – ist das "
              "Netzlaufwerk verbunden?")
        )
    else:
        try:
            probe = dst / ".crosswalk_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except OSError as exc:
            problems.append(
                _("Der Sicherungsordner ist nicht beschreibbar: {fehler}")
                .format(fehler=exc))
    mount = values.get("expected_mount", "")
    if mount:
        if not Path(mount).exists():
            problems.append(
                _("Der eingetragene Prüfpunkt existiert nicht: {punkt}")
                .format(punkt=mount))
        elif not os.path.ismount(mount):
            detected = find_mountpoint(values["target"]) if dst else ""
            hint = (
                _("\nDer richtige Prüfpunkt wäre: {punkt}\n"
                  "Diesen unter „Erweitert“ eintragen (oder Knopf "
                  "„Automatisch“ nutzen).").format(punkt=detected)
                if detected
                else _("\nEntweder das Netzlaufwerk verbinden – oder den "
                       "Prüfpunkt unter „Erweitert“ prüfen.")
            )
            problems.append(
                _("Das Netzlaufwerk ist am Prüfpunkt nicht verbunden: "
                  "{punkt}").format(punkt=mount) + hint
            )
    if src and dst and str(dst).startswith(str(src) + os.sep):
        problems.append(
            _("Der Sicherungsordner darf nicht innerhalb des zu "
              "sichernden Ordners liegen.")
        )
    return problems


def _choose_folder(window, title: str, callback) -> None:
    """Ordner-Auswahldialog.

    Gtk.FileDialog gibt es erst ab GTK 4.10 (ZorinOS 18 hat 4.12 – wir
    bleiben aber ab 4.8 kompatibel) und Gtk.FileChooserNative meldet in
    GTK4 keinen Antwort-Kanal. Daher bewusst klassisch: Gtk.Dialog +
    Gtk.FileChooserWidget + eigene Knöpfe – volles Adwaita-Aussehen,
    eindeutiges Annehmen/Abbrechen.
    """
    dialog = Gtk.Dialog(title=title, transient_for=window, modal=True,
                        default_width=760, default_height=520)
    chooser = Gtk.FileChooserWidget(
        action=Gtk.FileChooserAction.SELECT_FOLDER, vexpand=True)
    dialog.get_content_area().append(chooser)
    cancel = dialog.add_button(_("Abbrechen"), Gtk.ResponseType.CANCEL)
    accept = dialog.add_button(_("Wählen"), Gtk.ResponseType.ACCEPT)
    accept.add_css_class("suggested-action")

    def on_accept(_btn) -> None:
        file = chooser.get_file()
        if file is not None:
            path = file.get_path()
            if path:
                callback(path)
        dialog.destroy()

    accept.connect("clicked", on_accept)
    cancel.connect("clicked", lambda _b: dialog.destroy())
    dialog.connect("close", lambda _d: dialog.destroy())
    dialog.present()


def _headline(text: str) -> Gtk.Label:
    label = Gtk.Label(label=text, xalign=0.0)
    label.add_css_class("title-3")
    return label


def _sub(text: str) -> Gtk.Label:
    label = Gtk.Label(label=text, xalign=0.0, wrap=True)
    label.add_css_class("dim-label")
    label.add_css_class("caption")
    return label


def _card() -> tuple[Gtk.Box, Gtk.Box]:
    """Ein einfacher „Karten"-Rahmen im Adwaita-Stil."""
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    outer.add_css_class("card")
    outer.set_margin_top(12)
    outer.set_margin_bottom(12)
    outer.set_margin_start(12)
    outer.set_margin_end(12)
    inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    inner.set_margin_top(14)
    inner.set_margin_bottom(14)
    inner.set_margin_start(16)
    inner.set_margin_end(16)
    outer.append(inner)
    return outer, inner


def _scrolled_page() -> tuple[Gtk.ScrolledWindow, Gtk.Box]:
    """Scrollbereich mit breitenbegrenztem Inhalt (Adw.Clamp)."""
    scroller = Gtk.ScrolledWindow(vexpand=True)
    scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    clamp = Adw.Clamp(maximum_size=720, tightening_threshold=560)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    box.set_margin_top(16)
    box.set_margin_bottom(16)
    box.set_margin_start(16)
    box.set_margin_end(16)
    clamp.set_child(box)
    scroller.set_child(clamp)
    return scroller, box


# ---------------------------------------------------------------------------
# Seite 1: Status
# ---------------------------------------------------------------------------
class StatusPage:
    """Statusübersicht: Zustand, Fortschritt, Statistik, Aktionen."""

    def __init__(self, engine: SyncEngine, window):
        self.engine = engine
        self.window_ = window
        self.widget, root = _scrolled_page()

        # --- Statuskarte ------------------------------------------------
        card, lay = _card()
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.dot = Gtk.Image()
        self.dot.set_pixel_size(28)
        top.append(self.dot)
        self.status_big = Gtk.Label(label=_("Starte …"), xalign=0.0)
        self.status_big.add_css_class("title-1")
        top.append(self.status_big)
        lay.append(top)
        self.status_hint = _sub("")
        lay.append(self.status_hint)
        self.progress = Gtk.ProgressBar(show_text=True)
        self.progress.set_visible(False)
        lay.append(self.progress)
        # „Gesichert werden: 9 Ordner und 4 Programmdaten-Bausteine."
        self.selection_line = _sub("")
        self.selection_line.set_visible(False)
        lay.append(self.selection_line)
        # 2.1.3 (Befund 0c): „Mehr erfahren" bei eingeschränkter
        # Echtzeit-Überwachung – nur dann sichtbar.
        watch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.btn_watch_more = Gtk.Button(label=_("Mehr erfahren …"))
        self.btn_watch_more.add_css_class("flat")
        self.btn_watch_more.connect("clicked", self._on_watch_more)
        watch_row.append(self.btn_watch_more)
        self.watch_more_row = watch_row
        self.watch_more_row.set_visible(False)
        lay.append(self.watch_more_row)
        # 0.2.13 (C10): Die drei Knöpfe stehen in der Statuskarte oben
        # statt in einer eigenen Karte am Seitenende – sie sind ohne
        # Scrollen sichtbar, sobald das Fenster seine Standardhöhe
        # (680 px) hat. Sie stehen UNTER dem Titel statt daneben, damit
        # sie auch bei der schmalsten Fensterbreite vollständig passen.
        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        btn_row.set_margin_top(10)
        self.btn_sync = Gtk.Button(label=_("Jetzt sichern"))
        self.btn_sync.add_css_class("suggested-action")
        self.btn_sync.connect("clicked", self._on_sync_now)
        self.btn_pause = Gtk.Button(label=_("Pausieren"))
        self.btn_pause.connect("clicked", self._on_toggle_pause)
        self.btn_open_target = Gtk.Button(label=_("Sicherungsordner öffnen"))
        self.btn_open_target.connect("clicked", self._on_open_target)
        btn_row.append(self.btn_sync)
        btn_row.append(self.btn_pause)
        btn_row.append(self.btn_open_target)
        lay.append(btn_row)
        root.append(card)

        # --- Hinweis „Großer neuer Ordner" (Abschnitt 5) -----------------
        self.notice_card, notice_lay = _card()
        notice_title = Gtk.Label(
            label=_("Neuer Ordner wird mitgesichert"), xalign=0.0)
        notice_title.add_css_class("title-3")
        notice_lay.append(notice_title)
        self.notice_text = _sub("")
        notice_lay.append(self.notice_text)
        notice_btns = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        btn_ok = Gtk.Button(label=_("In Ordnung"))
        btn_ok.add_css_class("suggested-action")
        btn_ok.connect("clicked", self._on_notice_ok)
        btn_skip = Gtk.Button(label=_("Nicht sichern"))
        btn_skip.connect("clicked", self._on_notice_skip)
        notice_btns.append(btn_ok)
        notice_btns.append(btn_skip)
        notice_lay.append(notice_btns)
        self.notice_card.set_visible(False)
        root.append(self.notice_card)

        # --- Hinweis „Problemdateien" (0.2.9, 2.5) ------------------------
        # Dateien, die dauerhaft nicht gesichert werden konnten (z. B.
        # ohne Leseberechtigung): Meldung + Liste mit Grund in Klartext
        # + „Erneut versuchen" je Zeile und für alle. Die Karte ist so
        # gebaut, dass sie später auch andere Hinweise (B1) aufnehmen
        # kann – sie zeigt einfach die Liste aus dem Snapshot.
        self.problem_card, problem_lay = _card()
        self.problem_title = Gtk.Label(label="", xalign=0.0)
        self.problem_title.add_css_class("title-3")
        problem_lay.append(self.problem_title)
        self.problem_sub = _sub(_("Alles andere ist gesichert."))
        problem_lay.append(self.problem_sub)
        self.problem_liste = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=6)
        problem_lay.append(self.problem_liste)
        problem_btns = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.btn_retry_alle = Gtk.Button(label=_("Alle erneut versuchen"))
        self.btn_retry_alle.connect("clicked", self._on_retry_alle)
        problem_btns.append(self.btn_retry_alle)
        problem_lay.append(problem_btns)
        self.problem_card.set_visible(False)
        self._problem_signatur: tuple | None = None
        root.append(self.problem_card)

        # --- Statistikkarte ----------------------------------------------
        stats_card, stats_lay = _card()
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.set_homogeneous(True)
        self.stat_pending = self._make_stat(row, "0", _("ausstehende Übertragungen"))
        self.stat_total = self._make_stat(row, "0", _("übertragene Dateien gesamt"))
        self.stat_last = self._make_stat(row, "–", _("letzte Übertragung"))
        stats_lay.append(row)
        root.append(stats_card)

        # --- „Gerade eben" (M4) -------------------------------------------
        self.activity_card, activity_lay = _card()
        activity_title = Gtk.Label(label=_("Gerade eben"), xalign=0.0)
        activity_title.add_css_class("title-3")
        activity_lay.append(activity_title)
        # 0.2.11 (C6): Der Bereich hat in JEDEM Zustand dieselbe Höhe.
        # Alle Zeilen bleiben immer im Layout (eine leere Zeile belegt
        # ihre Höhe, zeigt aber weder Rahmen noch Text), statt ein- und
        # ausgeblendet zu werden. Die erste Zeile ist immer einzeilig:
        # links der laufende Vorgang bzw. die Ruhezeile (langer Weg wird
        # in der Mitte gekürzt), rechts das Tempo in einem eigenen
        # Label, das nie gekürzt oder umgebrochen wird.
        current_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                              spacing=12)
        self.activity_current = Gtk.Label(label="", xalign=0.0)
        self.activity_current.add_css_class("dim-label")
        self.activity_current.add_css_class("caption")
        self.activity_current.set_hexpand(True)
        self.activity_current.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.activity_tempo = Gtk.Label(label="", xalign=1.0)
        self.activity_tempo.add_css_class("dim-label")
        self.activity_tempo.add_css_class("caption")
        current_box.append(self.activity_current)
        current_box.append(self.activity_tempo)
        activity_lay.append(current_box)
        # Fünf fest vorgebaute Zeilen (neueste oben; 0.2.13/C10: fünf
        # statt acht, damit die Seite bei Standardhöhe vollständig ins
        # Fenster passt). Mittig gekürzt, damit lange Dateinamen
        # Anfang UND Endung zeigen.
        self.activity_rows: list[Gtk.Label] = []
        for _nr in range(5):
            row_label = Gtk.Label(label="", xalign=0.0)
            row_label.add_css_class("dim-label")
            row_label.add_css_class("caption")
            row_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            row_label.set_max_width_chars(72)
            activity_lay.append(row_label)
            self.activity_rows.append(row_label)
        # 0.2.2 (Befund 7c): gedrosselte Programmdaten erscheinen nicht
        # als Einzelereignisse, sondern höchstens als diese eine Zeile.
        self.activity_preset_line = Gtk.Label(label="", xalign=0.0)
        self.activity_preset_line.add_css_class("dim-label")
        self.activity_preset_line.add_css_class("caption")
        activity_lay.append(self.activity_preset_line)
        root.append(self.activity_card)

        # Die Knopfleiste steht seit 0.2.13 (C10) in der Statuskarte
        # oben – eine eigene Karte am Seitenende gibt es nicht mehr.

    @staticmethod
    def _make_stat(row: Gtk.Box, value: str, label_text: str) -> Gtk.Label:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        value_label = Gtk.Label(label=value, xalign=0.0)
        value_label.add_css_class("title-2")
        value_label.add_css_class("numeric")
        text = _sub(label_text)
        box.append(value_label)
        box.append(text)
        row.append(box)
        return value_label

    # ------------------------------------------------------------ Aktionen
    def _on_notice_ok(self, _btn) -> None:
        self.engine.accept_new_folder()
        self.window_.show_toast(_("Alles klar – der Ordner bleibt dabei."))

    def _on_notice_skip(self, _btn) -> None:
        name = (self.engine.snapshot().get("new_folder_notice") or {}).get(
            "name", "")
        self.engine.exclude_new_folder()
        self.window_.show_toast(
            _("„{name}“ wird nicht gesichert. Was bisher gesichert "
              "wurde, bleibt auf dem Netzlaufwerk erhalten.")
            .format(name=name)
        )

    def _on_sync_now(self, _btn) -> None:
        cfg = self.engine.config
        if not (cfg.get("source") and cfg.get("target")):
            self.window_.show_tab("einstellungen")
            self.window_.show_toast(
                _("Bitte zuerst den Sicherungsordner eintragen und speichern."))
            return
        # 2.1.3 (Befund 4): ehrliche Rückmeldung – läuft schon ein
        # Abgleich, wird nicht „Starte jetzt" vorgetäuscht.
        if self.engine.sync_now():
            self.window_.show_toast(
                _("Starte jetzt – ausstehende Übertragungen gehen sofort "
                "raus, danach folgt der Abgleich.")
            )
        else:
            self.window_.show_toast(
                _("Crosswalk prüft gerade deine Dateien – neue Änderungen "
                "werden trotzdem sofort gesichert.")
            )

    def _on_toggle_pause(self, _btn) -> None:
        self.engine.set_paused(not self.engine.paused)

    # ------------------------------------------------ Problemdateien (0.2.9)
    def _on_retry_einzeln(self, _btn, rel: str) -> None:
        self.engine.retry_problemdatei(rel)
        self.window_.show_toast(
            _("„{rel}“ wird gleich erneut versucht.").format(rel=rel))

    def _on_retry_alle(self, _btn) -> None:
        self.engine.retry_alle_problemdateien()
        self.window_.show_toast(
            _("Alle gemeldeten Dateien werden erneut versucht."))

    def _update_probleme(self, snap: dict) -> None:
        """Befüllt die Hinweis-Karte für Problemdateien (0.2.9, 2.5)."""
        probleme = snap.get("problemdateien") or []
        if not probleme:
            self.problem_card.set_visible(False)
            self._problem_signatur = None
            return
        n = len(probleme)
        self.problem_title.set_label(
            ngettext("{anzahl} Datei konnte nicht gesichert werden",
                     "{anzahl} Dateien konnten nicht gesichert werden",
                     n).format(anzahl=n)
        )
        # Liste nur neu aufbauen, wenn sie sich geändert hat (die
        # Status-Meldungen kommen bis zu zweimal pro Sekunde).
        signatur = tuple(
            (p["rel_path"], p["grund"], p["letzter_versuch"]) for p in probleme
        )
        if signatur != self._problem_signatur:
            self._problem_signatur = signatur
            kind = self.problem_liste.get_first_child()
            while kind is not None:
                naechstes = kind.get_next_sibling()
                self.problem_liste.remove(kind)
                kind = naechstes
            for p in probleme[:6]:
                zeile = Gtk.Box(
                    orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                versuch = ""
                if p.get("letzter_versuch"):
                    # Übersetzer: strftime-Format (nur Uhrzeit).
                    versuch = datetime.fromtimestamp(
                        p["letzter_versuch"]).strftime(
                        _(" · letzter Versuch %H:%M"))
                text = Gtk.Label(
                    label=f"{p['rel_path']} – {_(p['grund'])}{versuch}",
                    xalign=0.0,
                )
                text.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
                text.set_max_width_chars(60)
                text.set_hexpand(True)
                zeile.append(text)
                btn = Gtk.Button(label=_("Erneut versuchen"))
                btn.add_css_class("flat")
                btn.connect(
                    "clicked", self._on_retry_einzeln, p["rel_path"])
                zeile.append(btn)
                self.problem_liste.append(zeile)
            if n > 6:
                rest = _sub(
                    _("… und {anzahl} weitere.").format(anzahl=n - 6))
                self.problem_liste.append(rest)
        self.problem_card.set_visible(True)

    def _on_watch_more(self, _btn) -> None:
        """Erklärt die eingeschränkte Überwachung in Klartext und bietet
        die einmalige Anhebung der Systemeinstellung an (Befund 0c/0d)."""
        snap = self.engine.snapshot()
        zustand = snap.get("watch_status", "ok")
        # 0.3.1 (P2): der ganze Erklärtext ist je Fassung ein
        # Katalogeintrag – keine zusammengesetzten Bruchstücke.
        body = ueberwachung_erklaerung(zustand)

        def antwort(antwort_id: str) -> None:
            if antwort_id == compat.RESPONSE_APPLY:
                self._limit_anheben()

        compat.show_alert(
            self.window_,
            _("Warum ist die Überwachung eingeschränkt?"),
            body,
            [
                (compat.RESPONSE_CANCEL, _("Später"), ""),
                (compat.RESPONSE_APPLY, _("Systemeinstellung jetzt erhöhen …"),
                 "suggested"),
            ],
            antwort,
            default=compat.RESPONSE_APPLY,
        )

    def _limit_anheben(self) -> None:
        """Hebt die Systemgrenze per Passwort-Dialog an (0d)."""
        from .. import syslimits

        auswahl = getattr(self.engine, "_selection", None)
        ordner = (
            syslimits.ordner_in_auswahl_zaehlen(auswahl)
            if auswahl is not None
            else 1000
        )
        watches, instanzen = syslimits.vorschlag(ordner)

        def work() -> None:
            ok, meldung = syslimits.erhoehen(watches, instanzen)

            def fertig() -> bool:
                if ok:
                    self.window_.show_toast(
                        _("Einstellung erhöht – die Überwachung wird "
                        "jetzt neu aufgebaut.")
                    )
                    self.engine.restart_ueberwachung()
                elif meldung:
                    self.window_.show_toast(
                        _("Nicht erhöht: {meldung}. Crosswalk prüft "
                          "betroffene Ordner weiterhin alle 5 Minuten.")
                        .format(meldung=meldung)
                    )
                return False

            GLib.idle_add(fertig)

        threading.Thread(target=work, daemon=True).start()

    def _on_open_target(self, _btn) -> None:
        target = (self.engine.config.get("target") or "").strip()
        if not target:
            self.window_.show_toast(_("Es ist noch kein Sicherungsordner eingetragen."))
            return
        self.btn_open_target.set_sensitive(False)

        def finish(ok: bool) -> None:
            self.btn_open_target.set_sensitive(True)
            if not ok:
                self.window_.show_toast(
                    _("Der Sicherungsordner lässt sich nicht öffnen – "
                    "ist das Netzlaufwerk verbunden?")
                )

        open_path_async(self.window_, Path(target), on_done=finish)

    # ------------------------------------------------------------ Update
    def update_status(self, snap: dict) -> None:
        state: EngineState = snap["state"]
        # 2.1.3 (Befund 0c): Ist die Echtzeit-Überwachung ganz oder
        # teilweise aus, darf der Status NIE nur „Alles aktuell" heißen.
        watch = snap.get("watch_status", "ok")
        eingeschraenkt = state == EngineState.IDLE and watch != "ok"
        # 0.2.9 (2.5): Problemdateien ohne globalen Fehler lösen den
        # Hinweis-Zustand aus – sichtbar unterschieden von „Fehler"
        # (rot) und „Alles gesichert" (grün) durch Gelb.
        probleme = snap.get("problemdateien") or []
        hinweis = bool(probleme) and state != EngineState.ERROR
        color = STATE_COLORS.get(state, COLOR_OFF)
        if eingeschraenkt or hinweis:
            color = COLOR_BUSY  # gelb – weder grün noch rot
        self.dot.set_from_file(str(status_icon_path(color)))
        if hinweis:
            n = len(probleme)
            self.status_big.set_label(
                ngettext("{anzahl} Datei konnte nicht gesichert werden",
                         "{anzahl} Dateien konnten nicht gesichert werden",
                         n).format(anzahl=n)
            )
        elif eingeschraenkt:
            if watch == "ausgefallen":
                self.status_big.set_label(
                    _("Alles gesichert – Echtzeit-Überwachung ausgefallen"))
            else:
                self.status_big.set_label(
                    _("Alles gesichert – Echtzeit-Überwachung eingeschränkt"))
        else:
            self.status_big.set_label(_(state.value))
        hint = STATE_HINTS.get(state, "")
        # „“ muss unübersetzt bleiben: _("") liefert sonst den
        # Katalog-Vorspann statt einer Leerzeile.
        if hint:
            hint = _(hint)
        if eingeschraenkt:
            if watch == "ausgefallen":
                hint = _("Neue Änderungen werden nur alle 5 Minuten geprüft.")
            else:
                hint = _("Einige Ordner werden nur alle 5 Minuten geprüft.")
        if hinweis:
            hinweis_hint = _("Alles andere ist gesichert.")
            hint = f"{hinweis_hint} {hint}" if eingeschraenkt else hinweis_hint
        self.watch_more_row.set_visible(eingeschraenkt)
        # 0.2.8 (2d/2f): Der Fortschritt eines Abgleichs kommt
        # ausschließlich aus snapshot()["fortschritt"] – EINE Formel
        # für den ganzen Lauf, der Balken folgt den Bytes.
        fortschritt = snap.get("fortschritt")
        phase = (fortschritt or {}).get("phase", "")
        if phase == "zaehlen":
            # 2a: Vor dem Abgleich läuft die Auswahl einmal lokal
            # durch und zählt – groß/mittig wie die Wiederherstellung.
            self.status_big.set_label(_("Sicherung wird vorbereitet …"))
            self.status_hint.set_label(
                ngettext("{anzahl} Datei gezählt",
                         "{anzahl} Dateien gezählt",
                         fortschritt["dateien_erledigt"])
                .format(anzahl=fmt_count(fortschritt["dateien_erledigt"]))
            )
            self.progress.set_visible(True)
            self.progress.set_show_text(False)
            self.progress.pulse()  # Gesamtstand ist noch offen
        elif phase == "abgleich":
            bytes_gesamt = fortschritt["bytes_gesamt"]
            bytes_erledigt = fortschritt["bytes_erledigt"]
            dateien_gesamt = fortschritt["dateien_gesamt"]
            dateien_erledigt = fortschritt["dateien_erledigt"]
            anteil = (bytes_erledigt / bytes_gesamt) if bytes_gesamt else 1.0
            mb_pro_s = (snap.get("throughput") or {}).get("mb_per_s", 0.0)
            self.status_hint.set_label(
                _("Erster Abgleich läuft …")
                if state == EngineState.INDEXING
                else hint
            )
            self.progress.set_visible(True)
            self.progress.set_show_text(True)
            self.progress.set_fraction(anteil)
            tempo = f"{dezimal(mb_pro_s)} MB/s"
            self.progress.set_text(
                _("{fortschritt} · {erledigt} von {gesamt} Dateien · "
                  "{tempo}").format(
                    fortschritt=fortschritt_groessen(
                        bytes_erledigt, bytes_gesamt),
                    erledigt=fmt_count(dateien_erledigt),
                    gesamt=fmt_count(dateien_gesamt),
                    tempo=tempo)
            )
        else:
            # Kein laufender Abgleich – und bei „fertig" (2c): kein
            # Balken, die Anzeige folgt dem Zustand. Einzelne
            # Echtzeit-Übertragungen erscheinen unter „Gerade eben"
            # mit ihrer echten Rate (2e).
            self.progress.set_visible(False)
            if state == EngineState.ERROR and snap.get("last_error"):
                # Der Fehlertext selbst stammt aus der Engine und bleibt
                # deutsch (wie das Protokoll) – nur der Vorspann ist
                # Oberflächentext.
                hint += "\n" + _("Details: {fehler}").format(
                    fehler=snap["last_error"])
            self.status_hint.set_label(hint)
        self.stat_pending.set_label(fmt_count(snap["pending"]))
        self.stat_total.set_label(fmt_count(snap["synced_total"]))
        last = snap.get("last_sync") or "–"
        if last != "–":
            try:
                last = datetime.fromisoformat(last).strftime(
                    _("%d.%m.%Y %H:%M"))
            except ValueError:
                pass
        self.stat_last.set_label(last)
        self.btn_pause.set_label(_("Fortsetzen") if snap["paused"] else _("Pausieren"))
        self.btn_sync.set_sensitive(not snap["paused"])
        self.btn_open_target.set_sensitive(bool(self.engine.config.get("target")))

        # Zusammenfassung der Auswahl („Gesichert werden: …")
        if snap.get("selection_mode") == "home_smart":
            ordner, bausteine = snap.get("selection_summary", (0, 0))
            # 0.3.1 (P3): beide Zahlen mit eigener Einzahl/Mehrzahl.
            self.selection_line.set_label(
                gesichert_werden_text(ordner, bausteine))
            self.selection_line.set_visible(True)
        else:
            self.selection_line.set_visible(False)

        # Hinweis „Großer neuer Ordner"
        notice = snap.get("new_folder_notice")
        if notice:
            self.notice_text.set_label(
                _("Der Ordner „{name}“ ist neu und {groesse} groß. Er "
                  "wird ab jetzt automatisch mitgesichert.").format(
                    name=notice["name"], groesse=human_size(notice["size"]))
            )
            self.notice_card.set_visible(True)
        else:
            self.notice_card.set_visible(False)

        self._update_activity(snap)
        self._update_probleme(snap)

    # --------------------------------------------------- „Gerade eben" (M4)
    def _update_activity(self, snap: dict) -> None:
        """Füllt den Bereich „Gerade eben" aus dem Snapshot.

        Die Aktualisierung ist durch die Engine-Dämpfung ohnehin auf
        höchstens zwei pro Sekunde begrenzt – hier wird nur gelesen.

        0.2.11 (C6): Die Höhe des Bereichs ist in jedem Zustand
        gleich – nicht benötigte Zeilen werden geleert statt
        ausgeblendet, und die erste Zeile bleibt einzeilig (Vorgang
        links mit mittiger Kürzung, Tempo als eigenes Label rechts).
        """
        vorgang = snap.get("current_operation") or ""
        durchsatz = snap.get("throughput") or {}
        aktionen = snap.get("recent_actions") or []
        if vorgang:
            tempo = _("{dateien} Dateien/Minute · {rate} MB/s").format(
                dateien=durchsatz.get("files_per_min", 0),
                rate=dezimal(durchsatz.get("mb_per_s", 0.0)),
            )
            self.activity_current.set_label(_vorgang_anzeige(vorgang))
            self.activity_tempo.set_label(tempo)
        else:
            self.activity_tempo.set_label("")
            if snap.get("state") == EngineState.IDLE:
                # Befund 0c: auch die Aktivitätszeile darf bei
                # eingeschränkter Überwachung nicht „Alles aktuell"
                # sagen.
                eingeschraenkt = snap.get("watch_status", "ok") != "ok"
                zuletzt = next(
                    (e for e in aktionen if e[1] == "gesichert"), None
                )
                if eingeschraenkt:
                    self.activity_current.set_label(
                        _("Alles gesichert – Überwachung eingeschränkt.")
                    )
                elif zuletzt:
                    self.activity_current.set_label(
                        _("Alles aktuell. Zuletzt gesichert: {datei} um "
                          "{zeit}").format(
                            datei=zuletzt[2], zeit=zuletzt[0][:5])
                    )
                else:
                    self.activity_current.set_label(_("Alles aktuell."))
            else:
                self.activity_current.set_label("")
        for index, row_label in enumerate(self.activity_rows):
            if index < len(aktionen):
                zeit, aktion, rel, groesse = aktionen[index]
                eintrag = f"{zeit} · {_(aktion)} · {rel}"
                if groesse:
                    eintrag += f" · {human_size(groesse)}"
                row_label.set_label(eintrag)
            else:
                # C6: Der Platz bleibt belegt – die Zeile wird geleert
                # statt ausgeblendet, damit der Bereich seine Höhe hält.
                row_label.set_label("")
        # 0.2.2 (Befund 7c): eine gemeinsame Zeile statt vieler
        # gedrosselter Einzelereignisse. C6: auch sie bleibt immer im
        # Layout und wird nur geleert.
        naechste = snap.get("preset_next_sync", "")
        self.activity_preset_line.set_label(
            _("Programmdaten: nächste Sicherung um {zeit}")
            .format(zeit=naechste)
            if naechste else ""
        )


# ---------------------------------------------------------------------------
# Sicherungsordner-Abschnitt (in „Einstellungen“ und im Assistenten genutzt)
# ---------------------------------------------------------------------------
class TargetSection:
    """Sicherungsordner auf dem Netzlaufwerk eintragen, prüfen, speichern.

    Bewusst laienverständlich: „Netzlaufwerk“ statt Mount. Die
    technische Prüfzeile (Mountpunkt) liegt unter „Erweitert“ – hier
    wird sie bei Bedarf automatisch ermittelt."""

    def __init__(self, engine: SyncEngine, window, on_saved=None,
                 kompakt: bool = False):
        """``kompakt=True`` (Assistent, 2.1.2/B5): keine eigenen Knöpfe
        – der Assistent prüft und speichert über seinen „Weiter“-Knopf
        via :meth:`pruefen_speichern`; die Ergebniszeile bleibt."""
        self.engine = engine
        self.window_ = window
        self._after_check = "test"
        self._on_saved = on_saved
        self._on_check_fertig = None
        self._on_pruef_fertig = None
        cfg = engine.config

        group = Adw.PreferencesGroup(
            title=_("Sicherungsordner"),
            description=(
                _("Dorthin sichert Crosswalk deine Dateien – der Ordner auf "
                "deinem Netzlaufwerk.")
            ),
        )
        self.group = group

        self.edit_target = Adw.EntryRow(title=_("Sicherungsordner"))
        #: Zuletzt aus der Konfiguration geladener Wert – daran erkennt
        #: refresh(), ob der Nutzer zwischenzeitlich selbst getippt hat.
        self._geladen = cfg.get("target") or ""
        self.edit_target.set_text(self._geladen)
        browse = Gtk.Button(label=_("Durchsuchen …"), valign=Gtk.Align.CENTER)
        browse.connect(
            "clicked",
            lambda _b: _choose_folder(
                self.window_, _("Sicherungsordner wählen"),
                lambda p: self.edit_target.set_text(p),
            ),
        )
        self.edit_target.add_suffix(browse)
        group.add(self.edit_target)

        # Sichtbarer Hinweis: Ziel unter /mnt oder /media, aber kein
        # Prüfpunkt eingetragen (wird automatisch ermittelt).
        self.mount_warning = Adw.ActionRow(
            title=_("Netzlaufwerk-Prüfung fehlt"),
            # 1.0.6: Im Assistenten (kompakt) gibt es weder „Speichern"
            # noch „Erweitert" – dort gilt „Fertig"; auf der
            # Einstellungen-Seite stimmt der bisherige Text.
            subtitle=(
                _("Der Sicherungsordner liegt auf einem eingehängten "
                "Laufwerk. Crosswalk prüft normalerweise, ob das "
                "Netzlaufwerk wirklich verbunden ist. Die nötige Angabe "
                "ermittelt Crosswalk bei „Fertig“ selbst; ändern lässt "
                "sie sich später in den Einstellungen unter "
                "„Erweitert“.")
                if kompakt else
                _("Der Sicherungsordner liegt auf einem eingehängten "
                "Laufwerk. Crosswalk prüft normalerweise, ob das "
                "Netzlaufwerk wirklich verbunden ist – dazu fehlt noch "
                "die Angabe unter „Erweitert“. Beim Speichern versucht "
                "Crosswalk, sie selbst zu ermitteln.")
            ),
        )
        self.mount_warning.set_subtitle_lines(5)
        warn_icon = Gtk.Image.new_from_icon_name("dialog-warning-symbolic")
        warn_icon.add_css_class("warning")
        self.mount_warning.add_prefix(warn_icon)
        self.mount_warning.set_visible(False)
        group.add(self.mount_warning)
        self.edit_target.connect("changed", self._update_mount_warning)
        self._update_mount_warning()

        actions = Adw.PreferencesGroup()
        if not kompakt:
            btn_row = Gtk.Box(
                orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            btn_row.set_margin_top(6)
            self.btn_test = Gtk.Button(label=_("Verbindung testen"))
            self.btn_test.connect(
                "clicked", lambda _b: self._start_check("test"))
            self.btn_save = Gtk.Button(label=_("Speichern"))
            self.btn_save.add_css_class("suggested-action")
            self.btn_save.connect(
                "clicked", lambda _b: self._start_check("save"))
            btn_row.append(self.btn_test)
            btn_row.append(self.btn_save)
            actions.add(btn_row)
        else:
            self.btn_test = None
            self.btn_save = None
        self.test_result = Gtk.Label(label="", xalign=0.0, wrap=True)
        self.test_result.set_margin_top(8)
        actions.add(self.test_result)
        self.actions_group = actions
        #: Gruppen zum Einbetten (Einstellungen-Seite oder Assistent)
        self.groups = [self.group, self.actions_group]

    # ------------------------------------------------------------ Helfer
    def refresh(self) -> None:
        """Anzeige aus der aktuellen Konfiguration neu laden (2.1.2/B6).

        Überschreibt das Feld NICHT, wenn der Nutzer seit dem letzten
        Laden selbst etwas geändert hat (ungespeicherte Eingabe)."""
        aktuell = self.engine.config.get("target") or ""
        if self.edit_target.get_text().strip() == self._geladen.strip():
            self.edit_target.set_text(aktuell)
            self._geladen = aktuell
        self._update_mount_warning()

    def pruefen_speichern(self, on_fertig) -> None:
        """Prüfen + Speichern in einem Zug (Assistenten-„Weiter“, B5).

        ``on_fertig(ok)`` wird im GUI-Thread gerufen: ``True`` bei
        gespeichertem Ziel, ``False`` bei Problemen (die stehen dann
        in Klartext in der Ergebniszeile)."""
        self._on_check_fertig = on_fertig
        self._start_check("save")

    def pruefen(self, on_fertig) -> None:
        """Prüf-Modus für den Assistenten (1.0.5): prüft wie bisher im
        Hintergrund, schreibt aber nichts – kein Eintrag in der
        Konfiguration, kein Neustart der Überwachung, kein ``on_saved``.

        ``on_fertig(ok, ziel, ermittelter_mount)`` wird im GUI-Thread
        gerufen; bei Problemen (``ok`` falsch) steht der Klartext wie
        bisher in der Ergebniszeile."""
        self._on_pruef_fertig = on_fertig
        self._start_check("pruefen")

    def _update_mount_warning(self, *_args) -> None:
        target = self.edit_target.get_text().strip()
        mount = (self.engine.config.get("expected_mount") or "").strip()
        risky = target.startswith("/mnt/") or target.startswith("/media/")
        self.mount_warning.set_visible(risky and not mount)

    def values(self) -> dict:
        return {"target": self.edit_target.get_text().strip()}

    # ------------------------------------------------------------ Prüfen/Speichern
    def _start_check(self, action: str) -> None:
        """Prüft das Ziel im Hintergrund – Fenster bleibt bedienbar."""
        self._after_check = action
        if self.btn_test is not None:
            self.btn_test.set_sensitive(False)
            self.btn_save.set_sensitive(False)
        self.test_result.set_label(_("Prüfe Verbindung …"))
        self.test_result.remove_css_class("error")
        self.test_result.remove_css_class("success")
        source = (
            self.engine.config.get("source")
            or str(Path.home())
        )
        target = self.edit_target.get_text().strip()

        def work() -> None:
            # Prüfpunkt (Mount) fehlt? Vor dem Prüfen automatisch
            # ermitteln – der Nutzer soll davon nichts eintragen müssen.
            mount = (self.engine.config.get("expected_mount") or "").strip()
            if not mount:
                mount = find_mountpoint(target) or ""
            problems = check_paths(
                {"source": source, "target": target, "expected_mount": mount}
            )

            def finish() -> bool:
                self._on_check_done(problems, mount)
                return False

            GLib.idle_add(finish)

        threading.Thread(target=work, daemon=True).start()

    def _on_check_done(self, problems: list, detected_mount: str) -> None:
        if self.btn_test is not None:
            self.btn_test.set_sensitive(True)
            self.btn_save.set_sensitive(True)
        stamp = datetime.now().strftime("%H:%M:%S")
        fertig, self._on_check_fertig = self._on_check_fertig, None
        pruef_fertig, self._on_pruef_fertig = self._on_pruef_fertig, None
        ziel_text = self.edit_target.get_text().strip()
        if problems:
            self.test_result.set_label("❌ " + "\n❌ ".join(problems))
            self.test_result.add_css_class("error")
            if self._after_check == "save" and fertig is None:
                compat.show_alert(
                    self.window_,
                    _("Sicherungsordner prüfen"),
                    "\n\n".join(problems),
                    [(compat.RESPONSE_CANCEL, _("OK"), "")],
                    lambda _r: None,
                )
            if pruef_fertig is not None:
                pruef_fertig(False, ziel_text, detected_mount)
            if fertig is not None:
                fertig(False)
            return
        self.test_result.set_label(
            _("✔ Alles erreichbar und beschreibbar (geprüft um {zeit}).")
            .format(zeit=stamp)
        )
        self.test_result.add_css_class("success")
        if self._after_check == "pruefen":
            # 1.0.5: Nur prüfen – der Assistent merkt das Ziel selbst
            # vor; gespeichert wird erst mit „Fertig“.
            if pruef_fertig is not None:
                pruef_fertig(True, ziel_text, detected_mount)
            return
        if self._after_check != "save":
            if fertig is not None:
                fertig(True)
            return
        cfg = self.engine.config
        cfg.set("target", self.edit_target.get_text().strip())
        self._geladen = self.edit_target.get_text().strip()
        if detected_mount and not (cfg.get("expected_mount") or "").strip():
            cfg.set("expected_mount", detected_mount)
        if not (cfg.get("source") or "").strip():
            cfg.set("source", str(Path.home()))
        cfg.save()
        try:
            self.engine.reload_config()
        except Exception as exc:  # noqa: BLE001 – Speichern darf nie „tot" wirken
            compat.show_alert(
                self.window_,
                _("Überwachung meldet ein Problem"),
                _("Der Ordner wurde gespeichert, aber der Neustart der "
                  "Überwachung meldete ein Problem:\n{fehler}\n\n"
                  "Details stehen im Protokoll.").format(fehler=exc),
                [(compat.RESPONSE_CANCEL, _("OK"), "")],
                lambda _r: None,
            )
        self._update_mount_warning()
        if self._on_saved is not None:
            self._on_saved()
        elif fertig is None:
            self.window_.show_toast(
                _("Sicherungsordner gespeichert – der erste Abgleich läuft. "
                "Das kann bei vielen Dateien dauern.")
            )
            self.window_.show_tab("status")
        if fertig is not None:
            fertig(True)


# ---------------------------------------------------------------------------
# Seite 2: Was wird gesichert (Auswahlmodell, Abschnitt 6.2)
# ---------------------------------------------------------------------------
class SelectionPage:
    """„Was wird gesichert?“ – Ordner und Programmdaten mit Schaltern.

    Keine Pfade, keine Muster: Was du im Dateimanager siehst, wird
    gesichert; Programmdaten nur als verständliche Bausteine.
    """

    def __init__(self, engine: SyncEngine, window):
        self.engine = engine
        self.window_ = window
        self._ordner_rows: dict[str, Gtk.Switch] = {}
        self._preset_rows: dict[str, Gtk.Switch] = {}
        self._aufbau_laeuft = False

        page = Adw.PreferencesPage()
        self.widget = page

        self.info_row_group = Adw.PreferencesGroup()
        page.add(self.info_row_group)
        self.info_label = _sub(
            _("Alles, was du im Dateimanager siehst, wird gesichert. "
            "Versteckte Arbeitsdaten der Programme bleiben außen vor – "
            "bis auf die Programmdaten, die du unten ankreuzt.")
        )
        self.info_label.set_margin_bottom(6)
        self.info_row_group.add(self.info_label)

        self.folder_mode_group = Adw.PreferencesGroup(
            title=_("Sonderfall: eigener Ordner"))
        page.add(self.folder_mode_group)
        folder_note = Adw.ActionRow(
            title=_("Es wird ein selbst gewählter Ordner gesichert"),
            subtitle=(
                _("Diese Übersicht gilt für die Sicherung des persönlichen "
                "Ordners. Umstellen kannst du das unter "
                "„Einstellungen“ → „Erweitert“.")
            ),
        )
        folder_note.set_subtitle_lines(3)
        self.folder_mode_group.add(folder_note)
        self.folder_mode_group.set_visible(False)

        self.group_ordner = Adw.PreferencesGroup(
            title=_("Deine Ordner"),
            description=_("Neue Ordner werden automatisch mitgesichert."),
        )
        page.add(self.group_ordner)

        self.group_bausteine = Adw.PreferencesGroup(
            title=_("Programmdaten"),
            description=(
                _("Einstellungen und Daten dieser Programme – zum Beispiel "
                "Adressbücher, Lesezeichen und gespeicherte Zugänge.")
            ),
        )
        page.add(self.group_bausteine)

        self.refresh()

    # ------------------------------------------------------------ Aufbau
    def refresh(self) -> None:
        """Baut beide Gruppen aus der aktuellen Auswahl neu auf."""
        smart = (
            self.engine.config.get("selection_mode", "home_smart")
            == "home_smart"
        )
        self.group_ordner.set_visible(smart)
        self.group_bausteine.set_visible(smart)
        self.info_row_group.set_visible(smart)
        self.folder_mode_group.set_visible(not smart)
        if not smart:
            return
        self._build_selection_rows()

    def _selection(self) -> SelectionModel:
        if self.engine._selection is not None:
            return self.engine._selection
        return SelectionModel(
            source=Path(self.engine.config.get("source") or Path.home()),
            excluded_toplevel=list(
                self.engine.config.get("excluded_toplevel", [])),
            enabled_presets=list(
                self.engine.config.get("presets_enabled", [])),
            respect_nobackup=bool(
                self.engine.config.get("respect_nobackup", True)),
        )

    def _build_selection_rows(self) -> None:
        self._aufbau_laeuft = True
        try:
            for row in getattr(self, "_rows_ordner", []):
                self.group_ordner.remove(row)
            for row in getattr(self, "_rows_presets", []):
                self.group_bausteine.remove(row)
            self._ordner_rows = {}
            self._preset_rows = {}
            sel = self._selection()
            # --- Deine Ordner ------------------------------------------
            ordner_rows = []
            for name, ist_ordner in sel.sichtbare_eintraege():
                if not ist_ordner:
                    continue
                aktiv = name not in sel.excluded_toplevel
                row, switch = compat.make_switch_row(
                    name, _("Größe wird ermittelt …"), aktiv)
                switch.connect(
                    "notify::active",
                    self._on_ordner_toggled, name)
                self.group_ordner.add(row)
                ordner_rows.append(row)
                self._ordner_rows[name] = switch
                self._fill_size_async(row, sel.source / name)
            self._rows_ordner = ordner_rows
            # --- Programmdaten ------------------------------------------
            preset_rows = []
            for preset in _presets.PRESETS:
                if not _presets.ist_erkannt(preset, sel.source):
                    continue  # nicht vorhanden → nicht anzeigen
                aktiv = preset["id"] in sel.enabled_presets
                hinweis = (preset.get("mehr_erfahren")
                           or preset["wiederherstellen_hinweis"])
                rows, switch = compat.make_info_toggle_row(
                    _(preset["name"]),
                    _(preset["beschreibung"]),
                    _(hinweis) if hinweis else "",
                    aktiv,
                )
                switch.connect(
                    "notify::active", self._on_preset_toggled, preset["id"])
                groesse_row = Adw.ActionRow(title=_("Belegt im persönlichen Ordner"))
                groesse_label = Gtk.Label(
                    label=_("wird ermittelt …"), valign=Gtk.Align.CENTER)
                groesse_label.add_css_class("dim-label")
                groesse_row.add_suffix(groesse_label)
                rows.append(groesse_row)
                for row in rows:
                    self.group_bausteine.add(row)
                preset_rows.extend(rows)
                self._preset_rows[preset["id"]] = switch
                self._fill_preset_size_async(groesse_label, preset, sel.source)
            self._rows_presets = preset_rows
            if not preset_rows:
                leer = Adw.ActionRow(
                    title=_("Keine unterstützten Programme gefunden"),
                    subtitle=(
                        _("Sobald z. B. Thunderbird oder Brave eingerichtet "
                        "ist, erscheinen ihre Bausteine hier.")
                    ),
                )
                leer.set_subtitle_lines(3)
                self.group_bausteine.add(leer)
                self._rows_presets = [leer]
        finally:
            self._aufbau_laeuft = False

    def _fill_size_async(self, row: Adw.ActionRow, ordner: Path) -> None:
        def work() -> None:
            groesse = 0
            try:
                for root, _dirs, files in os.walk(ordner):
                    for datei in files:
                        try:
                            groesse += os.path.getsize(os.path.join(root, datei))
                        except OSError:
                            pass
            except OSError:
                pass

            def fertig() -> bool:
                row.set_subtitle(human_size(groesse))
                return False

            GLib.idle_add(fertig)

        threading.Thread(target=work, daemon=True).start()

    def _fill_preset_size_async(self, label: Gtk.Label, preset: dict,
                                home: Path) -> None:
        def work() -> None:
            groesse = _presets.groesse_des_bausteins(preset, home)

            def fertig() -> bool:
                label.set_label(human_size(groesse))
                return False

            GLib.idle_add(fertig)

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ Schalter
    def _on_ordner_toggled(self, switch, _param, name: str) -> None:
        if self._aufbau_laeuft:
            return
        aktiv = switch.get_active()
        cfg = self.engine.config
        excluded = list(cfg.get("excluded_toplevel", []))
        if aktiv and name in excluded:
            excluded.remove(name)
        elif not aktiv and name not in excluded:
            excluded.append(name)
        cfg.set("excluded_toplevel", excluded)
        cfg.save()
        self.engine.reload_config()
        if aktiv:
            self.window_.show_toast(
                _("„{name}“ wird wieder gesichert.").format(name=name))
        else:
            self.window_.show_toast(
                _("„{name}“ wird nicht mehr gesichert. Was bisher "
                  "gesichert wurde, bleibt auf dem Netzlaufwerk "
                  "erhalten.").format(name=name)
            )

    def _on_preset_toggled(self, switch, _param, preset_id: str) -> None:
        if self._aufbau_laeuft:
            return
        aktiv = switch.get_active()
        cfg = self.engine.config
        enabled = list(cfg.get("presets_enabled", []))
        if aktiv and preset_id not in enabled:
            enabled.append(preset_id)
        elif not aktiv and preset_id in enabled:
            enabled.remove(preset_id)
        cfg.set("presets_enabled", enabled)
        cfg.save()
        self.engine.reload_config()
        preset = _presets.get_preset(preset_id)
        # 0.3.0 (A4): Baustein-Namen sind N_-markiert – bei der
        # Anzeige übersetzen.
        name = (_(preset["name"]) if preset else preset_id)
        if aktiv:
            self.window_.show_toast(
                _("„{name}“ wird ab jetzt mitgesichert.").format(name=name))
        else:
            self.window_.show_toast(
                _("„{name}“ wird nicht mehr gesichert. Bisherige "
                  "Sicherungen bleiben erhalten.").format(name=name)
            )


# ---------------------------------------------------------------------------
# Seite 3: Wiederherstellung (0.2.5, Arbeitsauftrag Abschnitt 1)
# ---------------------------------------------------------------------------
_NICHTS = object()  # Zellmarke: „kein auswählbarer Stand" (Platzhalter)


class _BaumZeile:
    """Eine Zeile im Wiederherstellungs-Baum (links, aufklappbar).

    0.3.4: Die Zeile trägt kein Auf-/Zu- und Lade-Wissen mehr – das
    steht im GTK-freien ``BaumModell``. Hier liegen nur noch die
    Widgets; sie werden einmal erzeugt und beim Abgleich der Liste
    wiederverwendet."""

    __slots__ = ("schluessel", "eintrag", "row", "pfeil", "tiefe")

    def __init__(self, schluessel, eintrag, tiefe: int) -> None:
        self.schluessel = schluessel
        self.eintrag = eintrag  # BaumEintrag oder None (Infozeile)
        self.tiefe = tiefe
        self.row = None
        self.pfeil = None


def _zustandszeile(eintrag) -> str:
    """Zusatzzeile unter dem Namen (1b): gesichert / ältere Stände /
    gelöscht – in Alltagssprache."""
    if eintrag.typ == "baustein":
        return _("Programmdaten (werden als Ganzes wiederhergestellt)")
    if eintrag.typ == "programmdaten":
        return _("Versteckte Dateien und Programm-Bausteine")
    if eintrag.typ == "ordner":
        return ""
    if eintrag.gesichert and eintrag.staende:
        stand = ngettext("1 älterer Stand", "{anzahl} ältere Stände",
                         eintrag.staende).format(anzahl=eintrag.staende)
        return _("gesichert · {stand}").format(stand=stand)
    if eintrag.gesichert:
        return _("gesichert")
    if eintrag.papierkorb:
        return _("gelöscht – im Papierkorb")
    return _("gelöscht")


def _desktop_name(kennung: str, home: Path) -> str | None:
    """C2: Lesbarer Name aus der .desktop-Datei eines Flatpaks –
    bevorzugt die deutsche Übersetzung, sonst ``Name=``. Gesucht wird
    in den Export-Ordnern der Nutzer- und der System-Installation."""
    dateien = (
        home / ".local/share/flatpak/exports/share/applications"
        / f"{kennung}.desktop",
        Path("/var/lib/flatpak/exports/share/applications")
        / f"{kennung}.desktop",
    )
    for datei in dateien:
        try:
            text = datei.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        name: str | None = None
        im_eintrag = False
        for zeile in text.splitlines():
            zeile = zeile.strip()
            if zeile.startswith("["):
                im_eintrag = zeile == "[Desktop Entry]"
                continue
            if not im_eintrag or "=" not in zeile:
                continue
            schluessel, wert = zeile.split("=", 1)
            wert = wert.strip()
            if not wert:
                continue
            if schluessel == "Name[de]":
                return wert
            if schluessel == "Name":
                name = name or wert
        if name:
            return name
    return None


def _programmname_aus_pfad(rel: str, home: Path | None = None) -> str | None:
    """3c: Programmname aus dem Dateiort ableiten (bewusst KEIN
    Prozess-Scanning). Flatpak-Programme liegen unter
    ``.var/app/<kennung>`` – seit 0.2.7 (C2) wird die Kennung über die
    .desktop-Datei des Flatpaks lesbar („Signal" statt
    „org.signal.Signal"); ohne Treffer bleibt der letzte Teil der
    Kennung. Andere Programmdaten liegen unter einem versteckten
    Ordner wie ``.thunderbird``."""
    teile = rel.split("/")
    if len(teile) >= 3 and teile[0] == ".var" and teile[1] == "app":
        kennung = teile[2]
        name = _desktop_name(kennung, home or Path.home())
        return name or kennung.rsplit(".", 1)[-1]
    for teil in teile[:-1]:
        if teil.startswith(".") and len(teil) > 1:
            return teil[1:]
    return None


def _stempel_kurz(zeitpunkt) -> str:
    """Datumsformat des Arbeitsauftrags: „18.11.2026 23:38" (1c).
    0.3.0 (A4): die Formatzeichenkette kommt aus dem Katalog."""
    if zeitpunkt is None:
        return _("Zeitpunkt unbekannt")
    # Übersetzer: strftime-Format (Datum und Uhrzeit).
    return zeitpunkt.strftime(_("%d.%m.%Y %H:%M"))


class TimelinePage:
    """Wiederherstellung: aufklappbarer Ordnerbaum links, Stände rechts.

    0.2.5 (Arbeitsauftrag „Wiederherstellung"): Links steht die
    Sicherung als aufklappbarer Ordnerbaum (lazy geladen, Ordner
    zuerst, genau ein Knoten „Programmdaten" am Ende der Wurzel).
    Jede Datei trägt eine Zustands-Zusatzzeile; gelöschte Dateien
    stehen abgesetzt an ihrem Originalort. Rechts beginnt die Liste
    mit dem aktuellen Stand im Sicherungsordner, dann ältere Stände
    und Papierkorb, neueste zuerst (1c). Die Suche findet jede Datei
    und zeigt Treffer als Liste mit Pfad (1d – Trefferliste statt
    gefiltertem Baum, damit der Fundort sofort sichtbar ist).
    Wiederhergestellt wird immer an den Originalort, ohne Zielort-
    Auswahl (1e). Der Baum liest ausschließlich über die vier
    Schnittstellen der Engine – nie den Sicherungsordner (2a).

    Beim Einlesen steht eine große Ladeanzeige mittig (4a); dauert
    es länger, kommt nach etwa drei Sekunden ein beruhigender Satz
    dazu (4b). „Noch nichts gesichert" und „Sicherungsordner nicht
    erreichbar" bekommen dieselbe große Darstellung (4c).
    """

    def __init__(self, engine: SyncEngine, window):
        self.engine = engine
        self.window_ = window
        # 0.2.5: Laden, Ausklappen, Auswahl und Suche laufen im
        # Hintergrund – Lauf-Nummern erkennen veraltete Ergebnisse.
        self._laden_nr = 0
        self._auswahl_nr = 0
        self._such_nr = 0
        self._beruhigung_quelle = 0
        # 0.3.4: Auf-/Zu- und Ladestand steht im GTK-freien Modell;
        # die Oberfläche hält nur noch die erzeugten Zeilen.
        self._modell = BaumModell()
        self._zeilen: dict = {}          # schluessel -> _BaumZeile
        self._eintrag_by_schluessel: dict = {}
        self._tiefe: dict = {}           # schluessel -> Einruecktiefe
        self._zeile_by_row: dict = {}    # row -> _BaumZeile (Auswahl)
        self._such_eintraege: list = []
        self._stand_eintraege: list = []
        self._auswahl = None  # aktuell gewählter BaumEintrag

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.widget.set_margin_top(16)
        self.widget.set_margin_bottom(16)
        self.widget.set_margin_start(16)
        self.widget.set_margin_end(16)

        info = _sub(
            _("Hier holst du frühere Stände deiner Dateien zurück und "
            "findest gelöschte Dateien wieder. Links die Datei wählen, "
            "rechts den gewünschten Stand.")
        )
        self.widget.append(info)

        search_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.search = Gtk.SearchEntry(hexpand=True,
                                      placeholder_text=_("Datei suchen …"))
        # 1d: Die Suche läuft über die Zustandsdatenbank – kein
        # erneutes Einlesen des Sicherungsordners. 0.2.7 (C3): Die
        # Tipp-Pause übernimmt das Suchfeld selbst.
        self.search.set_search_delay(300)
        self.search.connect("search-changed", self._on_suche)
        self.search.connect("activate", self._on_suche)
        btn_refresh = Gtk.Button(icon_name="view-refresh-symbolic")
        btn_refresh.set_tooltip_text(_("Neu einlesen"))
        btn_refresh.connect("clicked", lambda _b: self.refresh())
        search_row.append(self.search)
        search_row.append(btn_refresh)
        self.widget.append(search_row)

        # ------------------------------------------------ Zustands-Stapel
        self.zustand_stack = Gtk.Stack(vexpand=True)
        self.zustand_stack.add_named(self._bau_ladeansicht(), "laden")
        self.zustand_stack.add_named(
            Adw.StatusPage(
                icon_name="folder-open-symbolic",
                title=_("Noch nichts gesichert"),
                description=(
                    _("Sobald Crosswalk Dateien gesichert hat, findest du "
                    "hier jede Datei mit ihren älteren Ständen und dem "
                    "Papierkorb.")
                ),
            ),
            "leer",
        )
        self.zustand_stack.add_named(self._bau_fehleransicht(), "fehler")
        self.zustand_stack.add_named(self._bau_inhalt(), "inhalt")
        self.widget.append(self.zustand_stack)
        self._update_buttons()

    # ------------------------------------------------------------ Ansichten
    def _bau_ladeansicht(self) -> Adw.StatusPage:
        """4a: große, mittige Ladeanzeige – kein modales Popup, keine
        leeren Listen."""
        self.lade_seite = Adw.StatusPage(title=_("Sicherung wird gelesen …"))
        self.lade_seite.set_description("")
        self.lade_spinner = Gtk.Spinner()
        self.lade_spinner.set_size_request(48, 48)
        self.lade_seite.set_child(self.lade_spinner)
        return self.lade_seite

    def _bau_fehleransicht(self) -> Adw.StatusPage:
        """4c: „Sicherungsordner nicht erreichbar" in derselben großen
        Darstellung wie die Ladeanzeige, mit Hinweis und erneutem
        Versuch."""
        seite = Adw.StatusPage(
            icon_name="network-error-symbolic",
            title=_("Sicherungsordner nicht erreichbar"),
            description=(
                _("Prüfe, ob das Netzlaufwerk verbunden ist. Sobald es "
                "wieder da ist, liest Crosswalk die Sicherung von "
                "selbst neu ein.")
            ),
        )
        knopf = Gtk.Button(label=_("Erneut versuchen"), halign=Gtk.Align.CENTER)
        knopf.add_css_class("suggested-action")
        knopf.add_css_class("pill")
        knopf.connect("clicked", lambda _b: self.refresh())
        seite.set_child(knopf)
        return seite

    def _bau_inhalt(self) -> Gtk.Widget:
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL,
                          vexpand=True, wide_handle=True)
        paned.set_position(430)

        # Links: Baum ODER Suchtreffer (1d)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        left.append(_headline(_("Deine Sicherung")))
        self.links_stack = Gtk.Stack(vexpand=True)
        self.file_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.file_list.add_css_class("boxed-list")
        self.file_list.connect("row-selected", self._on_baum_selected)
        left_scroll = Gtk.ScrolledWindow(vexpand=True)
        left_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        left_scroll.set_child(self.file_list)
        left_scroll.set_min_content_width(300)
        self.links_stack.add_named(left_scroll, "baum")
        self.search_list = Gtk.ListBox(
            selection_mode=Gtk.SelectionMode.SINGLE)
        self.search_list.add_css_class("boxed-list")
        self.search_list.connect("row-selected", self._on_suche_selected)
        such_scroll = Gtk.ScrolledWindow(vexpand=True)
        such_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        such_scroll.set_child(self.search_list)
        such_scroll.set_min_content_width(300)
        self.links_stack.add_named(such_scroll, "suche")
        self.links_stack.set_visible_child_name("baum")
        left.append(self.links_stack)
        paned.set_start_child(left)

        # Rechts: Stände der Auswahl (1c)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.rechts_titel = _headline(_("Stände"))
        right.append(self.rechts_titel)
        self.version_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.version_list.add_css_class("boxed-list")
        self.version_list.connect(
            "row-selected", lambda *_a: self._update_buttons())
        right_scroll = Gtk.ScrolledWindow(vexpand=True)
        right_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        right_scroll.set_child(self.version_list)
        right_scroll.set_min_content_width(340)
        right.append(right_scroll)

        # 3c/C2: Hinweis bei Datenbanken (Satz) – sichtbar im Dialog
        # UND hier in der Ansicht; nennt das Programm beim Namen,
        # wenn es sich bestimmen lässt (Text je Auswahl, siehe
        # _zeige_auswahl).
        self.satz_hinweis = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.satz_hinweis.set_margin_top(4)
        satz_icon = Gtk.Image.new_from_icon_name("dialog-information-symbolic")
        satz_icon.set_valign(Gtk.Align.START)
        self.satz_text = _sub(datenbank_hinweis(None))
        self.satz_hinweis.append(satz_icon)
        self.satz_hinweis.append(self.satz_text)
        self.satz_hinweis.set_visible(False)
        right.append(self.satz_hinweis)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.btn_restore = Gtk.Button(label=_("Wiederherstellen"))
        self.btn_restore.add_css_class("suggested-action")
        self.btn_restore.connect("clicked", self._on_restore)
        self.btn_show = Gtk.Button(label=_("Im Ordner anzeigen"))
        self.btn_show.connect("clicked", self._on_show)
        btn_row.append(self.btn_restore)
        btn_row.append(self.btn_show)
        right.append(btn_row)
        paned.set_end_child(right)
        return paned

    # ------------------------------------------------------------ Befüllen
    def refresh(self) -> None:
        """Neu einlesen – im Hintergrund, mit großer Ladeanzeige (4a).

        Der Hintergrund-Faden liest ausschließlich die
        Zustandsdatenbank (über ``wiederherstellung_inhalt``) und
        prüft einmal, ob der Sicherungsordner erreichbar ist – nur so
        kann er „nicht erreichbar" von „noch nichts gesichert"
        unterscheiden (4c). Der GUI-Faden berührt das Netzlaufwerk
        nie."""
        self._laden_nr += 1
        self._such_nr += 1
        self._beruhigung_stoppen()
        for liste in (self.file_list, self.search_list):
            while (row := liste.get_first_child()) is not None:
                liste.remove(row)
        self._modell.setze_wurzel([])
        self._zeilen = {}
        self._eintrag_by_schluessel = {}
        self._tiefe = {}
        self._zeile_by_row = {}
        self._such_eintraege = []
        # C1: leert auch die rechte Seite (version_list) und zeigt dort
        # wieder die Aufforderung (4b: Hinweis statt leerer Fläche).
        self._rechts_zuruecksetzen()

        ziel = (self.engine.config.get("target") or "").strip()
        if not ziel:
            self._zeige_endzustand("fehler")
            return
        self._zeige_laden()
        lauf = self._laden_nr

        def arbeit() -> tuple[bool, list]:
            # Läuft im Hintergrund – kein GUI-Zugriff hier!
            erreichbar = os.path.isdir(ziel)
            wurzel = self.engine.wiederherstellung_inhalt("")
            return erreichbar, wurzel

        def fertig(daten: tuple[bool, list]) -> bool:
            self._beruhigung_stoppen()
            if lauf != self._laden_nr:
                return False  # veralteter Lauf – Anzeige gehört wemanders
            erreichbar, wurzel = daten
            if not wurzel:
                self._zeige_endzustand("leer" if erreichbar else "fehler")
                return False
            self._registriere(wurzel, 0)
            self._modell.setze_wurzel(
                [(self._schluessel(e), self._aufklappbar(e)) for e in wurzel])
            self._baum_abgleichen()
            self.zustand_stack.set_visible_child_name("inhalt")
            self.lade_spinner.stop()
            # Was während des Ladens gesucht wurde, gilt sofort:
            if self.search.get_text().strip():
                self._on_suche(self.search)
            return False

        def faden() -> None:
            try:
                daten = arbeit()
            except Exception:  # noqa: BLE001 – Anzeige darf nicht hängen
                log.exception(_("Wiederherstellung: Laden fehlgeschlagen."))
                daten = (False, [])
            GLib.idle_add(fertig, daten)

        threading.Thread(
            target=faden, name="crosswalk-wiederherstellung", daemon=True
        ).start()

    def _zeige_laden(self) -> None:
        # 0.2.13 (C11): Derselbe ehrliche Wartetext wie bei der Suche –
        # muss der Bestand erst einmalig aufgebaut werden, sagt der
        # Titel das („eingelesen" statt „gelesen").
        self.lade_seite.set_title(
            _("Sicherung wird gelesen …")
            if self.engine.zeitleiste_bestand_vorhanden()
            else _("Sicherung wird eingelesen …"))
        self.lade_seite.set_description("")
        self.lade_spinner.start()
        self.zustand_stack.set_visible_child_name("laden")
        # 4b: nach etwa drei Sekunden ein beruhigender Satz.
        self._beruhigung_quelle = GLib.timeout_add(
            3000, self._beruhigung_anzeigen)

    def _beruhigung_anzeigen(self) -> bool:
        self._beruhigung_quelle = 0
        if self.zustand_stack.get_visible_child_name() == "laden":
            self.lade_seite.set_description(
                _("Das kann beim ersten Mal oder nach vielen Änderungen "
                "einen Moment dauern – Crosswalk liest die Sicherung "
                "gerade vollständig ein.")
            )
        return False

    def _beruhigung_stoppen(self) -> None:
        if self._beruhigung_quelle:
            GLib.source_remove(self._beruhigung_quelle)
            self._beruhigung_quelle = 0

    def _zeige_endzustand(self, name: str) -> None:
        """4c: „Noch nichts gesichert" und „nicht erreichbar" in
        derselben großen Darstellung – ohne leere Listen."""
        self.lade_spinner.stop()
        self.zustand_stack.set_visible_child_name(name)

    # ------------------------------------------------------------ Baum
    @staticmethod
    def _schluessel(eintrag):
        """Modell-Schlüssel eines Eintrags: ``(typ, rel)``."""
        return (eintrag.typ, eintrag.rel)

    @staticmethod
    def _aufklappbar(eintrag) -> bool:
        return eintrag.typ in ("ordner", "programmdaten")

    def _registriere(self, eintraege, tiefe: int) -> None:
        """Macht Einträge der Oberfläche bekannt (Schlüssel → Eintrag
        und Einrücktiefe) – Voraussetzung für Zeilenbau und Laden."""
        for e in eintraege:
            s = self._schluessel(e)
            self._eintrag_by_schluessel[s] = e
            self._tiefe[s] = tiefe

    def _zeile_fuer(self, schluessel) -> _BaumZeile:
        """Zeile zum Schlüssel – einmal erzeugt, dann wiederverwendet
        (0.3.4: nie zweimal einfügen, nur umhängen)."""
        z = self._zeilen.get(schluessel)
        if z is not None:
            return z
        if (isinstance(schluessel, tuple) and len(schluessel) == 2
                and schluessel[0] == "leer"):
            z = _BaumZeile(schluessel, None, self._tiefe[schluessel])
            row = Gtk.ListBoxRow(activatable=False, selectable=False)
            row.set_child(Gtk.Label(
                label=_("(leer)"), xalign=0.0, margin_top=6,
                margin_bottom=6,
                margin_start=4 + z.tiefe * 20 + 36))
            z.row = row
        else:
            z = self._neue_zeile(
                schluessel, self._eintrag_by_schluessel[schluessel],
                self._tiefe[schluessel])
        self._zeilen[schluessel] = z
        self._zeile_by_row[z.row] = z
        return z

    def _neue_zeile(self, schluessel, eintrag, tiefe: int) -> _BaumZeile:
        z = _BaumZeile(schluessel, eintrag, tiefe)
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(4 + tiefe * 20)
        box.set_margin_end(10)
        if eintrag.typ in ("ordner", "programmdaten"):
            pfeil = Gtk.Button(icon_name="pan-end-symbolic")
            pfeil.add_css_class("flat")
            pfeil.set_tooltip_text(_("Aufklappen"))
            pfeil.connect("clicked", self._on_umschalten, schluessel)
            z.pfeil = pfeil
            box.append(pfeil)
        else:
            platzhalter = Gtk.Box()
            platzhalter.set_size_request(30, -1)  # Flucht mit den Ordnern
            box.append(platzhalter)
        if eintrag.typ == "datei" and not eintrag.gesichert:
            icon_name = "user-trash-symbolic"
        else:
            icon_name = {
                "ordner": "folder-symbolic",
                "programmdaten": "emblem-system-symbolic",
                "baustein": "emblem-system-symbolic",
            }.get(eintrag.typ, "text-x-generic-symbolic")
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_valign(Gtk.Align.CENTER)  # 4a: bündig mit dem Namen
        box.append(icon)
        texte = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        texte.set_valign(Gtk.Align.CENTER)
        name = Gtk.Label(label=eintrag.name, xalign=0.0,
                         ellipsize=Pango.EllipsizeMode.END)
        texte.append(name)
        zustand = _zustandszeile(eintrag)
        if zustand:
            sub = Gtk.Label(label=zustand, xalign=0.0)
            sub.add_css_class("dim-label")
            sub.add_css_class("caption")
            texte.append(sub)
        box.append(texte)
        if eintrag.typ == "datei" and not eintrag.gesichert:
            # 1b: gelöschte Dateien stehen abgesetzt am Originalort.
            name.add_css_class("dim-label")
            icon.add_css_class("dim-label")
        row = Gtk.ListBoxRow()
        row.set_child(box)
        z.row = row
        return z

    def _pfeil_zustand(self, z: _BaumZeile) -> None:
        """Der Pfeil zeigt den Zustand aus dem Modell (0.3.4)."""
        if z.pfeil is None:
            return
        if self._modell.ist_aufgeklappt(z.schluessel):
            z.pfeil.set_icon_name("pan-down-symbolic")
            z.pfeil.set_tooltip_text(_("Zuklappen"))
        else:
            z.pfeil.set_icon_name("pan-end-symbolic")
            z.pfeil.set_tooltip_text(_("Aufklappen"))

    def _on_umschalten(self, _btn, schluessel) -> None:
        if self._modell.ist_aufgeklappt(schluessel):
            self._modell.zuklappen(schluessel)
        elif self._modell.aufklappen(schluessel):
            self._lade_kinder(schluessel)
        self._baum_abgleichen()

    def _baum_abgleichen(self) -> None:
        """Gleicht die Liste mit ``sichtbar()`` ab (0.3.4).

        Geht die Soll-Folge der Reihe nach durch: Steht an Position i
        nicht die richtige Zeile, wird die richtige – vorher falls
        nötig aus ihrer alten Position gelöst, nie mit Elternteil
        erneut eingefügt – an Position i gesetzt; übrig gebliebene
        Zeilen am Ende kommen weg. Die Auswahl bleibt erhalten, solange
        ihre Zeile sichtbar ist."""
        ausgewaehlt = self.file_list.get_selected_row()
        liste = self.file_list
        zeiger = liste.get_row_at_index(0)  # Ist-Zeile an Position i
        i = 0
        for schluessel in self._modell.sichtbar():
            z = self._zeile_fuer(schluessel)
            if zeiger is z.row:
                zeiger = zeiger.get_next_sibling()
            else:
                # Erst lösen, nie mit Elternteil erneut einfügen.
                if z.row.get_parent() is not None:
                    liste.remove(z.row)
                liste.insert(z.row, i)  # vor dem Zeiger
            self._pfeil_zustand(z)
            i += 1
        while zeiger is not None:
            naechster = zeiger.get_next_sibling()
            liste.remove(zeiger)
            zeiger = naechster
        if (ausgewaehlt is not None
                and ausgewaehlt.get_parent() is not None
                and self.file_list.get_selected_row() is not ausgewaehlt):
            self.file_list.select_row(ausgewaehlt)

    def _lade_kinder(self, schluessel) -> None:
        """Lazy-Laden (1b): Der Inhalt eines Ordners wird erst beim
        ersten Aufklappen gelesen – aus der Zustandsdatenbank, nie aus
        dem Sicherungsordner (2a). 0.3.4: Das Ergebnis trägt die
        Lauf-Nummer; veraltete Läufe werden verworfen, bevor das
        Modell sie verwerfen müsste."""
        lauf = self._laden_nr
        eintrag = self._eintrag_by_schluessel[schluessel]

        def arbeit() -> list:
            # Hintergrund – kein GUI-Zugriff!
            if eintrag.typ == "programmdaten":
                return self.engine.wiederherstellung_programmdaten()
            return self.engine.wiederherstellung_inhalt(eintrag.rel)

        def fertig(eintraege: list) -> bool:
            if lauf != self._laden_nr:
                return False  # zwischenzeitlich neu eingelesen
            self._registriere(eintraege, self._tiefe[schluessel] + 1)
            self._tiefe[leer_schluessel(schluessel)] = (
                self._tiefe[schluessel] + 1)
            self._modell.kinder_geladen(
                schluessel,
                [(self._schluessel(e), self._aufklappbar(e))
                 for e in eintraege])
            self._baum_abgleichen()
            return False

        def faden() -> None:
            try:
                daten = arbeit()
            except Exception:  # noqa: BLE001 – Anzeige darf nicht hängen
                log.exception(_("Wiederherstellung: Ordner lesen fehlgeschlagen."))
                daten = []
            GLib.idle_add(fertig, daten)

        threading.Thread(
            target=faden, name="crosswalk-wh-ordner", daemon=True
        ).start()

    @staticmethod
    def _lade_platzhalter(liste: Gtk.ListBox, text: str) -> None:
        row = Gtk.ListBoxRow(activatable=False, selectable=False)
        row.set_child(
            Gtk.Label(
                label=text, xalign=0.0, margin_top=8,
                margin_bottom=8, margin_start=10,
            )
        )
        liste.append(row)

    @staticmethod
    def _lade_warte(liste: Gtk.ListBox, text: str) -> None:
        """0.2.13 (C11): Ladezustand der Trefferliste – Spinner neben
        dem Text, damit sofort sichtbar ist, dass gearbeitet wird."""
        row = Gtk.ListBoxRow(activatable=False, selectable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10,
                      margin_top=8, margin_bottom=8, margin_start=10)
        spinner = Gtk.Spinner()
        spinner.start()
        box.append(spinner)
        box.append(Gtk.Label(label=text, xalign=0.0))
        row.set_child(box)
        liste.append(row)

    # ------------------------------------------------------------ Suche
    TREFFER_ANZEIGE = 200  # 1b: angezeigte Treffer; angefragt werden 201

    def _on_suche(self, entry) -> None:
        """1d/1b: Suche über alle Dateien – als Trefferliste mit Pfad
        (Entwicklerwahl, begründet im Abnahmeprotokoll). Die Tipp-Pause
        übernimmt seit 0.2.7 (C3) das Suchfeld selbst (search-delay) –
        es meldet geleerte Felder sofort, getippten Text erst nach der
        Verzögerung. Läuft über die Zustandsdatenbank, ohne den
        Sicherungsordner neu zu lesen."""
        text = entry.get_text().strip()
        if not text:
            self._such_nr += 1  # laufende Suche verwerfen
            self.links_stack.set_visible_child_name("baum")
            self._rechts_zuruecksetzen()  # C1: Wechsel zum Baum
            return
        self._suche_starten(text)

    def _suche_starten(self, text: str) -> None:
        """Führt die Suche aus – vom Suchfeld nach dessen Tipp-Pause
        gerufen (C3)."""
        self.links_stack.set_visible_child_name("suche")
        self._rechts_zuruecksetzen()  # C1: Wechsel zur Trefferliste
        self._such_nr += 1
        lauf = self._such_nr
        if len(text) < 2:
            # 1b: ein Zeichen – Hinweis statt leerer Liste.
            while (row := self.search_list.get_first_child()) is not None:
                self.search_list.remove(row)
            self._such_eintraege = []
            self._lade_platzhalter(
                self.search_list, _("Mindestens zwei Zeichen eingeben."))
            return

        # 0.2.13 (C11): Sofort Rückmeldung, bevor die Suche im
        # Hintergrund startet – alte Treffer oder der Hinweis vom
        # vorherigen Tastendruck bleiben nicht stehen. Muss der
        # Bestand dabei erst einmalig aufgebaut werden (liest dabei
        # das Netzlaufwerk ein), sagt der Text das ehrlich.
        while (row := self.search_list.get_first_child()) is not None:
            self.search_list.remove(row)
        self._such_eintraege = []
        self._lade_warte(
            self.search_list,
            _("Suche läuft …")
            if self.engine.zeitleiste_bestand_vorhanden()
            else _("Sicherung wird eingelesen …"))

        def arbeit() -> list:
            # 1b: ein Treffer mehr anfragen, als gezeigt werden – so
            # erkennt die Anzeige, ob es weitere Treffer gibt.
            return self.engine.wiederherstellung_suche(
                text, grenze=self.TREFFER_ANZEIGE + 1)

        def fertig(treffer: list) -> bool:
            if lauf != self._such_nr:
                return False
            while (row := self.search_list.get_first_child()) is not None:
                self.search_list.remove(row)
            self._such_eintraege = []
            if not treffer:
                self._lade_platzhalter(
                    self.search_list,
                    _("Keine Treffer für „{text}“").format(text=text))
                return False
            mehr = len(treffer) > self.TREFFER_ANZEIGE
            for eintrag in treffer[: self.TREFFER_ANZEIGE]:
                self.search_list.append(self._such_zeile(eintrag))
                self._such_eintraege.append(eintrag)
            if mehr:
                self._lade_platzhalter(
                    self.search_list,
                    _("Mehr als {grenze} Treffer – bitte genauer suchen.")
                    .format(grenze=self.TREFFER_ANZEIGE))
            return False

        def faden() -> None:
            # 0.2.13 (C11): Dauer und Trefferzahl jeder Suche landen
            # als DEBUG-Zeile im Protokoll – so lässt sich die
            # Wartezeit beim Praxistest nachmessen.
            begonnen = time.monotonic()
            try:
                daten = arbeit()
            except Exception:  # noqa: BLE001 – Anzeige darf nicht hängen
                log.exception(_("Wiederherstellung: Suche fehlgeschlagen."))
                daten = []
            log.debug(
                _("Suche „%s“: %.2f s, %d Treffer"),
                text, time.monotonic() - begonnen, len(daten))
            GLib.idle_add(fertig, daten)

        threading.Thread(
            target=faden, name="crosswalk-wh-suche", daemon=True
        ).start()

    def _such_zeile(self, eintrag) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        texte = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        texte.set_margin_top(6)
        texte.set_margin_bottom(6)
        texte.set_margin_start(10)
        texte.set_margin_end(10)
        name = Gtk.Label(label=eintrag.name, xalign=0.0,
                         ellipsize=Pango.EllipsizeMode.END)
        name.add_css_class("heading")
        texte.append(name)
        if eintrag.typ == "baustein":
            ort = "Programmdaten"
        else:
            ordner = eintrag.rel.rsplit("/", 1)[0] if "/" in eintrag.rel else ""
            ort = ordner or "oberste Ebene"
        detail = Gtk.Label(
            label=f"{ort} · {_zustandszeile(eintrag)}"
            if _zustandszeile(eintrag) else ort,
            xalign=0.0, ellipsize=Pango.EllipsizeMode.END)
        detail.add_css_class("dim-label")
        detail.add_css_class("caption")
        texte.append(detail)
        row.set_child(texte)
        return row

    def _on_suche_selected(self, _listbox, row) -> None:
        if row is None:
            return
        idx = row.get_index()
        if 0 <= idx < len(self._such_eintraege):
            self._zeige_auswahl(self._such_eintraege[idx])

    def _on_baum_selected(self, _listbox, row) -> None:
        if row is None:
            return
        z = self._zeile_by_row.get(row)
        if (z is not None and z.eintrag is not None
                and z.eintrag is not self._auswahl):
            # „ist schon gezeigt" abfangen: Der Abgleich (0.3.4) stellt
            # die Auswahl wieder her, ohne rechts neu zu laden.
            self._zeige_auswahl(z.eintrag)

    # ------------------------------------------------------------ Stände
    def _rechts_zuruecksetzen(self) -> None:
        """C1 (0.2.7): Beim Wechsel zwischen Baum und Suche zeigt die
        rechte Seite wieder die Aufforderung statt der alten Auswahl –
        die blieb sonst samt aktivem Knopf stehen. Ein noch laufender
        Ladevorgang der alten Auswahl wird dabei verworfen."""
        self._auswahl = None
        self._auswahl_nr += 1
        self.rechts_titel.set_label(_("Stände"))
        self.satz_hinweis.set_visible(False)
        while (row := self.version_list.get_first_child()) is not None:
            self.version_list.remove(row)
        self._stand_eintraege = []
        # 4b: ohne Auswahl steht rechts ein Hinweis, keine leere Fläche.
        self._lade_platzhalter(
            self.version_list,
            _("Wähle links eine Datei, um ihre Stände zu sehen."))
        self._stand_eintraege.append(_NICHTS)
        self._update_buttons()

    def _home(self) -> Path:
        """Home des gesicherten Nutzers = Quelle (Ort der Suche nach
        .desktop-Dateien, C2)."""
        return Path(self.engine.config.get("source") or str(Path.home()))

    def _zeige_auswahl(self, eintrag) -> None:
        """Füllt die rechte Seite (1c): aktueller Stand zuerst, dann
        ältere Stände und Papierkorb, neueste zuerst."""
        self._auswahl = eintrag
        while (row := self.version_list.get_first_child()) is not None:
            self.version_list.remove(row)
        self._stand_eintraege = []
        if eintrag.typ == "datei" and eintrag.satz:
            # C2: lesbarer Programmname statt Flatpak-Kennung.
            self.satz_text.set_label(datenbank_hinweis(
                _programmname_aus_pfad(eintrag.rel, self._home())))
            self.satz_hinweis.set_visible(True)
        else:
            self.satz_hinweis.set_visible(False)
        if eintrag.typ in ("ordner", "programmdaten"):
            self.rechts_titel.set_label(eintrag.name)
            self._lade_platzhalter(
                self.version_list,
                _("Wähle links eine Datei, um ihre Stände zu sehen."),
            )
            self._stand_eintraege.append(_NICHTS)
            self._update_buttons()
            return
        self.rechts_titel.set_label(eintrag.name)
        self._auswahl_nr += 1
        lauf = self._auswahl_nr
        self._lade_platzhalter(self.version_list, _("Stände werden geladen …"))

        if eintrag.typ == "baustein":
            def arbeit():
                # Hintergrund – kein GUI-Zugriff!
                return (
                    "baustein",
                    len(self.engine.preset_backup_files(eintrag.rel)),
                    self.engine.preset_versions(eintrag.rel),
                    eintrag.name,
                )
        else:
            def arbeit():
                return ("datei",
                        self.engine.wiederherstellung_staende(eintrag.rel))

        def fertig(daten) -> bool:
            if lauf != self._auswahl_nr:
                return False  # veraltet – Auswahl hat sich geändert
            while (row := self.version_list.get_first_child()) is not None:
                self.version_list.remove(row)
            self._stand_eintraege = []
            if daten[0] == "baustein":
                _art, aktuell, versionen, name = daten
                if aktuell:
                    self._append_stamp_row(
                        _("Letzte Sicherung"),
                        ngettext(
                            "{anzahl} Datei · aktueller Stand im "
                            "Sicherungsordner",
                            "{anzahl} Dateien · aktueller Stand im "
                            "Sicherungsordner",
                            aktuell).format(anzahl=aktuell))
                    self._stand_eintraege.append(None)  # = letzte Sicherung
                for stempel, zeitpunkt, anzahl in versionen:
                    # Übersetzer: strftime-Format (Datum und Uhrzeit).
                    stamp = zeitpunkt.strftime(_("%d.%m.%Y %H:%M"))
                    self._append_stamp_row(
                        _("Stand vom {zeitpunkt}").format(zeitpunkt=stamp),
                        ngettext("{anzahl} Datei · {name}",
                                 "{anzahl} Dateien · {name}",
                                 anzahl).format(anzahl=anzahl, name=name))
                    self._stand_eintraege.append(stempel)
            else:
                _art, eintraege = daten
                for entry in eintraege:
                    # 0.2.11 (C5): links der Zeitpunkt, rechts Art und
                    # Größe („<Text> · <Größe>"). Die Art-Beschriftung
                    # kommt aus der reinen Funktion in
                    # crosswalk.wiederherstellung – keine Zweitlogik
                    # hier, damit Anzeige und Vorauswahl dieselbe
                    # Regel teilen.
                    art = stand_art_text(entry, eintraege)
                    self._append_stamp_row(
                        _stempel_kurz(entry.timestamp),
                        f"{art} · {human_size(entry.size)}",
                    )
                    self._stand_eintraege.append(entry)
            if not self._stand_eintraege:
                self._append_leer_row()
            elif daten[0] == "datei":
                self._vorauswahl_stand()
            self._update_buttons()
            return False

        def faden() -> None:
            try:
                daten = arbeit()
            except Exception:  # noqa: BLE001 – Anzeige darf nicht hängen
                log.exception(_("Wiederherstellung: Stände laden fehlgeschlagen."))
                daten = ("datei", [])
            GLib.idle_add(fertig, daten)

        threading.Thread(
            target=faden, name="crosswalk-wh-staende", daemon=True
        ).start()

    def _vorauswahl_stand(self) -> None:
        """4c: Beim Wählen einer Datei ist rechts sofort ein Stand
        vorgewählt. 0.2.11 (C5): Die Regel steckt ausschließlich in
        der reinen Funktion ``wiederherstellung.vorauswahl_index`` –
        bei gelöschten Dateien ist das der jüngste Papierkorb-Eintrag
        (der letzte Inhalt vor dem Löschen), sonst der neueste ältere
        Stand bzw. der aktuelle Stand. Gefahrlos, weil vor dem
        Wiederherstellen immer der Bestätigungsdialog kommt."""
        # ``_stand_eintraege`` enthält im Datei-Zweig genau die
        # Einträge aus ``wiederherstellung_staende`` – Reihenfolge
        # und Objekte identisch, der Index passt daher 1:1 auf die
        # Zeilen der Liste.
        wahl = vorauswahl_index(self._stand_eintraege)
        if wahl is not None:
            row = self.version_list.get_row_at_index(wahl)
            if row is not None:
                self.version_list.select_row(row)

    def _append_stamp_row(self, titel_text: str, detail_text: str) -> None:
        row = Gtk.ListBoxRow()
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(10)
        box.set_margin_end(10)
        title = Gtk.Label(label=titel_text, xalign=0.0, hexpand=True)
        detail = Gtk.Label(label=detail_text, xalign=1.0)
        detail.add_css_class("dim-label")
        box.append(title)
        box.append(detail)
        row.set_child(box)
        self.version_list.append(row)

    def _append_leer_row(self) -> None:
        row = Gtk.ListBoxRow(activatable=False, selectable=False)
        row.set_child(Gtk.Label(label=_("Keine Stände vorhanden."),
                                xalign=0.0, margin_top=8,
                                margin_bottom=8, margin_start=10))
        self.version_list.append(row)
        self._stand_eintraege.append(_NICHTS)

    def _selected_stand(self) -> tuple[bool, object]:
        """(gewählt, wert): wert ist VersionInfo, Stempel-String oder
        None (= „Letzte Sicherung" eines Bausteins)."""
        row = self.version_list.get_selected_row()
        if row is None:
            return False, None
        idx = row.get_index()
        if 0 <= idx < len(self._stand_eintraege):
            zelle = self._stand_eintraege[idx]
            if zelle is _NICHTS:
                return False, None
            return True, zelle
        return False, None

    def _update_buttons(self) -> None:
        eintrag = self._auswahl
        gewaehlt, _wert = self._selected_stand()
        self.btn_restore.set_sensitive(
            eintrag is not None
            and eintrag.typ in ("datei", "baustein")
            and gewaehlt
        )
        self.btn_show.set_sensitive(
            eintrag is not None and eintrag.typ == "datei")

    # ------------------------------------------------------------ Aktionen
    def _on_restore(self, _btn) -> None:
        eintrag = self._auswahl
        gewaehlt, wert = self._selected_stand()
        if eintrag is None or not gewaehlt:
            return
        if eintrag.typ == "baustein":
            self._restore_preset(eintrag.rel, wert)
        else:
            self._restore_datei(eintrag, wert)

    def _restore_datei(self, eintrag, entry) -> None:
        """1e: Wiederherstellen immer am Originalort – ohne Zielort-
        Auswahl. Der Bestätigungsdialog hat zwei Varianten (Datei ist
        noch da / fehlt lokal) und warnt bei Programm-Datenbanken
        zusätzlich vor dem laufenden Programm (3c)."""
        rel = eintrag.rel
        quelle = Path(self.engine.config.get("source"))
        lokal_vorhanden = (quelle / rel).exists()  # lokale Platte
        if entry.timestamp is not None:
            zeit = entry.timestamp.strftime(_("%d.%m.%Y %H:%M"))
            was = (
                _("den aktuellen Stand vom {zeitpunkt}")
                .format(zeitpunkt=zeit)
                if entry.kind == "aktuell"
                else _("den Stand vom {zeitpunkt}").format(zeitpunkt=zeit)
            )
        else:
            was = _("den aktuellen Stand im Sicherungsordner")
        if lokal_vorhanden:
            body = (
                _("Die Datei wird durch {was} ersetzt. Der jetzige "
                  "Stand bleibt als älterer Stand erhalten.")
                .format(was=was)
            )
        else:
            body = _("Die Datei wird an ihrem ursprünglichen Ort "
                     "wiederhergestellt.")
        if eintrag.satz:
            programm = _programmname_aus_pfad(rel, self._home())
            if programm:
                hinweis = (
                    _("„{name}“ ist eine Programm-Datenbank. Beende "
                      "„{programm}“ vorher vollständig – sonst "
                      "überschreibt das Programm den wiederhergestellten "
                      "Stand sofort wieder.").format(
                        name=eintrag.name, programm=programm)
                )
            else:
                hinweis = _(
                    "„{name}“ ist eine Programm-Datenbank. Beende das "
                    "dazugehörige Programm vorher vollständig – sonst "
                    "überschreibt es den wiederhergestellten Stand "
                    "sofort wieder.").format(name=eintrag.name)
            body += "\n\n" + hinweis

        def on_answer(response: str) -> None:
            if response != compat.RESPONSE_OK:
                return
            betroffen = self.engine.wiederherstellen(rel, entry)
            if betroffen:
                self.window_.show_toast(
                    _("Wiederhergestellt – die Datei wird gleich wieder "
                    "gesichert.")
                )
            else:
                self.window_.show_toast(
                    _("Wiederherstellen hat nicht geklappt – Details stehen "
                    "im Protokoll."))
            self.refresh()

        compat.show_alert(
            self.window_,
            _("„{name}“ wiederherstellen?").format(name=eintrag.name),
            body,
            [
                (compat.RESPONSE_CANCEL, _("Abbrechen"), ""),
                (compat.RESPONSE_OK, _("Wiederherstellen"), "suggested"),
            ],
            on_answer,
        )

    # ------------------------------------------- Baustein (Abschnitt 4.4)
    def _programm_laeuft(self, prozess: str) -> bool:
        if not prozess:
            return False
        try:
            return subprocess.run(
                ["pgrep", "-x", prozess],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=5,
            ).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def _restore_preset(self, preset_id: str, stempel: str | None) -> None:
        preset = _presets.get_preset(preset_id)
        if not preset:
            return
        prozess = preset.get("prozess") or ""

        def pruefen_und_fragen() -> None:
            if self._programm_laeuft(prozess):
                # Erst beenden – sonst überschreibt das laufende
                # Programm die wiederhergestellten Daten sofort wieder.
                def erneut(response: str) -> None:
                    if response == "retry":
                        pruefen_und_fragen()

                compat.show_alert(
                    self.window_,
                    _("{name} ist noch geöffnet").format(
                        name=_(preset["name"])),
                    _("Bitte das Programm zuerst vollständig beenden – "
                    "sonst überschreibt es die wiederhergestellten "
                    "Daten sofort wieder."),
                    [
                        (compat.RESPONSE_CANCEL, _("Abbrechen"), ""),
                        ("retry", _("Erneut prüfen"), "suggested"),
                    ],
                    erneut,
                    default="retry",
                )
                return
            self._confirm_preset_restore(preset, stempel)

        pruefen_und_fragen()

    def _confirm_preset_restore(
            self, preset: dict, stempel: str | None) -> None:
        if stempel is None:
            zeit = _("die letzte Sicherung")
            stand_text = _("Alle Dateien dieses Bausteins werden so "
                           "wiederhergestellt, wie sie aktuell im "
                           "Sicherungsordner liegen.")
        else:
            # 0.2.3 (Abschnitt 2a): Kollisions-Stempel („…-1") über
            # die gemeinsame Zerlegefunktion lesen.
            zerlegt = parse_stempel(stempel)
            zeit = (
                _("den Stand vom {zeitpunkt}").format(
                    zeitpunkt=zerlegt[0].strftime(_("%d.%m.%Y %H:%M")))
                if zerlegt
                else _("den gewählten Stand")
            )
            stand_text = _(
                "Alle Dateien dieses Bausteins werden auf {zeitpunkt} "
                "zurückgesetzt. Der aktuelle Stand bleibt als ältere "
                "Version erhalten.").format(zeitpunkt=zeit)

        def on_answer(response: str) -> None:
            if response != compat.RESPONSE_OK:
                return
            anzahl, probleme = self.engine.restore_preset(
                preset["id"], stempel)
            if probleme:
                compat.show_alert(
                    self.window_,
                    _("Wiederherstellung mit Hinweisen abgeschlossen"),
                    ngettext("{anzahl} Datei wiederhergestellt.",
                             "{anzahl} Dateien wiederhergestellt.",
                             anzahl).format(anzahl=anzahl)
                    + "\n\n" + "\n".join(probleme[:5]),
                    [(compat.RESPONSE_CANCEL, _("OK"), "")],
                    lambda _r: None,
                )
            else:
                # H2: Nur das nennen, was wirklich passiert ist – die
                # Arbeitsplatz-Einstellungen nur, wenn sie auch
                # eingespielt wurden.
                nachricht = ngettext(
                    "{name}: {anzahl} Datei auf {zeitpunkt} "
                    "zurückgesetzt.",
                    "{name}: {anzahl} Dateien auf {zeitpunkt} "
                    "zurückgesetzt.",
                    anzahl).format(
                    name=_(preset["name"]), anzahl=anzahl, zeitpunkt=zeit)
                if preset["id"] == "desktop":
                    if self.engine.last_restore_einstellungen:
                        nachricht += _(
                            " Die Arbeitsplatz-Einstellungen wurden "
                            "eingespielt und werden nach der nächsten "
                            "Anmeldung vollständig wirksam."
                        )
                    else:
                        nachricht += _(
                            " Es lag kein Abzug der Arbeitsplatz-"
                            "Einstellungen in diesem Stand – Starter "
                            "und Skripte sind wieder da."
                        )
                self.window_.show_toast(nachricht)
            # 2.1.2/B1: beiseitegelegte bisherige Daten melden und
            # auf Knopfdruck im Dateimanager zeigen.
            self._aufbewahrt_anzeigen(preset)
            self.refresh()

        compat.show_alert(
            self.window_,
            _("{name} wiederherstellen?").format(name=_(preset["name"])),
            stand_text + "\n\n"
            + _("Danach: {hinweis}").format(
                hinweis=_(preset["wiederherstellen_hinweis"])),
            [
                (compat.RESPONSE_CANCEL, _("Abbrechen"), ""),
                (compat.RESPONSE_OK, _("Wiederherstellen"), "suggested"),
            ],
            on_answer,
        )

    def _aufbewahrt_anzeigen(self, preset: dict) -> None:
        """2.1.2/B1: Nach einer Baustein-Wiederherstellung melden, wo
        die bisherigen Daten dieses Rechners aufbewahrt liegen – mit
        Knopf „Ordner öffnen"."""
        orte = list(self.engine.last_restore_aufbewahrt)
        if not orte:
            return

        def on_answer(response: str) -> None:
            if response == "open":
                open_path_async(
                    self.window_, orte[0],
                    fail_hint=_("Der Aufbewahrungsordner ließ sich nicht "
                                "öffnen."))

        compat.show_alert(
            self.window_,
            _("{name} wurde wiederhergestellt").format(
                name=_(preset["name"])),
            _("Deine bisherigen Daten auf diesem Rechner wurden nicht "
              "gelöscht, sondern aufbewahrt unter:\n{orte}\n\nWenn du sie "
              "nicht mehr brauchst, kannst du sie unter „Einstellungen → "
              "Erweitert: Aufbewahrte Daten“ entfernen.").format(
                orte="\n".join(str(ort) for ort in orte[:3])),
            [
                (compat.RESPONSE_CANCEL, _("OK"), ""),
                ("open", _("Ordner öffnen"), "suggested"),
            ],
            on_answer,
        )

    def _on_show(self, _btn) -> None:
        eintrag = self._auswahl
        if eintrag is None or eintrag.typ != "datei":
            return
        rel = eintrag.rel
        gewaehlt, entry = self._selected_stand()
        target = self.engine.config.get("target", "")
        folder = (
            entry.file.parent if gewaehlt and entry is not None
            else Path(target) / Path(rel).parent
        )
        open_path_async(self.window_, folder)


# ---------------------------------------------------------------------------
# Ausschluss-Muster (eingebettet in Einstellungen → Erweitert)
# ---------------------------------------------------------------------------
class ExcludesSection:
    """Ausschlussmuster verwalten – nur unter „Erweitert“ sichtbar.

    Liefert PreferencesGroups, die die Einstellungsseite einbettet."""

    def __init__(self, engine: SyncEngine, window):
        self.engine = engine
        self.window_ = window

        self.group = Adw.PreferencesGroup(
            title=_("Erweitert: Ausgeschlossene Dateien"),
            description=(
                _("Muster für Dateien, die nicht gesichert werden – z. B. "
                "„Downloads/tmp/*“ oder „*.part“. Normalerweise ist hier "
                "nichts zu tun: Versteckte Programmdaten bleiben "
                "automatisch außen vor.")
            ),
        )
        self._pattern_rows: list[Adw.ActionRow] = []

        # M3: Einmaliger Hinweis bei Nutzerlisten mit Alt-Relikten
        # (*/.git/*, */Cache/* aus der 1.5.x-Standardliste).
        self.hint_group: Adw.PreferencesGroup | None = None
        if engine.config.get("excludes_hint_pending"):
            self.hint_group = Adw.PreferencesGroup()
            hinweis = Adw.ActionRow(
                title=_("Es gibt eine verbesserte Standardliste"),
                subtitle=(
                    _("Deine Ausschluss-Liste stammt noch aus einer "
                    "früheren Version und schließt u. a. die Projekt-"
                    "Historie (.git) und Ordner namens „Cache“ aus. "
                    "Die verbesserte Liste nimmt beides wieder auf – "
                    "eigene Muster gehen dabei verloren.")
                ),
            )
            hinweis.set_subtitle_lines(5)
            knoepfe = Gtk.Box(
                orientation=Gtk.Orientation.HORIZONTAL, spacing=8,
                valign=Gtk.Align.CENTER)
            uebernehmen = Gtk.Button(label=_("Übernehmen"))
            uebernehmen.add_css_class("suggested-action")
            uebernehmen.connect("clicked", self._on_hint_accept)
            behalten = Gtk.Button(label=_("Meine Liste behalten"))
            behalten.connect("clicked", self._on_hint_dismiss)
            knoepfe.append(uebernehmen)
            knoepfe.append(behalten)
            hinweis.add_suffix(knoepfe)
            self.hint_group.add(hinweis)

        self.add_group = Adw.PreferencesGroup()
        self.edit_pattern = Adw.EntryRow(
            title=_("Neues Muster (z. B. Downloads/tmp/*)"))
        add_btn = Gtk.Button(label=_("Hinzufügen"), valign=Gtk.Align.CENTER)
        add_btn.add_css_class("suggested-action")
        add_btn.connect("clicked", self._on_add)
        self.edit_pattern.add_suffix(add_btn)
        self.edit_pattern.connect("entry-activated", lambda _e: self._on_add())
        self.add_group.add(self.edit_pattern)
        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        btn_row.set_margin_top(10)
        btn_row.set_margin_bottom(6)
        btn_defaults = Gtk.Button(label=_("Standard wiederherstellen"))
        btn_defaults.connect("clicked", self._on_defaults)
        btn_save = Gtk.Button(label=_("Muster speichern"))
        btn_save.add_css_class("suggested-action")
        btn_save.connect("clicked", self._on_save)
        btn_row.append(btn_defaults)
        btn_row.append(btn_save)
        self.add_group.add(btn_row)

        self.groups = (
            [self.hint_group, self.group, self.add_group]
            if self.hint_group is not None
            else [self.group, self.add_group]
        )
        self._rebuild(engine.config.get("excludes", []))

    # ------------------------------------------------------------ M3-Hinweis
    def _hinweis_schliessen(self) -> None:
        """Hinweis gilt als beantwortet – er kommt nicht wieder."""
        self.engine.config.set("excludes_hint_pending", False)
        self.engine.config.save()
        if self.hint_group is not None:
            self.hint_group.set_visible(False)
            self.hint_group = None

    def _on_hint_accept(self, _btn) -> None:
        from ..config import DEFAULT_EXCLUDES

        self.engine.config.set("excludes", list(DEFAULT_EXCLUDES))
        self._rebuild(list(DEFAULT_EXCLUDES))
        self._hinweis_schliessen()
        self.engine.config.save()
        self.engine.reload_config()
        self.window_.show_toast(_("Verbesserte Standardliste übernommen."))

    def _on_hint_dismiss(self, _btn) -> None:
        self._hinweis_schliessen()
        self.window_.show_toast(_("Deine Liste bleibt, wie sie ist."))

    # ------------------------------------------------------------ Liste
    def _patterns(self) -> list[str]:
        return [row.get_title() for row in self._pattern_rows]

    def _rebuild(self, patterns: list) -> None:
        for row in self._pattern_rows:
            self.group.remove(row)
        self._pattern_rows = []
        for pattern in patterns:
            self._append_row(pattern)

    def _append_row(self, pattern: str) -> None:
        row = Adw.ActionRow(title=pattern)
        remove = Gtk.Button(icon_name="user-trash-symbolic",
                            valign=Gtk.Align.CENTER)
        remove.add_css_class("flat")
        remove.set_tooltip_text(_("Muster entfernen"))
        remove.connect("clicked", lambda _b: self._remove_row(row))
        row.add_suffix(remove)
        self.group.add(row)
        self._pattern_rows.append(row)

    def _remove_row(self, row) -> None:
        self.group.remove(row)
        self._pattern_rows.remove(row)

    # ------------------------------------------------------------ Aktionen
    def _on_add(self, _btn=None) -> None:
        text = self.edit_pattern.get_text().strip()
        if text and text not in self._patterns():
            self._append_row(text)
        self.edit_pattern.set_text("")

    def _on_defaults(self, _btn) -> None:
        self._rebuild(list(DEFAULT_EXCLUDES))
        self.window_.show_toast(
            _("Standardmuster geladen – bitte noch „Muster speichern“ drücken."))

    def _on_save(self, _btn) -> None:
        self.engine.config.set("excludes", self._patterns())
        self.engine.config.save()
        self.engine.reload_config()
        self.window_.show_toast(_("Ausschlüsse gespeichert."))


# ---------------------------------------------------------------------------
# Seite 5: Einstellungen
# ---------------------------------------------------------------------------
class SettingsPage:
    """Verhalten und Erscheinungsbild einstellen."""

    # 0.3.0 (A4): N_ – die Konstanten bleiben deutsche Schlüssel, die
    # Anzeige übersetzt beim Befüllen des ComboRow-Modells.
    THEME_LABELS = [N_("Systemeinstellung"), N_("Hell"), N_("Dunkel")]
    THEME_VALUES = ["system", "light", "dark"]
    # 0.3.0 (A4): „system" + die vier Sprachcodes aus i18n.
    SPRACH_WERTE = ["system", *SPRACHEN]

    def __init__(self, engine: SyncEngine, window):
        self.engine = engine
        self.window_ = window
        cfg = engine.config

        page = Adw.PreferencesPage()
        self.widget = page

        # --- Sicherungsordner (normaler Bereich, ganz oben) --------------
        self.target_section = TargetSection(engine, window)
        for gruppe in self.target_section.groups:
            page.add(gruppe)

        # --- Gelöschte Dateien -------------------------------------------
        del_group = Adw.PreferencesGroup(
            title=_("Gelöschte Dateien"),
            description=(
                _("Was soll mit Dateien passieren, die du auf dem Notebook "
                "löschst?")
            ),
        )
        page.add(del_group)
        mode = cfg.get("delete_mode", DELETE_MODE_TRASH)
        self.check_trash = Gtk.CheckButton()
        self.check_trash.set_active(mode != DELETE_MODE_KEEP)
        row_trash = Adw.ActionRow(
            title=_("In den Papierkorb auf dem Netzlaufwerk verschieben"),
            subtitle=(
                _("Empfohlen: Gelöschte Dateien bleiben noch eine Weile auf "
                "dem Netzlaufwerk erhalten und lassen sich wiederherstellen.")
            ),
        )
        row_trash.set_subtitle_lines(3)
        row_trash.add_prefix(self.check_trash)
        row_trash.set_activatable_widget(self.check_trash)
        self.check_keep = Gtk.CheckButton()
        self.check_keep.set_group(self.check_trash)
        self.check_keep.set_active(mode == DELETE_MODE_KEEP)
        row_keep = Adw.ActionRow(
            title=_("Auf dem Netzlaufwerk behalten"),
            subtitle=(
                _("Gelöschte Dateien bleiben dauerhaft auf dem Netzlaufwerk "
                "bestehen. Vorsicht: Das kann den Sicherungsordner auf "
                "Dauer aufblähen.")
            ),
        )
        row_keep.set_subtitle_lines(3)
        row_keep.add_prefix(self.check_keep)
        row_keep.set_activatable_widget(self.check_keep)
        del_group.add(row_trash)
        del_group.add(row_keep)

        # --- Ältere Stände & Papierkorb ------------------------------------
        ver_group = Adw.PreferencesGroup(title=_("Ältere Stände und Papierkorb"))
        page.add(ver_group)
        self.spin_versions, self.adj_versions = compat.make_spin_row(
            _("Ältere Stände aufbewahren (Tage)"),
            _("Alle Stände der letzten 24 Stunden bleiben erhalten, "
            "von jedem älteren Tag innerhalb dieser Frist die jeweils "
            "letzte Fassung. Der letzte ältere Stand einer Datei bleibt "
            "immer erhalten – bei gelöschten Dateien bis zum Ende der "
            "Papierkorb-Frist (0 = ältere Stände nicht ausdünnen)."),
            0, 365, int(cfg.get("version_days", 14)),
        )
        self.spin_trash, self.adj_trash = compat.make_spin_row(
            _("Papierkorb leeren nach"),
            _("Gelöschte Dateien im Papierkorb werden nach so vielen Tagen "
            "endgültig entfernt."),
            1, 365, cfg.get("trash_days", 30),
        )
        ver_group.add(self.spin_versions)
        ver_group.add(self.spin_trash)

        # --- Verhalten ------------------------------------------------------
        beh_group = Adw.PreferencesGroup(title=_("Verhalten"))
        page.add(beh_group)
        self.spin_settle, self.adj_settle = compat.make_spin_row(
            _("Wartezeit nach Änderung (Sekunden)"),
            _("Nach dieser Ruhepause wird eine geänderte Datei übertragen. "
            "Verhindert halbe Dateien beim Speichern."),
            1, 60, cfg.get("settle_seconds", 4),
        )
        beh_group.add(self.spin_settle)

        self.combo_theme = Adw.ComboRow(
            title=_("Erscheinungsbild"),
            subtitle=_("Hell, dunkel oder der Systemeinstellung folgen."),
        )
        self.combo_theme.set_model(
            Gtk.StringList.new([_(text) for text in self.THEME_LABELS]))
        try:
            idx = self.THEME_VALUES.index(cfg.get("theme", "system"))
        except ValueError:
            idx = 0
        self.combo_theme.set_selected(idx)
        self.combo_theme.connect("notify::selected", self._on_theme_changed)
        beh_group.add(self.combo_theme)

        # 0.3.0 (A4): Sprache der Oberfläche. Die Sprachnamen stehen
        # immer in ihrer eigenen Sprache (Endonyme), nur „Systemsprache"
        # folgt der Übersetzung. Wirkt nach Neustart von Crosswalk.
        self.combo_sprache = Adw.ComboRow(
            title=_("Sprache"),
            subtitle=_("Wird beim nächsten Start von Crosswalk wirksam."),
        )
        self.combo_sprache.set_model(Gtk.StringList.new([
            _(SPRACH_NAMEN["system"]),
            SPRACH_NAMEN["de"],
            SPRACH_NAMEN["en"],
            SPRACH_NAMEN["fr"],
            SPRACH_NAMEN["es"],
        ]))
        try:
            sidx = self.SPRACH_WERTE.index(cfg.get("sprache", "system"))
        except ValueError:
            sidx = 0
        self.combo_sprache.set_selected(sidx)
        self.combo_sprache.connect(
            "notify::selected", self._on_sprache_changed)
        beh_group.add(self.combo_sprache)

        self.row_autostart, self.switch_autostart = compat.make_switch_row(
            _("Automatisch mit dem Notebook starten"),
            _("Crosswalk startet im Hintergrund und meldet sich im "
            "Systembereich."),
            autostart.is_enabled(),
        )
        self.switch_autostart.connect("notify::active", self._on_autostart)
        beh_group.add(self.row_autostart)

        # --- Erweitert: Sonderfall eigener Ordner --------------------------
        adv_mode = Adw.PreferencesGroup(
            title=_("Erweitert: Was gesichert wird"),
            description=(
                _("Normalerweise sichert Crosswalk deinen persönlichen "
                "Ordner. Der Sonderfall ist für besondere Situationen "
                "gedacht – z. B. genau ein Projektordner.")
            ),
        )
        page.add(adv_mode)
        folder_mode = cfg.get("selection_mode", "home_smart") == "folder"
        self.row_folder_mode, self.switch_folder_mode = compat.make_switch_row(
            _("Nur einen selbst gewählten Ordner sichern"),
            _("Schaltet die Übersicht „Was wird gesichert“ aus. Stattdessen "
            "wird genau der unten eingetragene Ordner gesichert."),
            folder_mode,
        )
        self.switch_folder_mode.connect(
            "notify::active", self._on_folder_mode_toggled)
        adv_mode.add(self.row_folder_mode)
        self.edit_source = Adw.EntryRow(
            title=_("Zu sichernder Ordner (nur Sonderfall)"))
        self.edit_source.set_text(
            cfg.get("source") or str(Path.home()))
        browse_src = Gtk.Button(label=_("Durchsuchen …"), valign=Gtk.Align.CENTER)
        browse_src.connect(
            "clicked",
            lambda _b: _choose_folder(
                self.window_, _("Zu sichernden Ordner wählen"),
                lambda p: self.edit_source.set_text(p),
            ),
        )
        self.edit_source.add_suffix(browse_src)
        self.edit_source.set_sensitive(folder_mode)
        adv_mode.add(self.edit_source)

        # --- Erweitert: Prüfpunkt & Markierungsdateien ----------------------
        adv_net = Adw.PreferencesGroup(title=_("Erweitert: Netzlaufwerk-Prüfung"))
        page.add(adv_net)
        self.edit_mount = Adw.EntryRow(
            title=_("Prüfpunkt (Mountpunkt, z. B. /mnt/nas/home)"))
        self.edit_mount.set_text(cfg.get("expected_mount") or "")
        auto_btn = Gtk.Button(label=_("Automatisch"), valign=Gtk.Align.CENTER)
        auto_btn.connect("clicked", self._on_detect_mount)
        self.edit_mount.add_suffix(auto_btn)
        adv_net.add(self.edit_mount)
        self.row_nobackup, self.switch_nobackup = compat.make_switch_row(
            _("Markierungsdateien beachten (.nobackup)"),
            _("Ordner mit einer Datei namens „.nobackup“ oder "
            "„CACHEDIR.TAG“ werden nicht gesichert."),
            bool(cfg.get("respect_nobackup", True)),
        )
        adv_net.add(self.row_nobackup)

        # --- Erweitert: Aufräumen -------------------------------------------
        adv_clean = Adw.PreferencesGroup(
            title=_("Erweitert: Aufräumen"),
            description=(
                _("Daten, die früher gesichert wurden, aber nicht mehr zur "
                "Auswahl gehören (z. B. Überreste älterer Versionen), "
                "bleiben liegen, bis du sie hier aufräumst. Sie wandern "
                "in den Papierkorb auf dem Netzlaufwerk – nichts wird "
                "endgültig gelöscht.")
            ),
        )
        page.add(adv_clean)
        clean_row = Adw.ActionRow(
            title=_("Nicht mehr ausgewählte Daten im Sicherungsordner aufräumen"))
        self.btn_cleanup = Gtk.Button(
            label=_("Aufräumen …"), valign=Gtk.Align.CENTER)
        self.btn_cleanup.connect("clicked", self._on_cleanup)
        clean_row.add_suffix(self.btn_cleanup)
        adv_clean.add(clean_row)

        # --- Erweitert: Baustein-Stände (M1) ---------------------------------
        adv_preset = Adw.PreferencesGroup(
            title=_("Erweitert: Baustein-Stände"),
            description=(
                _("Programmdaten (Browser, E-Mail und Co.) ändern sich oft. "
                "Ihre älteren Stände werden zeitbasiert ausgedünnt: Die "
                "letzten 24 Stunden bleiben vollständig erhalten, danach "
                "ein Stand pro Tag. Gewöhnliche Dateien folgen der "
                "Tages-Regel aus „Ältere Stände und Papierkorb“ (oben).")
            ),
        )
        page.add(adv_preset)
        self.spin_baustein_tage, self.adj_baustein = compat.make_spin_row(
            _("Baustein-Stände behalten für (Tage)"),
            _("Nach so vielen Tagen werden ältere Stände von Programmdaten "
            "entfernt."),
            1, 90, int(cfg.get("baustein_tage", 14)),
        )
        adv_preset.add(self.spin_baustein_tage)
        # 0.2.2 (Befund 7c): Mindestabstand zwischen zwei Sicherungen
        # derselben Programmdaten – der letzte Stand geht nie verloren.
        self.spin_preset_intervall, self.adj_preset_intervall = (
            compat.make_spin_row(
                _("Programmdaten höchstens alle … Minuten sichern"),
                _("Programmdaten ändern sich ständig. Damit nicht jede "
                "Kleinigkeit sofort gesichert wird, wartet Crosswalk "
                "diesen Abstand ab – der letzte Stand kommt immer an. "
                "0 = sofort."),
                0, 720,
                int(cfg.get("preset_min_interval_seconds", 900)) // 60,
            )
        )
        adv_preset.add(self.spin_preset_intervall)

        # --- Erweitert: Ausschluss-Muster ------------------------------------
        self.excludes_section = ExcludesSection(engine, window)
        for gruppe in self.excludes_section.groups:
            page.add(gruppe)

        # --- Erweitert: Aufbewahrte Daten (2.1.2/B1) ---------------------
        adv_keep = Adw.PreferencesGroup(
            title=_("Erweitert: Aufbewahrte Daten"),
            description=(
                _("Beim Wiederherstellen von Programmdaten bewahrt "
                "Crosswalk die bisherigen Daten dieses Rechners auf "
                "statt sie zu löschen. Wenn du sie nicht mehr brauchst, "
                "kannst du sie hier entfernen.")
            ),
        )
        page.add(adv_keep)
        self.row_aufbewahrt = Adw.ActionRow(title=_("Aufbewahrte Daten"))
        self.btn_aufbewahrt_loeschen = Gtk.Button(
            label=_("Aufbewahrte Daten löschen …"), valign=Gtk.Align.CENTER)
        self.btn_aufbewahrt_loeschen.add_css_class("destructive-action")
        self.btn_aufbewahrt_loeschen.connect(
            "clicked", self._on_aufbewahrt_loeschen)
        self.row_aufbewahrt.add_suffix(self.btn_aufbewahrt_loeschen)
        adv_keep.add(self.row_aufbewahrt)
        self._refresh_aufbewahrungen()

        # --- Bearbeitungsstand verfolgen (2.1.2/B6) ---------------------
        #: True, sobald der Nutzer ein Formularfeld angefasst hat, ohne
        #: zu speichern – refresh() überschreibt dann nichts.
        self._bearbeitet = False
        for widget, signal in (
            (self.check_trash, "toggled"),
            (self.edit_source, "changed"),
            (self.edit_mount, "changed"),
        ):
            widget.connect(signal, self._als_bearbeitet)
        for schalter in (self.switch_folder_mode, self.switch_nobackup):
            schalter.connect("notify::active", self._als_bearbeitet)
        for adjustment in (
            self.adj_versions, self.adj_trash, self.adj_settle,
            self.adj_baustein, self.adj_preset_intervall,
        ):
            adjustment.connect("value-changed", self._als_bearbeitet)

        # --- Speichern -------------------------------------------------------
        actions = Adw.PreferencesGroup()
        page.add(actions)
        btn_save = Gtk.Button(label=_("Einstellungen speichern"))
        btn_save.add_css_class("suggested-action")
        btn_save.set_margin_top(6)
        btn_save.connect("clicked", self._on_save)
        actions.add(btn_save)
        version_label = Gtk.Label(
            label=_("{name} {version} · läuft nativ auf diesem System")
            .format(name=APP_NAME, version=__version__))
        version_label.add_css_class("dim-label")
        version_label.add_css_class("caption")
        version_label.set_margin_top(10)
        actions.add(version_label)

    # ------------------------------------------------------------ Anzeige
    def _als_bearbeitet(self, *_args) -> None:
        self._bearbeitet = True

    def refresh(self) -> None:
        """Alle angezeigten Werte aus der aktuellen Konfiguration neu
        laden (2.1.2/B6): Jeder Reiter zeigt beim Anzeigen den Stand
        der Konfiguration. Ungespeicherte Eingaben des Nutzers bleiben
        unangetastet."""
        cfg = self.engine.config
        self.target_section.refresh()
        self._refresh_aufbewahrungen()
        # Sofort wirksame Anzeigen stimmen immer mit dem Stand überein:
        self.switch_autostart.handler_block_by_func(self._on_autostart)
        self.switch_autostart.set_active(autostart.is_enabled())
        self.switch_autostart.handler_unblock_by_func(self._on_autostart)
        if self._bearbeitet:
            return  # ungespeicherte Eingaben nicht überschreiben
        mode = cfg.get("delete_mode", DELETE_MODE_TRASH)
        self.check_trash.set_active(mode != DELETE_MODE_KEEP)
        self.adj_versions.set_value(int(cfg.get("version_days", 14)))
        self.adj_trash.set_value(int(cfg.get("trash_days", 30)))
        self.adj_settle.set_value(int(cfg.get("settle_seconds", 4)))
        self.adj_baustein.set_value(int(cfg.get("baustein_tage", 14)))
        self.adj_preset_intervall.set_value(
            int(cfg.get("preset_min_interval_seconds", 900)) // 60)
        try:
            idx = self.THEME_VALUES.index(cfg.get("theme", "system"))
        except ValueError:
            idx = 0
        self.combo_theme.handler_block_by_func(self._on_theme_changed)
        self.combo_theme.set_selected(idx)
        self.combo_theme.handler_unblock_by_func(self._on_theme_changed)
        self.combo_sprache.handler_block_by_func(self._on_sprache_changed)
        try:
            sidx = self.SPRACH_WERTE.index(cfg.get("sprache", "system"))
        except ValueError:
            sidx = 0
        self.combo_sprache.set_selected(sidx)
        self.combo_sprache.handler_unblock_by_func(self._on_sprache_changed)
        folder_mode = cfg.get("selection_mode", "home_smart") == "folder"
        self.switch_folder_mode.set_active(folder_mode)
        self.edit_source.set_sensitive(folder_mode)
        self.edit_source.set_text(cfg.get("source") or str(Path.home()))
        self.edit_mount.set_text(cfg.get("expected_mount") or "")
        self.switch_nobackup.set_active(
            bool(cfg.get("respect_nobackup", True)))
        self._bearbeitet = False  # das Befüllen selbst zählt nicht

    def _refresh_aufbewahrungen(self) -> None:
        anzahl, groesse = self.engine.aufbewahrungen_info()
        if anzahl:
            self.row_aufbewahrt.set_subtitle(
                ngettext("{anzahl} Datei · {groesse}",
                         "{anzahl} Dateien · {groesse}", anzahl)
                .format(anzahl=fmt_count(anzahl),
                        groesse=human_size(groesse)))
        else:
            self.row_aufbewahrt.set_subtitle(_("Keine vorhanden"))
        self.btn_aufbewahrt_loeschen.set_sensitive(anzahl > 0)

    def _on_aufbewahrt_loeschen(self, _btn) -> None:
        anzahl, groesse = self.engine.aufbewahrungen_info()
        if not anzahl:
            return

        def on_answer(response: str) -> None:
            if response != compat.RESPONSE_OK:
                return
            self.engine.aufbewahrungen_loeschen()
            self._refresh_aufbewahrungen()
            self.window_.show_toast(_("Aufbewahrte Daten gelöscht."))

        compat.show_alert(
            self.window_,
            _("Aufbewahrte Daten löschen?"),
            ngettext(
                "Es ist {anzahl} aufbewahrte Datei ({groesse}) vorhanden. "
                "Sie wird endgültig gelöscht – das betrifft nur die beim "
                "Wiederherstellen beiseitegelegten früheren Programmdaten, "
                "nicht deine Sicherung auf dem Netzlaufwerk.",
                "Es sind {anzahl} aufbewahrte Dateien ({groesse}) "
                "vorhanden. Sie werden endgültig gelöscht – das betrifft "
                "nur die beim Wiederherstellen beiseitegelegten früheren "
                "Programmdaten, nicht deine Sicherung auf dem "
                "Netzlaufwerk.",
                anzahl).format(
                anzahl=fmt_count(anzahl), groesse=human_size(groesse)),
            [
                (compat.RESPONSE_CANCEL, _("Abbrechen"), ""),
                (compat.RESPONSE_OK, _("Endgültig löschen"), "destructive"),
            ],
            on_answer,
        )

    # ------------------------------------------------------------ Aktionen
    def _on_folder_mode_toggled(self, switch, _param) -> None:
        self.edit_source.set_sensitive(switch.get_active())

    def _on_detect_mount(self, _btn) -> None:
        target = self.target_section.edit_target.get_text().strip()
        if not target:
            self.window_.show_toast(
                _("Bitte zuerst den Sicherungsordner eintragen."))
            return

        def work() -> None:
            mount = find_mountpoint(target)

            def finish() -> bool:
                if mount:
                    self.edit_mount.set_text(mount)
                    self.window_.show_toast(
                        _("Prüfpunkt erkannt: {mount}").format(mount=mount))
                else:
                    self.window_.show_toast(
                        _("Kein eingehängtes Laufwerk gefunden – ist das "
                        "Netzlaufwerk verbunden?"))
                return False

            GLib.idle_add(finish)

        threading.Thread(target=work, daemon=True).start()

    def _on_cleanup(self, _btn) -> None:
        self.btn_cleanup.set_sensitive(False)
        self.btn_cleanup.set_label(_("Zähle …"))

        def work() -> None:
            try:
                anzahl, groesse = self.engine.unselected_target_overview()
            except OSError:
                anzahl, groesse = 0, 0

            def finish() -> bool:
                self.btn_cleanup.set_sensitive(True)
                self.btn_cleanup.set_label(_("Aufräumen …"))
                if anzahl == 0:
                    self.window_.show_toast(
                        _("Nichts aufzuräumen – der Sicherungsordner enthält "
                        "nur aktuell ausgewählte Daten.")
                    )
                    return False
                self._confirm_cleanup(anzahl, groesse)
                return False

            GLib.idle_add(finish)

        threading.Thread(target=work, daemon=True).start()

    def _confirm_cleanup(self, anzahl: int, groesse: int) -> None:
        def on_answer(response: str) -> None:
            if response != compat.RESPONSE_OK:
                return
            self.engine.request_cleanup_unselected()
            self.window_.show_toast(
                _("Räume auf – die Dateien wandern in den Papierkorb auf "
                "dem Netzlaufwerk.")
            )

        compat.show_alert(
            self.window_,
            _("Nicht mehr ausgewählte Daten aufräumen?"),
            ngettext(
                "Am Sicherungsordner liegt {anzahl} Datei ({groesse}), die "
                "nicht mehr zur Auswahl gehört.\n\nSie wird in den "
                "Papierkorb auf dem Netzlaufwerk verschoben und nach "
                "Ablauf der Papierkorb-Frist endgültig entfernt. Aktuell "
                "ausgewählte Daten bleiben unangetastet.",
                "Am Sicherungsordner liegen {anzahl} Dateien ({groesse}), "
                "die nicht mehr zur Auswahl gehören.\n\nSie werden in den "
                "Papierkorb auf dem Netzlaufwerk verschoben und nach "
                "Ablauf der Papierkorb-Frist endgültig entfernt. Aktuell "
                "ausgewählte Daten bleiben unangetastet.",
                anzahl).format(
                anzahl=fmt_count(anzahl), groesse=human_size(groesse)),
            [
                (compat.RESPONSE_CANCEL, _("Abbrechen"), ""),
                (compat.RESPONSE_OK, _("In den Papierkorb verschieben"),
                 "destructive"),
            ],
            on_answer,
        )

    def _on_theme_changed(self, combo, _param) -> None:
        idx = combo.get_selected()
        if 0 <= idx < len(self.THEME_VALUES):
            theme = self.THEME_VALUES[idx]
            self.window_.apply_theme(theme)
            self.engine.config.set("theme", theme)
            self.engine.config.save()

    def _on_sprache_changed(self, combo, _param) -> None:
        """0.3.0 (A4): Sprachwahl sofort speichern + Hinweis, dass sie
        erst nach dem nächsten Start wirkt."""
        idx = combo.get_selected()
        if 0 <= idx < len(self.SPRACH_WERTE):
            self.engine.config.set("sprache", self.SPRACH_WERTE[idx])
            self.engine.config.save()
            self.window_.show_toast(
                _("Wird beim nächsten Start von Crosswalk wirksam."))

    def _on_autostart(self, switch, _param) -> None:
        desired = switch.get_active()
        ok = autostart.enable() if desired else autostart.disable()
        if not ok:
            self.window_.show_toast(
                _("Autostart konnte nicht geändert werden – siehe Protokoll."))
            switch.handler_block_by_func(self._on_autostart)
            switch.set_active(autostart.is_enabled())
            switch.handler_unblock_by_func(self._on_autostart)

    def _on_save(self, _btn) -> None:
        cfg = self.engine.config
        cfg.set("delete_mode", DELETE_MODE_TRASH
                if self.check_trash.get_active() else DELETE_MODE_KEEP)
        cfg.set("version_days", int(self.adj_versions.get_value()))
        cfg.set("trash_days", int(self.adj_trash.get_value()))
        cfg.set("settle_seconds", int(self.adj_settle.get_value()))
        cfg.set("baustein_tage", int(self.adj_baustein.get_value()))
        # 0.2.2 (Befund 7c): Minuten → Sekunden.
        cfg.set("preset_min_interval_seconds",
                int(self.adj_preset_intervall.get_value()) * 60)
        # Erweitert: Sonderfall, Prüfpunkt, Markierungsdateien
        folder_mode = self.switch_folder_mode.get_active()
        cfg.set("selection_mode", "folder" if folder_mode else "home_smart")
        quelle = self.edit_source.get_text().strip()
        if quelle:
            cfg.set("source", quelle)
        cfg.set("expected_mount", self.edit_mount.get_text().strip())
        cfg.set("respect_nobackup", self.switch_nobackup.get_active())
        cfg.save()
        self.engine.reload_config()
        self._bearbeitet = False
        self.window_.show_toast(_("Einstellungen gespeichert."))


# ---------------------------------------------------------------------------
# Seite 6: Protokoll
# ---------------------------------------------------------------------------
class LogPage:
    """Protokoll-Ansicht mit Filter und automatischer Aktualisierung."""

    REFRESH_MS = 2000
    MAX_LINES = 5000

    def __init__(self, engine: SyncEngine, window, ring_handler):
        self.engine = engine
        self.window_ = window
        self.ring = ring_handler

        self.widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.widget.set_margin_top(16)
        self.widget.set_margin_bottom(16)
        self.widget.set_margin_start(16)
        self.widget.set_margin_end(16)

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.filter = Gtk.DropDown.new_from_strings(
            [_("Alles"), _("Nur Hinweise & Fehler"), _("Nur Fehler")])
        self.filter.set_tooltip_text(_("Protokoll filtern"))
        self.filter.connect("notify::selected", lambda *_a: self.redraw())
        toolbar.append(self.filter)
        spacer = Gtk.Box(hexpand=True)
        toolbar.append(spacer)
        btn_clear = Gtk.Button(label=_("Ansicht leeren"))
        btn_clear.connect(
            "clicked", lambda _b: self.buffer.set_text(""))
        toolbar.append(btn_clear)
        btn_open = Gtk.Button(label=_("Logdatei öffnen"))
        btn_open.connect("clicked", self._on_open_file)
        toolbar.append(btn_open)
        self.widget.append(toolbar)

        scroller = Gtk.ScrolledWindow(vexpand=True)
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        self.textview = Gtk.TextView(editable=False, cursor_visible=False)
        self.textview.add_css_class("card")
        self.textview.set_monospace(True)
        self.textview.set_top_margin(8)
        self.textview.set_bottom_margin(8)
        self.textview.set_left_margin(10)
        self.textview.set_right_margin(10)
        self.buffer = self.textview.get_buffer()
        scroller.set_child(self.textview)
        self.widget.append(scroller)
        self._scroller = scroller

        self.redraw()
        GLib.timeout_add(self.REFRESH_MS, self.redraw)

    # ------------------------------------------------------------ Inhalt
    def redraw(self) -> bool:
        lines = self.ring.lines()
        mode = self.filter.get_selected()
        if mode == 2:
            lines = [ln for ln in lines
                     if " ERROR " in ln or " CRITICAL " in ln]
        elif mode == 1:
            lines = [ln for ln in lines
                     if " DEBUG " not in ln and " INFO " not in ln]
        text = "\n".join(lines)
        if len(lines) > self.MAX_LINES:
            text = "\n".join(lines[-self.MAX_LINES:])
        if text != self.buffer.get_text(
                self.buffer.get_start_iter(),
                self.buffer.get_end_iter(), False):
            self.buffer.set_text(text)

            def scroll_bottom() -> bool:
                adj = self._scroller.get_vadjustment()
                adj.set_value(adj.get_upper() - adj.get_page_size())
                return False

            GLib.idle_add(scroll_bottom)
        return True  # Timer weiterlaufen lassen

    def _on_open_file(self, _btn) -> None:
        from ..config import DATA_DIR

        path = DATA_DIR / "crosswalk.log"
        if not path.exists():
            self.window_.show_toast(_("Noch keine Logdatei vorhanden."))
            return
        open_path_async(self.window_, path)
