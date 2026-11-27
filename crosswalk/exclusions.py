# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Ausschluss-Logik: entscheidet, ob ein Pfad synchronisiert wird.

Muster sind Glob-Muster (fnmatch), bezogen auf den relativen Pfad
innerhalb der Quelle. Es wird sowohl der komplette relative Pfad als
auch jeder Pfad-Bestandteil geprüft, damit Muster wie ``*.tmp`` und
``*/.cache/*`` intuitiv funktionieren.
"""
from __future__ import annotations

import fnmatch
from pathlib import PurePosixPath


def is_excluded(rel_path: str, patterns: list[str]) -> bool:
    """True, wenn ``rel_path`` von einem der Muster ausgeschlossen wird."""
    if not rel_path:
        return False
    rel = rel_path.replace("\\", "/")
    parts = PurePosixPath(rel).parts
    for pattern in patterns:
        pattern = pattern.strip()
        if not pattern:
            continue
        # Mit führendem "/" testen, damit Muster wie "*/.cache/*" auch
        # Ordner in der Wurzel der Quelle treffen.
        if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch("/" + rel, pattern):
            return True
        # Einzelne Pfad-Bestandteile prüfen (z. B. ".git" oder "*.tmp").
        for part in parts:
            if fnmatch.fnmatch(part, pattern):
                return True
    return False


def filter_paths(rel_paths: list[str], patterns: list[str]) -> list[str]:
    """Filtert ausgeschlossene Pfade aus einer Liste heraus."""
    return [p for p in rel_paths if not is_excluded(p, patterns)]
