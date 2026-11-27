# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Zentrale Kopierfunktion für alles, was in den Sicherungsordner
schreibt (0.2.8, Arbeitsauftrag Teil 1).

Warum nicht ``shutil.copy2``: Auf einem CIFS/SMB-Ziel puffert der Kernel
die geschriebenen Daten im Arbeitsspeicher (Page Cache). ``copy2``
schreibt eine mehrere GB große Datei am Stück und drückt sie erst am
Ende mit einem einzigen ``fsync`` auf das Netzlaufwerk – bis dahin
staut sich die ganze Datei als ungeschriebene („dirty") Daten, der
Kernel bremst dann ALLE schreibenden Programme des Rechners auf
Netzwerk-Tempo (Praxisfall: Notebook während der Erstsicherung einer
ISO über WLAN kaum bedienbar). Zusätzlich sah der Hänge-Wächter bis
zum Dateiende keinen Fortschritt und meldete fälschlich „Zugriff
hängt".

Diese Funktion kopiert blockweise (Blöcke höchstens 4 MiB) und leert
den Schreibpuffer spätestens nach jeweils ``flush_bytes`` (Vorgabe
32 MiB, einstellbar über den Konfigurationswert ``flush_mib``) mit
``os.fdatasync`` auf den offenen Schreib-Deskriptor. So bleibt der
Stau klein und gleichmäßig. Zwischen den Blöcken werden Stopp und
Pause geprüft – ein Beenden wartet nicht mehr auf das Ende einer
mehrere GB großen Datei; bei Abbruch räumt der Aufrufer die
Temp-Datei ab (siehe ``SyncEngine._atomic_copy``).

Rückmeldung NUR aus gelandeten Bytes: ``on_flush`` wird erst NACH
einem Leeren gerufen und meldet die seit dem letzten Leeren
tatsächlich auf das Ziel gedrückten Bytes – keine Timer-Meldungen,
keine ungeleerten Bytes. Daraus speisen sich der Hänge-Wächter, die
MB/s-Anzeige und der Fortschrittsbalken (alles in der Engine).

Metadaten wie bisher: ``shutil.copystat`` nach dem Kopieren (exakte
Änderungszeit, sonst Sync-Sturm durch die mtime-Toleranz). Am Ende
ein letztes ``os.fsync`` (Daten + Metadaten), wie bisher.
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

#: Blockgröße des Kopierens: höchstens 4 MiB (Arbeitsauftrag 1b).
CHUNK_BYTES = 4 * 1024 * 1024

#: Vorgabe für das Leeren des Schreibpuffers: spätestens alle 32 MiB
#: (Arbeitsauftrag 1b; einstellbar über ``flush_mib``).
FLUSH_BYTES_DEFAULT = 32 * 1024 * 1024


class CopyAborted(Exception):
    """Die Übertragung wurde zwischen zwei Blöcken abgebrochen
    (Programmende angefordert). Kein Fehler: Der Queue-Auftrag bleibt
    bestehen und wird beim nächsten Lauf erneut versucht; die
    Temp-Datei ist dann bereits entfernt."""


def copy_in_blocks(
    quelle: Path,
    ziel_fd: int,
    ziel_pfad: Path,
    *,
    flush_bytes: int = FLUSH_BYTES_DEFAULT,
    chunk_bytes: int = CHUNK_BYTES,
    on_flush=None,
    should_abort=None,
    is_paused=None,
) -> int:
    """Kopiert ``quelle`` blockweise in den offenen Deskriptor
    ``ziel_fd`` (Datei ``ziel_pfad``) und leert den Schreibpuffer
    spätestens alle ``flush_bytes``.

    - ``on_flush(bytes_seit_letztem_leeren)`` wird erst NACH jedem
      Leeren gerufen – die Rückmeldung zählt ausschließlich gelandete
      Bytes (1d). Leere Leerungen melden nichts.
    - ``should_abort()`` wird zwischen den Blöcken geprüft; True wirft
      :class:`CopyAborted` (1f).
    - ``is_paused()`` hält die Kopie zwischen den Blöcken an, bis es
      False liefert; ein Stopp wirkt auch während der Pause (1f).
    - Metadaten (inkl. exakter mtime) setzt ``shutil.copystat`` nach
      dem Kopieren (1c), danach drückt ein letztes ``os.fsync`` Daten
      und Metadaten auf das Ziel – wie bisher (1b).

    Rückgabe: Anzahl der geschriebenen Bytes. Der Aufrufer schließt
    den Deskriptor und benennt die Temp-Datei um (oder räumt sie im
    Fehlerfall ab).
    """
    geschrieben = 0
    ungeleert = 0
    with open(quelle, "rb") as src:
        while True:
            if should_abort is not None and should_abort():
                raise CopyAborted(str(quelle))
            while is_paused is not None and is_paused():
                if should_abort is not None and should_abort():
                    raise CopyAborted(str(quelle))
                time.sleep(0.1)
            chunk = src.read(chunk_bytes)
            if not chunk:
                break
            # os.write kann grundsätzlich weniger schreiben als
            # angefragt – Rest nachschieben, bis der Block draußen ist.
            blick = memoryview(chunk)
            while blick:
                n = os.write(ziel_fd, blick)
                blick = blick[n:]
            geschrieben += len(chunk)
            ungeleert += len(chunk)
            if ungeleert >= flush_bytes:
                # Daten drücken (ohne Metadaten – die kommen am Ende
                # über copystat + fsync): günstiger auf dem Ziel.
                os.fdatasync(ziel_fd)
                if on_flush is not None:
                    on_flush(ungeleert)
                ungeleert = 0
    # Metadaten wie bisher: exakte mtime, sonst Sync-Sturm (1c).
    shutil.copystat(quelle, ziel_pfad)
    # Letztes Leeren wie bisher – jetzt inkl. der copystat-Metadaten.
    os.fsync(ziel_fd)
    if ungeleert and on_flush is not None:
        on_flush(ungeleert)
    return geschrieben
