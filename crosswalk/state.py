# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Dauerhafte Warteschlange (Offline-Puffer) auf SQLite-Basis.

Jede erkannte Änderung landet zuerst hier. So überlebt die Queue
Neustarts, und bei ausgefallenem Mount geht nichts verloren – beim
Wiederverbinden wird die Queue der Reihe nach abgearbeitet.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

OP_UPSERT = "upsert"  # Datei neu oder geändert
OP_DELETE = "delete"  # Datei in der Quelle gelöscht


@dataclass
class QueueItem:
    id: int
    rel_path: str
    op: str
    queued_at: float
    attempts: int
    # 0.2.9 (Befund F1): Fehlerstatus eines Auftrags. Alle Felder haben
    # Rückfallwerte, damit alte Konstruktionen weiter funktionieren.
    naechster_versuch: float | None = None  # NULL = sofort fällig
    geparkt: int = 0                        # 1 = Problemdatei
    letzter_fehler: str | None = None       # „errno: Klartext"
    letzter_versuch: float | None = None
    src_size: int | None = None             # Quelle beim letzten Versuch
    src_mtime: float | None = None


class StateDB:
    """Thread-sichere Queue + kleine Statistik."""

    def __init__(self, db_path: Path):
        self._db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        # 0.3.5 (F4): Zähler, der bei JEDER Änderung an backup_files
        # oder staende steigt – Grundlage für den Zwischenstand des
        # Wiederherstellungs-Baums in der Engine. Reiner Speicherzähler;
        # er muss keinen Neustart überstehen.
        self._bestand_version = 0
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        # WAL: Leser (GUI-Status) blockieren den Schreiber (Worker) nicht
        # und umgekehrt – wichtig bei großen Erstabgleichen.
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    rel_path TEXT NOT NULL,
                    op TEXT NOT NULL,
                    queued_at REAL NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_queue_id ON queue(id)"
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS stats (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
                """
            )
            # Übertragungsliste (K1): Welche Pfade hat DIESE Installation
            # ans Ziel übertragen? Nur für diese Pfade darf die
            # Löscherkennung je einen Löschauftrag einreihen – Dateien
            # am Ziel, die z. B. von einem anderen Rechner stammen,
            # bleiben grundsätzlich unangetastet.
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS transferred (
                    rel_path TEXT PRIMARY KEY,
                    first_ts REAL NOT NULL,
                    last_ts REAL NOT NULL
                )
                """
            )
            # 0.2.2 (Befund 3a): Zeitleisten-Datenbestand. Crosswalk legt
            # jede Datei im Sicherungsordner, jeden älteren Stand und
            # jeden Papierkorb-Eintrag selbst an und entfernt sie selbst –
            # also wird genau das hier im selben Moment mitgeführt. Die
            # Zeitleiste rechnet nur noch auf diesen Tabellen, statt bei
            # jedem Öffnen das Netzlaufwerk zu durchsuchen.
            # ``backup_files``: welche Dateien liegen aktuell im
            # Sicherungsordner (ohne .crosswalk/). NICHT identisch mit
            # ``transferred``: transferred ist der Besitzvermerk DIESER
            # Installation (Löschhoheit), backup_files der bekannte
            # Bestand (auch übernommene/nachgetragene Dateien).
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS backup_files (
                    rel_path TEXT PRIMARY KEY,
                    groesse INTEGER NOT NULL DEFAULT 0,
                    mtime REAL NOT NULL DEFAULT 0
                )
                """
            )
            # ``staende``: ältere Stände und Papierkorb-Einträge.
            # ``zieldatei`` ist der Dateiname im Sicherungsordner,
            # relativ zur Zielwurzel (eindeutig, enthält den Stempel).
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS staende (
                    zieldatei TEXT PRIMARY KEY,
                    rel_path TEXT NOT NULL,
                    art TEXT NOT NULL,
                    stempel TEXT NOT NULL,
                    groesse INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_staende_rel "
                "ON staende(rel_path)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_staende_art "
                "ON staende(art)"
            )
        # 2.1.3 (Befund 1b): Größe und Änderungszeit der Quelle zum
        # Zeitpunkt der Übertragung – der regelmäßige Abgleich
        # vergleicht damit lokal, ohne Zugriff auf das Netzlaufwerk.
        # Nachrüstung bestehender Datenbanken (Alt-Einträge haben
        # NULL und werden bis zum nächsten Tiefenabgleich „wie heute"
        # geprüft).
        with self._lock:
            spalten = {
                row[1]
                for row in self._conn.execute(
                    "PRAGMA table_info(transferred)"
                ).fetchall()
            }
        with self._lock, self._conn:
            if "src_size" not in spalten:
                self._conn.execute(
                    "ALTER TABLE transferred ADD COLUMN src_size INTEGER"
                )
            if "src_mtime" not in spalten:
                self._conn.execute(
                    "ALTER TABLE transferred ADD COLUMN src_mtime REAL"
                )
        # 0.2.9 (Befund F1): Fehlerstatus der Queue-Aufträge –
        # Wartezeitstaffel, Parkstatus und die Quelldaten des letzten
        # Versuchs (damit der Abgleich echte Änderungen erkennt).
        # Nachrüstung bestehender Datenbanken ohne Datenverlust.
        with self._lock:
            queue_spalten = {
                row[1]
                for row in self._conn.execute(
                    "PRAGMA table_info(queue)"
                ).fetchall()
            }
        with self._lock, self._conn:
            if "naechster_versuch" not in queue_spalten:
                self._conn.execute(
                    "ALTER TABLE queue ADD COLUMN naechster_versuch REAL"
                )
            if "geparkt" not in queue_spalten:
                self._conn.execute(
                    "ALTER TABLE queue ADD COLUMN geparkt"
                    " INTEGER NOT NULL DEFAULT 0"
                )
            if "letzter_fehler" not in queue_spalten:
                self._conn.execute(
                    "ALTER TABLE queue ADD COLUMN letzter_fehler TEXT"
                )
            if "letzter_versuch" not in queue_spalten:
                self._conn.execute(
                    "ALTER TABLE queue ADD COLUMN letzter_versuch REAL"
                )
            if "src_size" not in queue_spalten:
                self._conn.execute(
                    "ALTER TABLE queue ADD COLUMN src_size INTEGER"
                )
            if "src_mtime" not in queue_spalten:
                self._conn.execute(
                    "ALTER TABLE queue ADD COLUMN src_mtime REAL"
                )

    # ------------------------------------------------- Übertragungsliste
    def mark_transferred(
        self,
        rel_path: str,
        src_size: int | None = None,
        src_mtime: float | None = None,
    ) -> None:
        """Erfolgreiche Übertragung vermerken (erster + letzter Zeitpunkt).

        ``src_size``/``src_mtime``: Größe und Änderungszeit der Quelle
        zum Zeitpunkt der Übertragung (2.1.3). Werden sie weggelassen,
        bleiben vorhandene Werte erhalten – ein bloßer
        Besitzvermerk löscht die Vergleichsdaten nicht.

        0.2.2 (Befund 3a): Jede von dieser Installation übertragene
        Datei liegt danach im Sicherungsordner – der Zeitleisten-
        Bestand (``backup_files``) wird daher im selben Moment
        mitgeführt (gleiche Transaktion)."""
        now = time.time()
        with self._lock, self._conn:
            if src_size is None:
                self._conn.execute(
                    "INSERT INTO transferred (rel_path, first_ts, last_ts) "
                    "VALUES (?, ?, ?) "
                    "ON CONFLICT(rel_path) DO UPDATE SET "
                    "last_ts = excluded.last_ts",
                    (rel_path, now, now),
                )
                self._conn.execute(
                    "INSERT INTO backup_files (rel_path, groesse, mtime) "
                    "VALUES (?, 0, 0) "
                    "ON CONFLICT(rel_path) DO NOTHING",
                    (rel_path,),
                )
            else:
                self._conn.execute(
                    "INSERT INTO transferred "
                    "(rel_path, first_ts, last_ts, src_size, src_mtime) "
                    "VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(rel_path) DO UPDATE SET "
                    "last_ts = excluded.last_ts, "
                    "src_size = excluded.src_size, "
                    "src_mtime = excluded.src_mtime",
                    (rel_path, now, now, src_size, src_mtime),
                )
                self._conn.execute(
                    "INSERT INTO backup_files (rel_path, groesse, mtime) "
                    "VALUES (?, ?, ?) "
                    "ON CONFLICT(rel_path) DO UPDATE SET "
                    "groesse = excluded.groesse, mtime = excluded.mtime",
                    (rel_path, int(src_size), float(src_mtime)),
                )
            self._bestand_geaendert()

    def mark_transferred_many(self, eintraege: list) -> None:
        """Viele Vermerke in EINER Transaktion (Migration/Übernahme).

        Einträge sind entweder Pfad-Strings (ohne Vergleichsdaten)
        oder ``(rel_path, src_size, src_mtime)``-Tupel (2.1.3).
        0.2.2 (Befund 3a): führt den Zeitleisten-Bestand gleich mit."""
        if not eintraege:
            return
        now = time.time()
        tupel = [
            (e, None, None) if isinstance(e, str) else e for e in eintraege
        ]
        with self._lock, self._conn:
            self._conn.executemany(
                "INSERT INTO transferred "
                "(rel_path, first_ts, last_ts, src_size, src_mtime) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(rel_path) DO UPDATE SET "
                "last_ts = excluded.last_ts, "
                "src_size = COALESCE(excluded.src_size, "
                "transferred.src_size), "
                "src_mtime = COALESCE(excluded.src_mtime, "
                "transferred.src_mtime)",
                [(rel, now, now, size, mtime) for rel, size, mtime in tupel],
            )
            self._conn.executemany(
                "INSERT INTO backup_files (rel_path, groesse, mtime) "
                "VALUES (?, COALESCE(?, 0), COALESCE(?, 0)) "
                "ON CONFLICT(rel_path) DO UPDATE SET "
                "groesse = COALESCE(excluded.groesse, "
                "backup_files.groesse), "
                "mtime = COALESCE(excluded.mtime, backup_files.mtime)",
                [(rel, size, mtime) for rel, size, mtime in tupel],
            )
            self._bestand_geaendert()

    def transferred_map(self) -> dict:
        """{rel_path: (src_size, src_mtime)} der ganzen Übertragungsliste –
        EIN Zugriff für den lokalen Abgleich (2.1.3, Befund 1b)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT rel_path, src_size, src_mtime FROM transferred"
            ).fetchall()
        return {rel: (size, mtime) for rel, size, mtime in rows}

    def unmark_transferred(self, rel_path: str) -> None:
        """Datei liegt im Papierkorb → kein laufender Besitzanspruch mehr.

        0.2.2 (Befund 3a): Im selben Moment aus dem Zeitleisten-
        Bestand austragen – sie liegt ja nicht mehr im Sicherungs-
        ordner, sondern im Papierkorb (als eigener Eintrag vermerkt)."""
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM transferred WHERE rel_path = ?", (rel_path,)
            )
            self._conn.execute(
                "DELETE FROM backup_files WHERE rel_path = ?", (rel_path,)
            )
            self._bestand_geaendert()

    def was_transferred(self, rel_path: str) -> bool:
        """Hat diese Installation den Pfad jemals übertragen?"""
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM transferred WHERE rel_path = ? LIMIT 1",
                (rel_path,),
            ).fetchone()
        return row is not None

    def transferred_count(self) -> int:
        with self._lock:
            (n,) = self._conn.execute(
                "SELECT COUNT(*) FROM transferred"
            ).fetchone()
        return int(n)

    def transferred_keys(self) -> list[str]:
        """Alle Pfade der Übertragungsliste (0.2.2: Schutz des
        Zeitleisten-Bestands gegen Rennen beim Neuaufbau)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT rel_path FROM transferred"
            ).fetchall()
        return [r["rel_path"] for r in rows]

    # --------------------------------------- Sicherungsbestand (Befund 3a)
    def bestand_version(self) -> int:
        """Laufende Nummer des Zeitleisten-Bestands (0.3.5, F4).

        Steigt bei JEDER Änderung an ``backup_files`` oder ``staende`` –
        in den Schreibmethoden dieses Abschnitts und in den
        Übertragungsvermerken (``mark_transferred``,
        ``mark_transferred_many``, ``unmark_transferred``), die den
        Bestand im selben Moment mitführen. Reine Lesezugriffe ändern
        die Nummer nicht. Die Engine baut den aufbereiteten Bestand
        des Wiederherstellungs-Baums nur neu auf, wenn sich diese
        Nummer (oder die Baustein-Auswahl) geändert hat."""
        with self._lock:
            return self._bestand_version

    def _bestand_geaendert(self) -> None:
        """Bestandszähler weiterzählen (0.3.5, F4).

        Ausschließlich am Ende einer Schreibtransaktion auf
        ``backup_files``/``staende`` aufrufen – der Aufrufer hält
        ``self._lock`` bereits."""
        self._bestand_version += 1

    def backup_file_set(
        self, rel_path: str, groesse: int = 0, mtime: float = 0.0
    ) -> None:
        """Datei liegt im Sicherungsordner (nach Übertragung/Übernahme)."""
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO backup_files (rel_path, groesse, mtime) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT(rel_path) DO UPDATE SET "
                "groesse = excluded.groesse, mtime = excluded.mtime",
                (rel_path, int(groesse), float(mtime)),
            )
            self._bestand_geaendert()

    def backup_files_set_many(self, eintraege: list[tuple]) -> None:
        """Viele Bestandsvermerke in EINER Transaktion (Aufbau/Abgleich).

        Einträge: ``(rel_path, groesse, mtime)`` oder nur Pfad-Strings."""
        if not eintraege:
            return
        tupel = [
            (e, 0, 0.0) if isinstance(e, str) else e for e in eintraege
        ]
        with self._lock, self._conn:
            self._conn.executemany(
                "INSERT INTO backup_files (rel_path, groesse, mtime) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT(rel_path) DO UPDATE SET "
                "groesse = excluded.groesse, mtime = excluded.mtime",
                [(rel, int(g), float(m)) for rel, g, m in tupel],
            )
            self._bestand_geaendert()

    def backup_file_remove(self, rel_path: str) -> None:
        """Datei liegt nicht mehr im Sicherungsordner (Papierkorb …)."""
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM backup_files WHERE rel_path = ?", (rel_path,)
            )
            self._bestand_geaendert()

    def backup_files_all(self) -> list[str]:
        """Alle bekannten Dateien des Sicherungsordners (sortiert)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT rel_path FROM backup_files ORDER BY rel_path"
            ).fetchall()
        return [r["rel_path"] for r in rows]

    def backup_files_map(self) -> dict:
        """``{rel_path: (groesse, mtime)}`` des Sicherungsbestands –
        EIN Zugriff für den Wiederherstellungs-Baum (0.2.5): Der
        „aktuelle Stand" bekommt so Größe und Änderungszeit, ohne den
        Sicherungsordner zu berühren."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT rel_path, groesse, mtime FROM backup_files"
            ).fetchall()
        return {r["rel_path"]: (r["groesse"], r["mtime"]) for r in rows}

    def backup_files_ersetzen(self, eintraege: list[tuple]) -> None:
        """Komplettabgleich (Pflegelauf): Bestand exakt so wie übergeben.

        Einträge: ``(rel_path, groesse, mtime)``. Was auf der Platte
        fehlt, fliegt raus; was neu ist, wird nachgetragen – in EINER
        Transaktion, damit Leser nie einen halben Bestand sehen."""
        tupel = [(rel, int(g), float(m)) for rel, g, m in eintraege]
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM backup_files")
            self._conn.executemany(
                "INSERT INTO backup_files (rel_path, groesse, mtime) "
                "VALUES (?, ?, ?)",
                tupel,
            )
            self._bestand_geaendert()

    # ---------------------------------- Stände und Papierkorb (Befund 3a)
    def stand_eintragen(
        self,
        zieldatei: str,
        rel_path: str,
        art: str,
        stempel: str,
        groesse: int = 0,
    ) -> None:
        """Älterer Stand („version") oder Papierkorb-Eintrag („trash")
        wurde angelegt – im selben Moment hier vermerkt."""
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO staende "
                "(zieldatei, rel_path, art, stempel, groesse) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(zieldatei) DO UPDATE SET "
                "rel_path = excluded.rel_path, art = excluded.art, "
                "stempel = excluded.stempel, groesse = excluded.groesse",
                (zieldatei, rel_path, art, stempel, int(groesse)),
            )
            self._bestand_geaendert()

    def stand_austragen(self, zieldatei: str) -> None:
        """Eine Stands-Datei wurde entfernt (Ausdünnen, Frist abgelaufen)."""
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM staende WHERE zieldatei = ?", (zieldatei,)
            )
            self._bestand_geaendert()

    def staende_austragen_many(self, zieldateien: list[str]) -> None:
        if not zieldateien:
            return
        with self._lock, self._conn:
            self._conn.executemany(
                "DELETE FROM staende WHERE zieldatei = ?",
                [(z,) for z in zieldateien],
            )
            self._bestand_geaendert()

    def staende_alle(self) -> list[dict]:
        """Alle Stände/Einträge: [{zieldatei, rel_path, art, stempel,
        groesse}] – die Datenbasis der Zeitleiste."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT zieldatei, rel_path, art, stempel, groesse "
                "FROM staende ORDER BY stempel DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def staende_rels(self) -> list[str]:
        """Dateien, zu denen es einen älteren Stand oder einen
        Papierkorb-Eintrag gibt (für ``timeline_files``)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT rel_path FROM staende ORDER BY rel_path"
            ).fetchall()
        return [r["rel_path"] for r in rows]

    def staende_ersetzen(self, eintraege: list[tuple]) -> None:
        """Komplettabgleich (Pflegelauf): Stände exakt so wie übergeben.

        Einträge: ``(zieldatei, rel_path, art, stempel, groesse)``."""
        tupel = [
            (z, rel, art, st, int(g)) for z, rel, art, st, g in eintraege
        ]
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM staende")
            self._conn.executemany(
                "INSERT INTO staende "
                "(zieldatei, rel_path, art, stempel, groesse) "
                "VALUES (?, ?, ?, ?, ?)",
                tupel,
            )
            self._bestand_geaendert()

    # -------------------------------------------------------------- Queue
    _FEHLER_SPALTEN = (
        "attempts, naechster_versuch, geparkt, letzter_fehler,"
        " letzter_versuch, src_size, src_mtime"
    )

    def _fehler_zeile(self, rel_path: str) -> sqlite3.Row | None:
        """Fehlerstatus einer bestehenden Zeile (None, wenn keiner)."""
        return self._conn.execute(
            f"SELECT {self._FEHLER_SPALTEN} FROM queue WHERE rel_path = ?"
            " AND (attempts > 0 OR geparkt != 0"
            " OR naechster_versuch IS NOT NULL)",
            (rel_path,),
        ).fetchone()

    def _einfuegen(self, rel_path: str, op: str, queued_at: float,
                   fehler: sqlite3.Row | None) -> None:
        if fehler is None:
            self._conn.execute(
                "INSERT INTO queue (rel_path, op, queued_at) VALUES (?, ?, ?)",
                (rel_path, op, queued_at),
            )
        else:
            self._conn.execute(
                "INSERT INTO queue (rel_path, op, queued_at,"
                f" {self._FEHLER_SPALTEN})"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    rel_path, op, queued_at,
                    fehler["attempts"], fehler["naechster_versuch"],
                    fehler["geparkt"], fehler["letzter_fehler"],
                    fehler["letzter_versuch"], fehler["src_size"],
                    fehler["src_mtime"],
                ),
            )

    def enqueue(self, rel_path: str, op: str, reset_fehler: bool = False) -> None:
        """Fügt eine Operation hinzu; doppelte Einträge werden zusammengeführt.

        Steht für denselben Pfad schon ein upsert an und es kommt ein delete,
        wird das upsert ersetzt. Umgekehrt (delete vor upsert) genauso –
        es zählt immer nur der letzte Zustand.

        0.2.9: Der Fehlerstatus (Versuchszähler, Wartezeit, Parken) bleibt
        beim Ersetzen erhalten – sonst würde der regelmäßige Abgleich die
        Wartezeitstaffel immer wieder auf null stellen. Nur ein echtes
        Änderungsereignis oder „Erneut versuchen" setzt zurück
        (``reset_fehler=True``).
        """
        with self._lock, self._conn:
            fehler = None if reset_fehler else self._fehler_zeile(rel_path)
            self._conn.execute("DELETE FROM queue WHERE rel_path = ?", (rel_path,))
            self._einfuegen(rel_path, op, time.time(), fehler)

    def enqueue_many(self, items: list[tuple[str, str]],
                     reset_fehler: bool = False) -> None:
        """Viele Einträge in EINER Transaktion – für den Vollabgleich.

        Einzelnes enqueue() würde bei einem ganzen Home-Ordner Zehntausende
        Commits auslösen und den Erstabgleich minutenlang ausbremsen.

        0.2.9: Fehlerstatus bleibt wie bei enqueue() erhalten, außer
        ``reset_fehler=True`` (echte Änderungsereignisse).
        """
        if not items:
            return
        now = time.time()
        with self._lock, self._conn:
            fehler_map = {}
            if not reset_fehler:
                for rel, _ in items:
                    zeile = self._fehler_zeile(rel)
                    if zeile is not None:
                        fehler_map[rel] = zeile
            self._conn.executemany(
                "DELETE FROM queue WHERE rel_path = ?",
                [(rel,) for rel, _ in items],
            )
            for rel, op in items:
                self._einfuegen(rel, op, now, fehler_map.get(rel))

    def peek_batch(self, limit: int = 50) -> list[QueueItem]:
        """Älteste FÄLLIGE Einträge zuerst (FIFO = faire Nachhol-Priorität).

        0.2.9: Es werden nur fällige Aufträge geliefert – geparkte
        Problemdateien und Aufträge in der Wartezeit
        (``naechster_versuch`` in der Zukunft) nicht. Ein dauerhaft
        scheiternder Auftrag blockiert dadurch die dahinter liegenden
        nicht mehr (Befund F1).
        """
        jetzt = time.time()
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM queue WHERE geparkt = 0"
                " AND (naechster_versuch IS NULL OR naechster_versuch <= ?)"
                " ORDER BY id LIMIT ?",
                (jetzt, limit),
            ).fetchall()
        return [self._item_aus_zeile(r) for r in rows]

    @staticmethod
    def _item_aus_zeile(r: sqlite3.Row) -> QueueItem:
        return QueueItem(
            id=r["id"],
            rel_path=r["rel_path"],
            op=r["op"],
            queued_at=r["queued_at"],
            attempts=r["attempts"],
            naechster_versuch=r["naechster_versuch"],
            geparkt=r["geparkt"],
            letzter_fehler=r["letzter_fehler"],
            letzter_versuch=r["letzter_versuch"],
            src_size=r["src_size"],
            src_mtime=r["src_mtime"],
        )

    def ack(self, item_id: int) -> None:
        """Eintrag erfolgreich verarbeitet → entfernen."""
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM queue WHERE id = ?", (item_id,))

    def fail_datei(
        self,
        item_id: int,
        fehler: str,
        pause_sekunden: float | None,
        src_size: int | None = None,
        src_mtime: float | None = None,
    ) -> int:
        """Dateifehler vermerken: Zähler +1, Grund und Wartezeit setzen (0.2.9).

        ``pause_sekunden`` ist die Wartezeit bis zum nächsten Versuch
        (Staffel); ``None`` beim letzten Versuch – danach parkt die
        Engine den Auftrag über parken(). Gibt den neuen
        Versuchszähler zurück.
        """
        jetzt = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE queue SET attempts = attempts + 1,"
                " letzter_fehler = ?, letzter_versuch = ?,"
                " naechster_versuch = ?, src_size = ?, src_mtime = ?"
                " WHERE id = ?",
                (
                    fehler, jetzt,
                    None if pause_sekunden is None else jetzt + pause_sekunden,
                    src_size, src_mtime, item_id,
                ),
            )
            row = self._conn.execute(
                "SELECT attempts FROM queue WHERE id = ?", (item_id,)
            ).fetchone()
        return int(row["attempts"]) if row else 0

    def parken(self, item_id: int, fehler: str) -> None:
        """Auftrag nach dem letzten Fehlversuch als Problemdatei parken (0.2.9).

        Geparkte Aufträge werden nicht mehr automatisch versucht; sie
        kommen nur über „Erneut versuchen", eine Änderung der Datei
        oder den täglichen Pflegelauf wieder an die Reihe.
        """
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE queue SET geparkt = 1, naechster_versuch = NULL,"
                " letzter_fehler = ? WHERE id = ?",
                (fehler, item_id),
            )

    def parken_versuch(self, item_id: int, fehler: str) -> None:
        """Pflegelauf-Versuch an einer Problemdatei vermerken (0.2.9).

        Aktualisiert nur Grund und Zeitpunkt – der Parkstatus bleibt,
        und es beginnt KEINE neue Wartezeitstaffel.
        """
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE queue SET letzter_fehler = ?, letzter_versuch = ?"
                " WHERE id = ?",
                (fehler, time.time(), item_id),
            )

    def retry(self, rel_path: str) -> None:
        """„Erneut versuchen" für eine Datei: Zähler 0, sofort fällig (0.2.9)."""
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE queue SET attempts = 0, geparkt = 0,"
                " naechster_versuch = NULL, letzter_fehler = NULL"
                " WHERE rel_path = ?",
                (rel_path,),
            )

    def retry_alle(self) -> int:
        """„Erneut versuchen" für ALLE geparkten Problemdateien (0.2.9)."""
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE queue SET attempts = 0, geparkt = 0,"
                " naechster_versuch = NULL, letzter_fehler = NULL"
                " WHERE geparkt = 1"
            )
            return int(cur.rowcount)

    def problemdateien(self) -> list[dict]:
        """Alle geparkten Problemdateien für die Hinweis-Anzeige (0.2.9)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT rel_path, op, attempts, letzter_fehler,"
                " letzter_versuch FROM queue WHERE geparkt = 1"
                " ORDER BY rel_path"
            ).fetchall()
        return [dict(r) for r in rows]

    def geparkte_items(self) -> list[QueueItem]:
        """Geparkte Aufträge für den täglichen Pflegelauf (0.2.9)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM queue WHERE geparkt = 1 ORDER BY id"
            ).fetchall()
        return [self._item_aus_zeile(r) for r in rows]

    def fehler_status(self, rel_path: str) -> dict | None:
        """Fehlerstatus eines wartenden Auftrags, sonst None (0.2.9).

        Der Abgleich vergleicht ``src_size``/``src_mtime`` mit der
        aktuellen Quelle: Nur bei echter Änderung wird der Auftrag
        zurückgesetzt und sofort erneut versucht – unveränderte
        Problemdateien behalten ihre Wartezeit bzw. ihr Parken.
        """
        with self._lock:
            row = self._fehler_zeile(rel_path)
        return dict(row) if row else None

    def fehlversuche_zuruecknehmen(self, item_ids: list[int]) -> None:
        """Sicherheitsnetz (0.2.9): Fehlversuche einer Serie zurücknehmen.

        Wird aufgerufen, wenn 10 verschiedene Dateien hintereinander
        ohne Erfolg scheitern – dann ist das Ziel global gestört, und
        die angerechneten Fehlversuche der Serie waren ungerecht. Je
        übergebenem Auftreten sinkt der Zähler um 1 (mindestens 0);
        die Wartezeit entfällt, sodass die Aufträge nach Erholung des
        Ziels sofort wieder fällig sind. Ein in dieser Serie erfolgtes
        Parken wird ebenfalls aufgehoben – es beruhte auf angerechneten
        Fehlversuchen, die bei gestörtem Ziel ungerecht waren.
        """
        if not item_ids:
            return
        with self._lock, self._conn:
            self._conn.executemany(
                "UPDATE queue SET attempts = MAX(0, attempts - 1),"
                " naechster_versuch = NULL, geparkt = 0 WHERE id = ?",
                [(i,) for i in item_ids],
            )

    def requeue(self, item_id: int) -> None:
        """Eintrag ans ENDE der Queue stellen.

        Für Dateien, die gerade noch geschrieben werden: Sie sollen
        später erneut versucht werden, ohne die dahinter wartenden
        Einträge zu blockieren (FIFO-Stau vermeiden).

        0.2.9: Ein vorhandener Fehlerstatus bleibt dabei erhalten –
        „wird noch geschrieben" ist weiterhin weder ein Fehlversuch
        noch ein Grund, die Wartezeitstaffel zu verwerfen.
        """
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT * FROM queue WHERE id = ?", (item_id,)
            ).fetchone()
            if row is None:
                return
            self._conn.execute("DELETE FROM queue WHERE id = ?", (item_id,))
            self._einfuegen(row["rel_path"], row["op"], time.time(), row)

    def delete_where_op(self, op: str) -> int:
        """Alle Einträge eines Typs entfernen, z. B. Löschaufträge verwerfen."""
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM queue WHERE op = ?", (op,))
            return int(cur.rowcount)

    def pending_count(self) -> int:
        with self._lock:
            (n,) = self._conn.execute("SELECT COUNT(*) FROM queue").fetchone()
        return int(n)

    def pending_count_aktiv(self) -> int:
        """Wartende Aufträge ohne geparkte Problemdateien (0.2.9).

        Geparkte Dateien zählen nicht als „ausstehend" – sie werden im
        Hinweis geführt. Aufträge in der Wartezeit (noch nicht geparkt)
        zählen wie andere wartende Aufträge mit.
        """
        with self._lock:
            (n,) = self._conn.execute(
                "SELECT COUNT(*) FROM queue WHERE geparkt = 0"
            ).fetchone()
        return int(n)

    def faellig_count(self) -> int:
        """Aufträge, die JETZT bearbeitet werden können (0.3.6).

        Gleiches Prädikat wie peek_batch(): nicht geparkt und keine
        laufende Wartezeit (``naechster_versuch`` in der Zukunft).
        Grundlage für den Wächter – zurückgestellte Aufträge in der
        Wartezeit sind kein Anzeichen eines Hängers. Alle Anzeigen
        rechnen unverändert mit pending_count_aktiv().
        """
        jetzt = time.time()
        with self._lock:
            (n,) = self._conn.execute(
                "SELECT COUNT(*) FROM queue WHERE geparkt = 0"
                " AND (naechster_versuch IS NULL OR naechster_versuch <= ?)",
                (jetzt,),
            ).fetchone()
        return int(n)

    def has_pending(self, rel_path: str) -> bool:
        """Liegt für diesen Pfad bereits ein Auftrag in der Queue?"""
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM queue WHERE rel_path = ? LIMIT 1", (rel_path,)
            ).fetchone()
        return row is not None

    def clear(self) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM queue")

    # -------------------------------------------------------------- Stats
    def stat_set(self, key: str, value: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO stats (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def stat_get(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM stats WHERE key = ?", (key,)
            ).fetchone()
        return row["value"] if row else default

    def stat_inc(self, key: str, amount: int = 1) -> int:
        current = int(self.stat_get(key, "0") or 0) + amount
        self.stat_set(key, str(current))
        return current

    def close(self) -> None:
        with self._lock:
            self._conn.close()
