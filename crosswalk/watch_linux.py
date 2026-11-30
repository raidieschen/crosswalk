# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Linux-Überwachungsschicht: EINE inotify-Instanz für alle Punkte.

2.1.3 (Befund 0a): watchdogs ``InotifyObserver`` legte bis Version 6 für
JEDEN ``schedule()``-Aufruf einen eigenen Emitter mit eigener
inotify-Instanz an. Seit der verengten Beobachtung (2.1.1, M2) gibt es
pro Flatpak-Programm, pro Baustein-Unterordner und pro sichtbarem
Ordner einen eigenen Punkt – auf dem Praxisgerät 152. Das übersteigt
das Linux-Limit ``fs.inotify.max_user_instances`` (Standard: 128 je
Benutzer, geteilt mit allen Programmen) → kompletter, stiller Ausfall
der Echtzeit-Überwachung.

Diese Schicht nutzt genau EINE inotify-Instanz (per ctypes direkt auf
``inotify_init1``/``inotify_add_watch``/``read``) für beliebig viele
Beobachtungspunkte. Die Schnittstelle bildet das von der Engine
genutzte Teilstück von watchdogs ``Observer`` nach (``schedule``,
``start``, ``stop``, ``join``, ``is_alive``, ``daemon``), sodass der
übrige Code unverändert bleibt. Unter anderen Betriebssystemen wird
weiterhin watchdog verwendet (Fallback in der Engine).

Eigenverwaltung der Rekursion: inotify selbst ist NICHT rekursiv –
neue Unterordner werden bei ``IN_CREATE|IN_ISDIR`` bzw.
``IN_MOVED_TO|IN_ISDIR`` sofort nachgemeldet, entfernte Watches bei
``IN_IGNORED`` ausgetragen. Umbenennungen werden über den Cookie von
``IN_MOVED_FROM``/``IN_MOVED_TO`` gepaart; ungepaarte Fälle gelten als
gelöscht/neu. ``IN_Q_OVERFLOW`` stößt über einen Rückruf sofort einen
lokalen Abgleich an (kein stiller Verlust).
"""
from __future__ import annotations

import ctypes
import errno as errno_mod
import logging
import os
import select
import struct
import threading
from .i18n import _

log = logging.getLogger("crosswalk.watch")

# inotify-Konstanten (linux/inotify.h)
IN_MODIFY = 0x00000002
IN_ATTRIB = 0x00000004
IN_CLOSE_WRITE = 0x00000008
IN_MOVED_FROM = 0x00000040
IN_MOVED_TO = 0x00000080
IN_CREATE = 0x00000100
IN_DELETE = 0x00000200
IN_DELETE_SELF = 0x00000400
IN_MOVE_SELF = 0x00000800
IN_Q_OVERFLOW = 0x00004000
IN_IGNORED = 0x00008000
IN_ONLYDIR = 0x01000000
IN_ISDIR = 0x40000000

IN_NONBLOCK = os.O_NONBLOCK
IN_CLOEXEC = os.O_CLOEXEC

# Maske für alle Beobachtungspunkte: Erstellen, Ändern, Löschen,
# Umbenennen/Verschieben. IN_ONLYDIR: unsere Punkte sind immer Ordner.
_MASKE = (
    IN_CREATE | IN_MODIFY | IN_ATTRIB | IN_CLOSE_WRITE
    | IN_DELETE | IN_DELETE_SELF | IN_MOVED_FROM | IN_MOVED_TO
    | IN_MOVE_SELF | IN_ONLYDIR
)

# struct inotify_event: int wd; uint32 mask, cookie, len; char name[]
_KOPF = struct.Struct("iIII")

_LESEPUFFER = 1024 * 1024


class FsEreignis:
    """Minimales Ereignis-Objekt – deckt die Felder ab, die der
    Engine-Handler liest (``src_path``, ``dest_path``, ``is_directory``).

    ``art`` unterscheidet die Einzelfälle: ``neu``, ``geaendert``,
    ``geloescht``; Umbenennungen erkennt man am gesetzten
    ``dest_path``.
    """

    __slots__ = ("src_path", "dest_path", "is_directory", "art")

    def __init__(self, src_path: str, dest_path: str = "",
                 is_directory: bool = False, art: str = "neu"):
        self.src_path = src_path
        self.dest_path = dest_path
        self.is_directory = is_directory
        self.art = art


class LinuxObserver:
    """Ein Beobachter mit genau einer inotify-Instanz (Befund 0a).

    ``fehlstellen`` sammelt Unterordner, deren Anmeldung scheiterte
    (z. B. ENOSPC = Watch-Limit erschöpft): Teilausfall statt
    Totalausfall (Befund 0b) – die Engine zählt und meldet sie.
    """

    def __init__(self) -> None:
        self._libc = ctypes.CDLL(None, use_errno=True)
        fd = self._libc.inotify_init1(IN_NONBLOCK | IN_CLOEXEC)
        if fd < 0:
            fehler = ctypes.get_errno()
            # EMFILE: Instanz-Limit je Benutzer erreicht.
            raise OSError(fehler, os.strerror(fehler))
        self._fd = fd
        self._lock = threading.Lock()
        self._wd_info: dict[int, list] = {}   # wd → [pfad, rekursiv]
        self._pfad_wd: dict[str, int] = {}    # pfad → wd
        self._handler = None
        # Rückruf bei IN_Q_OVERFLOW (Engine: lokaler Abgleich sofort).
        self.on_overflow = None
        # Öffentlich: Pfade, die NICHT beobachtet werden (Befund 0b).
        self.fehlstellen: list[str] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.daemon = True  # watchdog-Kompatibilität (Engine setzt es)

    # ------------------------------------------------------------ Aufbau
    def schedule(self, handler, path: str, recursive: bool = False) -> str:
        """Meldet einen Beobachtungspunkt an (Schlüssel = Pfad).

        Schlägt die Anmeldung des Punkts selbst fehl (z. B. EMFILE/
        ENOSPC), fliegt ``OSError`` – die Engine zählt den Punkt als
        Fehlstelle und fährt mit den übrigen fort. Scheitern bei
        rekursiver Anmeldung einzelne UNTERORDNER, landen sie in
        ``fehlstellen`` ohne den Punkt zu verwerfen.
        """
        self._handler = handler
        pfad = os.path.abspath(os.fspath(path))
        if self._add(pfad, recursive) is None:
            fehler = ctypes.get_errno() or errno_mod.ENOSPC
            raise OSError(fehler, os.strerror(fehler))
        if recursive:
            self._melde_baum_an(pfad, wurzel_ist_angemeldet=True)
        return pfad

    def _add(self, pfad: str, rekursiv: bool) -> int | None:
        """Ein Watch-Verzeichnis anmelden; liefert den wd oder None."""
        with self._lock:
            if pfad in self._pfad_wd:
                return self._pfad_wd[pfad]
            wd = self._libc.inotify_add_watch(
                self._fd, os.fsencode(pfad), _MASKE
            )
            if wd < 0:
                fehler = ctypes.get_errno()
                if fehler not in (errno_mod.ENOENT, errno_mod.EACCES,
                                  errno_mod.ENOTDIR):
                    log.warning(
                        _("Beobachtungspunkt %s nicht möglich: %s"),
                        pfad, os.strerror(fehler),
                    )
                return None
            self._wd_info[wd] = [pfad, rekursiv]
            self._pfad_wd[pfad] = wd
            return wd

    def _remove(self, wd: int, kernel_aufruf: bool = True) -> None:
        """Wd austragen (nach IN_IGNORED bzw. beim aktiven Abmelden)."""
        with self._lock:
            info = self._wd_info.pop(wd, None)
            if info is not None:
                self._pfad_wd.pop(info[0], None)
        if kernel_aufruf:
            self._libc.inotify_rm_watch(self._fd, wd)

    @property
    def watch_anzahl(self) -> int:
        with self._lock:
            return len(self._wd_info)

    # --------------------------------------------------------- Lebenszyklus
    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._lies_schleife,
            name="crosswalk-inotify",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def join(self, timeout: float | None = None) -> None:
        thread = self._thread
        if thread is not None:
            thread.join(timeout=timeout)
            if not thread.is_alive():
                try:
                    os.close(self._fd)
                except OSError:
                    pass
                self._thread = None

    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # --------------------------------------------------------- Lesen
    def _lies_schleife(self) -> None:
        while not self._stop.is_set():
            try:
                bereit, _w, _x = select.select([self._fd], [], [], 0.25)
            except (OSError, ValueError):
                break  # fd geschlossen
            if not bereit:
                continue
            try:
                daten = os.read(self._fd, _LESEPUFFER)
            except BlockingIOError:
                continue
            except OSError:
                break
            if not daten:
                continue
            try:
                self._verarbeite(daten)
            except Exception:  # noqa: BLE001 – Überwachung darf nie sterben
                log.exception(_("Fehler beim Verarbeiten der Ereignisse."))

    def _verarbeite(self, daten: bytes) -> None:
        """Parst einen Lesepuffer und verteilt die Ereignisse.

        Umbenennungs-Paarung: Der Kernel stellt ``IN_MOVED_FROM`` und
        ``IN_MOVED_TO`` eines Vorgangs mit gleichem Cookie direkt
        hintereinander in die Warteschlange. Gepaart wird innerhalb
        eines Lesepuffers; was danach ungepaart bleibt, gilt als
        gelöscht (weg) bzw. neu (her). Bei voller Kernel-Warteschlange
        kann ein Paar theoretisch über zwei Puffer reißen – dann gibt
        es gelöscht+neu statt verschoben, was die Engine ohnehin
        gleich behandelt (Löschauftrag + erneute Übertragung).

        Verwaltung (Rekursion nachmelden/austragen, Pfad-Umbenennung)
        läuft VOR dem Verteilen, damit kein Folgeereignis verloren
        geht.
        """
        roh: list[tuple[int, int, int, str]] = []
        pos = 0
        while pos + _KOPF.size <= len(daten):
            wd, maske, cookie, laenge = _KOPF.unpack_from(daten, pos)
            pos += _KOPF.size
            name = daten[pos:pos + laenge].split(b"\0", 1)[0]
            pos += laenge
            try:
                name_s = os.fsdecode(name)
            except UnicodeDecodeError:
                name_s = name.decode("utf-8", "surrogateescape")
            roh.append((wd, maske, cookie, name_s))

        ausgehende_von: dict[int, tuple[str, bool]] = {}
        verteilen: list[FsEreignis] = []

        for wd, maske, cookie, name in roh:
            if maske & IN_Q_OVERFLOW:
                rueckruf = self.on_overflow
                if rueckruf is not None:
                    try:
                        rueckruf()
                    except Exception:  # noqa: BLE001
                        log.exception(_("Overflow-Rückruf fehlgeschlagen."))
                continue
            if maske & IN_IGNORED:
                self._remove(wd, kernel_aufruf=False)
                continue
            info = self._wd_info.get(wd)
            if info is None:
                continue  # Watch inzwischen abgemeldet
            eltern, rekursiv = info
            pfad = os.path.join(eltern, name) if name else eltern
            ist_ordner = bool(maske & IN_ISDIR)

            if maske & (IN_DELETE_SELF | IN_MOVE_SELF):
                # Der beobachtete Ordner selbst ist weg/verschoben –
                # IN_IGNORED folgt und räumt die Tabelle auf.
                continue

            if maske & IN_MOVED_FROM:
                ausgehende_von[cookie] = (pfad, ist_ordner)
                continue
            if maske & IN_MOVED_TO:
                quelle = ausgehende_von.pop(cookie, None)
                if ist_ordner and rekursiv:
                    # Watches sofort nachmelden UND vorhandenen Inhalt
                    # melden: Was zwischen Anlegen und Anmeldung des
                    # Watches entstand (klassische Lücke bei schnellem
                    # Befüllen), erzeugt sonst nie ein Ereignis.
                    inhalt = self._melde_baum_an(pfad)
                    verteilen.extend(inhalt)
                if quelle is not None:
                    quell_pfad, _rest = quelle
                    if ist_ordner:
                        self._benenne_baum_um(quell_pfad, pfad)
                    verteilen.append(FsEreignis(quell_pfad, pfad,
                                                ist_ordner, art="neu"))
                else:
                    # Ungepaart hereingeschoben = neu
                    verteilen.append(FsEreignis(pfad, "", ist_ordner,
                                                art="neu"))
                continue
            if maske & IN_CREATE:
                if ist_ordner and rekursiv:
                    # Wie bei IN_MOVED_TO: Watch sofort + bereits
                    # vorhandenen Inhalt melden (Lücke zwischen mkdir
                    # und Watch-Anmeldung schließen).
                    inhalt = self._melde_baum_an(pfad)
                    verteilen.extend(inhalt)
                verteilen.append(FsEreignis(pfad, "", ist_ordner,
                                            art="neu"))
                continue
            if maske & IN_DELETE:
                verteilen.append(FsEreignis(pfad, "", ist_ordner,
                                            art="geloescht"))
                continue
            if maske & (IN_MODIFY | IN_CLOSE_WRITE | IN_ATTRIB):
                if not ist_ordner:
                    verteilen.append(
                        FsEreignis(pfad, "", False, art="geaendert"))
                continue

        # Ungepaart herausgeschoben = gelöscht; zugehörige Unterwatches
        # aktiv abmelden (der Teilbaum liegt außerhalb der Auswahl).
        for pfad, ist_ordner in ausgehende_von.values():
            if ist_ordner:
                self._melde_baum_ab(pfad)
            verteilen.append(FsEreignis(pfad, "", ist_ordner,
                                        art="geloescht"))

        handler = self._handler
        if handler is None:
            return
        for ereignis in verteilen:
            try:
                if ereignis.dest_path:
                    handler.on_moved(ereignis)
                elif ereignis.art == "geloescht":
                    handler.on_deleted(ereignis)
                elif ereignis.art == "geaendert":
                    handler.on_modified(ereignis)
                else:
                    handler.on_created(ereignis)
            except Exception:  # noqa: BLE001 – Lesethread darf nie sterben
                log.exception(_("Ereignis-Verteilung fehlgeschlagen."))

    # ----------------------------------------------------- Rekursion
    def _melde_baum_an(self, pfad: str,
                       wurzel_ist_angemeldet: bool = False
                       ) -> list[FsEreignis]:
        """Neuen (Unter-)Baum sofort beobachten (moved-in/create).

        Liefert „neu"-Ereignisse für Dateien, die der Durchlauf findet:
        Was vor der Watch-Anmeldung entstand (Lücke zwischen mkdir und
        Anmeldung), erzeugt sonst nie ein Kernel-Ereignis. Doppelt
        gemeldete Dateien (eigenes Ereignis + Fund) sind unschädlich –
        die Engine bündelt und dedupliziert ohnehin.
        """
        gefunden: list[FsEreignis] = []
        if not wurzel_ist_angemeldet:
            if self._add(pfad, True) is None:
                self.fehlstellen.append(pfad)
                return gefunden
        try:
            for wurzel, ordner, dateien in os.walk(pfad):
                for name in ordner:
                    unter = os.path.join(wurzel, name)
                    if os.path.islink(unter):
                        continue  # Symlinks nicht folgen (Schleifen)
                    if self._add(unter, True) is None:
                        self.fehlstellen.append(unter)
                for name in dateien:
                    gefunden.append(
                        FsEreignis(os.path.join(wurzel, name), "",
                                   False, art="neu"))
        except OSError:
            pass
        return gefunden

    def _melde_baum_ab(self, pfad: str) -> None:
        """Watches eines Teilbaums abmelden (aus der Auswahl bewegt)."""
        with self._lock:
            kandidaten = [
                wd for wd, info in self._wd_info.items()
                if info[0] == pfad or info[0].startswith(pfad + os.sep)
            ]
        for wd in kandidaten:
            self._remove(wd)

    def _benenne_baum_um(self, alt: str, neu: str) -> None:
        """Pfadpräfix eines beobachteten Teilbaums nach Umbenennen
        aktualisieren (der Kernel hält die Watches selbst weiter)."""
        with self._lock:
            for wd, info in self._wd_info.items():
                pfad = info[0]
                if pfad == alt or pfad.startswith(alt + os.sep):
                    neuer = neu + pfad[len(alt):]
                    info[0] = neuer
                    self._pfad_wd.pop(pfad, None)
                    self._pfad_wd[neuer] = wd
