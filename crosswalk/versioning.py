# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Versionierung und Papierkorb am Ziel.

Layout am Ziel (alles unter ``<Ziel>/.crosswalk/``)::

    .crosswalk/
      versionen/<relativer/pfad>/datei.txt.v20261118-101500
      versionen/<relativer/pfad>/datei.txt.v20261118-093000
      papierkorb/<relativer/pfad>/datei.txt.d20261118-101500

Der Zeitstempel im Dateinamen macht die Zeitleiste auch ohne Datenbank
lesbar – man kann zur Not alles per Dateimanager wiederfinden.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .blockcopy import copy_in_blocks
from .config import META_DIR_NAME, TRASH_DIR_NAME, VERSIONS_DIR_NAME
from .i18n import _

log = logging.getLogger("crosswalk")

VERSION_SUFFIX = ".v"   # gefolgt von YYYYMMDD-HHMMSS
TRASH_SUFFIX = ".d"     # gefolgt von YYYYMMDD-HHMMSS


@dataclass
class VersionInfo:
    """Eine aufbewahrte Version oder ein Papierkorb-Eintrag."""

    rel_path: str        # relativer Originalpfad
    file: Path           # tatsächliche Datei am Ziel
    timestamp: datetime  # wann gesichert/gelöscht
    size: int
    kind: str            # "version" | "trash"
    kollision: int = 0   # Kollisionsnummer des Stempels (0.2.3, Abschnitt 2)


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


_STEMPEL_TEXT_RE = re.compile(r"^(\d{8}-\d{6})(?:-(\d+))?$")


def parse_stempel(raw: str) -> tuple[datetime, int] | None:
    """Zerlegt einen Stempel-Text ``JJJJMMTT-hhmmss`` oder
    ``JJJJMMTT-hhmmss-N`` in (Zeitpunkt, Kollisionsnummer) – die
    gemeinsame Zerlegefunktion für alle Stellen (0.2.3, Abschnitt 2a).

    Entstehen zwei Stände derselben Datei in derselben Sekunde, hängt
    ``_unique_dest`` eine Kollisionsnummer an (``…-1``, ``…-2`` …).
    Ohne Nummer gilt 0. Bei gleichem Zeitpunkt ist die höhere Nummer
    der jüngere Stand (Abschnitt 2b)."""
    treffer = _STEMPEL_TEXT_RE.fullmatch(raw)
    if not treffer:
        return None
    try:
        zeitpunkt = datetime.strptime(treffer.group(1), "%Y%m%d-%H%M%S")
    except ValueError:
        return None  # Kalenderdatum ungültig (z. B. 20261340-…)
    return zeitpunkt, int(treffer.group(2) or 0)


def stempel_schluessel(raw: str) -> tuple[datetime, int]:
    """Vergleichsschlüssel (Zeitpunkt, Kollisionsnummer) für
    Stempel-Texte – die EINZIGE Stelle, die die Reihenfolge von
    Ständen definiert (0.2.3, Abschnitt 2b): zeitlich aufsteigend,
    bei gleichem Zeitpunkt die höhere Kollisionsnummer zuletzt.
    Unleserliche Stempel gelten als ältestmöglich."""
    return parse_stempel(raw) or (datetime.min, -1)


def datei_nachweislich_weg(pfad: Path) -> bool | None:
    """Direkte Abfrage am Dateisystem (0.2.4, Abschnitte A2/A3/B1):
    Fehlt ``pfad`` nachweislich?

    Grundsatz: Gelöscht wird nur, was nachweislich fehlt – „konnte
    nicht gelesen werden" ist kein Nachweis. Darum drei Antworten:

    - ``True``: nachweislich nicht vorhanden („existiert nicht").
    - ``False``: vorhanden – ein Symlink zählt als vorhanden, auch
      wenn sein Ziel fehlt (``os.lstat`` folgt ihm nicht, B1).
    - ``None``: nicht prüfbar (jeder andere Fehler, z. B. EIO auf
      einem aussetzenden Netzlaufwerk) – der Aufrufer muss die Datei
      dann behandeln, als sei sie noch da.
    """
    try:
        os.lstat(pfad)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return None
    return False


def _parse_stamp(name: str, suffix: str) -> tuple[str, datetime, int] | None:
    """Zerlegt ``datei.txt.v20261118-101500[-N]`` in (Basisname,
    Zeitstempel, Kollisionsnummer)."""
    idx = name.rfind(suffix)
    if idx < 0:
        return None
    base = name[:idx]
    zerlegt = parse_stempel(name[idx + len(suffix):])
    if zerlegt is None:
        return None
    zeitpunkt, kollision = zerlegt
    return base, zeitpunkt, kollision


class VersionStore:
    """Verwaltet Versionen und Papierkorb eines Zielordners."""

    def __init__(self, target_root: Path):
        self.target_root = Path(target_root)
        self.meta_root = self.target_root / META_DIR_NAME
        # Migration: hieß die App noch „SynoSync“, lagen die Daten unter
        # .synosync – einmalig umbenennen, damit nichts verloren geht.
        legacy = self.target_root / ".synosync"
        if legacy.is_dir() and not self.meta_root.exists():
            try:
                legacy.rename(self.meta_root)
            except OSError:
                self.meta_root = legacy  # kein Schreibzugriff? Dann dort weiter.
        self.versions_root = self.meta_root / VERSIONS_DIR_NAME
        self.trash_root = self.meta_root / TRASH_DIR_NAME

    # ------------------------------------------------------------ Versionen
    def _unique_dest(self, folder: Path, name: str) -> Path:
        """Zeitstempel-Name; bei Kollision (gleiche Sekunde) wird ergänzt."""
        dest = folder / name
        counter = 1
        while dest.exists():
            dest = folder / f"{name}-{counter}"
            counter += 1
        return dest

    def store_version(
        self,
        rel_path: str,
        current_target_file: Path,
        stamp: str | None = None,
        *,
        on_flush=None,
        should_abort=None,
        is_paused=None,
        flush_bytes: int | None = None,
    ) -> Path | None:
        """Sichert die bisherige Ziel-Datei als Version, bevor sie überschrieben wird.

        ``stamp`` erzwingt einen gemeinsamen Zeitstempel – nötig für
        Gruppen (Abschnitt 4.3): logins.json und key4.db müssen mit
        identischem Stempel versioniert werden, sonst ist das Paar
        bei der Wiederherstellung wertlos.

        0.2.8 (Arbeitsauftrag 1i): Die NAS→NAS-Kopie des Altstands
        läuft über die zentrale Kopierfunktion (blockweise, Puffer
        wird spätestens alle ``flush_bytes`` geleert, Stopp/Pause
        zwischen den Blöcken) – siehe ``blockcopy``. Geschrieben wird
        zunächst in eine Temp-Datei im Versionsordner und erst dann
        atomar umbenannt: Ein Abbruch hinterlässt damit niemals eine
        halb geschriebene Datei, die der Zeitleisten-Durchlauf als
        vollständigen Stand einlesen würde (``_parse_stamp`` ignoriert
        Temp-Namen ohne Stempel-Suffix ohnehin). Die Rückmeldung
        (``on_flush``) zählt gelandete Bytes – die Altstand-Kopie
        fließt in die MB/s-Anzeige, nicht in den Abgleichs-Fortschritt
        (der zählt nur Quelldateien des Laufs).
        """
        current_target_file = Path(current_target_file)
        if not current_target_file.is_file():
            return None
        folder = self.versions_root / Path(rel_path).parent
        folder.mkdir(parents=True, exist_ok=True)
        dest = self._unique_dest(
            folder,
            f"{current_target_file.name}{VERSION_SUFFIX}{stamp or _stamp()}",
        )
        fd, tmp_name = tempfile.mkstemp(
            prefix=".crosswalk-tmp-", dir=str(folder)
        )
        try:
            kopier_kwargs: dict = {
                "on_flush": on_flush,
                "should_abort": should_abort,
                "is_paused": is_paused,
            }
            if flush_bytes is not None:
                kopier_kwargs["flush_bytes"] = flush_bytes
            copy_in_blocks(current_target_file, fd, Path(tmp_name),
                           **kopier_kwargs)
            os.close(fd)
            fd = -1
            os.replace(tmp_name, dest)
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
        return dest

    # ------------------------------------------------------------ Papierkorb
    def move_to_trash(self, rel_path: str, target_file: Path) -> Path | None:
        """Verschiebt eine am Ziel gelöschte Datei in den Papierkorb."""
        target_file = Path(target_file)
        if not target_file.is_file():
            return None
        folder = self.trash_root / Path(rel_path).parent
        folder.mkdir(parents=True, exist_ok=True)
        dest = self._unique_dest(
            folder, f"{target_file.name}{TRASH_SUFFIX}{_stamp()}"
        )
        shutil.move(str(target_file), dest)
        return dest

    def purge_trash(self, days: int) -> list[Path]:
        """Löscht Papierkorb-Einträge, deren Löschdatum älter als ``days`` ist.

        Maßgeblich ist ausschließlich der Zeitstempel im Dateinamen
        (``….dJJJJMMTT-hhmmss``) – also der Moment, in dem die Datei in
        den Papierkorb wanderte. Die mtime der Datei darf nicht
        herangezogen werden: ``shutil.move`` (= ``os.rename``) erhält
        sie, sodass eine vor 400 Tagen zuletzt geänderte, aber heute
        gelöschte Datei sonst beim nächsten Aufräumen sofort endgültig
        entfernt würde. Einträge ohne lesbaren Stempel bleiben liegen
        und werden nur protokolliert.

        Liefert die entfernten Dateien (0.2.2, Befund 3a).
        """
        if days <= 0 or not self.trash_root.is_dir():
            return []
        cutoff = datetime.now() - timedelta(days=days)
        removed: list[Path] = []
        for file in self.trash_root.rglob("*"):
            if not file.is_file():
                continue
            parsed = _parse_stamp(file.name, TRASH_SUFFIX)
            if parsed is None:
                log.warning(
                    _("Papierkorb-Eintrag ohne Datumsstempel wird nicht "
                    "gelöscht: %s"), file,
                )
                continue
            _basisname, deleted_at, _kollision = parsed
            if deleted_at < cutoff:
                try:
                    file.unlink()
                    removed.append(file)
                except OSError:
                    pass
        self._cleanup_empty_dirs(self.trash_root)
        return removed

    def purge_orphan_versions(self, days: int) -> list[Path]:
        """Entfernt Versionen, deren Originaldatei am Ziel fehlt.

        Beim Übertragen wird seit 0.2.2 (Nachtrag 1, 9b) nichts mehr
        ausgedünnt. Stände gelöschter Dateien folgen der Papierkorb-
        Frist (0.2.3, Abschnitt 1b): Ihr jüngster Stand bleibt bis
        zum Fristende erhalten (``_thin_normale_staende`` hält ihn als
        Mindestbestand fest); was älter als ``days`` Tage ist (gemessen
        am Zeitstempel im Dateinamen), entfernt dieser Lauf endgültig.
        So überlebt eine gelöschte Datei in ihren Ständen genauso
        lange wie im Papierkorb – aber nicht länger.

        Liefert die entfernten Dateien (0.2.2, Befund 3a).
        """
        if days <= 0 or not self.versions_root.is_dir():
            return []
        cutoff = datetime.now() - timedelta(days=days)
        removed: list[Path] = []
        for file in self.versions_root.rglob("*"):
            if not file.is_file():
                continue
            parsed = _parse_stamp(file.name, VERSION_SUFFIX)
            if parsed is None:
                continue
            base, stamped, _kollision = parsed
            if stamped >= cutoff:
                continue
            original = self.target_root / file.parent.relative_to(
                self.versions_root
            ) / base
            if datei_nachweislich_weg(original) is not True:
                # Original vorhanden – oder gerade nicht prüfbar:
                # „konnte nicht gelesen werden" ist kein Nachweis,
                # die Versionen bleiben (0.2.4, Grundsatz Abschnitt A).
                continue
            try:
                file.unlink()
                removed.append(file)
            except OSError:
                pass
        self._cleanup_empty_dirs(self.versions_root)
        return removed

    # ------------------------------------------------------------ Abfragen
    def _collect(self, root: Path, suffix: str, kind: str) -> list[VersionInfo]:
        result: list[VersionInfo] = []
        if not root.is_dir():
            return result
        for file in root.rglob("*"):
            if not file.is_file():
                continue
            parsed = _parse_stamp(file.name, suffix)
            if not parsed:
                continue
            base, ts, kollision = parsed
            rel = str((file.parent.relative_to(root)) / base)
            try:
                size = file.stat().st_size
            except OSError:
                size = 0
            result.append(
                VersionInfo(
                    rel_path=rel, file=file, timestamp=ts, size=size,
                    kind=kind, kollision=kollision,
                )
            )
        # Neueste zuerst; bei gleichem Stempel ist das höhere
        # Kollisions-Suffix der jüngere Stand (0.2.3, Abschnitt 2b).
        result.sort(key=lambda v: (v.timestamp, v.kollision), reverse=True)
        return result

    def _collect_unter(
        self, basis: Path, praefix: Path, suffix: str, kind: str, rel_path: str
    ) -> list[VersionInfo]:
        """``_collect`` in einem Unterordner; rel_path bezieht sich wie
        gewohnt auf die Wurzel des Standspeichers (die Treffer-Pfade
        werden dafür um ``praefix`` ergänzt)."""
        treffer: list[VersionInfo] = []
        for info in self._collect(basis, suffix, kind):
            voll = str(praefix / info.rel_path)
            if voll != rel_path:
                continue
            info.rel_path = voll
            treffer.append(info)
        return treffer

    def list_versions(self, rel_path: str | None = None) -> list[VersionInfo]:
        """Alle Versionen, optional auf eine Datei eingegrenzt (neueste zuerst).

        2.1.3 (Befund 3): Bei einer Datei wird nur deren Unterordner
        gelesen (Stände liegen als ``<ordner>/<name>.v<stempel>``),
        nicht mehr der ganze Versionsbaum – auf dem Netzlaufwerk
        entscheidet das über Sekunden."""
        if rel_path is None:
            return self._collect(self.versions_root, VERSION_SUFFIX, "version")
        praefix = Path(rel_path).parent
        basis = self.versions_root / praefix
        return self._collect_unter(
            basis, praefix, VERSION_SUFFIX, "version", rel_path
        )

    def list_trash(self, rel_path: str | None = None) -> list[VersionInfo]:
        """Alle Papierkorb-Einträge, optional auf eine Datei eingegrenzt.

        Wie ``list_versions``: bei einer Datei nur deren Unterordner."""
        if rel_path is None:
            return self._collect(self.trash_root, TRASH_SUFFIX, "trash")
        praefix = Path(rel_path).parent
        basis = self.trash_root / praefix
        return self._collect_unter(
            basis, praefix, TRASH_SUFFIX, "trash", rel_path
        )

    # ------------------------------------------------------------ Restore
    @staticmethod
    def restore(version_file: Path, destination: Path) -> None:
        """Kopiert eine Version/einen Papierkorb-Eintrag an einen Zielort."""
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(version_file, destination)

    # ------------------------------------------------------------ Pflege
    @staticmethod
    def _cleanup_empty_dirs(root: Path) -> None:
        if not root.is_dir():
            return
        for folder in sorted(
            (p for p in root.rglob("*") if p.is_dir()),
            key=lambda p: len(p.parts),
            reverse=True,
        ):
            try:
                folder.rmdir()  # klappt nur, wenn leer
            except OSError:
                pass
