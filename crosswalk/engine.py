# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Sync-Engine: Echtzeit-Überwachung + dauerhafte Queue + Nachhol-Sync.

Ablauf
------
1. watchdog (inotify) beobachtet die Quelle rekursiv.
2. Ereignisse werden gebündelt (Datei muss kurz „ruhen"), dann in die
   SQLite-Queue geschrieben – der Offline-Puffer.
3. Ein Worker-Thread arbeitet die Queue ab, sobald das Ziel erreichbar
   ist. Ist der Mount weg (unterwegs, ausgefallen), wartet er und
   prüft periodisch. Sobald der Mount wieder da ist, läuft die Queue
   mit Vorrang leer, bevor neue Ereignisse drankommen.
4. Regelmäßig (und beim Start) gleicht ein Vollscan Quelle und Ziel ab,
   damit auch Änderungen nachgeholt werden, die ohne laufende App
   passiert sind.
"""
from __future__ import annotations

import errno
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from datetime import datetime, timedelta
from enum import Enum

from .i18n import _, N_
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from . import watch_linux as _watch_linux
from . import wiederherstellung as _wh
from .wiederherstellung import BaumEintrag

from .config import (
    CONFIG_DIR,
    DATA_DIR,
    DEFAULT_EXCLUDES,
    Config,
    DELETE_MODE_KEEP,
    META_DIR_NAME,
)
from . import presets as _presets
from .exclusions import is_excluded
from .selection import SelectionModel
from .state import OP_DELETE, OP_UPSERT, StateDB
from .versioning import (
    TRASH_SUFFIX,
    VERSION_SUFFIX,
    VersionInfo,
    VersionStore,
    _parse_stamp,
    _stamp,
    datei_nachweislich_weg,
    parse_stempel,
    stempel_schluessel,
)
from .blockcopy import CopyAborted, copy_in_blocks


class MountLostError(RuntimeError):
    """Der erwartete Mountpunkt ist mitten im Lauf verschwunden."""


class FileNotReadyError(RuntimeError):
    """Datei wird gerade noch geschrieben – später erneut versuchen."""


# 0.2.9 (Befund F1): Fehlerklassifizierung bei der Übertragung.
# Diese errno-Werte am Ziel betreffen IMMER das ganze Ziel – sie
# dürfen nie als Fehler einer einzelnen Datei gewertet werden.
_ERRNO_ZIEL_GLOBAL = frozenset({
    errno.ENOSPC,     # Ziel voll
    errno.EDQUOT,     # Speicherkontingent am Ziel erschöpft
    errno.ESTALE,     # Netzlaufwerk-Handle ungültig (Mount gestört)
    errno.ENOTCONN,   # Verbindung zum Netzlaufwerk abgebrochen
    errno.EHOSTDOWN,  # Netzlaufwerk-Gerät nicht erreichbar
    errno.ETIMEDOUT,  # Netzlaufwerk antwortet nicht
    errno.EROFS,      # Ziel nur noch lesbar eingebunden
})

# Typische Fehler, die NUR diese eine Datei betreffen – mit dem
# Klartext für die Hinweis-Anzeige (2.5).
# 0.3.0 (A4): N_ – die Kurztexte bleiben deutsch (Protokoll), die
# Anzeige übersetzt bei der Nutzung mit _().
_ERRNO_DATEI_GRUND = {
    errno.EACCES: N_("Keine Leseberechtigung"),
    errno.EPERM: N_("Keine Leseberechtigung"),
    errno.EIO: N_("Lesefehler auf dem Datenträger"),
    errno.EINVAL: N_("Name vom Netzlaufwerk abgelehnt"),
    errno.EILSEQ: N_("Name vom Netzlaufwerk abgelehnt"),
    errno.ENAMETOOLONG: N_("Name vom Netzlaufwerk abgelehnt"),
}

# Wartezeitstaffel bis zum Parken (Sekunden) für Versuch 1 bis 4;
# nach dem 5. Fehlversuch wird der Auftrag als Problemdatei geparkt.
_STAFFEL_SEKUNDEN = (60, 300, 1800, 7200)
_MAX_VERSUCHE = 5

# Sicherheitsnetz: Scheitern so viele VERSCHIEDENE Dateien
# hintereinander, ohne dass dazwischen eine Übertragung gelingt,
# gilt das Ziel als gestört (globaler Fehler) – und die angerechneten
# Fehlversuche der Serie werden zurückgenommen.
_SICHERHEITSNETZ_SERIE = 10


class EngineState(Enum):
    # 0.3.0 (A4): Die Werte bleiben deutsche Schlüssel (Vergleiche,
    # Protokoll) – N_ markiert sie nur für den Katalog; die Anzeige
    # übersetzt bei der Nutzung mit _().
    STOPPED = N_("Gestoppt")
    NO_CONFIG = N_("Nicht eingerichtet")
    OFFLINE = N_("Ziel nicht erreichbar")
    SYNCING = N_("Sicherung läuft")
    INDEXING = N_("Erster Abgleich (Indizierung)")
    # 2.1.3 (Befund 2): Jeder weitere Abgleich ist ein eigener,
    # ehrlicher Zustand – nie „Gestoppt", solange gearbeitet wird.
    CHECKING = N_("Prüfe Dateien")
    IDLE = N_("Alles aktuell")
    PAUSED = N_("Pausiert")
    ERROR = N_("Fehler")


class _SourceEventHandler(FileSystemEventHandler):
    """Leitet Dateisystem-Ereignisse an die Engine weiter.

    Jede Methode ist abgesichert: Ein Fehler darf NIEMALS bis zu
    watchdogs Dispatcher-Thread durchschlagen – sonst endet die
    Echtzeit-Überwachung unbemerkt und nur noch der stündliche
    Vollabgleich kaschiert den Ausfall."""

    def __init__(self, engine: "SyncEngine"):
        self._engine = engine

    def on_created(self, event):
        try:
            if event.is_directory:
                # Nur für die Erkennung neuer Ordner auf oberster Ebene
                # relevant – die Engine filtert selbst.
                self._engine.notify_dir_created(event.src_path)
            else:
                self._engine.notify_changed(event.src_path)
        except Exception:  # noqa: BLE001 – Observer darf nicht sterben
            self._engine.log.exception(_("Datei-Ereignis fehlgeschlagen."))

    def on_modified(self, event):
        try:
            if not event.is_directory:
                self._engine.notify_changed(event.src_path)
        except Exception:  # noqa: BLE001 – Observer darf nicht sterben
            self._engine.log.exception(_("Datei-Ereignis fehlgeschlagen."))

    def on_deleted(self, event):
        try:
            if event.is_directory:
                # Ordner gelöscht/herausbewegt: watchdog meldet NUR den
                # Ordner, keine Ereignisse für die enthaltenen Dateien.
                self._engine.notify_dir_deleted(event.src_path)
            else:
                self._engine.notify_deleted(event.src_path)
        except Exception:  # noqa: BLE001 – Observer darf nicht sterben
            self._engine.log.exception(_("Datei-Ereignis fehlgeschlagen."))

    def on_moved(self, event):
        try:
            if event.is_directory:
                self._engine.notify_dir_moved(event.src_path, event.dest_path)
            else:
                self._engine.notify_deleted(event.src_path)
                self._engine.notify_changed(event.dest_path)
        except Exception:  # noqa: BLE001 – Observer darf nicht sterben
            self._engine.log.exception(_("Datei-Ereignis fehlgeschlagen."))


class SyncEngine:
    """Steuert Überwachung, Queue und Übertragung. GUI-unabhängig."""

    def __init__(self, config: Config, state: StateDB, logger):
        self.config = config
        self.state_db = state
        self.log = logger

        self._state = EngineState.STOPPED
        self._last_error = ""
        # 2.1.3 (Befund 2): „Letzte Übertragung" übersteht den
        # Neustart – der Zeitpunkt liegt in der Zustandsdatenbank.
        self._last_sync = self.state_db.stat_get("last_sync", "")
        # 2.1.3 (Befund 4): Läuft gerade ein Abgleich? (sync_now
        # meldet das ehrlich zurück, statt „Starte jetzt" zu sagen)
        self._scan_laeuft = False
        # 2.1.3 (Befund 5): Markierungsdatei + Absturz-Protokoll
        self._markierung: Path | None = None
        self._absturz_log = None
        # H2: Wurden bei der letzten Baustein-Wiederherstellung die
        # Arbeitsplatz-Einstellungen wirklich eingespielt? (ehrliche
        # Erfolgsmeldung in der Oberfläche)
        self.last_restore_einstellungen = False
        # 2.1.2: Orte, an denen bei der letzten Wiederherstellung
        # vorherige Programmdaten aufbewahrt wurden (leer = nichts
        # aufzubewahren gewesen).
        self.last_restore_aufbewahrt: list[Path] = []
        # 2.1.2 (Befund 3): Kalender-Zeitbezug der Ausdünnung und der
        # Stichtage injizierbar – Tests hängen sonst von der Uhrzeit
        # des Laufs ab (Tagesgrenzen). _clock bleibt die monotone Uhr
        # der Notbremse, _jetzt die Kalenderuhr.
        self._jetzt = datetime.now
        # M4: „Gerade eben" – Ringpuffer (Uhrzeit, Aktion, Pfad, Größe),
        # aktueller Vorgang und Durchsatz-Messung (gleitend 30 s) für
        # den Status-Reiter. Aktionen in Klartext für Laien.
        self._recent_actions: deque[tuple[str, str, str, int]] = deque(
            maxlen=50)
        # 0.2.8: Bytes und Dateien getrennt führen. „MB/s" zählt nur
        # tatsächlich gelandete Bytes (bei jedem Leeren des
        # Schreibpuffers gemeldet) – eine 6-GB-Datei, die am Stück
        # kopiert wird, erzeugt damit laufend echte Werte statt
        # minutenlang „0,0 MB/s". „Dateien/Minute" bleibt reine
        # Dateizählung (ein Eintrag je fertiger Datei).
        self._durchsatz_bytes: deque[tuple[float, int]] = deque()
        self._durchsatz_dateien: deque[float] = deque()
        self._current_operation = ""
        # 0.2.8 (ToDo E1): Fortschritt des laufenden Abgleichs nach
        # Bytes. None außerhalb eines Laufs; während eines Laufs ein
        # dict (siehe snapshot()["fortschritt"]).
        self._fortschritt: dict | None = None
        # Merklisten des laufenden Laufs:
        # _lauf_groessen: rel -> beim Zählen festgestellte Größe
        # _lauf_datei_bytes: rel -> bereits gemeldete Bytes (Deckelung,
        #   damit eine zwischenzeitlich gewachsene Datei den Fortschritt
        #   nie über 100 % treibt)
        # _lauf_abgerechnet: rel fertig verrechnet (Gruppenpartner und
        #   Wiederholungen dürfen nicht doppelt zählen)
        self._lauf_groessen: dict[str, int] = {}
        self._lauf_datei_bytes: dict[str, int] = {}
        self._lauf_abgerechnet: set[str] = set()
        # „wird noch geschrieben" nur einmal je Datei melden, bis sie
        # erfolgreich gesichert ist – sonst verdrängt eine hartnäckige
        # Datei den ganzen Ringpuffer.
        self._skip_gemeldet: set[str] = set()
        self._callbacks: list = []

        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._paused = False

        self._observer: Observer | None = None
        self._observer_last_restart = 0.0
        self._observer_restart_pending = False
        # 2.1.3 (Befund 0b): Punkte/Unterordner ohne Beobachtung (z. B.
        # Watch-Limit) – sie werden über den Abgleich im 5-Minuten-Takt
        # abgesichert und in der Anzeige ehrlich gemeldet (0c).
        self._watch_fehlstellen: set[str] = set()
        # Gewünschte Beobachtungspunkte des letzten Aufbaus – Grundlage
        # für _resync_watches, damit dauerhafte Fehlstellen KEINE
        # Neustart-Schleife auslösen.
        self._watch_wunsch: set[str] = set()
        # Nächster erlaubter Neuversuch nach einem gescheiterten Aufbau
        # (Abklingzeit, damit nicht im Sekundentakt neu aufgebaut wird).
        self._observer_naechster_versuch = 0.0
        self._worker: threading.Thread | None = None
        # Settle-Merkliste statt ein Timer-Thread pro Ereignis: Früher
        # startete jede geänderte Datei einen eigenen Thread – beim
        # Einfügen eines Ordners mit tausenden Dateien liefen tausende
        # Threads gleichzeitig, bis Thread.start() scheiterte und die
        # Echtzeit-Überwachung unbemerkt starb. Jetzt merkt sich der
        # Handler nur die Fälligkeit; EIN Hintergrund-Thread reiht
        # fällige Einträge gebündelt ein.
        self._settle_due: dict[str, float] = {}
        self._settler: threading.Thread | None = None
        self._next_full_scan = 0.0
        # Erster Abgleich (Indizierung) – persistent markiert, damit die
        # Sonderanzeige auch einen Neustart ueberlebt.
        self._initial_done = (
            self.state_db.stat_get("initial_scan_done", "0") == "1"
        )
        self._scan_count = 0
        self._flush_done = 0
        self._last_emit = 0.0
        # 0.2.9 (F1): Serie aufeinanderfolgender Dateifehler
        # [(item_id, rel_path)] für das Sicherheitsnetz – 10
        # verschiedene Dateien ohne Erfolg gelten als globaler
        # Zielfehler; jede gelingende Übertragung leert die Serie.
        self._fehler_serie: list[tuple[int, str]] = []
        # Watchdog: macht einen haengenden Worker sichtbar. Haengt ein
        # CIFS-Zugriff (stat/copy) im Kernel, laesst er sich in Python
        # nicht abfangen – aber der Stillstand wird als Fehler gemeldet,
        # statt dauerhaft „Synchronisiere" vorzutaeuschen.
        self._last_progress = time.time()
        self._hang_reported = False
        # 0.3.6: Seit wann liegt UNUNTERBROCHEN fällige Arbeit an?
        # Der Wächter misst die Stillstands-Uhr frühestens ab diesem
        # Zeitpunkt – eine Ruhephase vor Arbeitsbeginn zählt nicht
        # (Befund F5a). Nur der Wächter-Thread schreibt diesen Merker.
        self._arbeit_seit: float | None = None
        self._target_announced = False
        # Notbremse gegen Massenloeschungen (Typ 2): Zeitstempel echter
        # Papierkorb-Verschiebungen in einem gleitenden Fenster + Flag;
        # die GUI fragt aktiv nach, bevor es weitergeht. Nur tatsaechlich
        # verschobene Dateien zaehlen (Temp-Datei-Speicher a la KeePassXC
        # erzeugen sonst lauter Phantom-Loeschungen). _clock ist
        # austauschbar, damit Tests das Zeitfenster steuern koennen.
        self._delete_events: deque[float] = deque()
        self._clock = time.monotonic
        self._delete_guard = False
        self._synology_note_logged = False
        self._tmp_cleaned_dirs: set = set()
        # --- Auswahlmodell (Version 2.1.0) -----------------------------
        # Zentrale Ja/Nein-Frage „wird dieser Pfad gesichert?". None im
        # Modus „folder": Dann gilt wie bisher die ganze Quelle.
        self._selection: SelectionModel | None = None
        self._build_selection()
        # Beobachtungspunkte der Echtzeit-Überwachung: Schlüssel ist der
        # relative Pfad ("" = Quellwurzel, nicht rekursiv).
        self._watches: dict = {}
        # „Bekannte Ordner" einmalig still übernehmen (Neuinstallation /
        # Migration) – danach lösen NEUE Ordner die Größenprüfung aus.
        self._known_initialized = (
            self.state_db.stat_get("known_toplevel_initialized", "0") == "1"
        )
        # Hinweis „Großer neuer Ordner" für die GUI: {"name", "size"}.
        self._new_folder_notice: dict | None = None
        self._size_checks_running: set[str] = set()
        # Ausstehender Aufräum-Auftrag (Einstellungen → Erweitert).
        self._cleanup_requested = False
        # 0.2.2 (Befund 7c): Drosselung der Baustein-Dateien.
        # ``_preset_letzte``: Drossel-Schlüssel (Datei oder Gruppe) →
        # Zeitpunkt der letzten Übertragung (monotonic).
        # ``_preset_nachlauf``: Schlüssel → (Fälligkeit, Pfad) der
        # nachlaufenden Übertragung – der letzte Stand eines
        # Intervalls geht nie verloren.
        self._preset_letzte: dict = {}
        self._preset_nachlauf: dict = {}
        # 0.3.5 (F4): Zwischenstand für den Wiederherstellungs-Baum.
        # Der aufbereitete Bestand (Rohbestand, Bestand ohne
        # Baustein-Dateien, Matcher, Bausteine mit Bestand) wird einmal
        # aufgebaut und von allen drei Baum-Aufrufen wiederverwendet;
        # neu aufgebaut nur, wenn sich StateDB.bestand_version() oder
        # die Baustein-Auswahl (presets_enabled) ändert. Die
        # Zugehörigkeit einer Datei zu den Bausteinen hängt nur von
        # Pfad und Auswahl ab und wird je Auswahl gemerkt
        # (_wh_zugehoerigkeit: Auswahl-Tupel → rel → Bausteine).
        # _wh_schloss deckt Prüfen und Neuaufbau ab – die Aufrufe
        # kommen aus mehreren Hintergrundfäden, während der Worker
        # den Bestand ändert.
        self._wh_schloss = threading.Lock()
        self._wh_zwischenstand: tuple | None = None
        self._wh_zugehoerigkeit: dict[tuple, dict[str, frozenset]] = {}

    def _build_selection(self) -> None:
        """Auswahlmodell aus der Konfiguration (neu) aufbauen.

        Modus „home_smart": sichtbare Ordner ja, versteckte nur über
        Bausteine. Modus „folder": kein Modell – das bisherige
        Verhalten (ganze Quelle, Ausschlusslisten) bleibt unverändert.
        """
        if self.config.get("selection_mode", "home_smart") != "home_smart":
            self._selection = None
            return
        source = (self.config.get("source") or "").strip()
        if not source or not Path(source).is_dir():
            self._selection = None
            return
        internal: list[str] = []
        for special in (DATA_DIR, CONFIG_DIR):
            try:
                internal.append(str(Path(special).relative_to(Path(source))))
            except (ValueError, TypeError):
                pass
        self._selection = SelectionModel(
            source=Path(source),
            excluded_toplevel=list(self.config.get("excluded_toplevel", [])),
            enabled_presets=list(self.config.get("presets_enabled", [])),
            respect_nobackup=bool(self.config.get("respect_nobackup", True)),
            internal_prefixes=internal,
        )

    def _is_selected(self, rel: str) -> bool:
        """Gehört der Pfad zur aktuellen Auswahl? (Erste Prüfung überall.)"""
        if self._selection is None:
            return True  # Modus „folder": bisheriges Verhalten
        return self._selection.is_selected(rel)

    def _ist_ausgeschlossen(self, rel: str) -> bool:
        """Allgemeine Ausschlussliste.

        0.2.2 (Befund 7b): Muster, die der Nutzer SELBST hinzugefügt
        hat (nicht in der mitgelieferten ``DEFAULT_EXCLUDES`` stehen),
        gelten überall – auch innerhalb von Bausteinen. Muster aus der
        Standardliste gelten innerhalb von Bausteinen weiterhin nicht:
        Bausteine sind kuratierte Positivlisten – was ein Baustein
        ausdrücklich einschließt (z. B. Thunderbird-Filter), darf ein
        altes Standard-Muster nicht wieder wegnehmen."""
        excludes = self.config.get("excludes", [])
        if not is_excluded(rel, excludes):
            return False
        if self._selection is not None and self._selection._preset_match(rel):
            eigene = [
                muster
                for muster in excludes
                if muster not in DEFAULT_EXCLUDES
            ]
            return is_excluded(rel, eigene)
        return True

    # ------------------------------------- Drosselung der Baustein-Dateien
    def _preset_intervall(self) -> float:
        """Konfigurierte Drossel (Sekunden), 0 = aus (Befund 7c)."""
        try:
            return max(
                0.0,
                float(self.config.get("preset_min_interval_seconds", 900)),
            )
        except (TypeError, ValueError):
            return 900.0

    def _preset_drossel_key(self, rel: str, gkey) -> object | None:
        """Drossel-Schlüssel für einen Queue-Auftrag – oder None, wenn
        die Datei ungedrosselt bleibt (Dokumente & Co.; Befund 7c).

        Gruppen (z. B. logins.json + key4.db) teilen sich EINEN
        Schlüssel: Sie werden gemeinsam gedrosselt, damit ihr
        gemeinsamer Stand erhalten bleibt."""
        if self._preset_intervall() <= 0:
            return None
        if self._selection is None:
            return None
        if not self._selection._preset_match(rel):
            return None
        return gkey if gkey is not None else rel

    def _preset_gedrosselt(self, key, rel: str) -> bool:
        """True, wenn die nächste Übertragung des Schlüssels erst am
        Ende seines Intervalls fällig ist. Merkt dann die nachlaufende
        Übertragung vor – der LETZTE Stand des Intervalls geht nie
        verloren, er kommt nur später (Befund 7c)."""
        with self._lock:
            letzte = self._preset_letzte.get(key)
            if letzte is None:
                return False
            rest = self._preset_intervall() - (time.monotonic() - letzte)
            if rest <= 0:
                return False
            faellig = letzte + self._preset_intervall()
            bestehend = self._preset_nachlauf.get(key)
            if bestehend is None:
                self._preset_nachlauf[key] = (faellig, {rel})
            else:
                # Früheste Fälligkeit behalten, geänderte Pfade sammeln
                # (Gruppe: jedes Mitglied kommt mit eigenem Auftrag).
                due, rels = bestehend
                rels.add(rel)
                self._preset_nachlauf[key] = (min(due, faellig), rels)
        self.log.debug(
            _("Baustein-Datei gedrosselt (nächste Sicherung in %.0f s): %s"),
            rest, rel,
        )
        return True

    def _preset_uebertragen(self, key) -> None:
        """Übertragung des Schlüssels vermerken; eventuell vorgemerkte
        Nachläufe älterer Stände verwerfen – der aktuelle Stand ist
        ja gesichert (Befund 7c)."""
        with self._lock:
            self._preset_letzte[key] = time.monotonic()
            self._preset_nachlauf.pop(key, None)

    def _preset_nachlauf_faellig(self) -> list[str]:
        """Fällige nachlaufende Übertragungen herauslösen (Befund 7c)."""
        jetzt = time.monotonic()
        faellig: list[str] = []
        with self._lock:
            for key, (due, rels) in list(self._preset_nachlauf.items()):
                if due <= jetzt:
                    del self._preset_nachlauf[key]
                    faellig.extend(sorted(rels))
        return faellig

    def _preset_naechste_anzeige(self) -> str:
        """Uhrzeit der nächsten fälligen Baustein-Sicherung („HH:MM")
        für die eine Zeile in „Gerade eben" (Befund 7c) – leer, wenn
        nichts aufgeschoben ist."""
        with self._lock:
            dues = [due for due, _rels in self._preset_nachlauf.values()]
        if not dues:
            return ""
        uhrzeit = time.time() + max(0.0, min(dues) - time.monotonic())
        return datetime.fromtimestamp(uhrzeit).strftime("%H:%M")

    def _als_einzelereignis(self, rel: str) -> bool:
        """Darf die Datei einzeln in „Gerade eben" erscheinen?
        Gedrosselte Programmdaten nicht (Befund 7c) – für sie gibt es
        höchstens die eine Zeile „Programmdaten: nächste Sicherung
        um …"."""
        if self._preset_intervall() <= 0:
            return True
        if self._selection is None:
            return True
        return not self._selection._preset_match(rel)

    # --------------------------------------------------------- Beobachter
    def add_listener(self, callback) -> None:
        """GUI/Tray registriert sich für Statusänderungen: cb(snapshot: dict)."""
        with self._lock:
            self._callbacks.append(callback)

    # ------------------------------------------------ „Gerade eben" (M4)
    def _aktion(self, aktion: str, rel: str, groesse: int = 0) -> None:
        """Meldet eine abgeschlossene Datei-Aktion an den Ringpuffer.

        Die Oberfläche liest die letzten acht Einträge aus dem Snapshot –
        gedämpft auf höchstens zwei Aktualisierungen pro Sekunde, daher
        ist ein Eintrag pro Datei hier unproblematisch.
        """
        with self._lock:
            self._recent_actions.appendleft(
                (datetime.now().strftime("%H:%M:%S"), aktion, rel, groesse)
            )

    def _durchsatz_bytes_melden(self, groesse: int) -> None:
        """Gelandete Bytes für die MB/s-Anzeige vermerken (0.2.8).

        Wird ausschließlich beim Leeren des Schreibpuffers gerufen –
        nur was am Ziel angekommen ist, zählt als Durchsatz."""
        if groesse <= 0:
            return
        with self._lock:
            self._durchsatz_bytes.append((time.time(), groesse))

    def _durchsatz_datei_melden(self) -> None:
        """Eine fertig übertragene Datei für „Dateien/Minute" zählen."""
        with self._lock:
            self._durchsatz_dateien.append(time.time())

    def _throughput(self) -> dict:
        """Gleitender Durchsatz über die letzten 30 Sekunden."""
        cutoff = time.time() - 30.0
        while self._durchsatz_bytes and self._durchsatz_bytes[0][0] < cutoff:
            self._durchsatz_bytes.popleft()
        while self._durchsatz_dateien and self._durchsatz_dateien[0] < cutoff:
            self._durchsatz_dateien.popleft()
        anzahl = len(self._durchsatz_dateien)
        bytes_gesamt = sum(b for _zeit, b in self._durchsatz_bytes)
        return {
            # 30-s-Fenster → Dateien pro Minute verdoppelt
            "files_per_min": anzahl * 2,
            "mb_per_s": bytes_gesamt / 30.0 / 1_000_000,
        }

    def _flush_bytes(self) -> int:
        """Leer-Schwelle des Schreibpuffers in Bytes (``flush_mib``).

        Standard 32 MiB (0.2.8): spätestens nach so vielen ungeleerten
        Bytes wird ``os.fsync``/``os.fdatasync`` auf den Schreib-
        Deskriptor gerufen, damit sich der Page-Cache nie bis zur
        Kernel-Drossel aufstaut."""
        try:
            mib = int(self.config.get("flush_mib", 32))
        except (TypeError, ValueError):
            mib = 32
        mib = max(1, min(1024, mib))
        return mib * 1024 * 1024

    # ------------------------------------- Fortschritt des Laufs (0.2.8)
    # Ein Lauf (= Abgleich) hat drei Phasen:
    #   „zaehlen"  – die Auswahl wird einmal lokal durchlaufen (dieselbe
    #                Auswahl-/Ausschlusslogik wie der Abgleich, ohne
    #                Zugriff auf den Sicherungsordner), Größen werden
    #                gemerkt. dateien_erledigt/bytes_erledigt zeigen den
    #                laufenden Zählstand, die Gesamtwerte sind noch 0.
    #   „abgleich" – bytes_gesamt/dateien_gesamt stehen fest (= 100 %);
    #                erledigt wächst blockweise je Leeren (übertragene
    #                Dateien) bzw. mit voller Größe (identische,
    #                verschwundene oder unlesbare Dateien).
    #   „fertig"   – bytes_erledigt == bytes_gesamt; bleibt stehen, bis
    #                der nächste Lauf beginnt.
    def _lauf_beginnen(self) -> None:
        """Neuen Lauf eröffnen: Phase „zaehlen", Merklisten leer."""
        with self._lock:
            self._fortschritt = {
                "phase": "zaehlen",
                "bytes_gesamt": 0,
                "bytes_erledigt": 0,
                "dateien_gesamt": 0,
                "dateien_erledigt": 0,
            }
            self._lauf_groessen = {}
            self._lauf_datei_bytes = {}
            self._lauf_abgerechnet = set()
        self._emit(force=True)

    def _lauf_zaehlen(self, source: Path) -> bool:
        """Phase „zaehlen": Auswahl lokal durchlaufen und Größen merken.

        Gleiche Auswahl- und Ausschlusslogik wie der Abgleich
        (``_scan_selection`` bzw. ``_walk_folder_mode`` mit einer
        Zähl-„verarbeite"), aber ohne jeden Zugriff auf den
        Sicherungsordner. False bei Abbruch (Beenden angefordert)."""
        groessen: dict[str, int] = {}
        seen: set[str] = set()  # Dedupe wie im Abgleich (Baustein-Überlapp.)
        letzter_flush = [time.time()]

        def spuelpunkt(erzwingen: bool = False) -> None:
            # Die Echtzeit-Warteschlange hat wie beim Abgleich Vorrang.
            if not erzwingen and time.time() - letzter_flush[0] < 2.0:
                return
            letzter_flush[0] = time.time()
            self._progress_ping()
            self._flush_queue()

        def zaehle(rel: str, quelldatei: Path) -> None:
            # Dieselbe Filterfolge wie „verarbeite" im Abgleich –
            # nur so stimmen Zählung und Abgleich überein.
            if self._is_internal(rel) or self._ist_ausgeschlossen(rel):
                return
            if rel in seen:
                return
            seen.add(rel)
            try:
                groesse = quelldatei.stat().st_size
            except OSError:
                # Verschwunden/nicht lesbar: Größe 0 merken – die Datei
                # wird im Abgleich als erledigt verrechnet (Vermerk im
                # Protokoll dort).
                groesse = 0
            groessen[rel] = groesse
            with self._lock:
                if self._fortschritt is not None:
                    self._fortschritt["dateien_erledigt"] = len(groessen)
                    self._fortschritt["bytes_erledigt"] += groesse
            self._progress_ping()  # Zählen ist Fortschritt (Wächter)
            if len(seen) % 200 == 0:
                self._emit()

        if self._selection is not None:
            abgebrochen = self._scan_selection(source, seen, zaehle,
                                               spuelpunkt)
        else:
            abgebrochen = self._walk_folder_mode(source, zaehle, spuelpunkt)
        if abgebrochen or self._stop.is_set():
            return False
        with self._lock:
            self._lauf_groessen = groessen
            if self._fortschritt is not None:
                self._fortschritt["dateien_erledigt"] = len(groessen)
                self._fortschritt["bytes_erledigt"] = sum(groessen.values())
        self._emit(force=True)
        return True

    def _lauf_abgleich_beginnen(self) -> None:
        """Atomarer Umschaltpunkt „zaehlen" → „abgleich".

        Der erste abgleich-Snapshot trägt die Endwerte der Zählphase als
        Gesamtwerte; erledigt startet bei 0. Sonderfall leere Auswahl:
        direkt „fertig"."""
        with self._lock:
            bytes_gesamt = sum(self._lauf_groessen.values())
            dateien_gesamt = len(self._lauf_groessen)
            phase = "abgleich" if dateien_gesamt else "fertig"
            self._fortschritt = {
                "phase": phase,
                "bytes_gesamt": bytes_gesamt,
                "bytes_erledigt": 0 if phase == "abgleich" else bytes_gesamt,
                "dateien_gesamt": dateien_gesamt,
                "dateien_erledigt": (
                    0 if phase == "abgleich" else dateien_gesamt),
            }
        self._emit(force=True)

    def _lauf_bytes(self, rel: str, n: int) -> None:
        """n gelandete Bytes einer übertragenen Datei des Laufs melden.

        Gedeckelt auf die beim Zählen festgestellte Größe – wächst die
        Datei zwischen Zählen und Übertragen, treibt sie den Fortschritt
        nicht über 100 %. Dateien außerhalb des Laufs (Echtzeit-
        Übertragungen, Baustein-Stände) zählen nicht mit."""
        if n <= 0:
            return
        with self._lock:
            if (self._fortschritt is None
                    or self._fortschritt["phase"] != "abgleich"):
                return
            if rel not in self._lauf_groessen or rel in self._lauf_abgerechnet:
                return
            bereits = self._lauf_datei_bytes.get(rel, 0)
            deckel = self._lauf_groessen[rel]
            neu = min(deckel, bereits + n)
            if neu <= bereits:
                return
            self._lauf_datei_bytes[rel] = neu
            self._fortschritt["bytes_erledigt"] += neu - bereits

    def _lauf_datei_fertig(self, rel: str) -> None:
        """Datei des Laufs abschließend verrechnen (Rest bis zur
        gezählten Größe + Dateizähler). Genau einmal je Datei."""
        with self._lock:
            if (self._fortschritt is None
                    or self._fortschritt["phase"] != "abgleich"):
                return
            if rel not in self._lauf_groessen or rel in self._lauf_abgerechnet:
                return
            self._lauf_abgerechnet.add(rel)
            rest = (self._lauf_groessen[rel]
                    - self._lauf_datei_bytes.get(rel, 0))
            if rest > 0:
                self._fortschritt["bytes_erledigt"] += rest
            self._fortschritt["dateien_erledigt"] += 1
            if self._fortschritt["dateien_erledigt"] >= (
                    self._fortschritt["dateien_gesamt"]):
                self._lauf_abschliessen_gesperrt()

    def _lauf_ohne_uebertragung(self, rel: str) -> None:
        """Datei ohne Byte-Übertragung verrechnen: identisch am Ziel,
        verschwunden oder nicht lesbar (volle gezählte Größe)."""
        self._lauf_datei_fertig(rel)

    def _lauf_abschliessen_gesperrt(self) -> None:
        """Phase „fertig" setzen (Aufrufer hält ``_lock``).

        bytes_erledigt wird exakt auf bytes_gesamt gezogen – Rundungs-
        und Deckelungsreste dürfen nicht stehen bleiben."""
        if self._fortschritt is None:
            return
        self._fortschritt["phase"] = "fertig"
        self._fortschritt["bytes_erledigt"] = (
            self._fortschritt["bytes_gesamt"])
        self._fortschritt["dateien_erledigt"] = (
            self._fortschritt["dateien_gesamt"])
        # Merklisten freigeben – der nächste Lauf beginnt frisch.
        self._lauf_groessen = {}
        self._lauf_datei_bytes = {}
        self._lauf_abgerechnet = set()

    def _lauf_verwerfen(self) -> None:
        """Lauf ohne Abschluss fallen lassen (Abbruch durch Pause/
        Beenden): kein „fertig" vortäuschen – die Anzeige fällt auf
        die normale Statuszeile zurück, der nächste Lauf beginnt
        frisch mit „zaehlen"."""
        with self._lock:
            self._fortschritt = None
            self._lauf_groessen = {}
            self._lauf_datei_bytes = {}
            self._lauf_abgerechnet = set()
        self._emit(force=True)

    def _lauf_datei_parken(self, rel: str) -> None:
        """Geparkte Datei aus dem Lauf-Fortschritt nehmen (0.2.9, 2.6).

        Eine geparkte Datei gilt als abgearbeitet: Ihre Bytes fallen
        aus Zähler UND Nenner – der Balken erreicht 100 %, sobald
        alles andere gelandet ist, und fällt nie zurück."""
        with self._lock:
            if (self._fortschritt is None
                    or self._fortschritt["phase"] != "abgleich"):
                return
            if rel not in self._lauf_groessen or rel in self._lauf_abgerechnet:
                return
            groesse = self._lauf_groessen.pop(rel)
            gelandet = self._lauf_datei_bytes.pop(rel, 0)
            self._fortschritt["bytes_gesamt"] = max(
                0, self._fortschritt["bytes_gesamt"] - groesse)
            self._fortschritt["dateien_gesamt"] = max(
                0, self._fortschritt["dateien_gesamt"] - 1)
            self._fortschritt["bytes_erledigt"] = max(
                0, self._fortschritt["bytes_erledigt"] - gelandet)
            if self._fortschritt["dateien_erledigt"] >= (
                    self._fortschritt["dateien_gesamt"]):
                self._lauf_abschliessen_gesperrt()

    # ------------------------------------------------- 0.2.9: Fehler (F1)
    def _fehler_einstufen(self, exc: Exception, quelle: Path) -> str:
        """Übertragungsfehler einordnen: „global", „datei", „quelle_weg".

        - „quelle_weg": Die Quelle ist während der Übertragung
          verschwunden (Löschung/Umbenennung) – KEIN Fehler; das wird
          über den bestehenden Weg behandelt (2.2).
        - „global": Das Ziel ist gestört – bekannte Ziel-Fehlernummern
          (voll, Kontingent, Mount weg, nur lesbar …), eine kranke
          Zielgesundheit oder ein Fehler, der gar kein Dateisystem-
          fehler ist. Der Durchgang endet mit Zustand „Fehler", und
          es wird KEIN Fehlversuch angerechnet.
        - „datei": Betrifft nur diesen Auftrag. Vor JEDER solchen
          Einstufung wird die Zielgesundheit geprüft (Mount,
          Zielwurzel, Testschreiben – kurz gecacht über
          target_available(), damit eine Fehlerserie das Netzlaufwerk
          nicht mit Prüfungen belegt).
        """
        if isinstance(exc, OSError):
            fehler_nr = exc.errno
            if fehler_nr in _ERRNO_ZIEL_GLOBAL:
                return "global"
            if fehler_nr == errno.ENOENT and not quelle.exists():
                return "quelle_weg"
            if not self.target_available():
                return "global"
            return "datei"
        # Kein Dateisystemfehler (z. B. Programmfehler): Verhalten von
        # 0.2.8 beibehalten – Durchgang endet mit „Fehler", statt
        # womöglich gesunde Dateien zu parken.
        return "global"

    def _datei_fehlgeschlagen(self, item, exc: Exception) -> None:
        """Dateifehler anrechnen: Staffel, Parken, Sicherheitsnetz (0.2.9).

        Je Fehlversuch genau EINE Protokollzeile (Pfad, Fehlernummer,
        Klartext, Versuch n/5, nächster Versuch); beim Parken eine
        eigene Zeile. Das Sicherheitsnetz wertet 10 verschiedene
        Dateien ohne Erfolg als globalen Zielfehler und nimmt die
        Fehlversuche der Serie zurück."""
        # 0.3.6 (Befund F5): Ein abgeschlossener (gescheiterter) Versuch
        # ist ein Lebenszeichen – die Engine arbeitet. Muss VOR dem
        # Sicherheitsnetz stehen, damit ein globaler Zielfehler nicht
        # gleich wieder als „läuft wieder" umgedeutet wird.
        self._progress_ping()
        fehler_nr = exc.errno if isinstance(exc, OSError) else None
        if fehler_nr is not None:
            fehler_text = f"{fehler_nr}: {exc.strerror or exc}"
        else:
            fehler_text = str(exc)
        try:
            st = (Path(self.config.get("source")) / item.rel_path).stat()
            src_size, src_mtime = st.st_size, st.st_mtime
        except OSError:
            src_size = src_mtime = None
        versuch = item.attempts + 1
        if versuch >= _MAX_VERSUCHE:
            self.state_db.fail_datei(
                item.id, fehler_text, None, src_size, src_mtime
            )
            self.log.warning(
                _("Übertragung fehlgeschlagen: %s (Fehler %s, Versuch %d/%d)."),
                item.rel_path, fehler_text, versuch, _MAX_VERSUCHE,
            )
            self.state_db.parken(item.id, fehler_text)
            self.log.warning(
                _("%s als Problemdatei geparkt – kein automatischer "
                "Versuch mehr (Änderung, „Erneut versuchen“ oder der "
                "tägliche Pflegelauf holen sie zurück)."), item.rel_path,
            )
            # Fortschritt: geparkte Datei gilt als abgearbeitet (2.6).
            self._lauf_datei_parken(item.rel_path)
        else:
            pause = _STAFFEL_SEKUNDEN[min(versuch, len(_STAFFEL_SEKUNDEN)) - 1]
            naechster = time.time() + pause
            self.state_db.fail_datei(
                item.id, fehler_text, pause, src_size, src_mtime
            )
            self.log.warning(
                _("Übertragung fehlgeschlagen: %s (Fehler %s, Versuch %d/%d, "
                "nächster Versuch %s)."),
                item.rel_path, fehler_text, versuch, _MAX_VERSUCHE,
                datetime.fromtimestamp(naechster).strftime("%d.%m.%Y %H:%M"),
            )
        # Sicherheitsnetz: 10 VERSCHIEDENE Dateien hintereinander ohne
        # Erfolg → globaler Zielfehler; die angerechneten Fehlversuche
        # der Serie werden zurückgenommen.
        self._fehler_serie.append((item.id, item.rel_path))
        verschiedene = {rel for _id, rel in self._fehler_serie}
        if len(verschiedene) >= _SICHERHEITSNETZ_SERIE:
            self.state_db.fehlversuche_zuruecknehmen(
                [item_id for item_id, _rel in self._fehler_serie]
            )
            self.log.error(
                _("Übertragung abgebrochen: %d verschiedene Dateien sind "
                "hintereinander fehlgeschlagen, ohne dass dazwischen "
                "eine Übertragung gelang – das Ziel ist vermutlich "
                "gestört. Die Fehlversuche dieser Serie wurden "
                "zurückgenommen."), len(verschiedene),
            )
            self._fehler_serie.clear()
            self._set_state(
                EngineState.ERROR,
                "Ziel vermutlich gestört (10 Dateien ohne Erfolg)",
            )

    def _problemdateien_anzeige(self) -> list[dict]:
        """Problemdateien mit Klartext-Grund für Fenster und Leiste (0.2.9)."""
        ausgabe = []
        for eintrag in self.state_db.problemdateien():
            grund_text = eintrag.get("letzter_fehler") or ""
            fehler_nr = None
            if ":" in grund_text:
                kopf = grund_text.split(":", 1)[0].strip()
                if kopf.lstrip("-").isdigit():
                    fehler_nr = int(kopf)
            ausgabe.append({
                "rel_path": eintrag["rel_path"],
                "op": eintrag["op"],
                "grund": _ERRNO_DATEI_GRUND.get(fehler_nr, grund_text),
                "errno": fehler_nr,
                "versuche": eintrag["attempts"],
                "letzter_versuch": eintrag["letzter_versuch"],
            })
        return ausgabe

    def retry_problemdatei(self, rel_path: str) -> None:
        """„Erneut versuchen" für eine Problemdatei: Zähler 0, sofort
        fällig (0.2.9, 2.3)."""
        self.state_db.retry(rel_path)
        self._wake.set()
        self._emit(force=True)

    def retry_alle_problemdateien(self) -> None:
        """„Erneut versuchen" für ALLE Problemdateien (0.2.9, 2.3)."""
        self.state_db.retry_alle()
        self._wake.set()
        self._emit(force=True)

    def _vorgang(self, text: str) -> None:
        """Setzt die Zeile „aktueller Vorgang" (leer = Ruhezustand)."""
        with self._lock:
            self._current_operation = text

    def _emit(self, force: bool = False) -> None:
        # Daempfung: Zaehler-Updates hoechstens 2x pro Sekunde an die GUI,
        # damit sie bei riesigen Abgleichen keine Signalflut abarbeitet.
        now = time.time()
        if not force and now - self._last_emit < 0.5:
            return
        self._last_emit = now
        snapshot = self.snapshot()
        with self._lock:
            callbacks = list(self._callbacks)
        for cb in callbacks:
            try:
                cb(snapshot)
            except Exception:  # noqa: BLE001 – Listener darf Engine nicht stören
                pass

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "state": self._state,
                "last_error": self._last_error,
                "last_sync": self._last_sync,
                # 0.2.9 (F1): Geparkte Problemdateien zählen nicht als
                # „ausstehend" – sie werden im Hinweis geführt.
                # Aufträge in der Wartezeit zählen mit.
                "pending": self.state_db.pending_count_aktiv(),
                # 0.2.9 (2.5): Geparkte Problemdateien mit Klartext-Grund
                # für den Hinweis-Zustand (Fenster + Leistensymbol).
                "problemdateien": self._problemdateien_anzeige(),
                "scanned": self._scan_count,
                "transferred": self._flush_done,
                "initial": not self._initial_done,
                "synced_total": int(self.state_db.stat_get("synced_total", "0") or 0),
                "paused": self._paused,
                "delete_guard": self._delete_guard,
                "delete_count": self._recent_deletes(),
                "source_file_count": int(
                    self.state_db.stat_get("source_file_count", "0") or 0
                ),
                "selection_mode": self.config.get(
                    "selection_mode", "home_smart"
                ),
                "selection_summary": (
                    self._selection.zusammenfassung()
                    if self._selection is not None
                    else (0, 0)
                ),
                "new_folder_notice": self._new_folder_notice,
                # 2.1.3 (Befund 0c): Ehrliche Anzeige bei (Teil-)
                # Ausfall der Echtzeit-Überwachung.
                "watch_status": self.watch_status(),
                "watch_unbeobachtet": len(self._watch_fehlstellen),
                # M4: „Gerade eben" – Ringpuffer, aktueller Vorgang,
                # Durchsatz (gleitend 30 s).
                "recent_actions": list(self._recent_actions),
                "current_operation": self._current_operation,
                "throughput": self._throughput(),
                # 0.2.8 (ToDo E1): Fortschritt des laufenden Abgleichs
                # nach Bytes – die einzige Quelle der Fortschritts-
                # anzeige. None außerhalb eines Laufs.
                "fortschritt": (
                    dict(self._fortschritt)
                    if self._fortschritt is not None
                    else None
                ),
                # 0.2.2 (Befund 7c): eine Zeile für gedrosselte
                # Programmdaten statt vieler Einzelereignisse.
                "preset_next_sync": self._preset_naechste_anzeige(),
            }

    def _set_state(self, state: EngineState, error: str = "") -> None:
        with self._lock:
            changed = self._state != state or (error and error != self._last_error)
            self._state = state
            if error:
                self._last_error = error
        if changed:
            self._emit(force=True)

    # --------------------------------------------------------- Lebenszyklus
    def start(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        # 2.1.3 (Befund 2): Von der ersten Sekunde an einen ehrlichen
        # Arbeitszustand zeigen – nie „Gestoppt", solange Crosswalk
        # läuft. Vor dem ersten Abgleich: Indizierung, danach Prüfung.
        self._set_state(
            EngineState.INDEXING
            if not self._initial_done
            else EngineState.CHECKING
        )
        self._markierung_anlegen()
        self._faulthandler_aktivieren()
        self._stop.clear()
        self._timeline_index_bei_neuinstallation_markieren()
        self._start_observer_async()
        self._settler = threading.Thread(
            target=self._settler_loop, name="crosswalk-settler", daemon=True
        )
        self._settler.start()
        self._worker = threading.Thread(
            target=self._run, name="crosswalk-worker", daemon=True
        )
        self._worker.start()
        threading.Thread(
            target=self._watchdog, name="crosswalk-watchdog", daemon=True
        ).start()
        self.log.info(_("Crosswalk-Engine gestartet."))
        # M3: automatisch ersetzte Alt-Standardliste einmal protokollieren.
        notiz = getattr(self.config, "excludes_migration_note", None)
        if notiz:
            self.log.info(_(notiz))
            self.config.excludes_migration_note = None
        self.log.info(
            _("Quelle: %s | Zielordner: %s | Mount: %s"),
            self.config.get("source") or "—",
            self.config.get("target") or "—",
            self.config.get("expected_mount") or "—",
        )

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        with self._lock:
            self._settle_due.clear()
        if self._settler:
            self._settler.join(timeout=5)
            self._settler = None
        if self._observer:
            self._observer.stop()
            self._observer.join(timeout=5)
            self._observer = None
        if self._worker:
            self._worker.join(timeout=10)
            self._worker = None
        self._set_state(EngineState.STOPPED)
        # 2.1.3 (Befund 5): ordnungsgemäß beendet → Markierung weg.
        self._markierung_entfernen()
        self.log.info(_("Crosswalk-Engine gestoppt."))

    # ----------------------------------------- Lebenszeichen (2.1.3, Befund 5)
    def _markierung_anlegen(self) -> None:
        """Markierungsdatei „running" beim Start anlegen.

        Bleibt sie liegen (Absturz, hartes Abschalten), meldet der
        nächste Start das im Protokoll – mitsamt dem Zeitpunkt der
        Markierung, damit der Absturz zeitlich eingeordnet werden kann.
        """
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            markierung = DATA_DIR / "running"
            if markierung.exists():
                zeitpunkt = datetime.fromtimestamp(
                    markierung.stat().st_mtime
                ).strftime("%Y-%m-%d %H:%M:%S")
                self.log.warning(
                    _("Crosswalk wurde beim letzten Mal nicht "
                    "ordnungsgemäß beendet (%s)."),
                    zeitpunkt,
                )
            markierung.write_text(
                datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "\n",
                encoding="utf-8",
            )
            self._markierung = markierung
        except OSError:
            self._markierung = None
            self.log.debug(_("Markierungsdatei konnte nicht geschrieben werden."))

    def _markierung_entfernen(self) -> None:
        markierung = self._markierung
        self._markierung = None
        if markierung is None:
            return
        try:
            markierung.unlink(missing_ok=True)
        except OSError:
            pass

    def _faulthandler_aktivieren(self) -> None:
        """Harte Abstürze (z. B. Segfault in einer C-Bibliothek) landen
        als Stack-Abzug in ``absturz.log`` – sonst ist ein solcher
        Absturz komplett unsichtbar."""
        try:
            import faulthandler

            DATA_DIR.mkdir(parents=True, exist_ok=True)
            self._absturz_log = open(  # noqa: SIM115 – bleibt offen
                DATA_DIR / "absturz.log", "a", encoding="utf-8"
            )
            faulthandler.enable(file=self._absturz_log)
        except OSError:
            self._absturz_log = None
            self.log.debug(_("absturz.log konnte nicht geöffnet werden."))

    def reload_config(self) -> None:
        """Nach Konfigurationsänderung aufrufen: Observer neu aufsetzen."""
        # M3: automatisch ersetzte Alt-Standardliste einmal protokollieren.
        notiz = getattr(self.config, "excludes_migration_note", None)
        if notiz:
            self.log.info(_(notiz))
            self.config.excludes_migration_note = None
        self._build_selection()
        self._start_observer_async()
        self.request_full_scan()
        self._wake.set()
        self._emit()

    def _start_observer_async(self) -> None:
        """Setzt die Echtzeit-Überwachung im Hintergrund auf.

        watchdogs ``schedule()`` meldet jedes Verzeichnis einzeln beim
        Kernel an – bei einer großen Quelle (z. B. das ganze
        Home-Verzeichnis) dauert das spürbar lange. Das darf weder den
        GUI-Thread noch den Worker blockieren, daher eigener Thread.
        """
        with self._lock:
            if getattr(self, "_observer_starting", False):
                return  # ein Aufbau läuft bereits
            self._observer_starting = True

        def work() -> None:
            try:
                self._start_observer()
            finally:
                with self._lock:
                    self._observer_starting = False

        threading.Thread(
            target=work, name="crosswalk-observer-setup", daemon=True
        ).start()

    def _start_observer(self) -> None:
        if self._observer:
            self._observer.stop()
            self._observer.join(timeout=30)
            self._observer = None
        source = self.config.get("source") or ""
        if source and Path(source).is_dir():
            # 2.1.3 (Befund 0a): Unter Linux EINE inotify-Instanz für
            # alle Beobachtungspunkte (watch_linux). watchdog legte bis
            # Version 6 pro schedule()-Aufruf eine eigene Instanz an –
            # mit den verengten Punkten aus 2.1.1 (pro Programm/
            # Unterordner einer) wurde das Instanz-Limit je Benutzer
            # (Standard 128, geteilt mit allen Programmen) gesprengt
            # und die Echtzeit-Überwachung fiel komplett aus.
            self._watch_fehlstellen = set()
            try:
                if sys.platform.startswith("linux"):
                    observer = _watch_linux.LinuxObserver()
                    observer.on_overflow = self._on_watch_overflow
                else:
                    observer = Observer()
                handler = _SourceEventHandler(self)
                if self._selection is None:
                    # Modus „folder": ganze Quelle rekursiv (bisheriges
                    # Verhalten für Sonderfälle).
                    observer.schedule(handler, source, recursive=True)
                    self._watches = {}
                    self._watch_wunsch = set()
                    self.log.info(_("Überwache Quelle: %s"), source)
                else:
                    # Modus „home_smart": nur die Auswahl beobachten –
                    # versteckte Programm-Ordner (.cache & Co.) lösen
                    # keinerlei Ereignisse mehr aus.
                    self._watches = self._schedule_smart(
                        observer, handler, Path(source)
                    )
                observer.daemon = True
                observer.start()
                self._observer = observer
                self._observer_naechster_versuch = 0.0
                if self._watch_fehlstellen:
                    # Befund 0b: Teilausfall – der Rest bleibt aktiv,
                    # die Lücken sichert der 5-Minuten-Abgleich ab.
                    self.log.warning(
                        _("Echtzeit-Überwachung eingeschränkt: %d "
                        "Beobachtungspunkte nicht möglich (Limit?). "
                        "Diese Ordner werden alle 5 Minuten geprüft."),
                        len(self._watch_fehlstellen),
                    )
            except OSError as exc:
                # z. B. inotify-Limit erschöpft. Kein Abbruch: Der
                # regelmäßige Abgleich holt die Änderungen trotzdem
                # nach (im 5-Minuten-Takt, Befund 0b).
                self._observer = None
                self._observer_naechster_versuch = time.time() + 300.0
                self.log.warning(
                    _("Echtzeit-Überwachung nicht möglich (%s). "
                    "Änderungen werden alle 5 Minuten über den "
                    "Abgleich übernommen."), exc,
                )
            self._emit(force=True)

    def _on_watch_overflow(self) -> None:
        """IN_Q_OVERFLOW: Ereignisse ging verloren → sofort lokaler
        Abgleich (Befund 0a) – kein stiller Verlust."""
        self.log.warning(
            _("Echtzeit-Überwachung: Ereignis-Warteschlange übergelaufen "
            "– gleiche Quelle und Sicherung jetzt lokal ab.")
        )
        self.request_full_scan()
        self._wake.set()

    def watch_status(self) -> str:
        """„ok“ / „eingeschraenkt“ / „ausgefallen“ (Befund 0c).

        Grundlage für die ehrliche Anzeige: Ist die Überwachung ganz
        oder teilweise aus, darf der Status nie nur „Alles aktuell“
        heißen. Ohne Quelle, vor/nach dem Lauf bzw. während des
        (asynchronen) Aufbaus gilt „ok“ – es gibt nichts zu melden.
        """
        if not (self.config.get("source") or ""):
            return "ok"
        if not (self._worker and self._worker.is_alive()):
            return "ok"  # Engine läuft nicht (z. B. Gestoppt/Fehler)
        if self._observer is None:
            if getattr(self, "_observer_starting", False):
                return "ok"  # Aufbau läuft gerade
            return "ausgefallen"
        if self._watch_fehlstellen:
            return "eingeschraenkt"
        return "ok"

    def restart_ueberwachung(self) -> None:
        """Öffentlich: Überwachung neu aufbauen (z. B. nachdem der
        Nutzer das System-Limit über den Hinweisdialog angehoben hat,
        Befund 0d)."""
        self._observer_naechster_versuch = 0.0
        self._start_observer_async()

    def _desired_watch_keys(self, source: Path) -> dict[str, tuple[bool, Path]]:
        """Gewünschte Beobachtungspunkte: Schlüssel → (rekursiv, Pfad).

        - Quellwurzel ("") NICHT rekursiv (nur oberste Ebene): neue
          Ordner und lose Dateien werden so erkannt, ohne dass
          versteckte Programm-Ordner Ereignisse auslösen.
        - Jeder ausgewählte sichtbare Ordner rekursiv.
        - Baustein-Wurzeln mit Positivliste VERENGT (M2): Wurzel und
          Profilordner flach (Dateien wie „Local State", „prefs.js"
          kommen so an), nur Unterordner mit gesichertem Inhalt
          rekursiv (z. B. „Extensions") – Cache- und Mail-Ablagen
          bekommen keinen Beobachtungspunkt mehr. Bei Flatpak heißt
          das: „.var/app" flach (neue Programme werden erkannt) plus
          je „.var/app/<id>/config" ein eigener Punkt.
        - Baustein-Wurzeln ohne Positivliste („**") rekursiv;
          einzelne Baustein-Dateien über ihren Elternordner (flach).
        """
        assert self._selection is not None
        wunsch: dict[str, tuple[bool, Path]] = {"": (False, source)}
        for name in self._selection.ausgewaehlte_ordner():
            pfad = source / name
            if name not in wunsch and pfad.is_dir():
                wunsch[name] = (True, pfad)
        for preset, wurzel in self._selection._preset_wurzeln:
            rel_pfad = wurzel["pfad"]
            pfad = source / rel_pfad
            try:
                if pfad.is_file():
                    eltern = str(Path(rel_pfad).parent)
                    if eltern not in wunsch:
                        wunsch[eltern] = (False, pfad.parent)
                    continue
                if not pfad.is_dir():
                    continue
                relevant = _presets.relevante_unterordner(wurzel)
                if relevant is None:
                    # Keine Eingrenzung möglich → rekursiv wie bisher.
                    if rel_pfad not in wunsch:
                        wunsch[rel_pfad] = (True, pfad)
                    continue
                aussparungen = _presets.beobachten_aussparungen(
                    preset, wurzel)
                wunsch.setdefault(rel_pfad, (False, pfad))
                for profil in sorted(
                        p for p in pfad.iterdir() if p.is_dir()):
                    rel_profil = f"{rel_pfad}/{profil.name}"
                    wunsch.setdefault(rel_profil, (False, profil))
                    try:
                        unterordner = sorted(
                            u for u in profil.iterdir() if u.is_dir())
                    except OSError:
                        continue
                    for unter in unterordner:
                        if unter.name not in relevant:
                            continue
                        if _presets.ausgespart(unter.name, aussparungen):
                            continue
                        rel_unter = f"{rel_profil}/{unter.name}"
                        wunsch.setdefault(rel_unter, (True, unter))
            except OSError:
                continue
        return wunsch

    def _schedule_smart(
        self, observer: "Observer", handler, source: Path
    ) -> dict:
        """Beobachtungspunkte für den Modus „home_smart" (Abschnitt 3).

        Befund 0b: Scheitert ein einzelner Punkt, bleiben alle anderen
        aktiv. Fehlstellen werden gezählt und von der Anzeige gemeldet;
        der 5-Minuten-Abgleich sichert sie ab.
        """
        wunsch = self._desired_watch_keys(source)
        self._watch_wunsch = set(wunsch)
        watches: dict = {}
        for schluessel, (rekursiv, pfad) in wunsch.items():
            try:
                watches[schluessel] = observer.schedule(
                    handler, str(pfad), recursive=rekursiv
                )
            except OSError as exc:
                self._watch_fehlstellen.add(str(pfad))
                self.log.warning(
                    _("Beobachtungspunkt %s nicht möglich: %s"),
                    schluessel or "(Quelle)", exc,
                )
        # Einzelne Unterordner, die bei der rekursiven Anmeldung
        # scheiterten (nur die eigene Linux-Schicht meldet sie so).
        for fehlstelle in getattr(observer, "fehlstellen", []):
            self._watch_fehlstellen.add(fehlstelle)
        self.log.info(
            _("Echtzeit-Überwachung: %d Beobachtungspunkte "
            "(vorher: gesamte Quelle rekursiv, inkl. aller "
            "versteckten Programm-Ordner)."),
            len(watches),
        )
        return watches

    def _resync_watches(self) -> None:
        """Beobachtungspunkte mit der aktuellen Auswahl abgleichen.

        Nur bei echten Änderungen (Ordner kommt hinzu/weg, Baustein
        taucht auf) wird der Observer neu aufgesetzt – ein laufender
        Abgleich bleibt ungestört."""
        if self._observer is None or self._selection is None:
            return
        source = Path(self.config.get("source") or "")
        try:
            wunsch = self._desired_watch_keys(source)
        except OSError:
            return
        # Vergleich gegen den letzten WUNSCH, nicht gegen die
        # erfolgreich angemeldeten Punkte: Dauerhafte Fehlstellen
        # (Befund 0b) dürfen keine Neustart-Schleife auslösen.
        if set(wunsch) != self._watch_wunsch:
            self._start_observer_async()

    # --------------------------------------------------------- Pause
    def setup_age_hours(self) -> float | None:
        """Stunden seit Abschluss der Einrichtung (None = unbekannt).

        Grundlage für den entschärften Notbremse-Dialog (K1.3): In den
        ersten 24 Stunden ist „Löschaufträge verwerfen“ der Standard.
        """
        roh = self.state_db.stat_get("setup_ts", "")
        try:
            ts = float(roh)
        except (TypeError, ValueError):
            return None
        if ts <= 0:
            return None
        return (time.time() - ts) / 3600.0

    @property
    def paused(self) -> bool:
        return self._paused

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        if not paused:
            self._wake.set()
        self._emit()

    # --------------------------------------------------------- Ereignisse
    def _rel(self, path: str) -> str | None:
        source = self.config.get("source") or ""
        try:
            return str(Path(path).relative_to(Path(source)))
        except ValueError:
            return None

    def _is_internal(self, rel: str) -> bool:
        """Pfade, die niemals synchronisiert werden dürfen.

        - ``.crosswalk`` (Metadaten am Ziel – sicherheitshalber auch in
          der Quelle ignorieren)
        - ``.SynologyDrive`` (Arbeitsdaten des Synology-Drive-Clients:
          zehntausende Temp-/Signaturdateien, kein Nutzerinhalt)
        - das eigene Daten- und Konfigverzeichnis, falls es innerhalb
          der Quelle liegt (Log + state.db ändern sich ständig und
          würden eine Endlosschleife auslösen).
        """
        if rel.split(os.sep)[0] in (META_DIR_NAME, ".SynologyDrive"):
            return True
        source = self.config.get("source") or ""
        if not source:
            return False
        for special in (DATA_DIR, CONFIG_DIR):
            try:
                prefix = str(Path(special).relative_to(Path(source)))
            except (ValueError, TypeError):
                continue
            if rel == prefix or rel.startswith(prefix + os.sep):
                return True
        return False

    def notify_changed(self, abs_path: str) -> None:
        """Datei neu/geändert → nach Ruhephase in die Queue."""
        rel = self._rel(abs_path)
        if rel is None or self._ist_ausgeschlossen(rel):
            return
        if self._is_internal(rel):
            return
        if self._selection is not None:
            if self._selection.ist_markerdatei(rel):
                # .nobackup/CACHEDIR.TAG neu oder geändert: kann die
                # Auswahl eines ganzen Ordners kippen → Merker-Cache
                # leeren und neu abgleichen. Die Markierungsdatei
                # selbst wird nie gesichert.
                self._selection.invalidate_marker_cache(os.path.dirname(rel))
                self.request_full_scan()
                return
            if not self._selection.is_selected(rel):
                return
        settle = max(0.05, float(self.config.get("settle_seconds", 2.0)))
        with self._lock:
            # Nur die Fälligkeit merken – KOSTENLOS pro Ereignis, auch
            # bei tausenden gleichzeitig. Jedes neue Ereignis zur selben
            # Datei verlängert die Ruhephase (wie bisher).
            due = time.monotonic() + settle
            self._settle_due[rel] = due
            # Gruppen (Abschnitt 4.3): Passwort-Speicher & Co. müssen
            # ZUSAMMEN gesichert werden – Partner mit derselben
            # Fälligkeit vormerken, damit ein Durchgang beide erfasst.
            if self._selection is not None:
                for member in self._selection.gruppenmitglieder(rel):
                    if member != rel:
                        self._settle_due[member] = due

    def _settler_loop(self) -> None:
        """Reiht „beruhigte" Dateien gebündelt in die Queue ein.

        Ein einziger Hintergrund-Thread für alle Settle-Fristen:
        schont die Thread-Zahl bei Massen-Ereignissen und schreibt
        fällige Einträge in EINER Transaktion (enqueue_many) statt
        einzeln."""
        while not self._stop.is_set():
            try:
                now = time.monotonic()
                with self._lock:
                    due = [
                        rel
                        for rel, when in self._settle_due.items()
                        if when <= now
                    ]
                    for rel in due:
                        del self._settle_due[rel]
                if due:
                    # 0.2.9: Echtes Änderungsereignis → ein vorhandener
                    # Fehlerstatus (Wartezeit/Parken) wird zurückgesetzt,
                    # die Datei ist sofort wieder fällig (2.3).
                    self.state_db.enqueue_many(
                        [(rel, OP_UPSERT) for rel in due],
                        reset_fehler=True,
                    )
                    self._wake.set()
                    self._emit()
                # 0.2.2 (Befund 7c): aufgeschobene Baustein-Dateien am
                # Intervallende nachholen – der letzte Stand des
                # Intervalls geht nie verloren.
                nachlauf = self._preset_nachlauf_faellig()
                if nachlauf:
                    self.state_db.enqueue_many(
                        [(rel, OP_UPSERT) for rel in nachlauf])
                    self._wake.set()
                    self._emit()
            except Exception:  # noqa: BLE001 – Settler darf nie sterben
                # 2.1.3 (Befund 0): Ein Fehler hier würde die
                # Echtzeit-Sicherung lautlos stoppen (die Anzeige
                # bliebe „Alles aktuell").
                self.log.exception(
                    _("Fehler beim Einreihen beruhigter Dateien."))
            self._stop.wait(0.5)

    def notify_deleted(self, abs_path: str) -> None:
        rel = self._rel(abs_path)
        if rel is None or self._ist_ausgeschlossen(rel):
            return
        if self._is_internal(rel):
            return
        if self._selection is not None:
            if self._selection.ist_markerdatei(rel):
                # Markierungsdatei entfernt → der Ordner kann wieder in
                # die Auswahl rücken.
                self._selection.invalidate_marker_cache(os.path.dirname(rel))
                self.request_full_scan()
                return
            if not self._selection.is_selected(rel):
                # Nicht ausgewählt = keine Löschung (Abschnitt 7):
                # Abgewähltes bleibt unangetastet am Ziel stehen.
                return
        # Löschungen sofort einreihen (kein Abwarten nötig).
        # 0.2.9: Echtes Löschereignis → Fehlerstatus zurücksetzen.
        self._drop_settled(rel)
        self.state_db.enqueue(rel, OP_DELETE, reset_fehler=True)
        self._wake.set()
        self._emit()

    def notify_dir_moved(self, src_path: str, dest_path: str) -> None:
        """Ordner umbenannt/verschoben: Die alte Seite wird als Löschung
        behandelt; liegt die neue Seite innerhalb der Quelle, stößt ein
        Vollabgleich die Übertragung des neuen Orts an."""
        self.notify_dir_deleted(src_path)
        if self._rel(dest_path) is not None:
            self.request_full_scan()

    def notify_dir_deleted(self, abs_path: str) -> None:
        """Ordner gelöscht oder aus der Quelle herausbewegt.

        watchdog meldet dafür nur EIN Ereignis für den Ordner, nicht für
        jede enthaltene Datei. Damit der Ordner bei Typ 2 nicht dauerhaft
        am Ziel stehen bleibt, werden alle Dateien am Ziel unterhalb des
        Ordners einzeln als Löschauftrag eingereiht – sie laufen wie
        jede andere Löschung über die Notbremse. Ist das Ziel gerade
        nicht erreichbar, holt es der regelmäßige Vollabgleich nach.
        """
        rel = self._rel(abs_path)
        if rel is None or self._is_internal(rel):
            return
        if self._ist_ausgeschlossen(rel):
            return
        if self.config.get("delete_mode") == DELETE_MODE_KEEP:
            return  # Typ 1: am Ziel niemals löschen
        self._drop_settled(rel, subtree=True)
        target_raw = (self.config.get("target") or "").strip()
        if not target_raw:
            return
        target_root = Path(target_raw)
        target_dir = target_root / rel
        try:
            if not target_dir.is_dir():
                return
            batch: list[tuple[str, str]] = []
            for root, dirs, files in os.walk(target_dir):
                dirs[:] = [d for d in dirs if d != META_DIR_NAME]
                for name in files:
                    if self._is_engine_temp(name):
                        continue
                    file_rel = os.path.relpath(
                        os.path.join(root, name), target_root
                    )
                    # K1: nur eigene Übertragungen; außerdem nur, was
                    # zur aktuellen Auswahl gehört.
                    if (
                        not self._is_selected(file_rel)
                        or not self.state_db.was_transferred(file_rel)
                    ):
                        continue
                    batch.append((file_rel, OP_DELETE))
        except OSError:
            return  # Ziel klemmt – der Vollabgleich holt es später nach
        if batch:
            # 0.2.9: Echtes Löschereignis → Fehlerstatus zurücksetzen.
            self.state_db.enqueue_many(batch, reset_fehler=True)
            self._wake.set()
            self._emit()

    def _drop_settled(self, rel: str, subtree: bool = False) -> None:
        """Verwirft wartende Settle-Einträge für einen Pfad/Teilbaum."""
        with self._lock:
            keys = [
                key
                for key in self._settle_due
                if key == rel or (subtree and key.startswith(rel + os.sep))
            ]
            for key in keys:
                del self._settle_due[key]

    # ------------------------------------------------- Neue Ordner (§5)
    def notify_dir_created(self, abs_path: str) -> None:
        """Ordner neu angelegt/eingefügt.

        Interessant ist nur die oberste Ebene: Ein neuer sichtbarer
        Ordner bekommt einen eigenen Beobachtungspunkt, sein Inhalt
        wird umgehend gesichert, und bei unbekannten Ordnern läuft die
        Größenprüfung mit Hinweis an."""
        rel = self._rel(abs_path)
        if rel is None or os.sep in rel or "/" in rel:
            return  # nur oberste Ebene (Unterordner laufen über den
            # rekursiven Beobachtungspunkt ihres Elternordners mit)
        name = rel
        if self._selection is None:
            # Modus „folder": rekursive Beobachtung deckt alles ab.
            self._enqueue_tree(name)
            return
        if name.startswith("."):
            # Versteckter Ordner: könnte eine Baustein-Wurzel sein
            # (z. B. Thunderbird gerade installiert).
            self._resync_watches()
            return
        if name in self._selection.excluded_toplevel:
            return
        # Neuen Beobachtungspunkt + Auswahl aufnehmen und Inhalt sichern.
        self._resync_watches()
        self._enqueue_tree(name)
        self._handle_known_folder(name)

    def _enqueue_tree(self, rel_root: str) -> None:
        """Alle ausgewählten Dateien unterhalb eines Ordners einreihen.

        Nutzt den normalen Settle-Pfad: Gerade hineinkopierte Ordner
        (VM-Images, Fotoarchive) wachsen noch – Stabilitätsprüfung und
        Ruhephase greifen wie bei jeder anderen Änderung.
        """
        source = Path(self.config.get("source") or "")
        basis = source / rel_root
        try:
            for root, dirs, files in os.walk(basis):
                for name in files:
                    self.notify_changed(os.path.join(root, name))
        except OSError:
            pass

    def _handle_known_folder(self, name: str) -> None:
        """„Bekannte Ordner" pflegen; bei NEUEN Ordnern Größenprüfung."""
        if not self._known_initialized:
            return  # Erster Lauf: Bestand still übernehmen (Scan unten)
        known = list(self.config.get("known_toplevel", []))
        if name in known:
            return
        known.append(name)
        self.config.set("known_toplevel", known)
        self.config.save()
        self.log.info(_("Neuer Ordner wird ab jetzt gesichert: %s"), name)
        self._start_size_check(name)

    def _update_known_toplevel(self) -> None:
        """Gleicht die Liste bekannter Ordner nach einem Abgleich ab.

        Deckt Ordner ab, die entstanden sind, WÄHREND die App nicht
        lief (für solche gab es kein Dateisystem-Ereignis)."""
        if self._selection is None:
            return
        aktuell = [
            name
            for name, ist_ordner in self._selection.sichtbare_eintraege()
            if ist_ordner
        ]
        known = list(self.config.get("known_toplevel", []))
        if not self._known_initialized:
            # Erstlauf (Neuinstallation oder Migration aus 1.x/2.0):
            # Der gesamte Bestand gilt als bekannt – KEINE Hinweisflut
            # für Ordner, die es schon immer gab.
            self.config.set("known_toplevel", aktuell)
            self.config.save()
            self._known_initialized = True
            self.state_db.stat_set("known_toplevel_initialized", "1")
            return
        geaendert = False
        for name in aktuell:
            if (
                name not in known
                and name not in self._selection.excluded_toplevel
            ):
                known.append(name)
                geaendert = True
                self.log.info(
                    _("Neuer Ordner wird ab jetzt gesichert: %s"), name
                )
                self._start_size_check(name)
        if geaendert:
            self.config.set("known_toplevel", known)
            self.config.save()

    def _start_size_check(self, name: str) -> None:
        """Größe eines neuen Ordners im Hintergrund bestimmen.

        Läuft erst nach einer kurzen Beruhigungsphase: Beim Einfügen
        eines Ordners meldet das Dateisystem den Ordner sofort, der
        Inhalt wächst aber noch – erst dann ist die Größe aussagekräftig.
        """
        if name in self._size_checks_running:
            return  # läuft bereits (Ereignis + Abgleich können doppeln)
        self._size_checks_running.add(name)
        source = Path(self.config.get("source") or "")
        schwelle = (
            float(self.config.get("new_folder_notify_gb", 5)) * 1024**3
        )
        verzoegerung = max(
            3.0, float(self.config.get("settle_seconds", 2.0)) * 2
        )

        def arbeiten() -> None:
            try:
                if self._stop.wait(verzoegerung):
                    return
                groesse = 0
                try:
                    for root, _dirs, files in os.walk(source / name):
                        if self._stop.is_set():
                            return
                        for datei in files:
                            try:
                                groesse += os.path.getsize(
                                    os.path.join(root, datei)
                                )
                            except OSError:
                                pass
                except OSError:
                    return
                if groesse < schwelle:
                    return
                with self._lock:
                    self._new_folder_notice = {"name": name, "size": groesse}
                self.log.info(
                    _("Neuer Ordner %s ist %.1f GB groß – Hinweis im Fenster."),
                    name, groesse / 1024**3,
                )
                self._emit(force=True)
            finally:
                self._size_checks_running.discard(name)

        threading.Thread(
            target=arbeiten, name="crosswalk-sizecheck", daemon=True
        ).start()

    def accept_new_folder(self) -> None:
        """Nutzer bestätigt den neuen Ordner („In Ordnung")."""
        with self._lock:
            self._new_folder_notice = None
        self._emit(force=True)

    def exclude_new_folder(self) -> None:
        """Nutzer will den neuen Ordner NICHT sichern („Nicht sichern").

        Der Ordner landet auf der Auswahlliste „nicht sichern"; was
        bereits am Sicherungsordner liegt, bleibt stehen (bewusst kein
        Löschen – Abschnitt 5)."""
        with self._lock:
            notice = self._new_folder_notice
            self._new_folder_notice = None
        if not notice:
            return
        name = notice["name"]
        excluded = list(self.config.get("excluded_toplevel", []))
        if name not in excluded:
            excluded.append(name)
        known = [n for n in self.config.get("known_toplevel", []) if n != name]
        self.config.set("excluded_toplevel", excluded)
        self.config.set("known_toplevel", known)
        self.config.save()
        self.log.info(_("Ordner wird nicht gesichert: %s"), name)
        self.reload_config()
        self._emit(force=True)

    @staticmethod
    def _is_engine_temp(name: str) -> bool:
        """Eigene Temp-Dateien am Ziel (atomare Übertragung) – niemals
        als Nutzerdatei behandeln (weder löschen noch übertragen)."""
        return name.startswith(".crosswalk-tmp-")

    # --------------------------------------------------------- Ziel-Check
    def target_available(self) -> bool:
        raw_target = (self.config.get("target") or "").strip()
        if not raw_target:
            return False
        # Achtung: Path("") waere "." – daher raw_target strikt pruefen.
        target = Path(raw_target)
        expected_mount = (self.config.get("expected_mount") or "").strip()
        if expected_mount and not os.path.ismount(expected_mount):
            return False
        now = time.time()
        # Existenz prüfen (kurz gecacht, damit Massen-Abfolgen nicht pro
        # Datei eine Netzwerk-Runde kosten). Ein weggebrochener Mount
        # wird dadurch nicht verdeckt: Die Schreibroutine prüft die
        # Zielwurzel unmittelbar vor jedem Schreibzugriff erneut.
        if getattr(self, "_isdir_ok_until", 0.0) < now:
            if not self._io_with_timeout(lambda t: t.is_dir(), target):
                return False
            self._isdir_ok_until = now + 2.0
        # Schreibprobe (gecacht über wenige Sekunden, um Traffic zu sparen).
        if getattr(self, "_probe_ok_until", 0.0) > now:
            return True
        if not self._io_with_timeout(self._write_probe, target):
            return False
        self._probe_ok_until = now + 30
        return True

    @staticmethod
    def _write_probe(target: Path) -> bool:
        # Die Zielwurzel NIEMALS selbst anlegen: Ist sie weg (Mount
        # abgebrochen), würde die Probe sonst einen lokalen
        # Schattenordner erzeugen und den Mount-Verlust verdecken.
        if not target.is_dir():
            return False
        meta = target / META_DIR_NAME
        meta.mkdir(exist_ok=True)
        probe = meta / ".probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True

    def _io_with_timeout(self, func, *args, timeout: float = 8.0) -> bool:
        """Dateizugriff mit Timeout.

        Ein toter CIFS/SMB-Mount laesst jeden Zugriff (stat, open) im
        Kernel haengen – ohne Absicherung wuerde der Sync-Worker fuer
        immer blockieren. Deshalb laeuft der Zugriff in einem Neben-
        Thread; laeuft noch ein aelterer Aufruf, gilt das Ziel weiterhin
        als nicht erreichbar (es entsteht hoechstens ein wartender
        Thread, kein Thread-Stau).
        """
        if getattr(self, "_io_busy", False):
            return False
        self._io_busy = True
        result: list[bool] = []

        def runner() -> None:
            try:
                result.append(bool(func(*args)))
            except OSError:
                result.append(False)
            finally:
                self._io_busy = False

        threading.Thread(target=runner, daemon=True).start()
        deadline = time.time() + timeout
        while time.time() < deadline:
            if result:
                return result[0]
            if not self._io_busy:
                return False
            time.sleep(0.05)
        self.log.warning(
            _("Zeitüberschreitung beim Zugriff auf das Ziel – "
            "Mount klemmt (Netzwerk weg oder Synology im Standby?).")
        )
        return False

    # --------------------------------------------------------- Worker
    def _run(self) -> None:
        self.request_full_scan()
        # 0.2.2 (Befund 3b): Der Pflegelauf läuft täglich statt
        # stündlich, und sein Zeitpunkt übersteht den Neustart
        # (Zustandsdatenbank). Er läuft NICHT sofort beim ersten
        # Programmstart: Liegt am Ziel schon eine große Sicherung
        # (Update-Fall), müsste der Abgleich des Zeitleisten-Bestands
        # sonst sofort das ganze Netzlaufwerk durchlaufen – der
        # Arbeitsfaden wäre blockiert und Echtzeit-Änderungen müssten
        # warten (Befund 1a). Erster Lauf spätestens 24 h nach
        # Installation/Update; der Zeitleisten-Bestand wird unabhängig
        # davon bei der ersten Abfrage aufgebaut (Befund 3b).
        try:
            letzte_wartung = float(
                self.state_db.stat_get("last_maintenance", "") or 0.0
            )
        except ValueError:
            letzte_wartung = 0.0
        if not letzte_wartung:
            letzte_wartung = time.time()
            self.state_db.stat_set("last_maintenance", str(letzte_wartung))
        # 0.2.3 (Abschnitt 3a): Scheitert der Pflegelauf, liegt bis zu
        # diesem Zeitpunkt eine Sperre auf weiteren Versuchen – sonst
        # liefe der vollständige Netzlaufwerk-Durchlauf bei jedem
        # Schleifendurchlauf erneut an. Übersteht den Neustart
        # (Zustandsdatenbank).
        try:
            wartung_gesperrt_bis = float(
                self.state_db.stat_get("maintenance_retry_after", "")
                or 0.0
            )
        except ValueError:
            wartung_gesperrt_bis = 0.0
        poll = max(1.0, float(self.config.get("poll_seconds", 5.0)))
        while not self._stop.is_set():
            try:
                if self._paused:
                    self._set_state(EngineState.PAUSED)
                    self._wait(poll)
                    continue
                if not self.config.get("source") or not self.config.get("target"):
                    self._set_state(EngineState.NO_CONFIG)
                    self._wait(poll)
                    continue
                if not self.target_available():
                    self._target_announced = False
                    self._set_state(EngineState.OFFLINE)
                    self._wait(poll)
                    continue
                if not self._target_announced:
                    self._target_announced = True
                    self.log.info(
                        _("Zielordner erreichbar: %s"),
                        self.config.get("target"),
                    )

                # Ausstehender Aufräum-Auftrag (Einstellungen → Erweitert)
                if self._cleanup_requested:
                    self._cleanup_requested = False
                    self._run_cleanup_unselected()

                # Ziel erreichbar: erst wartende Uebertragungen abarbeiten
                # (Nachhol-Queue hat Vorrang!), dann den Vollabgleich.
                self._flush_queue()
                if time.time() >= self._next_full_scan:
                    # 2.1.3 (Befund 1b): Tiefenabgleich (mit Ziel-
                    # Durchlauf) nur noch bei Bedarf – der regelmäßige
                    # Abgleich vergleicht lokal gegen die
                    # Übertragungsliste.
                    deep = self._deep_scan_faellig()
                    completed = self._full_scan(deep=deep)
                    if completed and not self._initial_done:
                        self._initial_done = True
                        self.state_db.stat_set("initial_scan_done", "1")
                        self.log.info(_("Erster Abgleich abgeschlossen."))
                    if completed and deep:
                        self.state_db.stat_set(
                            "last_deep_scan", str(time.time())
                        )
                    minutes = float(self.config.get("full_scan_minutes", 60))
                    if minutes > 0 and self.watch_status() != "ok":
                        # Befund 0b: Nicht beobachtete Ordner werden
                        # alle 5 Minuten geprüft, statt stündlich. Der
                        # Abgleich vergleicht lokal (Befund 1b) – der
                        # kurze Takt kostet kein Netzlaufwerk-Tempo.
                        minutes = min(minutes, 5.0)
                    self._next_full_scan = (
                        time.time() + minutes * 60 if minutes > 0 else float("inf")
                    )
                # Der Scan kann neue Dateien vorgemerkt haben – direkt hinterher.
                self._flush_queue()

                if (
                    time.time() - letzte_wartung > 24 * 3600
                    and time.time() >= wartung_gesperrt_bis
                ):
                    # 0.2.2 (Befund 3b): täglicher Pflegelauf = derselbe
                    # Code wie der öffentliche Sofort-Lauf (2.1.2).
                    try:
                        self.run_maintenance()
                    except Exception as exc:  # noqa: BLE001 – Schleife läuft weiter
                        # 0.2.3 (Abschnitt 3): Frühestens nach einer
                        # Stunde ein neuer Versuch; der Fehler steht mit
                        # Ursache im Protokoll. Die Anzeige bleibt im
                        # Normalzustand – die Echtzeit-Sicherung läuft
                        # davon unberührt weiter (3b).
                        wartung_gesperrt_bis = time.time() + 3600
                        self.state_db.stat_set(
                            "maintenance_retry_after",
                            str(wartung_gesperrt_bis),
                        )
                        self.log.error(
                            _("Pflegelauf fehlgeschlagen (Ursache: %s) – "
                            "nächster Versuch frühestens in einer "
                            "Stunde."), exc, exc_info=True,
                        )
                    else:
                        letzte_wartung = time.time()
                        self.state_db.stat_set(
                            "last_maintenance", str(letzte_wartung)
                        )
                        if wartung_gesperrt_bis:
                            wartung_gesperrt_bis = 0.0
                            self.state_db.stat_set(
                                "maintenance_retry_after", "0"
                            )

                if self._state not in (EngineState.ERROR,):
                    self._set_state(
                        EngineState.SYNCING
                        if self.state_db.pending_count_aktiv()
                        else EngineState.IDLE
                    )
                self._wait(poll)
            except Exception as exc:  # noqa: BLE001 – Hauptschleife darf nie sterben
                self.log.exception(_("Unerwarteter Fehler in der Sicherungsschleife."))
                self._set_state(EngineState.ERROR, str(exc))
                self._wait(poll * 2)

    def _wait(self, seconds: float) -> None:
        self._wake.wait(seconds)
        self._wake.clear()

    def _deep_scan_faellig(self) -> bool:
        """Wann läuft der Tiefenabgleich (liest das Netzlaufwerk)?

        2.1.3 (Befund 1b): nur noch
        - beim allerersten Abgleich,
        - nach „Sicherung auf diesem Rechner fortführen" (K1),
        - zur einmaligen Migration der Übertragungsliste, und
        - einmal täglich im Leerlauf (nichts ausstehend).
        Alle anderen Abgleiche vergleichen lokal gegen die
        Übertragungsliste – ohne Netzlaufwerk-Zugriff.
        """
        if not self._initial_done:
            return True
        if self.config.get("adopt_existing_on_start"):
            return True
        if not self.state_db.stat_get("transferred_migrated", ""):
            return True
        try:
            letzter = float(
                self.state_db.stat_get("last_deep_scan", "0") or 0
            )
        except ValueError:
            letzter = 0.0
        return (
            self.state_db.pending_count_aktiv() == 0
            and time.time() - letzter > 24 * 3600
        )

    # --------------------------------------------------------- Watchdog
    def _progress_ping(self) -> None:
        """Wird bei jedem abgeschlossenen Arbeitsschritt gerufen."""
        self._last_progress = time.time()
        if self._hang_reported:
            self._hang_reported = False
            self.log.info(_("Übertragung läuft wieder."))
            if self._state == EngineState.ERROR:
                self._set_state(EngineState.SYNCING)

    def _watchdog(self) -> None:
        """Erkennt einen haengenden Worker und meldet ihn sichtbar.

        Stirbt ein CIFS-Mount mitten in stat()/copy(), haengt der
        Worker im Kernel (D-State) – in Python nicht abfangbar. Ohne
        diesen Waechter bliebe der Status fuer immer auf
        „Synchronisiere" stehen, obwohl nichts mehr passiert (genau
        der Fehler, der zu falschen Erfolgsmeldungen fuehrt).
        """
        while not self._stop.is_set():
            hang_after = float(self.config.get("hang_minutes", 5)) * 60.0
            if hang_after <= 0:
                hang_after = 300.0
            interval = min(10.0, max(0.5, hang_after / 3))
            self._stop.wait(interval)
            if self._stop.is_set():
                return
            self._ensure_observer_alive()
            if self._paused or self._hang_reported:
                self._arbeit_seit = None
                continue
            if self._state not in (
                EngineState.SYNCING,
                EngineState.INDEXING,
                EngineState.CHECKING,
            ):
                self._arbeit_seit = None
                continue
            try:
                # 0.3.6 (Befund F5b): Nur FÄLLIGE Arbeit zählt. Aufträge
                # in der Wartezeit (Staffel nach einem Fehlversuch) und
                # geparkte Problemdateien sind kein Zeichen eines
                # Hängers – die Anzeigen rechnen weiterhin mit
                # pending_count_aktiv().
                faellig = self.state_db.faellig_count()
            except Exception:  # noqa: BLE001 – Waechter darf nie sterben
                continue
            if faellig == 0 and self._state not in (
                EngineState.INDEXING, EngineState.CHECKING
            ):
                self._arbeit_seit = None
                continue
            # 0.3.6 (Befund F5a): Die Uhr läuft frühestens ab dem
            # Moment, in dem fällige Arbeit anliegt – eine Ruhephase
            # davor (der letzte Fortschritt liegt lange zurück, weil
            # schlicht nichts zu tun war) zählt nicht mit.
            if self._arbeit_seit is None:
                self._arbeit_seit = time.time()
            silent = time.time() - max(self._last_progress, self._arbeit_seit)
            if silent > hang_after:
                self._hang_reported = True
                msg = (
                    f"Seit {int(silent)} Sekunden keine Übertragung, "
                    f"obwohl {faellig} Dateien warten – der Zugriff auf "
                    f"das Ziel hängt (Mount klemmt?). Netzlaufwerk prüfen "
                    f"(findmnt) und Crosswalk neu starten."
                )
                self.log.error(_("Übertragung hängt: %s"), msg)
                self._set_state(EngineState.ERROR, msg)

    def _ensure_observer_alive(self) -> None:
        """Erkennt eine gestorbene Echtzeit-Überwachung und startet sie neu.

        Läuft der Observer-Thread nicht mehr (z. B. nach einem Fehler im
        Dispatcher), würde das sonst unbemerkt bleiben – der stündliche
        Vollabgleich kaschiert den Ausfall. Deshalb: sichtbarer
        Fehlerstatus + Neustart (mit Abklingzeit, damit ein dauerhaft
        scheiternder Aufbau nicht im Sekundentakt wiederholt wird)."""
        if getattr(self, "_observer_starting", False):
            return
        observer = self._observer
        if observer is None:
            # 2.1.3 (Befund 0b): Aufbau lief nie oder schlug fehl (z. B.
            # Limit erschöpft). Mit Abklingzeit erneut versuchen – das
            # Limit kann sich ändern (andere Programme beendet, Nutzer
            # hat das Limit über den Hinweisdialog angehoben). Bis
            # dahin sichert der 5-Minuten-Abgleich alles ab.
            now = time.time()
            if (
                now >= self._observer_naechster_versuch
                and (self.config.get("source") or "")
            ):
                self._observer_naechster_versuch = now + 300.0
                self.log.info(
                    _("Echtzeit-Überwachung: neuer Aufbauversuch …")
                )
                self._start_observer_async()
            return
        if observer.is_alive():
            if self._observer_restart_pending:
                self._observer_restart_pending = False
                self.log.info(_("Echtzeit-Überwachung läuft wieder."))
                if self._state == EngineState.ERROR:
                    # Der nächste Worker-Durchlauf setzt den passenden Stand.
                    self._set_state(EngineState.IDLE)
            return
        now = time.time()
        if now - self._observer_last_restart < 60.0:
            return
        self._observer_last_restart = now
        self._observer_restart_pending = True
        self._observer = None
        self.log.error(
            _("Echtzeit-Überwachung ist unerwartet gestoppt – wird neu "
            "gestartet. Bis dahin sichert der regelmäßige Abgleich "
            "weiter.")
        )
        self._set_state(
            EngineState.ERROR,
            "Echtzeit-Überwachung abgestürzt – Neustart läuft; der "
            "regelmäßige Abgleich sichert weiter.",
        )
        self._start_observer_async()

    # --------------------------------------------------------- Queue abarbeiten
    def _flush_queue(self) -> None:
        upserts = 0
        deletes = 0
        target_root = Path(self.config.get("target"))
        # Gruppen (Abschnitt 4.3): Alle Mitglieder einer Gruppe bekommen
        # im selben Lauf denselben Versionsstempel – egal, ob die
        # Änderung über Ereignisse hereinkam (notify_changed reiht ALLE
        # Mitglieder in die Queue) oder über den Vollabgleich (nur die
        # geänderte Datei). Dazu drei Merker für diesen Lauf:
        # - im_lauf: tatsächlich übertragene Dateien
        # - gruppen_stempel: Gruppe → vergebener Stempel
        # - aktive_gruppen: Gruppen mit mind. einer echten Übertragung
        im_lauf: set[str] = set()
        gruppen_stempel: dict[frozenset, str] = {}
        aktive_gruppen: set[frozenset] = set()
        # 0.2.10 (Befund F0): Drossel-Schlüssel, in deren Gruppe in
        # DIESEM Lauf bereits etwas übertragen wurde. Sie dürfen die
        # restlichen Mitglieder desselben Laufs nicht mehr drosseln –
        # sonst blockiert die eigene Scharfschaltung (2.2: die Drossel
        # wird scharf, sobald IRGENDEIN Mitglied übertragen wurde) den
        # gemeinsamen Stand.
        drossel_im_lauf: set = set()
        # H2: Die dconf-Gruppe (Binärdatei + lesbarer Abzug) bekommt
        # den Abzug EINMAL pro Lauf frisch geschrieben, BEVOR das
        # erste Mitglied übertragen wird – egal in welcher Reihenfolge
        # die Aufträge in der Queue liegen. Nur so haben Abzug und
        # Binärdatei im selben Stand denselben Inhalt-Zeitpunkt.
        # 0.2.10: Der Abzug wird erst NACH der Drosselprüfung
        # geschrieben (2.2) und nur bei geändertem Inhalt (2.1) – sonst
        # zündet der eigene Schreibvorgang die Überwachung endlos.
        dconf_erfrischt: set[frozenset] = set()
        try:
            while not self._stop.is_set() and not self._paused:
                batch = self.state_db.peek_batch(50)
                if not batch:
                    break
                self._set_state(EngineState.SYNCING)
                for item in batch:
                    if (
                        self._stop.is_set()
                        or self._paused
                        or not self.target_available()
                    ):
                        return
                    # Notbremse VOR dem naechsten Loeschvorgang.
                    if (
                        item.op == OP_DELETE
                        and self.config.get("delete_mode") != DELETE_MODE_KEEP
                        and self._recent_deletes() >= self._delete_limit()
                    ):
                        self._trip_delete_guard()
                        return
                    if item.op == OP_DELETE:
                        self._vorgang(
                            f"Verschiebe in den Papierkorb: {item.rel_path}"
                        )
                    else:
                        self._vorgang(f"Übertrage: {item.rel_path}")
                    try:
                        # Gruppen (Abschnitt 4.3): Partner-Dateien mit
                        # identischem Versionsstempel im selben Durchgang
                        # sichern – sonst passt z. B. der Schlüssel nicht
                        # mehr zu den gespeicherten Zugangsdaten.
                        gruppe: list[str] = []
                        stempel: str | None = None
                        gkey: frozenset | None = None
                        if item.op == OP_UPSERT and self._selection is not None:
                            mitglieder = self._selection.gruppenmitglieder(
                                item.rel_path
                            )
                            gruppe = [
                                m for m in mitglieder if m != item.rel_path
                            ]
                            if gruppe:
                                gkey = frozenset(mitglieder)
                                stempel = gruppen_stempel.setdefault(
                                    gkey, _stamp()
                                )
                        # Steht das Gruppenmitglied selbst in der Queue
                        # (Ereignis-Pfad) und wurde ein Geschwister in
                        # diesem Lauf schon übertragen, braucht auch die
                        # unveränderte Datei eine Version mit dem
                        # Gruppenstempel – sonst fehlt sie im gemeinsamen
                        # Stand (force). 0.2.10 (2.3): … es sei denn, SIE
                        # wurde in diesem Lauf bereits übertragen – dann
                        # gäbe ein weiterer Queue-Eintrag derselben
                        # Datei einen zweiten Stand mit gleichem Inhalt.
                        erzwinge = (
                            gkey is not None
                            and gkey in aktive_gruppen
                            and item.rel_path not in im_lauf
                        )
                        # 0.2.2 (Befund 7c): Baustein-Dateien höchstens
                        # einmal je Intervall – nachlaufend, der letzte
                        # Stand des Intervalls wird am Ende gesichert.
                        drossel_key = self._preset_drossel_key(
                            item.rel_path, gkey
                        )
                        if (
                            drossel_key is not None
                            and drossel_key not in drossel_im_lauf
                            and self._preset_gedrosselt(
                                drossel_key, item.rel_path
                            )
                        ):
                            self.state_db.ack(item.id)
                            continue
                        if (
                            gkey is not None
                            and ".config/dconf/user" in gkey
                            and gkey not in dconf_erfrischt
                        ):
                            # H2: Abzug VOR der ersten Übertragung der
                            # Gruppe schreiben und sicher in der Queue
                            # verankern (sonst bliebe er im Vollabgleich
                            # als „geänderter Partner" liegen). 0.2.10:
                            # erst HIER – nach der Drosselprüfung (2.2) –
                            # und nur noch bei geändertem Inhalt (2.1,
                            # in _write_dconf_dump). Blieb der Abzug
                            # unangetastet, ist auch kein Auftrag nötig.
                            frisch = self._write_dconf_dump()
                            dconf_erfrischt.add(gkey)
                            abzug = (
                                Path(self.config.get("source"))
                                / ".config" / "dconf"
                                / "dconf-sicherung.txt"
                            )
                            if abzug.is_file() and frisch is not False:
                                self.state_db.enqueue(
                                    ".config/dconf/"
                                    "dconf-sicherung.txt",
                                    OP_UPSERT,
                                )
                        uebertragen = self._process(
                            item.rel_path, item.op,
                            stamp=stempel, force=erzwinge,
                        )
                        self.state_db.ack(item.id)
                        if uebertragen and self._fehler_serie:
                            # Eine gelingende Übertragung unterbricht
                            # die Fehlerserie des Sicherheitsnetzes.
                            self._fehler_serie.clear()
                        if item.op == OP_UPSERT and uebertragen:
                            im_lauf.add(item.rel_path)
                            if gkey is not None:
                                aktive_gruppen.add(gkey)
                            if drossel_key is not None:
                                # 0.2.10 (2.2): Die Drossel wird scharf,
                                # sobald IRGENDEIN Mitglied der Gruppe
                                # übertragen wurde – der Schlüssel bleibt
                                # für den Rest dieses Laufs entsperrt
                                # (drossel_im_lauf), damit der gemeinsame
                                # Stand vollständig wird.
                                self._preset_uebertragen(drossel_key)
                                drossel_im_lauf.add(drossel_key)
                        # 0.2.10 (2.3): Partner nur mitziehen, wenn in der
                        # Gruppe in diesem Lauf wirklich etwas übertragen
                        # wurde. Ohne echte Änderung entsteht weder ein
                        # Stand noch eine Übertragung – das war die
                        # Stands-Flut unveränderter Gruppen (Befund F0).
                        if gkey is None or gkey not in aktive_gruppen:
                            gruppe = []
                        for partner in gruppe:
                            partner_quelle = (
                                Path(self.config.get("source")) / partner
                            )
                            partner_ziel = target_root / partner
                            if not partner_quelle.is_file():
                                continue
                            if partner in im_lauf:
                                # 0.2.10 (2.3): In diesem Lauf schon
                                # übertragen – kein zweiter Stand durch
                                # den Partner-Zweig eines späteren
                                # Auftrags derselben Gruppe.
                                continue
                            if drossel_key is None:
                                if self.state_db.has_pending(partner):
                                    # Der Partner steht selbst in der Queue
                                    # (z. B. Erstabgleich: beide neu) – sein
                                    # eigener Auftrag übernimmt. Sonst gäbe
                                    # es eine „Version" einer Datei, die in
                                    # diesem Moment erst neu angelegt wurde.
                                    continue
                                if not self._files_equal(
                                    partner_quelle, partner_ziel, strict=True
                                ):
                                    # Der Partner hat EIGENE Änderungen – die
                                    # laufen über seinen nächsten Auftrag.
                                    continue
                            # 0.2.2 (Befund 7c): Mit Drossel wird die Gruppe
                            # als GANZES übertragen, sobald das Intervall
                            # es erlaubt – auch Mitglieder mit eigenem
                            # Auftrag oder eigenen Änderungen. Sonst würde
                            # der erste Auftrag übertragen und die übrigen
                            # Mitglieder auf das Intervallende geschoben:
                            # Die Gruppe läge dann bis dahin als Mischstand
                            # im Sicherungsordner (z. B. neuer Schlüsselbund
                            # mit alter Zugangsdaten-Datei). Die eigenen
                            # Aufträge der Mitglieder laufen danach ins
                            # Leere (Vergleich: schon aktuell) und werden
                            # nur noch quittiert.
                            try:
                                # Partner inhaltlich unverändert: force
                                # sorgt für die Version mit dem
                                # Gruppenstempel (Abschnitt 4.3).
                                if self._process(
                                    partner, OP_UPSERT,
                                    stamp=stempel, force=True,
                                ):
                                    im_lauf.add(partner)
                                    # 0.2.10: Partner-Kopien zählen als
                                    # echte Übertragung (2.4) und scharf
                                    # für die Drossel (2.2).
                                    upserts += 1
                                    if drossel_key is not None:
                                        self._preset_uebertragen(
                                            drossel_key
                                        )
                                        drossel_im_lauf.add(drossel_key)
                            except FileNotReadyError:
                                # Partner wird noch geschrieben – kommt
                                # über das normale Ereignis nach.
                                self.notify_changed(str(partner_quelle))
                            self._progress_ping()
                        # Erst NACH erfolgreicher Verarbeitung zählen –
                        # der „übertragen"-Zähler soll echte Erfolge
                        # zeigen, keine Versuche.
                        self._flush_done += 1
                        self._progress_ping()
                        if item.op == OP_DELETE:
                            # Nur zählen, wenn am Ziel wirklich etwas in
                            # den Papierkorb wanderte. Temp-Datei-Speicher
                            # (z. B. KeePassXC via QSaveFile) erzeugen
                            # sonst bei JEDEM Speichern einen Phantom-
                            # Löschauftrag und lösen irgendwann zu
                            # Unrecht die Notbremse aus.
                            if uebertragen:
                                deletes += 1
                                self._register_delete()
                        elif uebertragen:
                            # 0.2.10 (2.4): ehrlich zählen – nur, was
                            # wirklich kopiert wurde. War die Datei am
                            # Ziel schon aktuell, ist das kein
                            # „übertragen" (die alte Zeile „3 übertragen"
                            # im Leerlauf kam genau daher).
                            upserts += 1
                    except FileNotReadyError:
                        # Datei wird noch geschrieben: ans Ende der Queue,
                        # damit sie später erneut drankommt, ohne die
                        # dahinter wartenden Aufträge zu blockieren.
                        # 0.2.8: NICHT als erledigt verrechnen – sie
                        # wurde ja noch nicht gesichert.
                        self.state_db.requeue(item.id)
                        # 0.3.6 (Befund F5c): Das Zurückstellen ist ein
                        # abgeschlossener Arbeitsschritt und damit ein
                        # Lebenszeichen – eine lange geschriebene Datei
                        # darf keinen Hänger-Alarm auslösen.
                        self._progress_ping()
                        # M4: einmal je Datei melden, nicht bei jedem
                        # erneuten Versuch (Ringpuffer-Schutz).
                        if item.rel_path not in self._skip_gemeldet:
                            self._skip_gemeldet.add(item.rel_path)
                            self._aktion(
                                N_("übersprungen (wird noch geschrieben)"),
                                item.rel_path,
                            )
                    except CopyAborted:
                        # 0.2.8 (1f): Beenden mitten in einer Datei –
                        # kein Fehler. Der Auftrag bleibt in der Queue
                        # (kein ack), die Temp-Datei ist bereits
                        # entfernt; das Beenden wartet nicht auf das
                        # Ende einer großen Datei.
                        return
                    except MountLostError as exc:
                        self.log.warning(
                            _("Mount mitten im Lauf verloren: %s"), exc
                        )
                        self._set_state(EngineState.OFFLINE)
                        return
                    except Exception as exc:  # noqa: BLE001
                        # 0.2.9 (Befund F1): Fehler einordnen, statt den
                        # ganzen Durchgang abzubrechen. Ein Dateifehler
                        # stellt nur DIESEN Auftrag zurück (Wartezeit-
                        # staffel bis zum Parken) – der Durchgang macht
                        # mit dem nächsten Auftrag weiter. Nur globale
                        # Zielfehler enden wie bisher mit „Fehler".
                        einstufung = self._fehler_einstufen(
                            exc,
                            Path(self.config.get("source")) / item.rel_path,
                        )
                        if einstufung == "quelle_weg":
                            # Quelle während der Übertragung verschwunden
                            # (Löschung/Umbenennung) – über den bestehenden
                            # Weg: kein Fehlversuch, keine Problemdatei.
                            self.state_db.ack(item.id)
                            self._lauf_ohne_uebertragung(item.rel_path)
                            self.log.debug(
                                _("Quelle während der Übertragung "
                                "verschwunden – als erledigt verrechnet: "
                                "%s"), item.rel_path,
                            )
                            continue
                        if einstufung == "global":
                            self.log.error(
                                _("Übertragung wegen Zielfehler abgebrochen "
                                "(%s): %s"), item.rel_path, exc,
                            )
                            self._fehler_serie.clear()
                            self._set_state(EngineState.ERROR, str(exc))
                            return
                        self._datei_fehlgeschlagen(item, exc)
                        if self._state == EngineState.ERROR:
                            # Das Sicherheitsnetz hat zugeschlagen.
                            return
                        continue
                self._emit()
        finally:
            self._vorgang("")
            if upserts or deletes:
                # Eine Zusammenfassung pro Lauf statt einer INFO-Zeile
                # pro Datei – Einzeldateien stehen nur noch im Debug-Log.
                parts = []
                if upserts:
                    parts.append(_("%d übertragen") % upserts)
                if deletes:
                    parts.append(_("%d in den Papierkorb verschoben") % deletes)
                self.log.info(
                    _("Übertragungslauf: %s · %d ausstehend."),
                    ", ".join(parts),
                    self.state_db.pending_count_aktiv(),
                )

    # ------------------------------------------------- Notbremse Löschen
    def _delete_limit(self) -> int:
        """Ab so vielen Löschungen im Zeitfenster greift die Notbremse.

        Grundlage ist die aktuelle Dateianzahl am Ziel (vom Vollabgleich
        ermittelt und persistent abgelegt) – nicht die Summe aller jemals
        übertragenen Dateien: Die wächst mit jeder Wiederholung und würde
        die Schwelle mit der Zeit beliebig aufweichen."""
        minimum = int(self.config.get("delete_guard_min", 50))
        percent = float(self.config.get("delete_guard_percent", 20))
        total = int(self.state_db.stat_get("target_file_count", "0") or 0)
        if total <= 0:  # Zielseite noch nicht gezählt → Quellseite
            total = int(self.state_db.stat_get("source_file_count", "0") or 0)
        if total <= 0:  # noch gar kein Abgleich gelaufen → grober Anker
            total = int(self.state_db.stat_get("synced_total", "0") or 0)
        return max(minimum, int(total * percent / 100))

    def _guard_window_seconds(self) -> float:
        minutes = float(self.config.get("delete_guard_window_minutes", 10))
        return max(1.0, minutes) * 60.0

    def _register_delete(self) -> None:
        """Eine echte Papierkorb-Verschiebung im Zeitfenster vermerken."""
        self._delete_events.append(self._clock())

    def _recent_deletes(self) -> int:
        """Echte Löschungen innerhalb des gleitenden Zeitfensters.

        Normale, über Tage verteilte Löschungen summieren sich so nicht
        auf – nur ein gehäuftes Auftreten löst die Notbremse aus."""
        cutoff = self._clock() - self._guard_window_seconds()
        while self._delete_events and self._delete_events[0] < cutoff:
            self._delete_events.popleft()
        return len(self._delete_events)

    def _trip_delete_guard(self) -> None:
        """Notbremse ziehen: hart pausieren und die GUI fragen lassen."""
        if self._delete_guard:
            return
        self._delete_guard = True
        self._paused = True
        self.log.warning(
            _("Notbremse: %d Löschungen innerhalb von %d Minuten – Schwelle "
            "(%d) erreicht. Pausiert, bis im Fenster bestätigt oder "
            "verworfen wird."),
            self._recent_deletes(),
            int(self._guard_window_seconds() / 60),
            self._delete_limit(),
        )
        self._set_state(EngineState.PAUSED)
        self._emit(force=True)

    def allow_deletes(self) -> None:
        """Nutzer hat bestätigt: Die Löschungen waren Absicht, weiter."""
        self._delete_events.clear()
        self._delete_guard = False
        self._paused = False
        self._wake.set()
        self.log.info(_("Massenlöschung vom Nutzer bestätigt – weiter geht's."))
        self._emit(force=True)

    def cancel_pending_deletes(self) -> int:
        """Nutzer lehnt ab: alle wartenden Löschaufträge verwerfen.

        Am Ziel bleibt dann alles stehen, als wäre nichts gelöscht
        worden. Gibt die Zahl der verworfenen Aufträge zurück.
        """
        removed = self.state_db.delete_where_op(OP_DELETE)
        self._delete_events.clear()
        self._delete_guard = False
        self._paused = False
        self._wake.set()
        self.log.warning(
            _("Massenlöschung gestoppt: %d wartende Löschaufträge verworfen."),
            removed,
        )
        self._emit(force=True)
        return removed

    # --------------------------------------------------------- Verarbeitung
    def _process(
        self,
        rel: str,
        op: str,
        stamp: str | None = None,
        force: bool = False,
    ) -> bool:
        """Verarbeitet einen Queue-Auftrag.

        ``stamp``: gemeinsamer Versionsstempel für Gruppen (Abschnitt
        4.3). ``force``: auch scheinbar unveränderte Dateien übertragen
        (Gruppenpartner brauchen eine Version mit dem Gruppenstempel).

        Rückgabe: bei OP_UPSERT True, wenn die Datei tatsächlich
        übertragen wurde; bei OP_DELETE True, wenn eine Zieldatei in
        den Papierkorb wanderte (nur so darf die Notbremse zählen –
        siehe _flush_queue)."""
        moved_to_trash = False
        # Letzte Sicherung vor JEDEM Schreibzugriff: Ist ein Pflicht-
        # Mountpunkt konfiguriert, muss er auch wirklich ein Mount sein –
        # sonst würde lokal in einen Schattenordner geschrieben (genau
        # der Datenverlust-Fall, der sonst unsichtbar bleibt).
        expected_mount = (self.config.get("expected_mount") or "").strip()
        if expected_mount and not os.path.ismount(expected_mount):
            raise MountLostError(expected_mount)
        # Und die Zielwurzel muss in diesem Moment existieren. Sie wird
        # hier NIEMALS neu angelegt – ein weggebrochener Mount darf
        # nicht durch einen lokal nachgebauten Pfad verdeckt werden.
        target_root = Path(self.config.get("target"))
        if not target_root.is_dir():
            raise MountLostError(str(target_root))

        source_file = Path(self.config.get("source")) / rel
        target_file = target_root / rel

        # Ausschlüsse gelten auch für Aufträge, die schon in der Queue
        # lagen, bevor der Ausschluss eingeführt wurde (z. B. Update
        # auf eine Version mit neuen Standard-Ausschlüssen).
        if self._is_internal(rel) or self._ist_ausgeschlossen(rel):
            return False
        # Auswahl-Modell: Was nicht (mehr) ausgewählt ist, wird weder
        # geschrieben noch gelöscht (Abschnitt 7: abgewählte Daten sind
        # keine Löschungen).
        if not self._is_selected(rel):
            return False

        if op == OP_UPSERT:
            if not source_file.is_file():
                # 0.2.8 (2b): zwischenzeitlich verschwunden → als
                # erledigt verrechnen (Vermerk im Protokoll).
                self._lauf_ohne_uebertragung(rel)
                self.log.debug(
                    _("Übertragung entfällt, Quelle verschwunden – als "
                    "erledigt verrechnet: %s"), rel,
                )
                return False
            # Ereignisgesteuert = strikt: auch schnelle, gleich große
            # Änderungen (z. B. Tippfehlerkorrektur) müssen ankommen.
            if not force and self._files_equal(
                source_file, target_file, strict=True
            ):
                # 2.1.3 (Befund 1b): Alt-Eintrag ohne Größe/Zeit hier
                # mitpflegen, damit der regelmäßige Abgleich künftig
                # lokal vergleichen kann. NUR auffrischen, was diese
                # Installation bereits übertragen hat – keine stille
                # Übernahme fremder Dateien am Ziel.
                if self.state_db.was_transferred(rel):
                    try:
                        st = source_file.stat()
                    except OSError:
                        st = None
                    if st is not None:
                        self.state_db.mark_transferred(
                            rel, st.st_size, st.st_mtime
                        )
                # 0.2.8 (2b): identisch am Ziel → volle gezählte Größe
                # als erledigt verrechnen.
                self._lauf_ohne_uebertragung(rel)
                return False  # schon aktuell
            if not self._is_stable(source_file):
                raise FileNotReadyError(rel)
            # Waehrend des Stabilitaets-Sleeps kann der Mount
            # weggebrochen sein – also DANACH erneut pruefen, bevor
            # auch nur ein Byte geschrieben wird.
            if not target_root.is_dir():
                raise MountLostError(str(target_root))
            store = VersionStore(target_root)
            try:
                target_file.parent.mkdir(parents=True, exist_ok=True)
                self._atomic_copy(
                    source_file, target_file, rel, store, stamp=stamp
                )
            except FileNotFoundError as exc:
                # 0.2.9: Verschwundene QUELLE ist kein Mount-Verlust –
                # die Exception geht weiter hoch und wird dort als
                # „quelle_weg" erledigt (Löschung/Umbenennung
                # übernimmt, kein Fehlversuch).
                if not source_file.exists():
                    raise
                raise MountLostError(str(target_file.parent)) from exc
            # 0.2.2 (Nachtrag 1, Befund 9b): Beim Übertragen wird
            # NICHTS mehr ausgedünnt – das war die Fehlerstelle des
            # Stands-Verlusts. Ausgedünnt wird einheitlich im
            # Pflegelauf (run_maintenance).
            try:
                quell_stat = source_file.stat()
            except OSError:
                quell_stat = None
            # Übertragungsliste (K1): Diese Installation „besitzt" den
            # Pfad am Ziel – nur solche Pfade dürfen je automatisch
            # gelöscht werden. 2.1.3 (Befund 1b): dazu Größe und
            # Änderungszeit der Quelle zum Übertragungszeitpunkt – der
            # regelmäßige Abgleich vergleicht damit rein lokal.
            if quell_stat is not None:
                self.state_db.mark_transferred(
                    rel, quell_stat.st_size, quell_stat.st_mtime
                )
            else:
                self.state_db.mark_transferred(rel)
            total = self.state_db.stat_inc("synced_total")
            with self._lock:
                self._last_sync = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            # 2.1.3 (Befund 2): „Letzte Übertragung" übersteht den
            # Neustart – in der Zustandsdatenbank ablegen.
            self.state_db.stat_set("last_sync", self._last_sync)
            # M4: „Gerade eben" + Durchsatz-Messung
            groesse = quell_stat.st_size if quell_stat is not None else 0
            # 0.2.2 (Befund 7c): gedrosselte Programmdaten nicht als
            # Einzelereignis – nur die eine Sammelzeile.
            if self._als_einzelereignis(rel):
                self._aktion(N_("gesichert"), rel, groesse)
            # 0.2.8 (1g): „Dateien/Minute" bleibt reine Dateizählung;
            # die MB/s kommen aus den gelandeten Bytes (on_flush).
            self._durchsatz_datei_melden()
            # 0.2.8 (2b): Rest der Datei bis zur gezählten Größe +
            # Dateizähler verrechnen (genau einmal je Datei).
            self._lauf_datei_fertig(rel)
            self._skip_gemeldet.discard(rel)
            # Einzeldateien nur im Debug-Log – das normale Protokoll
            # bekommt eine Zusammenfassung pro Übertragungslauf.
            self.log.debug(_("Übertragen (#%d): %s"), total, rel)
            return True

        elif op == OP_DELETE:
            if self.config.get("delete_mode") == DELETE_MODE_KEEP:
                # Typ 1: am Ziel niemals löschen.
                self.log.debug(_("Am Ziel belassen (Typ 1): %s"), rel)
                return False
            # Typ 2: in den Papierkorb verschieben.
            # 0.2.4 (B1): Rennen zwischen Tiefenabgleich und Ereignis-
            # Pfad – die Quelle UNMITTELBAR vor dem Verschieben
            # prüfen. Existiert sie (auch als Symlink), ist der Auftrag
            # gegenstandslos; ist sie nicht prüfbar, gilt derselbe
            # Grundsatz wie in Abschnitt A („konnte nicht gelesen
            # werden" ist kein Nachweis). Ein verworfener Auftrag ist
            # kein Löschvorgang: nichts wandert in den Papierkorb, die
            # Übertragungsliste bleibt unverändert, die Notbremse
            # zählt nicht mit (Rückgabe False, siehe _flush_queue).
            quell_nachweis = datei_nachweislich_weg(source_file)
            if quell_nachweis is False:
                self.log.info(
                    _("Löschauftrag verworfen, Quelle vorhanden: %s"), rel
                )
                return False
            if quell_nachweis is None:
                self.log.warning(
                    _("Löschauftrag verworfen, Quelle nicht prüfbar: %s"),
                    rel,
                )
                return False
            if target_file.is_file():
                store = VersionStore(target_root)
                try:
                    papierkorb_groesse = target_file.stat().st_size
                except OSError:
                    papierkorb_groesse = 0
                ziel_papierkorb = store.move_to_trash(rel, target_file)
                if ziel_papierkorb is not None:
                    moved_to_trash = True
                    # 0.2.2 (Befund 7c): gedrosselte Programmdaten
                    # nicht als Einzelereignis.
                    if self._als_einzelereignis(rel):
                        self._aktion(
                            N_("in den Papierkorb"), rel,
                            papierkorb_groesse
                        )
                    # Aus der Übertragungsliste austragen (K1): Der Pfad
                    # liegt jetzt im Papierkorb und ist kein aktiver
                    # Besitz dieser Installation mehr.
                    self.state_db.unmark_transferred(rel)
                    # 0.2.2 (Befund 3a): Papierkorb-Eintrag im selben
                    # Moment in der Zeitleisten-Datenbank vermerken.
                    self._stand_vermerken(
                        ziel_papierkorb, rel, "trash", papierkorb_groesse
                    )
                    self.log.debug(_("In Papierkorb verschoben: %s"), rel)
                    # Leer gewordene Ordner am Ziel aufraeumen, sonst
                    # bleibt nach gelöschten Ordnern ein leeres Gerüst.
                    self._prune_empty_dirs_up(target_file.parent, target_root)
        return moved_to_trash

    @staticmethod
    def _prune_empty_dirs_up(folder: Path, stop_at: Path) -> None:
        """Entfernt leere Ordner aufwärts bis (ausschließlich) ``stop_at``."""
        folder = Path(folder)
        stop_at = Path(stop_at)
        while folder != stop_at and stop_at in folder.parents:
            try:
                folder.rmdir()  # klappt nur, wenn wirklich leer
            except OSError:
                break
            folder = folder.parent

    def _atomic_copy(
        self,
        source: Path,
        target: Path,
        rel: str,
        store: "VersionStore",
        stamp: str | None = None,
    ) -> None:
        """Überschreibt die Zieldatei ohne zerstörbare Zwischenstände.

        0.2.8 (Teil 1): Der gesamte Bytestrom läuft über die zentrale
        Kopierfunktion ``copy_in_blocks`` (blockweise ≤ 4 MiB,
        Puffer-Leeren spätestens alle ``flush_mib`` MiB, Stopp/Pause
        zwischen den Blöcken, Rückmeldung nur gelandeter Bytes) –
        Begründung und Details in ``blockcopy.py``.

        Strikte Reihenfolge (unverändert):
        1. Neue Datei zunächst als Temp-Datei ins Zielverzeichnis
           kopieren (inkl. Zeitstempel) und auf die Platte drücken.
        2. Die alte Zieldatei in den Versionen-Ordner sichern.
        3. Die Temp-Datei atomar auf den finalen Namen umbenennen.

        Reißt die Verbindung ab, gibt es danach entweder den alten
        Stand komplett oder eine liegengebliebene Temp-Datei – niemals
        eine halb geschriebene Datei unter dem finalen Namen.
        """
        fd, tmp_name = tempfile.mkstemp(
            prefix=".crosswalk-tmp-", dir=str(target.parent)
        )
        try:
            def gelandet(n: int) -> None:
                # Rückmeldung NUR aus gelandeten Bytes (1d): Wächter-
                # Meldung, Rate und Lauf-Fortschritt bekommen exakt
                # die Bytes, die der Puffer-Leerung ans Ziel gingen.
                self._progress_ping()
                self._durchsatz_bytes_melden(n)
                self._lauf_bytes(rel, n)
                self._emit()

            copy_in_blocks(
                source, fd, Path(tmp_name),
                flush_bytes=self._flush_bytes(),
                on_flush=gelandet,
                should_abort=self._stop.is_set,
                is_paused=lambda: self._paused,
            )
            os.close(fd)
            fd = -1
            if target.is_file():
                # 1i: Auch der Altstand läuft über die zentrale
                # Kopierfunktion. Seine gelandeten Bytes zählen für
                # Wächter und Rate, aber NICHT für den Fortschritt
                # des Laufs – der Altstand gehört nicht zum
                # Quellbestand.
                def stand_gelandet(n: int) -> None:
                    self._progress_ping()
                    self._durchsatz_bytes_melden(n)
                    self._emit()

                ziel_version = store.store_version(
                    rel, target, stamp=stamp,
                    on_flush=stand_gelandet,
                    should_abort=self._stop.is_set,
                    is_paused=lambda: self._paused,
                    flush_bytes=self._flush_bytes(),
                )
                if ziel_version is not None:
                    # M4: Der bisherige Ziel-Stand wurde als älterer
                    # Stand gesichert, bevor die neue Fassung landet.
                    try:
                        stand_groesse = target.stat().st_size
                    except OSError:
                        stand_groesse = 0
                    # 0.2.2 (Befund 7c): gedrosselte Programmdaten
                    # nicht als Einzelereignis.
                    if self._als_einzelereignis(rel):
                        self._aktion(
                            N_("älterer Stand angelegt"), rel,
                            stand_groesse
                        )
                    # 0.2.2 (Befund 3a): im selben Moment in den
                    # Zeitleisten-Datenbestand eintragen.
                    self._stand_vermerken(
                        ziel_version, rel, "version", stand_groesse
                    )
            os.replace(tmp_name, target)
            self._cleanup_stale_temps(target.parent)
        except BaseException:
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def _cleanup_stale_temps(self, folder: Path) -> None:
        """Räumt verwaiste Temp-Dateien früherer Läufe ab.

        Wurde Crosswalk mitten im atomaren Kopiervorgang abgewürgt
        (Reboot, Strom weg), bleibt eine ``.crosswalk-tmp-*``-Datei
        liegen. Pro Verzeichnis wird einmal pro Sitzung aufgeräumt,
        alles Jüngere als eine Stunde bleibt unangetastet (könnte
        gerade in Arbeit sein).
        """
        if folder in self._tmp_cleaned_dirs:
            return
        self._tmp_cleaned_dirs.add(folder)
        cutoff = time.time() - 3600
        try:
            for stale in folder.glob(".crosswalk-tmp-*"):
                try:
                    if stale.stat().st_mtime < cutoff:
                        stale.unlink()
                        self.log.debug(_("Temp-Leiche entfernt: %s"), stale)
                except OSError:
                    pass
        except OSError:
            pass

    def _is_stable(self, path: Path) -> bool:
        """True, wenn in die Datei gerade nicht mehr geschrieben wird.

        Nur frisch geänderte Dateien sind riskant (z. B. KeePass im
        Moment des Speicherns, laufende Downloads): Sie werden zweimal
        im Abstand von 0,5 s gelesen; ändern sich Größe oder mtime,
        gilt die Datei als unfertig. Ältere Dateien werden ohne
        Wartezeit kopiert – sonst würde ein Erstabgleich mit
        Hunderttausend Dateien ewig dauern.
        """
        try:
            first = path.stat()
        except OSError:
            return False
        fresh_window = max(
            2.0, float(self.config.get("settle_seconds", 2.0)) * 2
        )
        if time.time() - first.st_mtime > fresh_window:
            return True  # lange unverändert – kein Risiko
        time.sleep(0.5)
        try:
            second = path.stat()
        except OSError:
            return False
        return (
            first.st_size == second.st_size
            and first.st_mtime == second.st_mtime
        )

    def _files_equal(self, a: Path, b: Path, strict: bool = False) -> bool:
        """Vergleicht zwei Dateien.

        - Größe unterschiedlich → verschieden.
        - mtime innerhalb der Toleranz → gleich (Toleranz 2 s, damit
          Dateisystem-Rundung auf SMB-Mounts keinen Sync-Sturm auslöst).
        - Sonst (gleiche Größe, mtime abweichend) → SHA-256-Vergleich.
          Das fängt schnelle, gleich große Änderungen zuverlässig ab.

        ``strict=True`` (ereignisgesteuerte Queue) nutzt eine winzige
        mtime-Toleranz, damit kein echtes Ereignis verschluckt wird.
        """
        try:
            if not b.is_file():
                return False
            sa, sb = a.stat(), b.stat()
            if sa.st_size != sb.st_size:
                return False
            tolerance = 0.001 if strict else 2.0
            if abs(sa.st_mtime - sb.st_mtime) < tolerance:
                return True
            return self._hash(a) == self._hash(b)
        except OSError:
            return False

    def _hash(self, path: Path) -> str:
        """SHA-256 einer Datei in 1-MiB-Blöcken.

        0.2.8 (1h): meldet je gelesenem Block an den Wächter – der
        Tiefenabgleich einer mehrere GB großen Datei gilt damit nicht
        mehr als „hängt" (das Lesen selbst IST der Fortschritt)."""
        import hashlib

        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
                self._progress_ping()
        return digest.hexdigest()

    # --------------------------------------------------------- Vollscan
    def request_full_scan(self) -> None:
        self._next_full_scan = 0.0
        self._wake.set()

    def _adopt_identical_target_files(self, target: Path) -> int:
        """Übernahme (K1): Zieldateien, die lokal IDENTISCH existieren,
        in die Übertragungsliste aufnehmen.

        Nur Dateien aus dieser Liste darf die Löscherkennung je anfassen.
        Alles andere am Ziel bleibt grundsätzlich unangetastet – egal,
        ob es vom alten Rechner oder einer früheren Installation stammt.
        """
        quelle = Path(self.config.get("source") or "")
        gesamt = 0
        stapel: list[str] = []
        try:
            walker = os.walk(target)
            for root, dirs, files in walker:
                if self._stop.is_set():
                    break
                dirs[:] = [d for d in dirs if d != META_DIR_NAME]
                for name in files:
                    if self._is_engine_temp(name):
                        continue
                    rel = os.path.relpath(os.path.join(root, name), target)
                    if self._is_internal(rel) or self._ist_ausgeschlossen(rel):
                        continue
                    try:
                        quelldatei = quelle / rel
                        if quelldatei.is_file() and self._files_equal(
                            quelldatei, target / rel, strict=True
                        ):
                            # 2.1.3 (Befund 1b): Übernommene Dateien
                            # direkt mit Größe/Zeit – sonst würde der
                            # nächste regelmäßige Abgleich sie einzeln
                            # auf dem Netzlaufwerk anfragen.
                            st = quelldatei.stat()
                            stapel.append((rel, st.st_size, st.st_mtime))
                    except OSError:
                        continue
                    if len(stapel) >= 1000:
                        self.state_db.mark_transferred_many(stapel)
                        gesamt += len(stapel)
                        stapel.clear()
        except OSError:
            pass
        if stapel:
            self.state_db.mark_transferred_many(stapel)
            gesamt += len(stapel)
        return gesamt

    def adopt_existing_backup(self) -> int:
        """Assistenten-Knopf „Sicherung auf diesem Rechner fortführen“:
        bestehende Zieldateien übernehmen und neu abgleichen."""
        target = Path(self.config.get("target") or "")
        uebernommen = self._adopt_identical_target_files(target)
        self.state_db.stat_set("transferred_migrated", "1")
        self.log.info(
            _("Bestehende Sicherung übernommen: %d identische Dateien "
            "bekannt, alles andere am Ziel bleibt unangetastet."),
            uebernommen,
        )
        self.request_full_scan()
        return uebernommen

    # ----------------------------------------- öffentliche Läufe (2.1.2)
    def run_full_scan(self) -> bool:
        """Abgleich jetzt, blockierend (wie ``_full_scan``).

        2.1.3 (Befund 1b): Der regelmäßige Abgleich vergleicht lokal
        gegen die Übertragungsliste (kein Netzlaufwerk-Zugriff); der
        Tiefenabgleich bleibt dem Erstlauf und den Fälligkeiten aus
        ``_deep_scan_faellig`` vorbehalten.

        Öffentliche Schnittstelle – darf auch ohne gestartete Engine
        aufgerufen werden (das Auswahlmodell wird bei Bedarf aufgebaut).
        """
        if self._selection is None:
            self._build_selection()
        completed = self._full_scan(deep=not self._initial_done)
        worker_lebt = self._worker is not None and self._worker.is_alive()
        if (
            completed
            and not worker_lebt
            and self._state in (EngineState.CHECKING, EngineState.INDEXING)
        ):
            # Ohne laufenden Arbeitsfaden setzt niemand den Zustand
            # zurück – ehrlich abschließen.
            self._set_state(EngineState.IDLE)
        return completed

    def run_maintenance(self) -> None:
        """Alle Aufräumarbeiten sofort und blockierend (2.1.2):
        Papierkorb-Frist, verwaiste Versionen, Ausdünnung der Stände
        (Bausteine nach Stichtagen aus 2.1.2, gewöhnliche Dateien
        zeitgestaffelt nach 0.2.2/Nachtrag 1). Der tägliche Pflegelauf
        in der Hauptschleife ruft genau diese Methode.

        0.2.2 (Befund 3b): Der Zeitleisten-Datenbestand wird mit dem
        Sicherungsordner abgeglichen – fehlende Einträge (z. B. vor
        dem Update angelegte Stände) werden nachgetragen, nicht mehr
        vorhandene ausgetragen. Das darf dauern, es läuft im
        Hintergrund."""
        target_root = Path(self.config.get("target"))
        if not target_root.is_dir():  # kein Schattenordner-Risiko
            return
        store = VersionStore(target_root)
        days = int(self.config.get("trash_days", 30))
        removed = store.purge_trash(days)
        if removed:
            self.log.info(
                _("Papierkorb aufgeräumt: %d alte Dateien entfernt."),
                len(removed),
            )
        # Verwaiste Versionen gelöschter Dateien wachsen sonst
        # unbegrenzt – gleiche Frist wie der Papierkorb, Original am
        # Ziel muss fehlen.
        orphans = store.purge_orphan_versions(days)
        if orphans:
            self.log.info(
                _("Versionen aufgeräumt: %d verwaiste Versionen entfernt."),
                len(orphans),
            )
        # 0.2.2 (Nachtrag 1, 9b/9c): Zuerst den Zeitleisten-
        # Datenbestand mit dem Sicherungsordner abgleichen – danach
        # ist die Datenbank die verlässliche Grundlage der Ausdünnung,
        # und ausgedünnte Stände werden im selben Lauf aus ihr
        # ausgetragen.
        # 0.2.4 (A1/A4): Nur ein VOLLSTÄNDIGER Durchlauf ersetzt die
        # Bestände und erlaubt das Ausdünnen. Bei einem Lesefehler
        # wurde bereits mit Pfad und Fehler gewarnt – der Pflegelauf
        # bricht deshalb nicht ab (A4), das Ausdünnen entfällt nur in
        # diesem Lauf („konnte nicht gelesen werden" ist kein Nachweis).
        # 0.2.9: Der Pflegeversuch für Problemdateien hängt NICHT am
        # Index-Aufbau – er läuft auch, wenn das Ausdünnen diesmal
        # entfällt.
        self._problemdateien_pflegeversuch()
        if not self._timeline_index_neu_aufbauen():
            return
        # Gewöhnliche Dateien zeitgestaffelt ausdünnen (9a).
        self._thin_normale_staende(store)
        # Baustein-Stände zeitbasiert ausdünnen (Stichtage, 2.1.2).
        self._thin_preset_versions(store)

    def _problemdateien_pflegeversuch(self) -> None:
        """Täglicher Pflegeversuch für geparkte Problemdateien (0.2.9).

        Jede Problemdatei wird genau EINMAL versucht: Gelingt es, ist
        sie raus; misslingt es, bleibt sie geparkt (Grund und Zeitpunkt
        werden aktualisiert) – es beginnt KEINE neue Wartezeitstaffel.
        """
        geparkte = self.state_db.geparkte_items()
        if not geparkte:
            return
        self.log.info(
            _("Pflegelauf: %d Problemdatei(en) werden einmal erneut "
            "versucht."), len(geparkte),
        )
        for item in geparkte:
            if self._stop.is_set() or self._paused:
                break
            if not self.target_available():
                break
            try:
                self._process(item.rel_path, item.op)
                self.state_db.ack(item.id)
                self.log.info(
                    _("Pflegelauf: Problemdatei gesichert: %s"), item.rel_path
                )
            except Exception as exc:  # noqa: BLE001
                einstufung = self._fehler_einstufen(
                    exc, Path(self.config.get("source")) / item.rel_path
                )
                if einstufung == "quelle_weg":
                    # Quelle ist weg – die Löscherkennung übernimmt.
                    self.state_db.ack(item.id)
                    continue
                if einstufung == "global":
                    # Ziel gestört – der Rest bleibt geparkt; die
                    # Hauptschleife meldet den Zustand wie üblich.
                    self.log.error(
                        _("Pflegelauf: Problemdatei-Versuche abgebrochen, "
                        "Ziel gestört (%s): %s"), item.rel_path, exc,
                    )
                    break
                fehler_nr = exc.errno if isinstance(exc, OSError) else None
                fehler_text = (
                    f"{fehler_nr}: {exc.strerror or exc}"
                    if fehler_nr is not None else str(exc)
                )
                self.state_db.parken_versuch(item.id, fehler_text)
                self.log.warning(
                    _("Pflegelauf: Problemdatei weiterhin nicht "
                    "übertragbar: %s (Fehler %s)."), item.rel_path, fehler_text,
                )
        self._emit(force=True)

    def _full_scan(self, deep: bool = False) -> bool:
        """Gleicht Quelle und Sicherung ab. True, wenn der Lauf
        vollständig durchlief (nicht pausiert/gestoppt wurde).

        ``deep=False`` – regelmäßiger Abgleich (2.1.3, Befund 1b):
        Jede Quelldatei wird NUR mit ihrem Eintrag in der
        Übertragungsliste verglichen (Größe + Änderungszeit der Quelle
        zum Übertragungszeitpunkt) – ohne Netzlaufwerk-Zugriff. Nur
        Dateien ohne Eintrag oder mit Abweichung werden eingereiht;
        die Löscherkennung läuft ebenfalls gegen die Übertragungsliste
        statt per Ziel-Durchlauf.

        ``deep=True`` – Tiefenabgleich (bisheriger Abgleich): direkter
        Vergleich Quelle ↔ Ziel; beim Erstabgleich, nach „Sicherung
        fortführen" (K1) und einmal täglich im Leerlauf. Ergänzt dabei
        fehlende Größen/Zeiten in der Übertragungsliste (Migration).
        """
        source = Path(self.config.get("source"))
        target = Path(self.config.get("target"))
        if not source.is_dir():
            # Ohne lesbare Quelle kein Abgleich – vor allem darf dann die
            # Löscherkennung nicht laufen (sie sähe eine „leere" Quelle
            # und würde das ganze Ziel als gelöscht einstufen).
            return False
        # 2.1.3 (Befund 2): ehrlicher Arbeitszustand für die Anzeige.
        self._scan_laeuft = True
        self._set_state(
            EngineState.INDEXING
            if not self._initial_done
            else EngineState.CHECKING
        )
        # 0.2.8 (ToDo E1): Fortschritt nach Bytes. Zuerst „zaehlen"
        # (nur lokale Quelle, kein Zugriff auf den Sicherungsordner),
        # dann „abgleich" mit festen Gesamtwerten (= 100 %).
        self._lauf_beginnen()
        try:
            if not self._lauf_zaehlen(source):
                # Beenden/Pause mitten im Zählen: kein Zwischenstand
                # stehen lassen (die Anzeige würde sonst „zaehlen"
                # zeigen, obwohl nichts mehr läuft).
                self._lauf_verwerfen()
                return False
            self._lauf_abgleich_beginnen()
            ergebnis = self._full_scan_inner(source, target, deep)
            if ergebnis:
                # Alles Verbliebene (z. B. eingereiht, aber noch nicht
                # übertragen) wird vom nachfolgenden Queue-Lauf des
                # Arbeitsfadens verrechnet – „fertig" setzt die
                # Verrechnung selbst, sobald die letzte Datei des
                # Laufs abgeschlossen ist.
                pass
            else:
                # Abbruch (Pause/Beenden): kein „fertig" vortäuschen –
                # der Lauf wird verworfen, der nächste beginnt frisch.
                self._lauf_verwerfen()
            return ergebnis
        finally:
            self._scan_laeuft = False

    def _full_scan_inner(self, source: Path, target: Path, deep: bool) -> bool:
        """Arbeitsrumpf von ``_full_scan`` (Zustand wird außen gesetzt)."""
        if target.is_dir():
            # K1-Migration (einmalig): Bestandsinstallationen kennen
            # ihre eigene bisherige Sicherung noch nicht als „eigene
            # Übertragung". Was lokal identisch existiert, wird
            # übernommen – erst danach darf die Löscherkennung laufen.
            if not self.state_db.stat_get("transferred_migrated", ""):
                uebernommen = self._adopt_identical_target_files(target)
                self.state_db.stat_set("transferred_migrated", "1")
                self.log.info(
                    _("Einmalige Übernahme der bestehenden Sicherung: "
                    "%d identische Dateien in die Übertragungsliste "
                    "aufgenommen."),
                    uebernommen,
                )
            # K1-Assistent: „Sicherung auf diesem Rechner fortführen"
            if self.config.get("adopt_existing_on_start"):
                uebernommen = self._adopt_identical_target_files(target)
                self.config.set("adopt_existing_on_start", False)
                self.config.save()
                self.log.info(
                    _("Bestehende Sicherung fortgeführt: %d identische "
                    "Dateien übernommen."),
                    uebernommen,
                )
        found = 0
        scanned = 0
        batch: list[tuple[str, str]] = []
        # 0.2.9 (F1): Echte Änderungen an Dateien mit Fehlerstatus –
        # sie werden mit Zähler 0 und sofort fällig eingereiht.
        batch_reset: list[tuple[str, str]] = []
        seen: set[str] = set()  # alle nicht ausgeschlossenen Quell-Dateien
        self._scan_count = 0
        self._emit(force=True)
        aborted = False
        # 2.1.3 (Befund 1b): Übertragungsliste EINMAL einlesen –
        # {rel: (groesse, mtime)} der Quelle zum Übertragungszeitpunkt.
        tmap = self.state_db.transferred_map()
        auffrischung: list[tuple[str, int, float]] = []
        letzter_flush = [time.time()]

        def spuelpunkt(erzwingen: bool = False) -> None:
            """Befund 1a: Die Warteschlange hat immer Vorrang – auch
            mitten im Abgleich wird sie laufend abgearbeitet (alle 2 s
            bzw. nach jedem Verzeichnis). Gleiche Datei nie gleichzeitig:
            Abgleich und Übertragung laufen hier im selben Faden
            nacheinander, die Queue dedupliziert."""
            if not erzwingen and time.time() - letzter_flush[0] < 2.0:
                return
            letzter_flush[0] = time.time()
            self._progress_ping()
            self._flush_queue()

        def einreihen_upsert(rel: str, quelldatei: Path) -> bool:
            """Reiht (rel, upsert) ein – mit Fehlerstatus-Logik (0.2.9).

            Liegt für den Pfad ein Fehlerstatus vor (Wartezeit oder
            Parken), wird NUR bei einer echten Änderung der Quelle seit
            dem letzten Versuch neu eingereiht – dann mit Zähler 0 und
            sofort fällig. Eine unveränderte Problemdatei behält ihre
            Wartezeit bzw. ihr Parken und gilt für diesen Durchlauf als
            entschieden (Fortschritt: erledigt). True = eingereiht."""
            fehler = self.state_db.fehler_status(rel)
            if fehler is None:
                batch.append((rel, OP_UPSERT))
                return True
            try:
                st = quelldatei.stat()
            except OSError:
                st = None
            if (
                st is not None
                and fehler.get("src_size") == st.st_size
                and fehler.get("src_mtime") is not None
                and abs(st.st_mtime - fehler["src_mtime"]) <= 2.0
            ):
                # Unverändert seit dem letzten Versuch – Wartezeit/
                # Parken bleibt (kein neuer Auftrag, kein Reset).
                self._lauf_ohne_uebertragung(rel)
                return False
            # Echte Änderung (oder Quelle nicht lesbar) → Zähler 0.
            batch_reset.append((rel, OP_UPSERT))
            return True

        def verarbeite(rel: str, quelldatei: Path) -> None:
            """Eine Quelldatei prüfen und bei Abweichung einreihen."""
            nonlocal found, scanned
            if self._is_internal(rel) or self._ist_ausgeschlossen(rel):
                return
            scanned += 1
            self._scan_count = scanned
            seen.add(rel)
            # M4: aktueller Vorgang für die Status-Anzeige – gedrosselt
            # (alle 50 Dateien), damit der String-Wechsel nicht selbst
            # zur Last wird. „Prüfe Ordner" statt Dateiname: wechselt
            # seltener und bleibt auch bei langen Namen lesbar.
            if scanned % 50 == 1:
                ordner = rel.rsplit("/", 1)[0] if "/" in rel else "Home"
                self._vorgang(f"Prüfe Ordner: {ordner}")
            if scanned % 250 == 0:
                spuelpunkt()
            if deep:
                if not self._files_equal(quelldatei, target / rel):
                    if einreihen_upsert(rel, quelldatei):
                        found += 1
                else:
                    # 0.2.8 (ToDo E1): identisch am Ziel → volle Größe
                    # als erledigt verrechnen (keine Übertragung nötig).
                    self._lauf_ohne_uebertragung(rel)
                    if rel in tmap:
                        # Migration (1b): Größe/Zeit am Tiefenabgleich
                        # nachpflegen, damit der regelmäßige Abgleich
                        # künftig lokal vergleichen kann.
                        try:
                            st = quelldatei.stat()
                        except OSError:
                            st = None
                        if st is not None:
                            auffrischung.append(
                                (rel, st.st_size, st.st_mtime)
                            )
            else:
                eintrag = tmap.get(rel)
                if eintrag is not None and eintrag[0] is not None:
                    # Lokaler Vergleich – KEIN Netzlaufwerk-Zugriff.
                    try:
                        st = quelldatei.stat()
                    except OSError:
                        st = None
                    if st is None:
                        # 0.2.8: verschwunden/nicht lesbar → als
                        # erledigt verrechnen (Vermerk im Protokoll).
                        self._lauf_ohne_uebertragung(rel)
                        self.log.debug(
                            _("Abgleich: Quelldatei nicht lesbar – als "
                            "erledigt verrechnet: %s"), rel,
                        )
                    elif st.st_size != eintrag[0] or abs(
                        st.st_mtime - (eintrag[1] or 0.0)
                    ) > 2.0:
                        if einreihen_upsert(rel, quelldatei):
                            found += 1
                    else:
                        # Unverändert (lokaler Vergleich) → erledigt.
                        self._lauf_ohne_uebertragung(rel)
                elif eintrag is not None:
                    # Alt-Eintrag ohne Größe/Zeit (Migration): „wie
                    # heute" gegen das Ziel prüfen, bis der nächste
                    # Tiefenabgleich die Werte ergänzt.
                    if not self._files_equal(quelldatei, target / rel):
                        if einreihen_upsert(rel, quelldatei):
                            found += 1
                    else:
                        self._lauf_ohne_uebertragung(rel)
                else:
                    # Ohne Eintrag wird eingereiht (Befund 1b) – die
                    # Übertragung selbst prüft strikt gegen das Ziel.
                    if einreihen_upsert(rel, quelldatei):
                        found += 1
            # Gebündelt schreiben + Status zwischendurch melden, damit
            # die GUI beim ersten (großen) Abgleich nicht „eingefroren"
            # wirkt und der Fortschritt sichtbar wird.
            if len(batch) >= 500 or len(batch_reset) >= 500:
                self.state_db.enqueue_many(batch)
                batch.clear()
                self.state_db.enqueue_many(batch_reset, reset_fehler=True)
                batch_reset.clear()
                self._progress_ping()
                self._emit()

        if self._selection is not None:
            # Modus „home_smart" (Abschnitt 3): Der Abgleich läuft nur
            # über ausgewählte Pfade – versteckte Programm-Ordner
            # werden gar nicht erst betreten.
            aborted = self._scan_selection(
                source, seen, verarbeite, spuelpunkt
            )
        else:
            aborted = self._walk_folder_mode(source, verarbeite, spuelpunkt)
        if batch:
            self.state_db.enqueue_many(batch)
            self._progress_ping()
        if batch_reset:
            self.state_db.enqueue_many(batch_reset, reset_fehler=True)
            self._progress_ping()
        if auffrischung:
            self.state_db.mark_transferred_many(auffrischung)
        if found:
            self.log.info(
                _("Vollabgleich: %d Dateien geprüft, %d zur Übertragung vorgemerkt."),
                scanned, found,
            )
        if not aborted:
            # Grundlage für die Notbremse (Schwelle in % der Dateianzahl)
            # und für den GUI-Hinweis bei sehr großen Quellen.
            self.state_db.stat_set("source_file_count", str(scanned))
        # Löscherkennung: was gesichert war, aber in der Quelle fehlt,
        # wurde gelöscht, während die App nicht lief – oder ein Ordner
        # wurde als Ganzes herausbewegt (watchdog meldet dann nur den
        # Ordner selbst). Läuft NUR nach einem vollständig gelaufenen
        # Abgleich: Ein abgebrochener Scan hätte eine lückenhafte
        # Quell-Liste und würde alles Übrige fälschlich löschen.
        # 2.1.3 (Befund 1b): Der regelmäßige Abgleich prüft das gegen
        # die Übertragungsliste (ohne Netzlaufwerk); nur der
        # Tiefenabgleich durchläuft noch das Ziel selbst.
        if not aborted and self.config.get("delete_mode") != DELETE_MODE_KEEP:
            if deep:
                self._scan_target_deletes(target, seen)
            else:
                geloescht = self._transferred_deletes(seen, tmap)
                del geloescht  # Zähler nur im Protokoll (dort geloggt)
                # Bezugsgröße der Notbremse: der eigene Bestand.
                self.state_db.stat_set("target_file_count", str(len(tmap)))
        if not aborted and self._selection is not None:
            # Ordner, die entstanden sind, WÄHREND die App aus war,
            # gibt es nur hier zu entdecken (kein Dateisystem-Ereignis).
            self._update_known_toplevel()
            self._resync_watches()
        self._vorgang("")
        self._emit()
        return not aborted

    def _walk_folder_mode(self, source: Path, verarbeite, spuelpunkt) -> bool:
        """Quell-Durchlauf im Modus „folder" (ganze Quelle).

        0.2.8: Als eigene Methode, damit die Zählphase des Fortschritts
        (ToDo E1) und der Abgleich EXAKT denselben Durchlauf teilen.
        Liefert True, wenn der Lauf abgebrochen wurde."""
        aborted = False
        for root, dirs, files in os.walk(source):
            if self._stop.is_set() or self._paused:
                aborted = True
                break
            rel_dir = os.path.relpath(root, source)
            if ".SynologyDrive" in dirs and not self._synology_note_logged:
                self._synology_note_logged = True
                self.log.info(
                    _(".SynologyDrive gefunden – Arbeitsdaten des "
                    "Synology-Drive-Clients werden grundsätzlich nicht "
                    "gesichert.")
                )
            dirs[:] = [
                d
                for d in dirs
                if d != META_DIR_NAME
                and not self._ist_ausgeschlossen(
                    d if rel_dir == "." else f"{rel_dir}/{d}"
                )
                and not self._is_internal(
                    d if rel_dir == "." else f"{rel_dir}/{d}"
                )
            ]
            # Sichtbare Dateien und Ordner zuerst, Punktdateien
            # zuletzt: Beim Erstabgleich sollen Dokumente & Co. so
            # früh wie möglich am Ziel sichtbar sein, nicht erst
            # nach dem Versteckt-Dateien-Anhang.
            dirs.sort(key=lambda d: (d.startswith("."), d.lower()))
            for name in sorted(
                files, key=lambda n: (n.startswith("."), n.lower())
            ):
                rel = name if rel_dir == "." else f"{rel_dir}/{name}"
                verarbeite(rel, source / rel)
            # Befund 1a: nach jedem Verzeichnis die Warteschlange
            # abarbeiten (Echtzeit-Änderungen warten nicht auf das
            # Ende des Abgleichs).
            spuelpunkt(erzwingen=True)
        return aborted

    def _scan_selection(
        self, source: Path, seen: set, verarbeite, spuelpunkt=None
    ) -> bool:
        """Abgleich nur über ausgewählte Pfade (Modus „home_smart").

        ``spuelpunkt`` (2.1.3, Befund 1a) wird nach jedem Verzeichnis
        und jeder Wurzel gerufen, damit die Warteschlange Vorrang
        behält. Liefert True, wenn der Lauf abgebrochen wurde."""
        assert self._selection is not None
        sel = self._selection

        def spuelen() -> None:
            if spuelpunkt is not None:
                spuelpunkt(erzwingen=True)

        for art, rel_wurzel in sel.scan_wurzeln():
            if self._stop.is_set() or self._paused:
                return True
            if art == "datei":
                quelldatei = source / rel_wurzel
                if quelldatei.is_file() and not sel.ist_markerdatei(rel_wurzel):
                    verarbeite(rel_wurzel, quelldatei)
            elif art == "baum":
                for root, dirs, files in os.walk(source / rel_wurzel):
                    if self._stop.is_set() or self._paused:
                        return True
                    # Markierte Ordner (.nobackup / CACHEDIR.TAG) werden
                    # mitsamt allem Inhalt übersprungen.
                    if sel.respect_nobackup and sel._hat_marker(Path(root)):
                        dirs[:] = []
                        continue
                    rel_dir = os.path.relpath(root, source)
                    dirs[:] = [
                        d
                        for d in dirs
                        if d != META_DIR_NAME
                        and not self._ist_ausgeschlossen(
                            d if rel_dir == "." else f"{rel_dir}/{d}"
                        )
                        and not self._is_internal(
                            d if rel_dir == "." else f"{rel_dir}/{d}"
                        )
                    ]
                    dirs.sort(key=lambda d: (d.startswith("."), d.lower()))
                    for name in sorted(
                        files, key=lambda n: (n.startswith("."), n.lower())
                    ):
                        rel = name if rel_dir == "." else f"{rel_dir}/{name}"
                        verarbeite(rel, Path(root) / name)
                    spuelen()  # Befund 1a: nach jedem Verzeichnis
            elif art.startswith("baustein:"):
                preset = _presets.get_preset(art.split(":", 1)[1])
                if not preset:
                    continue
                for rel in _presets.dateien_des_bausteins(preset, source):
                    if self._stop.is_set() or self._paused:
                        return True
                    if rel in seen:
                        continue  # z. B. überlappende Wurzeln zweier Bausteine
                    verarbeite(rel, source / rel)
                spuelen()  # Befund 1a: nach jedem Baustein
        return False

    def _transferred_deletes(self, seen: set[str], tmap: dict) -> int:
        """Löscherkennung des regelmäßigen Abgleichs (2.1.3, Befund 1b):
        gegen die Übertragungsliste statt per Durchlauf des
        Sicherungsordners – ohne einen einzigen Netzlaufwerk-Zugriff.

        Es gelten genau dieselben Schutzregeln wie beim Ziel-Durchlauf
        (``_scan_target_deletes``): nur ausgewählte, nicht
        ausgeschlossene Pfade, die DIESE Installation übertragen hat.
        """
        batch: list[tuple[str, str]] = []
        count = 0
        for rel in tmap:
            if (
                rel in seen
                or self._is_internal(rel)
                or self._ist_ausgeschlossen(rel)
                # Abschnitt 7: abgewählte Daten am Sicherungsordner sind
                # KEINE Löschungen und bleiben unangetastet.
                or not self._is_selected(rel)
            ):
                continue
            batch.append((rel, OP_DELETE))
            count += 1
            if len(batch) >= 500:
                self.state_db.enqueue_many(batch)
                batch.clear()
        if batch:
            self.state_db.enqueue_many(batch)
        if count:
            self.log.info(
                _("Abgleich: %d gesicherte Dateien haben keine Quelle "
                "mehr – als gelöscht vorgemerkt (Typ 2: Papierkorb)."),
                count,
            )
        return count

    def _scan_target_deletes(self, target: Path, seen: set[str]) -> int:
        """Reiht Löschaufträge für Zieldateien ohne Quell-Datei ein.

        Ausschlüsse und .crosswalk-Metadaten werden respektiert: Was
        nicht synchronisiert wird, wird auch nicht gelöscht. Die
        eingereihten Aufträge laufen über die Notbremse wie jede
        andere Löschung.
        """
        try:
            if not target.is_dir():
                return 0
        except OSError:
            return 0
        batch: list[tuple[str, str]] = []
        count = 0
        visited = 0
        aborted = False
        for root, dirs, files in os.walk(target):
            if self._stop.is_set() or self._paused:
                aborted = True
                break
            dirs[:] = [d for d in dirs if d != META_DIR_NAME]
            for name in files:
                if self._is_engine_temp(name):
                    continue
                visited += 1
                rel = os.path.relpath(os.path.join(root, name), target)
                if (
                    rel in seen
                    or self._is_internal(rel)
                    or self._ist_ausgeschlossen(rel)
                    # Abschnitt 7: Die Löscherkennung darf NUR innerhalb
                    # der aktuellen Auswahl greifen – abgewählte oder
                    # markierte Daten am Sicherungsordner sind KEINE
                    # Löschungen und bleiben unangetastet.
                    or not self._is_selected(rel)
                    # K1: … und nur für Pfade, die DIESE Installation
                    # jemals übertragen hat. Eine bestehende Sicherung
                    # vom alten Gerät wird bei Neuinstallation niemals
                    # angefasst.
                    or not self.state_db.was_transferred(rel)
                ):
                    continue
                batch.append((rel, OP_DELETE))
                count += 1
                if len(batch) >= 500:
                    self.state_db.enqueue_many(batch)
                    batch.clear()
        if batch:
            self.state_db.enqueue_many(batch)
        if not aborted:
            # Aktuelle Dateianzahl am Ziel – Bezugsgröße der Notbremse.
            self.state_db.stat_set("target_file_count", str(visited))
        if count:
            self.log.info(
                _("Vollabgleich: %d Dateien am Ziel haben keine Quelle "
                "mehr – als gelöscht vorgemerkt (Typ 2: Papierkorb)."),
                count,
            )
        return count

    # ------------------------------------- Aufräumen am Ziel (Abschnitt 7)
    def _unselected_target_files(self):
        """Zieldateien AUSSERHALB der aktuellen Auswahl auflisten.

        Nur im Modus „home_smart" sinnvoll; liefert (rel, Pfad)-Paare.
        Interne Pfade und eigene Temp-Dateien zählen nie dazu."""
        if self._selection is None:
            return
        target = Path((self.config.get("target") or "").strip() or ".")
        if not target.is_dir():
            return
        for root, dirs, files in os.walk(target):
            if self._stop.is_set():
                return
            dirs[:] = [d for d in dirs if d != META_DIR_NAME]
            for name in files:
                if self._is_engine_temp(name):
                    continue
                rel = os.path.relpath(os.path.join(root, name), target)
                if self._is_internal(rel):
                    continue
                if not self._selection.covers(rel):
                    yield rel, Path(root) / name

    def unselected_target_overview(self) -> tuple[int, int]:
        """(Anzahl, Bytes) nicht mehr ausgewählter Daten am Ziel."""
        anzahl = 0
        groesse = 0
        for _rel, pfad in self._unselected_target_files() or ():
            anzahl += 1
            try:
                groesse += pfad.stat().st_size
            except OSError:
                pass
        return anzahl, groesse

    def request_cleanup_unselected(self) -> None:
        """Aufräum-Auftrag einstellen (läuft im Worker, nicht in der GUI)."""
        self._cleanup_requested = True
        self._wake.set()

    def _run_cleanup_unselected(self) -> None:
        """Nicht mehr ausgewählte Zieldaten in den Papierkorb verschieben.

        Bewusste Nutzeraktion (mit Bestätigung im Fenster) – darum
        bewusst NICHT über die Lösch-Notbremse. Es wird nur
        verschoben, nichts endgültig entfernt."""
        expected_mount = (self.config.get("expected_mount") or "").strip()
        if expected_mount and not os.path.ismount(expected_mount):
            self.log.warning(_("Aufräumen übersprungen: Netzlaufwerk fehlt."))
            return
        target = Path(self.config.get("target"))
        if not target.is_dir():
            return
        store = VersionStore(target_root := target)
        verschoben = 0
        for rel, pfad in self._unselected_target_files() or ():
            if self._stop.is_set():
                break
            try:
                try:
                    pk_groesse = pfad.stat().st_size
                except OSError:
                    pk_groesse = 0
                ziel_papierkorb = store.move_to_trash(rel, pfad)
                if ziel_papierkorb is not None:
                    verschoben += 1
                    # 0.2.2 (Befund 3a): Zeitleisten-Bestand mitführen.
                    self.state_db.backup_file_remove(
                        rel.replace(os.sep, "/")
                    )
                    self._stand_vermerken(
                        ziel_papierkorb, rel, "trash", pk_groesse
                    )
                    self._prune_empty_dirs_up(pfad.parent, target_root)
                    if verschoben % 100 == 0:
                        self._progress_ping()
            except OSError as exc:
                self.log.warning(_("Aufräumen: %s nicht verschoben: %s"), rel, exc)
        self.log.info(
            _("Aufräumen abgeschlossen: %d nicht mehr ausgewählte "
            "Dateien in den Papierkorb verschoben."),
            verschoben,
        )
        self._emit(force=True)

    # ------------------------------------- Baustein-Stände (Abschnitt 4.4)
    def _stichtage(
        self, stempel_liste: list[str], jetzt: datetime, tage: int
    ) -> list[str]:
        """Stichtage der Baustein-Stände (2.1.2, Abschnitt 2):

        - ALLE Stempel der letzten 24 Stunden sind Stichtage.
        - Für jeden älteren Kalendertag innerhalb von ``tage`` Tagen
          ist der ÄLTESTE Stempel des Tages der Stichtag – er beschreibt
          den Zustand vor der ersten Änderung des Tages, also das
          Tagesende des Vortags. (Der jüngste des Tages würde für
          Dateien, die sich an dem Tag nicht geändert haben, einen
          falschen Zeitpunkt rekonstruieren.)

        Unleserliche Stempel tauchen hier nicht auf – die Ausdünnung
        lässt ihre Dateien separat unangetastet. Kollisions-Stempel
        (``…-1``) sind lesbar; bei gleichem Zeitpunkt ist die niedrigere
        Kollisionsnummer der ältere Stand (0.2.3, Abschnitt 2b).
        """
        auswahl: set[str] = set()
        aeltester_pro_tag: dict[str, tuple[tuple, str]] = {}
        for stempel in stempel_liste:
            zerlegt = parse_stempel(stempel)
            if zerlegt is None:
                continue
            zeitpunkt, kollision = zerlegt
            alter_sekunden = (jetzt - zeitpunkt).total_seconds()
            if alter_sekunden < 24 * 3600:
                auswahl.add(stempel)
                continue
            if alter_sekunden > tage * 24 * 3600:
                continue  # jenseits der Aufbewahrung
            tag = zeitpunkt.strftime("%Y-%m-%d")
            schluessel = (zeitpunkt, kollision)
            bisher = aeltester_pro_tag.get(tag)
            if bisher is None or schluessel < bisher[0]:
                aeltester_pro_tag[tag] = (schluessel, stempel)
        auswahl.update(s for _k, s in aeltester_pro_tag.values())
        return sorted(auswahl, key=stempel_schluessel, reverse=True)

    # ------------------------------------- Zeitleiste (2.1.3, Befund 3)
    def _baustein_versions_wurzeln(
        self, store: VersionStore, preset_ids: list[str]
    ) -> list[Path]:
        """Unterordner des Versionsordners, die Stände der Bausteine
        enthalten können – NUR diese werden gelesen.

        Ordner-Wurzeln (z. B. ``.thunderbird``) liegen als gleichnamiger
        Unterordner im Versionsordner; Datei-Wurzeln (z. B.
        ``.config/monitors.xml``) liegen direkt in ihrem Elternordner –
        dann wird dieser gelesen (er deckt meist weitere Wurzeln
        desselben Bausteins gleich mit ab)."""
        quelle = Path((self.config.get("source") or "").strip() or ".")
        ziel = Path((self.config.get("target") or "").strip() or ".")
        roh: list[Path] = []
        for preset_id in preset_ids:
            preset = _presets.get_preset(preset_id)
            if not preset:
                continue
            for wurzel in _presets.wurzeln_des_bausteins(preset):
                pfad = wurzel["pfad"]
                if (ziel / pfad).is_file() or (quelle / pfad).is_file():
                    basis = store.versions_root / Path(pfad).parent
                else:
                    basis = store.versions_root / pfad
                roh.append(basis)
        # Dopplungen und bereits enthaltene Unterordner wegräumen,
        # sonst läuft der einzige Durchlauf Bereiche doppelt.
        basisliste: list[Path] = []
        for basis in sorted(set(roh), key=lambda p: len(p.parts)):
            if any(
                basis != behalten and basis.is_relative_to(behalten)
                for behalten in basisliste
            ):
                continue
            basisliste.append(basis)
        return basisliste

    # ------------------------------------- Zeitleisten-Datenbestand (0.2.2)
    def _stand_vermerken(
        self, zieldatei_abs: Path, rel: str, art: str, groesse: int
    ) -> None:
        """Frisch angelegten älteren Stand / Papierkorb-Eintrag im
        selben Moment in der Zeitleisten-Datenbank vermerken (Befund 3a).

        Schlägt der Vermerk fehl, bleibt die Übertragung selbst
        erfolgreich – der nächste Pflegelauf gleicht die Datenbank
        mit dem Sicherungsordner ab und trägt den Eintrag nach."""
        try:
            ziel = Path((self.config.get("target") or "").strip() or ".")
            zieldatei = os.path.relpath(zieldatei_abs, ziel).replace(
                os.sep, "/"
            )
            name = Path(zieldatei_abs).name
            suffix = VERSION_SUFFIX if art == "version" else TRASH_SUFFIX
            stempel = name.rsplit(suffix, 1)[-1] if suffix in name else ""
            self.state_db.stand_eintragen(
                zieldatei, rel.replace(os.sep, "/"), art, stempel, groesse
            )
        except Exception:  # noqa: BLE001 – nie die Übertragung stören
            self.log.debug(
                _("Zeitleisten-Vermerk fehlgeschlagen."), exc_info=True
            )

    def _staende_austragen(
        self, dateien: list[Path], store: VersionStore
    ) -> None:
        """Entfernte Stands-Dateien aus der Zeitleisten-Datenbank
        austragen (Ausdünnen, Frist abgelaufen) – Befund 3a."""
        if not dateien:
            return
        zieldateien = [
            os.path.relpath(d, store.target_root).replace(os.sep, "/")
            for d in dateien
        ]
        self.state_db.staende_austragen_many(zieldateien)

    def _timeline_index_neu_aufbauen(self) -> bool:
        """Baut den Zeitleisten-Datenbestand aus dem Sicherungsordner
        neu auf (Befund 3b).

        Läuft nur beim allerersten Bedarf (neues Gerät, gelöschte
        state.db, Übernahme einer bestehenden Sicherung) und im
        täglichen Pflegelauf – danach führt Crosswalk den Bestand
        mit, weil es jede Datei selbst anlegt und entfernt.

        Warteschlangen-Vorrang (Befund 1a): Der Durchlauf darf dauern
        (Netzlaufwerk), aber im Arbeitsfaden wird die Warteschlange
        alle 2 s zwischendurch abgearbeitet – Echtzeit-Änderungen
        warten nicht auf das Ende des Pflegelaufs.

        Rennen-Schutz: Was sich WÄHREND des Durchlaufs ändert (die
        zwischendurch übertragenen Dateien), wird nicht mit dem
        älteren Durchlauf-Ergebnis überschrieben: am Ende neu
        gekommene Einträge bleiben erhalten, währenddessen entfernte
        werden nicht wieder hingeschrieben. Alles andere spiegelt den
        Sicherungsordner, wie er ist – was dort verschwunden ist,
        wird ausgetragen (Befund 3b).
        """
        ziel_roh = (self.config.get("target") or "").strip()
        if not ziel_roh:
            return False
        ziel = Path(ziel_roh)
        if not ziel.is_dir():
            return False
        store = VersionStore(ziel)
        # Nur der Arbeitsfaden arbeitet die Warteschlange ab – wird der
        # Aufbau aus einer Abfrage (GUI-Hintergrundfaden) angestoßen,
        # läuft der Durchlauf einfach durch; die Übertragungen macht
        # weiterhin der Arbeitsfaden.
        im_worker = threading.current_thread() is self._worker
        letzter_flush = [time.time()]

        def spuelpunkt() -> None:
            """Befund 1a gilt auch im Pflegelauf: Warteschlange zuerst."""
            if not im_worker or time.time() - letzter_flush[0] < 2.0:
                return
            letzter_flush[0] = time.time()
            self._progress_ping()
            self._flush_queue()

        # 0.2.4 (A1): Der Durchlauf meldet Vollständigkeit. Jeder
        # Lesefehler – nicht lesbarer Ordner oder eine Dateiabfrage
        # mit einem anderen Fehler als „existiert nicht" – macht das
        # Ergebnis unvollständig: Dann wird weder die Übertragungs-
        # liste noch der Zeitleisten-Bestand ersetzt und in diesem
        # Lauf nichts ausgedünnt (Grundsatz: „konnte nicht gelesen
        # werden" ist kein Nachweis). Einzelheiten stehen unten bei
        # den Durchläufen zusätzlich im Protokoll.
        unvollstaendig: list[str] = []

        def lesefehler(fehler: OSError) -> None:
            """onerror für os.walk: nicht lesbarer Ordner."""
            unvollstaendig.append(f"{fehler.filename}: {fehler}")
            self.log.warning(
                _("Durchlauf unvollständig – Ordner nicht lesbar: %s (%s)"),
                fehler.filename, fehler,
            )

        def verschwunden(fehler: OSError) -> bool:
            """Nur „existiert nicht" (ENOENT/ENOTDIR) ist ein Nachweis
            des Fehlens – jeder andere Fehler macht den Durchlauf
            unvollständig."""
            return fehler.errno in (errno.ENOENT, errno.ENOTDIR)

        # Merkmale vor dem Durchlauf – für den Rennen-Schutz am Ende.
        alt_dateien = set(self.state_db.backup_files_all())
        alt_staende = {
            eintrag["zieldatei"] for eintrag in self.state_db.staende_alle()
        }

        bestand: list[tuple[str, int, float]] = []
        for root, dirs, files in os.walk(ziel, onerror=lesefehler):
            if im_worker and self._stop.is_set():
                return False  # halbes Ergebnis nie schreiben (nur im Lauf)
            dirs[:] = [
                d
                for d in dirs
                if d != META_DIR_NAME and d != ".SynologyDrive"
            ]
            for name in files:
                if self._is_engine_temp(name):
                    continue
                voll = Path(root) / name
                try:
                    st = voll.stat()
                except OSError as fehler:
                    # Nachweislich weg (Rennen): einfach überspringen.
                    # Jeder andere Fehler: Durchlauf unvollständig (A1).
                    if not verschwunden(fehler):
                        unvollstaendig.append(f"{voll}: {fehler}")
                        self.log.warning(
                            _("Durchlauf unvollständig – Datei nicht "
                            "lesbar: %s (%s)"), voll, fehler,
                        )
                    continue
                rel = os.path.relpath(voll, ziel).replace(os.sep, "/")
                bestand.append((rel, st.st_size, st.st_mtime))
            spuelpunkt()

        staende: list[tuple[str, str, str, str, int]] = []
        for basis, suffix, art in (
            (store.versions_root, VERSION_SUFFIX, "version"),
            (store.trash_root, TRASH_SUFFIX, "trash"),
        ):
            if not basis.is_dir():
                continue
            for root, _dirs, files in os.walk(basis, onerror=lesefehler):
                if im_worker and self._stop.is_set():
                    return False  # halbes Ergebnis nie schreiben (nur im Lauf)
                for name in files:
                    parsed = _parse_stamp(name, suffix)
                    if not parsed:
                        continue
                    stamm, _zeit, _kollision = parsed
                    voll = Path(root) / name
                    rel = str(
                        voll.parent.relative_to(basis) / stamm
                    ).replace(os.sep, "/")
                    zieldatei = os.path.relpath(voll, ziel).replace(
                        os.sep, "/"
                    )
                    stempel = name.rsplit(suffix, 1)[-1]
                    try:
                        groesse = voll.stat().st_size
                    except OSError as fehler:
                        # Auch der Stände-Durchlauf folgt dem Grundsatz
                        # (A1): nur „existiert nicht" gilt als weg.
                        if not verschwunden(fehler):
                            unvollstaendig.append(f"{voll}: {fehler}")
                            self.log.warning(
                                _("Durchlauf unvollständig – Stand nicht "
                                "lesbar: %s (%s)"), voll, fehler,
                            )
                        continue
                    staende.append((zieldatei, rel, art, stempel, groesse))
                spuelpunkt()
        spuelpunkt()  # Wartendes kommt noch VOR dem Umschreiben dran

        # 0.2.4 (A1): Ein unvollständiger Durchlauf ersetzt NICHTS –
        # Übertragungsliste und Zeitleisten-Bestand bleiben beim alten
        # Stand; der Aufrufer (Pflegelauf) lässt das Ausdünnen in
        # diesem Lauf aus. Sonst gälten Dateien eines unlesbaren
        # Ordners als gelöscht und ihr Mindestbestand entfiele.
        if unvollstaendig:
            self.log.warning(
                _("Durchlauf des Sicherungsordners unvollständig (%d "
                "Lesefehler) – Übertragungsliste und Zeitleisten-"
                "Bestand bleiben unverändert, Ausdünnen entfällt in "
                "diesem Lauf. Erster Fehler: %s"),
                len(unvollstaendig), unvollstaendig[0],
            )
            return False

        # Rennen-Schutz Sicherungsbestand: während des Durchlaufs
        # Entferntes nicht wieder hinschreiben, neu Übertragenes (steht
        # seit seiner Übertragung in der Datenbank) nicht verlieren.
        # Was NUR in der Übertragungsliste steht, aber weder im
        # Durchlauf noch im Datenbestand auftaucht, ist am
        # Sicherungsordner tatsächlich verschwunden – der Pflegelauf
        # trägt es aus (Befund 3b: Abgleich in BEIDE Richtungen).
        jetzt_dateien = set(self.state_db.backup_files_all())
        fortgefallen = alt_dateien - jetzt_dateien
        if fortgefallen:
            bestand = [b for b in bestand if b[0] not in fortgefallen]
        gesehen = {rel for rel, _g, _m in bestand}
        tmap = self.state_db.transferred_map()
        for rel in sorted(jetzt_dateien - alt_dateien):
            if rel in gesehen:
                continue
            groesse, mtime = tmap.get(rel, (0, 0.0))
            bestand.append((rel, int(groesse or 0), float(mtime or 0.0)))
            gesehen.add(rel)
        self.state_db.backup_files_ersetzen(bestand)

        # Rennen-Schutz Stände: während des Durchlaufs Ausgedünntes
        # nicht wieder hinschreiben, neu angelegte Stände behalten.
        jetzt_staende = {
            eintrag["zieldatei"]: eintrag
            for eintrag in self.state_db.staende_alle()
        }
        fortgefallen_staende = alt_staende - set(jetzt_staende)
        if fortgefallen_staende:
            staende = [
                s for s in staende if s[0] not in fortgefallen_staende
            ]
        gefunden = {s[0] for s in staende}
        for zieldatei, eintrag in jetzt_staende.items():
            if zieldatei in alt_staende or zieldatei in gefunden:
                continue  # alt (Durchlauf hat entschieden) oder gefunden
            staende.append((
                zieldatei,
                eintrag["rel_path"],
                eintrag["art"],
                eintrag["stempel"],
                int(eintrag["groesse"]),
            ))
        self.state_db.staende_ersetzen(staende)
        self.state_db.stat_set("timeline_index_built", "1")
        self.log.info(
            _("Zeitleisten-Datenbestand aufgebaut: %d Dateien im "
            "Sicherungsordner, %d ältere Stände/Papierkorb-Einträge."),
            len(bestand), len(staende),
        )
        return True

    def _timeline_index_bei_neuinstallation_markieren(self) -> None:
        """Neuinstallation: Der Zeitleisten-Bestand gilt von Anfang an
        als aufgebaut (Befund 3b) – er wird ab der ersten Datei
        mitgeführt, ein Durchlauf des Sicherungsordners ist nie nötig.

        Nur wenn die Zustandsdatenbank neu UND der Sicherungsordner
        leer ist, ist der mitgeführte Bestand von sich aus vollständig.
        Hat schon etwas Bestand (Update von 2.1.x, Übernahme einer
        bestehenden Sicherung), baut die erste Abfrage bzw. der
        tägliche Pflegelauf den Bestand einmal aus dem
        Sicherungsordner auf."""
        if self.state_db.stat_get("timeline_index_built", ""):
            return
        if self.state_db.stat_get("initial_scan_done", ""):
            return  # Bestandsinstallation (Update) – Aufbau bei Bedarf
        ziel_roh = (self.config.get("target") or "").strip()
        try:
            ziel = Path(ziel_roh) if ziel_roh else None
            leer = (
                ziel is not None
                and ziel.is_dir()
                and not any(ziel.iterdir())
            )
        except OSError:
            leer = False
        if leer:
            self.state_db.stat_set("timeline_index_built", "1")

    def _ensure_timeline_index(self) -> None:
        """Erste Zeitleisten-Abfrage baut den Datenbestand einmal auf
        (Befund 3b) – danach wird er mitgeführt bzw. im Pflegelauf
        abgeglichen. Ohne erreichbares Netzlaufwerk bleibt die
        Anzeige ehrlich leer."""
        if self.state_db.stat_get("timeline_index_built", ""):
            return
        self._timeline_index_neu_aufbauen()

    def zeitleiste_bestand_vorhanden(self) -> bool:
        """True, wenn der Datenbestand der Zeitleiste bereits aufgebaut
        ist (0.2.13, C11). Reiner Lesezugriff – die Oberfläche wählt
        damit den ehrlichen Wartetext: „Sicherung wird eingelesen …"
        nur beim einmaligen Erstaufbau, sonst „Suche läuft …"."""
        return bool(self.state_db.stat_get("timeline_index_built", ""))

    @staticmethod
    def _baustein_gehoert_zu(rel: str, preset_id: str) -> bool:
        """Strukturelle Baustein-Zuordnung OHNE Dateizugriff (Befund 3a).

        Die Wurzeln und Muster der Bausteine stehen in ``presets.py`` –
        ob ein relativer Pfad dazu gehört, ist reine Stringarbeit. Die
        bisherige Erkennung prüfte die Existenz der Wurzel im
        Dateisystem (ein Zugriff je Wurzel, auf dem Netzlaufwerk
        teuer) – für Pfade, die bereits im Datenbestand stehen, ist
        das überflüssig."""
        preset = _presets.get_preset(preset_id)
        if not preset:
            return False
        rel = rel.replace(os.sep, "/")
        return any(
            _presets.wurzel_matcht(preset, wurzel, rel)
            for wurzel in _presets.wurzeln_des_bausteins(preset)
        )

    def _versionen_index(
        self, store: VersionStore, preset_ids: list[str]
    ) -> dict[str, list[tuple[str, Path]]]:
        """Versionsordner EINMAL einlesen (2.1.3, Befund 3): Index
        ``rel → [(stempel, datei)]``, je Datei aufsteigend – beschränkt
        auf die Unterordner der Baustein-Wurzeln. Ältere Stände
        normaler Dateien werden dafür gar nicht erst angefasst."""
        index: dict[str, list[tuple[str, Path]]] = {}
        for basis in self._baustein_versions_wurzeln(store, preset_ids):
            if not basis.is_dir():
                continue
            for root, _dirs, files in os.walk(basis):
                for name in files:
                    parsed = _parse_stamp(name, VERSION_SUFFIX)
                    if not parsed:
                        continue
                    stamm, _zeit, _kollision = parsed
                    datei = Path(root) / name
                    rel = str(
                        datei.parent.relative_to(store.versions_root) / stamm
                    )
                    stempel = name.rsplit(".v", 1)[-1]
                    index.setdefault(rel, []).append((stempel, datei))
        for liste in index.values():
            # 0.2.3 (Abschnitt 2b): schlüsselbasiert – das höhere
            # Kollisions-Suffix ist der jüngere Stand.
            liste.sort(key=lambda eintrag: stempel_schluessel(eintrag[0]))
        return index

    def _thin_normale_staende(
        self, store: VersionStore, jetzt: datetime | None = None
    ) -> int:
        """Zeitgestaffelte Ausdünnung älterer Stände GEWÖHNLICHER
        Dateien (0.2.2, Nachtrag 1 / Befund 9a; 0.2.3, Abschnitt 1):

        - Alle Stände der letzten 24 Stunden bleiben.
        - Für jeden älteren Kalendertag innerhalb der Aufbewahrung
          bleibt genau EIN Stand: der jüngste dieses Tages.
        - Stände außerhalb der Aufbewahrung entfallen.
        - Mindestbestand (0.2.3, 1a): Der JÜNGSTE ältere Stand einer
          Datei bleibt immer erhalten, egal wie alt – solange die
          Datei im Sicherungsordner existiert. Er hält keine
          zusätzlichen Stände fest: Liegt ein jüngerer Stand innerhalb
          der Frist, entfallen ältere wie bisher.
        - Gelöschte Dateien (1b): Fehlt die Datei im Sicherungsordner,
          gilt der Mindestbestand nur bis zum Ende der Papierkorb-
          Frist (``trash_days``, gemessen am Stempel des Stands) –
          danach entfernt ``purge_orphan_versions`` im selben
          Pflegelauf auch den jüngsten Stand. Weitere Stände
          gelöschter Dateien folgen der Tages-Regel.

        Bausteine sind ausgenommen – für sie gilt die Stichtage-Regel
        aus 2.1.2, weil ein Baustein-Stand über alle seine Dateien
        hinweg rekonstruierbar bleiben muss. Läuft nur im Pflegelauf
        (9b) und liest den Zeitleisten-Datenbestand, der im selben
        Lauf abgeglichen wurde (darauf beruht auch der Mindestbestand:
        „existiert im Sicherungsordner" liest er aus ``backup_files``);
        ausgedünnte Dateien werden im selben Schritt aus der Datenbank
        ausgetragen (9c). ``jetzt`` ist injizierbar (für Tests)."""
        try:
            tage = int(self.config.get("version_days", 14))
        except (TypeError, ValueError):
            tage = 14
        if tage <= 0:
            return 0  # Ausdünnung abgeschaltet (1d)
        try:
            papierkorb_tage = int(self.config.get("trash_days", 30))
        except (TypeError, ValueError):
            papierkorb_tage = 30
        jetzt = jetzt or datetime.now()
        grenze_tag = jetzt - timedelta(hours=24)
        grenze_frist = jetzt - timedelta(days=tage)
        grenze_papierkorb = jetzt - timedelta(days=papierkorb_tage)
        ziel = Path((self.config.get("target") or "").strip() or ".")
        quelle = Path((self.config.get("source") or "").strip() or ".")
        # Baustein-Abgrenzung EINMAL bestimmen – dieselbe wie in
        # _thin_preset_versions: Eine Wurzel zählt, wenn sie in Quelle
        # ODER Sicherungsordner existiert (Quelle allein würde
        # Baustein-Stände verfehlen, deren Programm lokal entfernt
        # wurde). Danach reiner Stringvergleich – kein Zugriff aufs
        # Netzlaufwerk je Datei.
        preset_wurzeln: list[tuple[dict, dict]] = []
        for preset_id in (self.config.get("presets_enabled", []) or []):
            preset = _presets.get_preset(preset_id)
            if not preset:
                continue
            for home in (quelle, ziel):
                preset_wurzeln.extend(
                    (preset, wurzel)
                    for wurzel in _presets.erkannte_wurzeln(preset, home)
                )
        # Was im Sicherungsordner liegt, steht in der Übertragungs-
        # liste (im selben Pflegelauf ZUERST abgeglichen, 9b) – der
        # Mindestbestand braucht dafür keinen Dateizugriff.
        bestand = set(self.state_db.backup_files_all())
        # Stände je Datei sammeln (nur ältere Stände, kein Papierkorb).
        je_datei: dict[str, list[tuple[datetime, int, str]]] = {}
        for eintrag in self.state_db.staende_alle():
            if eintrag["art"] != "version":
                continue
            rel = eintrag["rel_path"]
            if any(
                _presets.wurzel_matcht(preset, wurzel, rel)
                for preset, wurzel in preset_wurzeln
            ):
                continue  # Baustein-Datei – Stichtage-Regel (2.1.2)
            zerlegt = parse_stempel(eintrag["stempel"])
            if zerlegt is None:
                continue  # unleserliche Stempel nie anfassen
            zeitpunkt, kollision = zerlegt
            je_datei.setdefault(rel, []).append(
                (zeitpunkt, kollision, eintrag["zieldatei"])
            )
        entfernte: list[Path] = []
        for rel, staende in je_datei.items():
            behalte: set[str] = set()
            juengster_pro_tag: dict[object, tuple[tuple, str]] = {}
            for zeitpunkt, kollision, zieldatei in staende:
                if zeitpunkt >= grenze_tag:
                    behalte.add(zieldatei)  # letzte 24 h: alles bleibt
                elif zeitpunkt >= grenze_frist:
                    tag = zeitpunkt.date()
                    # Zeitpunkt + Kollisionsnummer = Reihenfolge
                    # (0.2.3, Abschnitt 2b).
                    schluessel = (zeitpunkt, kollision)
                    bisher = juengster_pro_tag.get(tag)
                    if bisher is None or schluessel > bisher[0]:
                        juengster_pro_tag[tag] = (schluessel, zieldatei)
                # älter als die Aufbewahrung: fällt von selbst heraus
            behalte.update(z for _s, z in juengster_pro_tag.values())
            # Mindestbestand (0.2.3, 1a/1b): der jüngste ältere Stand
            # bleibt immer – bei gelöschten Dateien nur noch bis zum
            # Ende der Papierkorb-Frist.
            j_zeitpunkt, _j_kollision, j_zieldatei = max(
                staende, key=lambda e: (e[0], e[1])
            )
            if rel in bestand or (
                papierkorb_tage <= 0 or j_zeitpunkt >= grenze_papierkorb
            ):
                behalte.add(j_zieldatei)
            elif datei_nachweislich_weg(ziel / rel) is not True:
                # 0.2.4 (A2): Bevor der jüngste Stand einer ALS
                # GELÖSCHT GELTENDEN Datei fällt, direkt am
                # Sicherungsordner nachprüfen. Nur „existiert nicht"
                # zählt – ist die Datei doch noch da oder die Abfrage
                # nicht möglich, bleibt der Stand („konnte nicht
                # gelesen werden" ist kein Nachweis).
                behalte.add(j_zieldatei)
            for _zeitpunkt, _kollision, zieldatei in staende:
                if zieldatei in behalte:
                    continue
                pfad = ziel / zieldatei
                try:
                    pfad.unlink()
                    entfernte.append(pfad)
                except OSError:
                    pass
        if entfernte:
            # 9c: im selben Schritt aus der Zeitleisten-Datenbank
            # austragen – die Zeitleiste bietet nie einen Stand an,
            # den es nicht mehr gibt.
            self._staende_austragen(entfernte, store)
            VersionStore._cleanup_empty_dirs(store.versions_root)
            self.log.info(
                _("Ältere Stände ausgedünnt: %d Dateien entfernt "
                "(letzte 24 h vollständig, davor 1 Stand pro Tag, "
                "%d Tage; jüngster Stand bleibt als Mindestbestand)."),
                len(entfernte), tage,
            )
        return len(entfernte)

    def _thin_preset_versions(
        self, store: VersionStore, jetzt: datetime | None = None
    ) -> int:
        """Stichtag-Ausdünnung der Baustein-Stände (2.1.2, Abschnitt 2 –
        löst die M1-Regel aus 2.1.1 ab, die Mischstände erzeugte).

        Für jeden Stichtag K und jede Datei F des Bausteins bleibt
        genau die Version, die „Stand vom K" für F liefert (älteste
        Version von F mit Stempel >= K). Alle anderen Versionsdateien
        des Bausteins werden entfernt. So rekonstruiert JEDER Stichtag
        nach dem Ausdünnen exakt denselben Inhalt wie vorher. Gruppen
        bleiben automatisch konsistent, weil ihre Mitglieder dieselben
        Stempel tragen.

        Normale Dateien (kein Baustein) bleiben unangetastet – für sie
        gilt die Tages-Regel (0.2.2, Nachtrag 1: `version_days` in
        :meth:`_thin_normale_staende`).
        ``jetzt`` ist injizierbar (2.1.2, Abschnitt 3).
        """
        tage = int(self.config.get("baustein_tage", 14))
        aktive = list(self.config.get("presets_enabled", []))
        if tage <= 0 or not aktive:
            return 0
        quelle = Path((self.config.get("source") or "").strip() or ".")
        ziel = Path((self.config.get("target") or "").strip() or ".")
        jetzt = jetzt or self._jetzt()
        # Versionen der Bausteine einsammeln: rel → [(stempel, datei)].
        # 2.1.3 (Befund 3): EIN Durchlauf, nur die Unterordner der
        # Baustein-Wurzeln – ältere Stände normaler Dateien werden
        # nicht angefasst (die Tages-Regel gilt für sie, 0.2.2/9a).
        versionen: dict[str, list[tuple[str, Path]]] = {}
        unleserlich: set[Path] = set()
        for rel, liste in self._versionen_index(store, aktive).items():
            baustein = (
                _presets.baustein_fuer_pfad(rel, quelle, aktive)
                or _presets.baustein_fuer_pfad(rel, ziel, aktive)
            )
            if not baustein:
                continue  # normale Datei – Tages-Regel gilt für sie
            for stempel, datei in liste:
                if parse_stempel(stempel) is None:
                    unleserlich.add(datei)  # nicht anfassen
                    continue
                versionen.setdefault(rel, []).append((stempel, datei))
        if not versionen:
            return 0
        alle_stempel = sorted(
            {s for liste in versionen.values() for s, _rest in liste},
            key=stempel_schluessel,
        )
        stichtage = self._stichtage(alle_stempel, jetzt, tage)
        # Pro Datei behalten, was irgendein Stichtag zur exakten
        # Rekonstruktion braucht.
        behalten: set[Path] = set(unleserlich)
        for liste in versionen.values():
            # Schlüsselvergleich (Zeitpunkt, Kollisionsnummer) statt
            # Lexikografie – „…-10" ist jünger als „…-2" (0.2.3, 2b).
            nach_stempel = sorted(
                liste, key=lambda eintrag: stempel_schluessel(eintrag[0])
            )
            for stichtag in stichtage:
                stichtag_schluessel = stempel_schluessel(stichtag)
                kandidat = next(
                    (
                        (s, f)
                        for s, f in nach_stempel
                        if stempel_schluessel(s) >= stichtag_schluessel
                    ),
                    None,
                )
                if kandidat is not None:
                    behalten.add(kandidat[1])
                # Kein Kandidat: „Stand vom K" nutzt die aktuelle
                # Zieldatei – es ist keine Version nötig.
        entfernt = 0
        entfernte_dateien: list[Path] = []
        for liste in versionen.values():
            for _stempel, datei in liste:
                if datei in behalten:
                    continue
                try:
                    datei.unlink()
                    entfernt += 1
                    entfernte_dateien.append(datei)
                except OSError:
                    pass
        if entfernt:
            # 0.2.2 (Befund 3a): Ausgedünntes aus der Zeitleisten-
            # Datenbank austragen.
            self._staende_austragen(entfernte_dateien, store)
            VersionStore._cleanup_empty_dirs(store.versions_root)
            self.log.info(
                _("Baustein-Stände ausgedünnt: %d Dateien entfernt "
                "(Stichtage: letzte 24 h vollständig, davor 1 Stand "
                "pro Tag, %d Tage)."),
                entfernt, tage,
            )
        return entfernt

    def _zeitleiste_daten(
        self, preset_id: str
    ) -> tuple[set[str], dict[str, list[tuple[str, Path]]]]:
        """Bestand + Stände eines Bausteins aus der Zeitleisten-
        Datenbank – EIN Durchlauf (Befund 3a).

        Liefert (Dateien im Sicherungsordner, rel → [(stempel, datei)]
        aufsteigend). Die Stichtags-Pläne rechnen dann nur noch im
        Speicher auf diesen Daten."""
        ziel = Path((self.config.get("target") or "").strip() or ".")
        bestand = {
            rel
            for rel in self.state_db.backup_files_all()
            if self._baustein_gehoert_zu(rel, preset_id)
        }
        versionen: dict[str, list[tuple[str, Path]]] = {}
        for eintrag in self.state_db.staende_alle():
            if eintrag["art"] != "version":
                continue
            rel = eintrag["rel_path"]
            if not self._baustein_gehoert_zu(rel, preset_id):
                continue
            versionen.setdefault(rel, []).append(
                (eintrag["stempel"], ziel / eintrag["zieldatei"])
            )
        for liste in versionen.values():
            liste.sort(key=lambda eintrag: stempel_schluessel(eintrag[0]))
        return bestand, versionen

    def preset_backup_files(self, preset_id: str) -> list[str]:
        """Alle Dateien des Bausteins, die aktuell im Sicherungsordner
        liegen (K2.1).

        0.2.2 (Befund 3a): liest aus der Zeitleisten-Datenbank
        (``backup_files``) statt den Sicherungsordner zu durchsuchen –
        kein ``os.walk``, kein ``stat``, kein ``is_file()`` auf dem
        Netzlaufwerk. Der Bestand wird beim Anlegen/Entfernen
        mitgeführt und im Pflegelauf abgeglichen; beim allerersten
        Zugriff (neues Gerät, Übernahme) wird er einmal aufgebaut."""
        self._ensure_timeline_index()
        return [
            rel
            for rel in self.state_db.backup_files_all()
            if self._baustein_gehoert_zu(rel, preset_id)
        ]

    def preset_versions(
        self, preset_id: str, index: dict | None = None
    ) -> list[tuple[str, datetime, int]]:
        """Angebotene Stände eines Bausteins – NUR Stichtage
        (2.1.2, Abschnitt 2.3): alle Stempel der letzten 24 h plus je
        älterem Kalendertag innerhalb der Aufbewahrung der älteste
        Stempel des Tages, deterministisch aus den Regeln berechnet.

        Nur so ist garantiert, dass jeder angebotene Stand auch nach
        dem Ausdünnen exakt rekonstruierbar ist. Die Dateianzahl
        bezieht sich auf den rekonstruierten Stand (nicht auf die
        Zahl der Versionsdateien mit diesem Stempel).

        0.2.2 (Befund 3a): rechnet nur auf der Zeitleisten-Datenbank
        (``staende``) – kein Durchsuchen des Netzlaufwerks mehr, auch
        nicht nach einem Neustart. Der übergebene ``index`` (2.1.3)
        ist damit überflüssig und wird ignoriert.

        Rückgabe: [(Stempel, Zeitpunkt, Dateianzahl)], neueste zuerst.
        """
        self._ensure_timeline_index()
        staende = [
            eintrag
            for eintrag in self.state_db.staende_alle()
            if eintrag["art"] == "version"
            and self._baustein_gehoert_zu(eintrag["rel_path"], preset_id)
        ]
        stempel_set = {eintrag["stempel"] for eintrag in staende}
        tage = int(self.config.get("baustein_tage", 14))
        stichtage = self._stichtage(sorted(stempel_set), self._jetzt(), tage)
        # Befund 3a: Bestand + Stände EINMAL laden – die Dateianzahl
        # je Stichtag wird im Speicher bestimmt, nicht 20× neu gelesen.
        bestand, versionen = self._zeitleiste_daten(preset_id)
        dateien = set(bestand) | set(versionen)
        dateien.discard(".config/dconf/user")
        ergebnis = []
        for stempel in stichtage:
            zerlegt = parse_stempel(stempel)
            if zerlegt is None:
                continue
            zeitpunkt = zerlegt[0]
            anzahl = sum(
                1
                for rel in dateien
                if rel in bestand
                or any(
                    stempel_schluessel(s) >= zerlegt
                    for s, _f in versionen.get(rel, ())
                )
            )
            ergebnis.append((stempel, zeitpunkt, anzahl))
        return ergebnis

    def preset_backup_state(
        self,
        preset_id: str,
        stamp: str | None = None,
        index: dict | None = None,
    ) -> tuple[list[tuple[str, Path]], list[str]]:
        """Der komplette Datei-Plan eines Baustein-Stands (K2.1/K2.2).

        Liefert [(relativer Pfad, Datei im Sicherungsordner)] und
        Hinweise auf nicht rekonstruierbare Dateien.

        - ``stamp=None`` („Letzte Sicherung"): alle Dateien des
          Bausteins, wie sie aktuell im Sicherungsordner liegen.
        - ``stamp=T`` („Stand vom T"): je Datei die ÄLTESTE Version
          mit Stempel >= T (sie enthält den Inhalt, der über den
          Zeitpunkt T hinweg aktuell war – die Version mit Stempel T
          sichert den Inhalt von VOR der Änderung zu T); gibt es keine
          solche Version, die aktuelle Datei im Sicherungsordner.

        0.2.2 (Befund 3a): Der Plan entsteht aus der Zeitleisten-
        Datenbank – ohne eine einzige Dateianfrage am Netzlaufwerk.
        Ob die Dateien wirklich noch dort liegen, prüft erst die
        Wiederherstellung selbst (Befund 3b) – mit klarer Meldung,
        bevor irgendetwas zurückgespielt wird. Der übergebene
        ``index`` (2.1.3) ist damit überflüssig und wird ignoriert.
        """
        self._ensure_timeline_index()
        ziel = Path((self.config.get("target") or "").strip() or ".")
        plan: list[tuple[str, Path]] = []
        probleme: list[str] = []
        if not _presets.get_preset(preset_id):
            return plan, probleme

        bestand, versionen = self._zeitleiste_daten(preset_id)
        dateien = set(bestand) | set(versionen)
        for rel in sorted(dateien):
            if rel.replace(os.sep, "/") == ".config/dconf/user":
                # Niemals die laufende Einstellungs-Datenbank roh
                # zurückspielen – der lesbare Abzug ist Teil des
                # Bausteins und wird eingespielt (siehe restore_preset).
                continue
            if stamp is None:
                if rel in bestand:
                    plan.append((rel, ziel / rel))
                # Nur noch als Version vorhanden → wurde gelöscht und
                # gehört nicht zur „letzten Sicherung".
                continue
            stempel_schluessel_gesucht = stempel_schluessel(stamp)
            juengere = [
                e
                for e in versionen.get(rel, [])
                if stempel_schluessel(e[0]) >= stempel_schluessel_gesucht
            ]
            if juengere:
                plan.append((rel, juengere[0][1]))
            elif rel in bestand:
                plan.append((rel, ziel / rel))
            else:
                probleme.append(
                    f"{rel}: nicht im gewählten Stand enthalten.")
        return plan, probleme

    def timeline_files(self) -> list[str]:
        """Normale Dateien (KEINE Baustein-Dateien), zu denen es einen
        älteren Stand oder einen Papierkorb-Eintrag gibt – sortierte
        relative Pfade (0.2.2, Befund 3a).

        Liest ausschließlich die Zeitleisten-Datenbank; Zeitleiste und
        Abnahmeprüfung nutzen dieselbe Methode."""
        self._ensure_timeline_index()
        aktive = [
            pid
            for pid in (self.config.get("presets_enabled", []) or [])
            if _presets.get_preset(pid)
        ]
        ergebnis = []
        for rel in self.state_db.staende_rels():
            if any(
                self._baustein_gehoert_zu(rel, pid) for pid in aktive
            ):
                continue  # Baustein-Datei – steht als Aggregat oben
            ergebnis.append(rel)
        return sorted(ergebnis)

    def datei_staende(self, rel: str) -> list[VersionInfo]:
        """Alle älteren Stände und Papierkorb-Einträge EINER Datei aus
        der Zeitleisten-Datenbank (0.2.2, Befund 3a) – neueste zuerst,
        ohne Dateizugriff auf den Sicherungsordner.

        0.2.3 (Abschnitt 2): Kollisions-Stempel (``…-1``) sind
        vollwertige Stände; bei gleichem Zeitpunkt sortiert das höhere
        Suffix nach vorne."""
        self._ensure_timeline_index()
        ziel = Path((self.config.get("target") or "").strip() or ".")
        rel_norm = rel.replace(os.sep, "/")
        eintraege: list[VersionInfo] = []
        for eintrag in self.state_db.staende_alle():
            if eintrag["rel_path"] != rel_norm:
                continue
            zerlegt = parse_stempel(eintrag["stempel"])
            if zerlegt is None:
                continue
            zeitpunkt, kollision = zerlegt
            eintraege.append(
                VersionInfo(
                    rel_path=rel_norm,
                    file=ziel / eintrag["zieldatei"],
                    timestamp=zeitpunkt,
                    size=int(eintrag["groesse"]),
                    kind=eintrag["art"],
                    kollision=kollision,
                )
            )
        eintraege.sort(
            key=lambda e: (e.timestamp, e.kollision), reverse=True
        )
        return eintraege

    # ----------------------------------- Wiederherstellungs-Baum (0.2.5)
    def _wiederherstellung_universum(self) -> dict[str, tuple[bool, int, int]]:
        """``rel → (gesichert, ältere Stände, Papierkorb-Einträge)`` –
        EIN Abgriff der Zustandsdatenbank, ohne den Sicherungsordner
        zu berühren (Abschnitt 2a). Enthält auch gelöschte Dateien
        (nur noch Stände/Papierkorb) – sie stehen im Baum an ihrem
        Originalort."""
        self._ensure_timeline_index()
        return _wh.universum_aus(
            self.state_db.backup_files_all(), self.state_db.staende_alle()
        )

    def _wh_bestand(self) -> tuple:
        """Aufbereiteter Bestand des Wiederherstellungs-Baums (0.3.5, F4).

        Liefert ``(uni_roh, uni, matcher, vorhanden)``: den Rohbestand,
        den Bestand ohne Baustein-Dateien, die Matcher der aktiven
        Bausteine und die Menge der Bausteine mit Bestand. Der
        aufbereitete Stand wird wiederverwendet und nur neu aufgebaut,
        wenn sich ``StateDB.bestand_version()`` oder die
        Baustein-Auswahl (``presets_enabled``) geändert hat – vorher
        kostete JEDES Aufklappen/Suchen bei großen Beständen den
        vollen Aufbau samt Musterabgleich je Datei (bei ~100.000
        Dateien ≈ 2,7 s).

        Auch beim Neuaufbau wird nicht jede Datei erneut gegen die
        Muster geprüft: Die Zugehörigkeit zu den Bausteinen hängt nur
        vom Pfad und der Auswahl ab und wird je Auswahl gemerkt
        (``_wh_zugehoerigkeit``) – ein Neuaufbau nach einer
        Bestandsänderung prüft nur die neuen Pfade. Prüfen und
        Neuaufbau stehen unter EINEM Lock (``_wh_schloss``); die
        Datenbankzugriffe bleiben über ihren eigenen RLock
        fadensicher. Der gemerkte Stand wird unter der VOR dem
        Einlesen gelesenen Versionsnummer abgelegt – eine Änderung
        während des Aufbaus führt damit beim nächsten Aufruf
        automatisch zu einem erneuten (dann aktuellen) Aufbau."""
        auswahl = tuple(self.config.get("presets_enabled", []) or [])
        with self._wh_schloss:
            version = self.state_db.bestand_version()
            stand = self._wh_zwischenstand
            if (
                stand is not None
                and stand[0] == version
                and stand[1] == auswahl
            ):
                return stand[2], stand[3], stand[4], stand[5]
            uni_roh = self._wiederherstellung_universum()
            matcher = self._aktive_bausteine_matcher()
            gemerkt = self._wh_zugehoerigkeit.get(auswahl)
            if gemerkt is None:
                gemerkt = {}
                self._wh_zugehoerigkeit[auswahl] = gemerkt
            if len(gemerkt) - len(uni_roh) > 1000:
                # Pfade entfernter Dateien aus der Merkliste räumen,
                # damit sie über viele Löschungen nicht anwächst.
                gemerkt = {
                    rel: z for rel, z in gemerkt.items() if rel in uni_roh
                }
                self._wh_zugehoerigkeit[auswahl] = gemerkt
            uni: dict[str, tuple[bool, int, int]] = {}
            vorhanden: set[str] = set()
            for rel, werte in uni_roh.items():
                zugehoerig = gemerkt.get(rel)
                if zugehoerig is None:
                    zugehoerig = frozenset(
                        preset_id
                        for preset_id, preset, wurzeln, anfaenge in matcher
                        if self._rel_zu_baustein(
                            rel, preset, wurzeln, anfaenge
                        )
                    )
                    gemerkt[rel] = zugehoerig
                if zugehoerig:
                    vorhanden.update(zugehoerig)
                else:
                    uni[rel] = werte
            self._wh_zwischenstand = (
                version, auswahl, uni_roh, uni, matcher, vorhanden
            )
            return uni_roh, uni, matcher, vorhanden

    def _aktive_bausteine_matcher(self) -> list:
        """Aktive Bausteine mit EINMAL aufbereiteten Wurzeln (2b): Bei
        100.000 Dateien darf die Baustein-Zuordnung nicht pro Datei
        neu aufgebaut werden. Einträge: ``(preset_id, wurzeln,
        anfaenge)`` – ``anfaenge`` sind die ersten Pfadstücke der
        Wurzeln für einen billigen Vorfilter."""
        matcher = []
        for preset_id in (self.config.get("presets_enabled", []) or []):
            preset = _presets.get_preset(preset_id)
            if not preset:
                continue
            wurzeln = _presets.wurzeln_des_bausteins(preset)
            anfaenge = {w["pfad"].split("/", 1)[0] for w in wurzeln}
            matcher.append((preset_id, preset, wurzeln, anfaenge))
        return matcher

    @staticmethod
    def _rel_zu_baustein(rel: str, preset: dict, wurzeln: list,
                         anfaenge: set) -> bool:
        """Wie ``_baustein_gehoert_zu``, aber mit vorbereiteten
        Wurzeln und Vorfilter über das erste Pfadstück (2b)."""
        pfad = rel.replace(os.sep, "/")
        if pfad.split("/", 1)[0] not in anfaenge:
            return False
        return any(
            _presets.wurzel_matcht(preset, wurzel, pfad)
            for wurzel in wurzeln
        )

    def _rel_in_bausteinen(self, rel: str, matcher: list) -> bool:
        return any(
            self._rel_zu_baustein(rel, preset, wurzeln, anfaenge)
            for _pid, preset, wurzeln, anfaenge in matcher
        )

    def _bausteine_mit_bestand(
        self, uni_roh: dict, matcher: list
    ) -> set[str]:
        """Welche aktiven Bausteine haben Dateien im Universum? Ein
        einziger Durchlauf über alle Dateien (2b) statt Baustein mal
        Universum."""
        vorhanden: set[str] = set()
        if not matcher:
            return vorhanden
        offen = list(matcher)
        for rel in uni_roh:
            erstes = rel.split("/", 1)[0]
            naechste = []
            for eintrag in offen:
                preset_id, preset, wurzeln, anfaenge = eintrag
                if erstes in anfaenge and self._rel_zu_baustein(
                    rel, preset, wurzeln, anfaenge
                ):
                    vorhanden.add(preset_id)
                else:
                    naechste.append(eintrag)
            offen = naechste
            if not offen:
                break
        return vorhanden

    def _ohne_bausteine(
        self, uni: dict[str, tuple[bool, int, int]], matcher: list | None = None
    ) -> dict[str, tuple[bool, int, int]]:
        """Dateien aktiver Bausteine erscheinen nur als Aggregat unter
        „Programmdaten", nicht einzeln im Baum (1b) – reiner
        Stringvergleich, kein Dateizugriff."""
        if matcher is None:
            matcher = self._aktive_bausteine_matcher()
        if not matcher:
            return uni
        return {
            rel: werte
            for rel, werte in uni.items()
            if not self._rel_in_bausteinen(rel, matcher)
        }

    def wiederherstellung_inhalt(self, ordner: str = "") -> list:
        """Kinder eines Ordners als ``BaumEintrag`` (``""`` = Wurzel).

        In der Wurzel ohne versteckte Einträge – am Ende steht genau
        ein Knoten „Programmdaten" (1b), sofern es Programmdaten gibt.
        Ordner zuerst, dann Dateien, beide alphabetisch; Ordner, die
        nur noch Gelöschtes enthalten, erscheinen ebenfalls."""
        ordner = (ordner or "").replace(os.sep, "/").strip("/")
        _uni_roh, uni, matcher, vorhanden = self._wh_bestand()
        if ordner:
            return _wh.kinder(uni, ordner)
        eintraege = _wh.kinder(uni, "", versteckte="filtern")
        if self._programmdaten_eintraege(uni, matcher, vorhanden):
            eintraege.append(
                BaumEintrag(
                    name="Programmdaten", rel="", typ="programmdaten",
                    gesichert=True,
                )
            )
        return eintraege

    def wiederherstellung_programmdaten(self) -> list:
        """Inhalt des Knotens „Programmdaten": die Bausteine (als
        Aggregat, Wiederherstellung unverändert) und alle versteckten
        Einträge der Wurzel (1b)."""
        _uni_roh, uni, matcher, vorhanden = self._wh_bestand()
        return self._programmdaten_eintraege(uni, matcher, vorhanden)

    def _programmdaten_eintraege(
        self,
        uni: dict[str, tuple[bool, int, int]],
        matcher: list,
        vorhanden: set[str],
    ) -> list:
        eintraege: list = []
        # Wie bisher (K2.1): Der Baustein erscheint, sobald eine
        # seiner Dateien im Sicherungsordner liegt oder Stände
        # hat – gelesen aus dem Zwischenstand (0.3.5), ohne
        # Netzlaufwerk.
        for preset_id, preset, _wurzeln, _anfaenge in matcher:
            if preset_id not in vorhanden:
                continue
            eintraege.append(
                BaumEintrag(
                    name=preset["name"],
                    rel=preset_id,
                    typ="baustein",
                    gesichert=True,
                )
            )
        eintraege.extend(_wh.kinder(uni, "", versteckte="nur"))
        return eintraege

    def wiederherstellung_staende(self, rel: str) -> list[VersionInfo]:
        """Stände einer Datei für die rechte Seite (1c): zuerst der
        aktuelle Stand im Sicherungsordner (``kind="aktuell"``, nur
        wenn gesichert), dann ältere Stände und Papierkorb-Einträge,
        neueste zuerst. Alles aus der Zustandsdatenbank – kein Zugriff
        auf den Sicherungsordner (2a). Der Zeitpunkt des aktuellen
        Stands ist die Änderungszeit der Datei; ``None``, wenn sie
        unbekannt ist."""
        rel_norm = rel.replace(os.sep, "/")
        self._ensure_timeline_index()
        eintraege: list[VersionInfo] = []
        karte = self.state_db.backup_files_map()
        if rel_norm in karte:
            groesse, mtime = karte[rel_norm]
            ziel = Path((self.config.get("target") or "").strip() or ".")
            eintraege.append(
                VersionInfo(
                    rel_path=rel_norm,
                    file=ziel / rel_norm,
                    timestamp=(
                        datetime.fromtimestamp(mtime) if mtime else None
                    ),
                    size=int(groesse or 0),
                    kind="aktuell",
                )
            )
        eintraege.extend(self.datei_staende(rel_norm))
        return eintraege

    def wiederherstellung_suche(self, begriff: str, grenze: int = 200) -> list:
        """Suche über das gesamte Universum (1d) – findet JEDE Datei:
        gesicherte, gelöschte und versteckte. Bausteine werden nach
        ihrem Namen als Aggregat gefunden; ihre einzelnen Dateien
        bleiben im Baustein (1b). Begleitdateien von Datenbanken
        (-wal/-shm/-journal) tauchen nicht als eigene Treffer auf,
        wenn ihre Hauptdatei ebenfalls im Universum ist (3a); ihre
        Namen stehen im Feld ``satz`` der Hauptdatei – ein Suchtreffer
        trägt dieselben Angaben wie derselbe Eintrag im Baum, weil
        beide aus derselben Erzeugerin stammen (0.2.6, 2a).

        Begrenzung (0.2.6, 1a): Suchbegriffe unter zwei Zeichen (ohne
        Leerzeichen) liefern nichts. Es kommen höchstens ``grenze``
        Treffer – zuerst Treffer im Dateinamen, danach Treffer, die
        nur im Ordnerpfad passen, beide Gruppen alphabetisch nach
        Pfad; die Grenze schneidet hinten ab. Die Oberfläche fragt
        mit ``grenze=201`` an und erkennt so, ob es mehr als 200 gibt.

        Reine Speicher- und Datenbankarbeit – der Sicherungsordner
        wird nicht berührt (2a)."""
        needle = begriff.strip().lower()
        if len(needle) < 2:
            return []
        _uni_roh, uni, matcher, vorhanden = self._wh_bestand()
        # Baustein-Aggregate: Treffer im Anzeigenamen, stehen vor den
        # Datei-Treffern (sie sind die Zusammenfassung ihrer Dateien).
        treffer: list = []
        for preset_id, preset, _wurzeln, _anfaenge in matcher:
            if preset_id in vorhanden and needle in preset["name"].lower():
                treffer.append(
                    BaumEintrag(
                        name=preset["name"], rel=preset_id, typ="baustein",
                        gesichert=True,
                    )
                )
        namen_treffer: list = []   # needle passt auf den Dateinamen
        pfad_treffer: list = []    # needle passt nur auf den Ordnerpfad
        for rel in sorted(uni, key=str.lower):
            if needle not in rel.lower():
                continue
            name = rel.rsplit("/", 1)[-1]
            stamm = _wh.satz_stamm(name)
            if stamm is not None:
                ordner = rel[: len(rel) - len(name)]
                if ordner + stamm in uni:
                    continue  # Begleitdatei – steht am Satz der Hauptdatei
            eintrag = _wh.datei_eintrag(uni, rel)
            if needle in name.lower():
                namen_treffer.append(eintrag)
            else:
                pfad_treffer.append(eintrag)
        treffer.extend(namen_treffer)
        treffer.extend(pfad_treffer)
        return treffer[:grenze]

    def _satz_begleiter(self, rel_norm: str) -> dict[str, str]:
        """Bekannte Begleitdateien einer Datenbank (Abschnitt 3):
        ``{endung: rel}`` für -wal/-shm/-journal, die im
        Sicherungsordner liegen oder Stände haben."""
        karte = self.state_db.backup_files_map()
        staende_rels = set(self.state_db.staende_rels())
        return {
            endung: rel_norm + endung
            for endung in _wh.SATZ_ENDUNGEN
            if rel_norm + endung in karte or rel_norm + endung in staende_rels
        }

    def wiederherstellen(self, rel: str, stand: VersionInfo) -> list[str]:
        """Stellt ``rel`` an seinem Originalort wieder her (1e) und
        liefert alle betroffenen relativen Pfade.

        ``stand`` ist ein ``VersionInfo`` aus
        ``wiederherstellung_staende``. Geschrieben wird ausschließlich
        über ``restore_version`` (2c – die dconf-Sperre gilt dort);
        die Überwachung trägt den wiederhergestellten Stand danach wie
        jede andere Änderung zum Sicherungsordner und versioniert
        dabei den bisherigen – die Wiederherstellung ist umkehrbar.

        Datenbanken nur als Satz (Abschnitt 3b): Zur Hauptdatei
        gehören -wal/-journal/-shm, soweit bekannt. Beim aktuellen
        Stand kommen alle Satzdateien aus dem aktuellen Stand. Bei
        einem älteren Stand: Hauptdatei = der gewählte Stand;
        -wal/-journal = der Stand, der damals galt (ältester Stand mit
        Stempel ≥ Stempel der Hauptdatei), sonst der aktuelle Stand,
        sonst wird die Datei lokal entfernt. -shm wird nie
        zurückgeholt, sondern lokal entfernt (SQLite baut sie neu)."""
        rel_norm = rel.replace(os.sep, "/")
        quelle = Path(self.config.get("source"))
        ziel = Path((self.config.get("target") or "").strip() or ".")
        karte = self.state_db.backup_files_map()
        begleiter = self._satz_begleiter(rel_norm)
        if not begleiter:
            # Gewöhnliche Datei: ein einziger Pfad ist betroffen.
            return (
                [rel_norm] if self.restore_version(rel_norm, stand.file)
                else []
            )

        def schluessel(s: VersionInfo) -> tuple:
            return (s.timestamp or datetime.min, s.kollision)

        betroffen: list[str] = []
        # 1. Hauptdatei: der gewählte Stand.
        if self.restore_version(rel_norm, stand.file):
            betroffen.append(rel_norm)
        # 2. -wal/-journal: der zum gewählten Stand passende Stand.
        for endung in ("-wal", "-journal"):
            b_rel = begleiter.get(endung)
            if b_rel is None:
                continue
            zielstand = None
            if stand.kind == "aktuell":
                if b_rel in karte:
                    zielstand = ziel / b_rel
            else:
                wahl = schluessel(stand)
                passende = [
                    s
                    for s in self.datei_staende(b_rel)
                    if s.kind == "version" and schluessel(s) >= wahl
                ]
                if passende:
                    zielstand = min(passende, key=schluessel).file
                elif b_rel in karte:
                    zielstand = ziel / b_rel
            if zielstand is not None:
                if self.restore_version(b_rel, zielstand):
                    betroffen.append(b_rel)
            elif self._lokal_entfernen(quelle / b_rel, b_rel):
                betroffen.append(b_rel)
        # 3. -shm: nie zurückholen – lokal entfernen (3b).
        shm_rel = begleiter.get("-shm")
        if shm_rel is not None and self._lokal_entfernen(
            quelle / shm_rel, shm_rel
        ):
            betroffen.append(shm_rel)
        return betroffen

    def _lokal_entfernen(self, pfad: Path, rel: str) -> bool:
        """Entfernt eine lokale Datei im Rahmen einer Satz-
        Wiederherstellung (-shm immer; -wal/-journal, wenn es weder
        passenden Stand noch aktuellen Bestand gibt). True, wenn der
        Zielzustand („weg") erreicht ist."""
        try:
            pfad.unlink()
        except FileNotFoundError:
            return True  # war schon weg – Zielzustand erreicht
        except OSError as exc:
            self.log.error(
                _("Satz-Wiederherstellung: %s lokal nicht entfernt: %s"),
                rel, exc,
            )
            return False
        self.log.info(_("Lokal entfernt (Datenbank-Satz): %s"), rel)
        return True

    # ------------------------------------------------ Wiederherstellung
    @staticmethod
    def _prozess_laeuft(name: str) -> bool:
        """Läuft ein Programm mit genau diesem Namen gerade?"""
        if not name:
            return False
        try:
            return subprocess.run(  # noqa: S603
                ["pgrep", "-x", name], capture_output=True, timeout=5,
            ).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def _aufbewahrungsort(self) -> Path:
        """Basisordner für die Aufbewahrung EINER Wiederherstellung
        (2.1.2, Befund 1): ~/.local/share/crosswalk/
        vor-wiederherstellung/<JJJJMMTT-hhmmss>.

        Liegt im Crosswalk-Datenordner – wird weder gesichert noch
        als Programmprofil erkannt."""
        basis = (
            DATA_DIR / "vor-wiederherstellung"
            / self._jetzt().strftime("%Y%m%d-%H%M%S")
        )
        # Zwei Wiederherstellungen innerhalb derselben Sekunde dürfen
        # nicht kollidieren (shutil.move würde sonst abbrechen):
        kandidat, n = basis, 2
        while kandidat.exists():
            kandidat = basis.with_name(f"{basis.name}-{n}")
            n += 1
        return kandidat

    @staticmethod
    def aufbewahrungen_info() -> tuple[int, int]:
        """Anzahl der aufbewahrten Dateien und ihre Gesamtgröße."""
        basis = DATA_DIR / "vor-wiederherstellung"
        anzahl = 0
        groesse = 0
        if basis.is_dir():
            for root, _dirs, files in os.walk(basis):
                anzahl += len(files)
                for name in files:
                    try:
                        groesse += os.path.getsize(os.path.join(root, name))
                    except OSError:
                        pass
        return anzahl, groesse

    @staticmethod
    def aufbewahrungen_loeschen() -> int:
        """Entfernt alle Aufbewahrungen (auf Wunsch, mit Bestätigung
        in der Oberfläche). Rückgabe: Zahl der gelöschten Stände."""
        basis = DATA_DIR / "vor-wiederherstellung"
        geloescht = 0
        if basis.is_dir():
            for eintrag in basis.iterdir():
                if eintrag.is_dir():
                    shutil.rmtree(eintrag, ignore_errors=True)
                    geloescht += 1
        return geloescht

    def _restore_baustein(
        self,
        preset_id: str,
        stamp: str | None,
        plan: list[tuple[str, Path]],
        probleme: list[str],
        schritt=None,
    ) -> int:
        """Stellt einen Baustein wieder her – die EINE gemeinsame
        Funktion für Zeitleiste und Wiederherstellungs-Assistent
        (2.1.2, Befund 1).

        Programmprofile (Bausteine mit „ganz_ersetzen", z. B.
        Thunderbird, Brave) werden als Ganzes ersetzt: Läuft das
        Programm, gibt es nur einen Klartext-Hinweis und keinen
        Eingriff. Eine lokal vorhandene Wurzel (z. B. ~/.thunderbird)
        wird als Ganzes in die Aufbewahrung verschoben (gleiches
        Dateisystem → Umbenennen), danach wird der Stand vollständig
        eingespielt – keine „(wiederhergestellt)"-Kopien innerhalb
        eines Programmprofils.

        Übrige Bausteine (Arbeitsplatz-Einstellungen,
        Programm-Einstellungen, SSH/GPG, Schlüsselbund) werden
        dateiweise überschrieben; jede lokal vorhandene Datei, die
        sich vom einzuspielenden Stand unterscheidet, wird vorher in
        die Aufbewahrung kopiert (gleiche relative Struktur). Nichts
        geht ohne Kopie verloren.

        Danach landen alle Dateien, die lokal und im Sicherungsordner
        identisch sind, in der Übertragungsliste (2.1.2, Befund 4).
        """
        preset = _presets.get_preset(preset_id)
        if not preset:
            return 0
        quelle = Path(self.config.get("source"))
        ziel = Path((self.config.get("target") or "").strip() or ".")
        store = VersionStore(ziel)

        prozess = (preset.get("prozess") or "").strip()
        if prozess and self._prozess_laeuft(prozess):
            probleme.append(
                f"{prozess.capitalize()} läuft gerade. Bitte zuerst "
                f"{prozess.capitalize()} schließen und dann erneut "
                "versuchen."
            )
            return 0

        basis: Path | None = None

        def aufbewahrung() -> Path:
            nonlocal basis
            if basis is None:
                basis = self._aufbewahrungsort()
            return basis

        if preset.get("ganz_ersetzen"):
            # Nur Wurzeln verschieben, zu denen der Stand auch Dateien
            # enthält – sonst bliebe vom lokalen Profil nichts Neues.
            wurzeln = _presets.wurzeln_des_bausteins(preset)
            betroffen = [
                w["pfad"] for w in wurzeln
                if any(
                    rel.replace(os.sep, "/") == w["pfad"]
                    or rel.replace(os.sep, "/").startswith(w["pfad"] + "/")
                    for rel, _q in plan
                )
            ]
            for rel_wurzel in betroffen:
                lokal = quelle / rel_wurzel
                if not lokal.exists():
                    continue
                zielort = aufbewahrung() / rel_wurzel
                try:
                    zielort.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(lokal), str(zielort))
                except OSError as exc:
                    probleme.append(
                        f"{rel_wurzel}: Vorherige Daten konnten nicht "
                        f"aufbewahrt werden ({exc}) – der Baustein "
                        "wurde nicht angerührt."
                    )
                    return 0  # nichts verloren, nichts geändert
                self.last_restore_aufbewahrt.append(zielort)
                self.log.info(
                    _("Vorherige Programmdaten aufbewahrt: %s → %s"),
                    lokal, zielort,
                )

        restauriert = 0
        abzug_restauriert = False
        dateiweise = not preset.get("ganz_ersetzen")
        dateiweise_kopiert = False
        for rel, quelldatei in plan:
            if schritt is not None:
                try:
                    schritt(rel)
                except Exception:  # Anzeige darf den Lauf nie stoppen
                    self.log.debug(_("Fortschrittsanzeige fehlgeschlagen."),
                                   exc_info=True)
            ziel_ort = quelle / rel
            try:
                if (
                    dateiweise
                    and ziel_ort.is_file()
                    and not self._files_equal(ziel_ort, quelldatei,
                                              strict=True)
                ):
                    # Abweichende lokale Datei VOR dem Überschreiben
                    # in die Aufbewahrung kopieren (2.1.2).
                    zielort = aufbewahrung() / rel
                    zielort.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(ziel_ort, zielort)
                    dateiweise_kopiert = True
                store.restore(quelldatei, ziel_ort)
                restauriert += 1
                try:
                    groesse = Path(quelldatei).stat().st_size
                except OSError:
                    groesse = 0
                self._aktion(N_("wiederhergestellt"), rel, groesse)
                if rel.replace(os.sep, "/").endswith(
                        "dconf/dconf-sicherung.txt"):
                    abzug_restauriert = True
                # 2.1.2 (Befund 4): identisch mit dem Sicherungsordner
                # → Übertragungsliste, damit eine spätere Löschung
                # auch am Ziel ankommt.
                aktuell = ziel / rel
                if aktuell.is_file() and self._files_equal(
                        ziel_ort, aktuell, strict=True):
                    try:
                        st = Path(ziel_ort).stat()
                        self.state_db.mark_transferred(
                            rel, st.st_size, st.st_mtime)
                    except OSError:
                        self.state_db.mark_transferred(rel)
            except OSError as exc:
                probleme.append(f"{rel}: {exc}")
        if dateiweise_kopiert and basis is not None:
            self.last_restore_aufbewahrt.append(basis)
            self.log.info(
                _("Abweichende lokale Dateien aufbewahrt unter %s"), basis)

        if preset_id == "desktop":
            # H2 (2.1.1): Nur einspielen, wenn der Abzug in DIESEM
            # Lauf tatsächlich wiederhergestellt wurde – und dann
            # genau diesen Abzug (des gewählten Stands), nie den
            # gerade lokal herumliegenden.
            abzug = quelle / ".config" / "dconf" / "dconf-sicherung.txt"
            if abzug_restauriert and abzug.is_file():
                try:
                    with open(abzug, "rb") as daten:
                        proc = subprocess.run(  # noqa: S603
                            ["dconf", "load", "/"],
                            stdin=daten,
                            capture_output=True,
                            timeout=30,
                        )
                    if proc.returncode != 0:
                        probleme.append(
                            "Arbeitsplatz-Einstellungen konnten nicht "
                            "eingespielt werden (dconf load "
                            "fehlgeschlagen)."
                        )
                    else:
                        self.last_restore_einstellungen = True
                        self.log.info(
                            _("Arbeitsplatz-Einstellungen eingespielt "
                            "(dconf load, Stand %s)."),
                            stamp or "Letzte Sicherung",
                        )
                except (OSError, subprocess.SubprocessError) as exc:
                    probleme.append(
                        f"Arbeitsplatz-Einstellungen einspielen: {exc}")
        return restauriert

    def restore_preset(
        self, preset_id: str, stamp: str | None = None
    ) -> tuple[int, list[str]]:
        """Einen Baustein auf einen Stand zurückspielen (Zeitleiste).

        ``stamp=None`` stellt die „Letzte Sicherung" wieder her
        (aktueller Inhalt des Sicherungsordners, K2.1); ein Stempel
        den vollständigen „Stand vom T" (K2.2). Programmprofile
        werden als Ganzes ersetzt (vorherige Daten gehen in die
        Aufbewahrung, siehe ``last_restore_aufbewahrt``), übrige
        Bausteine dateiweise mit Sicherungskopie (2.1.2, Befund 1).
        Fehlende Ordner (frisches System) werden angelegt (K2.3).
        """
        self.last_restore_aufbewahrt = []
        # H2: Ehrliche Meldung – die Oberfläche darf nur dann von
        # eingespielten Einstellungen sprechen, wenn das auch passiert
        # ist (Abzug im Stand vorhanden + dconf load erfolgreich).
        self.last_restore_einstellungen = False
        plan, probleme = self.preset_backup_state(preset_id, stamp)
        fehlend = self._plan_fehlende_dateien(plan)
        if fehlend:
            # 0.2.2 (Befund 3b): Erst HIER wird am Netzlaufwerk
            # geprüft. Fehlt eine Datei des Stands, wird gar nicht
            # erst angefangen – nichts wird halb zurückgespielt.
            hinweise = [
                f"{rel}: fehlt im Sicherungsordner – der Stand wurde "
                "nicht angerührt."
                for rel in fehlend
            ]
            self.log.warning(
                _("Baustein %s nicht zurückgespielt: %d Dateien fehlen "
                "im Sicherungsordner (%s)."),
                preset_id, len(fehlend), ", ".join(fehlend[:5]),
            )
            return 0, hinweise + probleme
        restauriert = self._restore_baustein(preset_id, stamp, plan,
                                             probleme)
        self.log.info(
            _("Baustein %s auf Stand %s zurückgespielt: %d Dateien."),
            preset_id, stamp or "Letzte Sicherung", restauriert,
        )
        return restauriert, probleme

    @staticmethod
    def _plan_fehlende_dateien(plan: list[tuple[str, Path]]) -> list[str]:
        """Welche Dateien des Stands fehlen im Sicherungsordner?

        0.2.2 (Befund 3b): Der Plan selbst kommt aus der Datenbank –
        erst beim Wiederherstellen wird am Netzlaufwerk geprüft, ob
        die Dateien auch wirklich da sind."""
        return [rel for rel, quelldatei in plan if not quelldatei.is_file()]

    # --------------------------- Wiederherstellungs-Assistent (K2.3/K2.4)
    def backup_ordner(self) -> list[str]:
        """Sichtbare oberste Ordner im Sicherungsordner (Schritt 1 des
        Wiederherstellungs-Assistenten)."""
        ziel = Path((self.config.get("target") or "").strip() or ".")
        if not ziel.is_dir():
            return []
        try:
            return sorted(
                p.name for p in ziel.iterdir()
                if p.is_dir()
                and p.name != META_DIR_NAME
                and not p.name.startswith(".")
            )
        except OSError:
            return []

    def backup_bausteine(self) -> list[str]:
        """Bausteine, zu denen Dateien im Sicherungsordner liegen
        (Schritt 2 des Wiederherstellungs-Assistenten) – unabhängig
        davon, ob sie in den Einstellungen eingeschaltet sind."""
        return [
            preset["id"] for preset in _presets.PRESETS
            if self.preset_backup_files(preset["id"])
        ]

    @staticmethod
    def _wiederhergestellt_name(ziel_ort: Path) -> Path:
        """Konflikt-Name nach dem Muster „Name (wiederhergestellt).ext"
        (K2.4); bei Bedarf mit laufender Nummer."""
        kandidat = ziel_ort.with_name(
            f"{ziel_ort.stem} (wiederhergestellt){ziel_ort.suffix}")
        nummer = 2
        while kandidat.exists():
            kandidat = ziel_ort.with_name(
                f"{ziel_ort.stem} (wiederhergestellt {nummer})"
                f"{ziel_ort.suffix}")
            nummer += 1
        return kandidat

    def restore_full(
        self,
        ordner: list[str],
        baustein_ids: list[str],
        fortschritt=None,
    ) -> dict:
        """Stellt Ordner und Bausteine aus dem Sicherungsordner wieder
        her (K2.4 „Daten auf diesen Rechner zurückholen", 2.1.2).

        Normale Ordner (Dokumente, Bilder …): Konflikt-Regel – eine
        vorhandene lokale Datei bleibt unangetastet, die gesicherte
        wird als „Name (wiederhergestellt).ext" danebengelegt. Nur
        hier gilt diese Regel noch.

        Bausteine laufen über DIESELBE Funktion wie die Zeitleiste
        (2.1.2, Befund 1): Programmprofile werden als Ganzes ersetzt
        (vorherige Daten in der Aufbewahrung), übrige Bausteine
        dateiweise mit Sicherungskopie. Zurückgeholte Dateien, die
        lokal und im Sicherungsordner identisch sind, landen in der
        Übertragungsliste (2.1.2, Befund 4) – Konfliktkopien nicht.
        """
        quelle = Path(self.config.get("source"))
        ziel = Path((self.config.get("target") or "").strip() or ".")
        self.last_restore_aufbewahrt = []
        self.last_restore_einstellungen = False
        bericht = {"dateien": 0, "konflikte": 0, "probleme": []}
        zu_tun: list[tuple[Path, str]] = []
        gesehen: set[str] = set()
        for ordner_rel in ordner:
            basis = ziel / ordner_rel
            if not basis.is_dir():
                bericht["probleme"].append(
                    f"{ordner_rel}: im Sicherungsordner nicht gefunden.")
                continue
            for root, _dirs, files in os.walk(basis):
                for name in files:
                    quelldatei = Path(root) / name
                    rel = os.path.relpath(quelldatei, ziel)
                    if rel in gesehen:
                        continue
                    gesehen.add(rel)
                    zu_tun.append((quelldatei, rel))
        plaene: list[tuple[str, list]] = []
        for preset_id in baustein_ids:
            plan, probleme_b = self.preset_backup_state(preset_id, None)
            bericht["probleme"].extend(probleme_b)
            fehlend = self._plan_fehlende_dateien(plan)
            if fehlend:
                # 0.2.2 (Befund 3b): fehlende Dateien → dieser Baustein
                # wird gar nicht erst angefasst (kein halber Stand).
                bericht["probleme"].extend(
                    f"{rel}: fehlt im Sicherungsordner – Baustein "
                    "wurde nicht angerührt."
                    for rel in fehlend
                )
                continue
            plaene.append((preset_id, plan))
        gesamt = max(
            len(zu_tun) + sum(len(p) for _pid, p in plaene), 1)
        zaehler = 0

        def schritt(rel: str) -> None:
            nonlocal zaehler
            zaehler += 1
            if fortschritt is not None:
                try:
                    fortschritt(zaehler / gesamt, rel)
                except Exception:  # Anzeige darf den Lauf nie stoppen
                    self.log.debug(_("Fortschrittsanzeige fehlgeschlagen."),
                                   exc_info=True)

        for quelldatei, rel in zu_tun:
            schritt(rel)
            ziel_ort = quelle / rel
            konflikt = False
            try:
                if ziel_ort.exists():
                    ziel_ort = self._wiederhergestellt_name(ziel_ort)
                    bericht["konflikte"] += 1
                    konflikt = True
                ziel_ort.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(quelldatei, ziel_ort)
                bericht["dateien"] += 1
                try:
                    groesse = quelldatei.stat().st_size
                except OSError:
                    groesse = 0
                self._aktion(N_("wiederhergestellt"), rel, groesse)
                # 2.1.2 (Befund 4): identisch → Übertragungsliste,
                # Konfliktkopien ausdrücklich nicht.
                if not konflikt and self._files_equal(
                        ziel_ort, quelldatei, strict=True):
                    try:
                        st = Path(ziel_ort).stat()
                        self.state_db.mark_transferred(
                            rel, st.st_size, st.st_mtime)
                    except OSError:
                        self.state_db.mark_transferred(rel)
            except OSError as exc:
                bericht["probleme"].append(f"{rel}: {exc}")
        for preset_id, plan in plaene:
            bericht["dateien"] += self._restore_baustein(
                preset_id, None, plan, bericht["probleme"],
                schritt=schritt)
        self.log.info(
            _("Wiederherstellung aus dem Sicherungsordner: %d Dateien, "
            "%d Konflikte, %d Hinweise."),
            bericht["dateien"], bericht["konflikte"],
            len(bericht["probleme"]),
        )
        return bericht

    def _write_dconf_dump(self) -> bool:
        """Lesbaren Abzug der Arbeitsplatz-Einstellungen ablegen.

        Der Abzug landet IN DER QUELLE (~/.config/dconf/
        dconf-sicherung.txt) – so bleibt die Regel „gesichert wird
        nur, was in der Quelle liegt" intakt, und der Abzug wird wie
        jede andere Datei versioniert. Baustein C spielt bei der
        Wiederherstellung diesen Abzug ein (dconf load), statt die
        Binärdatei roh zu überschreiben.

        0.2.10 (2.1): Geschrieben wird NUR bei geändertem Inhalt – der
        Abzug liegt im überwachten Ordner, ein umsonst ersetzter Abzug
        zündet die eigene Überwachung (Befund F0: Endlosschleife).
        Rückgabe: True, wenn der Abzug (neu) geschrieben wurde; False
        bei gleichem Inhalt oder wenn kein Abzug möglich war."""
        quelle = Path(self.config.get("source") or "")
        ablage = quelle / ".config" / "dconf" / "dconf-sicherung.txt"
        try:
            proc = subprocess.run(  # noqa: S603
                ["dconf", "dump", "/"],
                capture_output=True,
                timeout=15,
            )
            if proc.returncode != 0:
                self.log.debug(_("dconf dump fehlgeschlagen (Code %s)."),
                               proc.returncode)
                return False
            try:
                if (
                    ablage.is_file()
                    and ablage.read_bytes() == proc.stdout
                ):
                    # Inhalt unverändert: Datei nicht anfassen – kein
                    # os.replace, keine neue mtime, kein neuer Inode.
                    return False
            except OSError:
                pass  # nicht lesbar → lieber frisch schreiben
            fd, tmp_name = tempfile.mkstemp(
                prefix=".crosswalk-dump-", dir=str(ablage.parent)
            )
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(proc.stdout)
                os.replace(tmp_name, ablage)
            except BaseException:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
            return True
        except (OSError, subprocess.SubprocessError) as exc:
            self.log.debug(_("dconf-Abzug nicht möglich: %s"), exc)
            return False

    def restore_version(self, rel: str, version_file) -> bool:
        """Stellt EINE Datei aus einem Stand/Papierkorb wieder her.

        Schreibt in die Quelle – die Überwachung trägt den Stand danach
        wie jede andere Änderung zum Sicherungsordner (und versioniert
        dabei den bisherigen Stand, nichts geht verloren)."""
        if rel.replace(os.sep, "/") == ".config/dconf/user":
            # Binäre Einstellungs-Datenbank niemals roh überschreiben –
            # dafür gibt es den Baustein „Desktop-Einstellungen" mit
            # dconf-Abzug (Abschnitt 4.4).
            self.log.warning(
                _("Wiederherstellen von .config/dconf/user verweigert "
                "(nur über den Baustein, mit dconf-Abzug).")
            )
            return False
        try:
            quelle = Path(self.config.get("source"))
            VersionStore.restore(Path(version_file), quelle / rel)
        except OSError as exc:
            self.log.error(
                _("Wiederherstellen fehlgeschlagen (%s): %s"), rel, exc
            )
            return False
        self.log.info(_("Wiederhergestellt: %s"), rel)
        try:
            groesse = (Path(self.config.get("source")) / rel).stat().st_size
        except OSError:
            groesse = 0
        self._aktion(N_("wiederhergestellt"), rel, groesse)
        return True

    # --------------------------------------------------------- manuell
    def sync_now(self) -> bool:
        """Für den Button 'Jetzt synchronisieren'.

        2.1.3 (Befund 4): Liefert False, wenn gerade bereits ein
        Abgleich läuft – die Oberfläche sagt dann ehrlich „Crosswalk
        prüft gerade deine Dateien", statt einen Neustart
        vorzutäuschen."""
        if self._scan_laeuft:
            return False
        self.request_full_scan()
        return True

    @staticmethod
    def reveal_in_file_manager(path: Path, timeout: float = 10.0) -> bool:
        """Öffnet den Dateimanager (best effort, Desktop-unabhängig).

        Wartet kurz auf den Öffner und wertet seinen Rückgabecode aus –
        nur so merkt der Aufrufer, ob das Öffnen geklappt ist (xdg-open
        scheitert z. B. sofort, wenn der Pfad nicht existiert). Bei
        einem hängenden Netzlaufwerk kann der Aufruf bis zu ``timeout``
        Sekunden blockieren – daher nie direkt im GUI-Thread aufrufen.
        """
        for cmd in (["xdg-open", str(path)], ["gio", "open", str(path)]):
            try:
                proc = subprocess.Popen(  # noqa: S603
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                if proc.wait(timeout=timeout) == 0:
                    return True
            except (OSError, subprocess.TimeoutExpired):
                continue
        return False
