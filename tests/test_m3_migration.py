"""Tests zur Alt-Listen-Migration M3 (Arbeitsauftrag 2.1.1).

Befund: Konfigurationen aus 1.x enthalten noch `*/.git/*` und
`*/Cache/*` – bei Bestandsnutzern bleiben die Projekt-Historie und
Nutzerordner namens „Cache" sonst dauerhaft außen vor.

Regeln:
- Gespeicherte Liste == frühere Standardliste (1.5.x) → automatisch
  ersetzen + Protokolleintrag.
- Vom Nutzer veränderte Liste mit Alt-Relikten → behalten + einmaliger
  Hinweis in Einstellungen → Erweitert.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import pytest

from crosswalk.config import (
    ALT_STANDARD_EXCLUDES,
    DEFAULT_EXCLUDES,
    Config,
)
from crosswalk.engine import SyncEngine
from crosswalk.state import StateDB

log = logging.getLogger("test")


def _schreibe_config(pfad: Path, excludes: list[str]) -> None:
    pfad.write_text(
        json.dumps({"source": "/home/ich", "excludes": excludes}),
        encoding="utf-8",
    )


def test_alte_standardliste_wird_automatisch_ersetzt(tmp_path):
    """Exakter 1.5.x-Stand → wird kommentiert ersetzt (M3, Fall 1)."""
    pfad = tmp_path / "config.json"
    _schreibe_config(pfad, list(ALT_STANDARD_EXCLUDES[0]))
    cfg = Config(path=pfad)
    assert cfg.get("excludes") == DEFAULT_EXCLUDES
    assert cfg.excludes_migration_note is not None
    assert "1.5.x" in cfg.excludes_migration_note


def test_nutzerliste_mit_relikten_bleibt_und_merkt_hinweis(tmp_path):
    """Veränderte Liste mit Alt-Relikt → unangetastet, Hinweis
    vorgemerkt (M3, Fall 2)."""
    pfad = tmp_path / "config.json"
    meine = list(ALT_STANDARD_EXCLUDES[0]) + ["Downloads/tmp/*"]
    _schreibe_config(pfad, meine)
    cfg = Config(path=pfad)
    assert cfg.get("excludes") == meine, "Nutzerliste wurde angerührt!"
    assert cfg.get("excludes_hint_pending") is True
    assert cfg.excludes_migration_note is None


def test_nutzerliste_ohne_relikte_bekommt_keinen_hinweis(tmp_path):
    """Eigene Liste ohne alte Muster → kein Hinweis, keine Änderung."""
    pfad = tmp_path / "config.json"
    meine = ["*.tmp", "Downloads/ gross/*"]
    _schreibe_config(pfad, meine)
    cfg = Config(path=pfad)
    assert cfg.get("excludes") == meine
    assert not cfg.get("excludes_hint_pending")


def test_aktuelle_liste_loest_nichts_aus(tmp_path):
    """Aktuelle Standardliste → weder Ersetzung noch Hinweis."""
    pfad = tmp_path / "config.json"
    _schreibe_config(pfad, list(DEFAULT_EXCLUDES))
    cfg = Config(path=pfad)
    assert cfg.get("excludes") == DEFAULT_EXCLUDES
    assert not cfg.get("excludes_hint_pending")
    assert cfg.excludes_migration_note is None


def test_hinweis_flag_bleibt_nach_speichern_erhalten(tmp_path):
    """Das Hinweis-Flag wird gespeichert, bis es beantwortet ist."""
    pfad = tmp_path / "config.json"
    meine = list(ALT_STANDARD_EXCLUDES[0]) + ["eigenes/*"]
    _schreibe_config(pfad, meine)
    cfg = Config(path=pfad)
    cfg.save()
    neu = Config(path=pfad)
    assert neu.get("excludes_hint_pending") is True


def test_engine_protokolliert_die_ersetzung(tmp_path, caplog):
    """Die automatische Ersetzung landet als Eintrag im Protokoll."""
    pfad = tmp_path / "config.json"
    _schreibe_config(pfad, list(ALT_STANDARD_EXCLUDES[0]))
    cfg = Config(path=pfad)
    src = tmp_path / "quelle"
    dst = tmp_path / "ziel"
    src.mkdir()
    dst.mkdir()
    cfg.update({"source": str(src), "target": str(dst)})
    engine = SyncEngine(cfg, StateDB(tmp_path / f"s_{time.time_ns()}.db"), log)
    try:
        with caplog.at_level(logging.INFO):
            engine.reload_config()
        assert any("1.5.x" in eintrag.message
                   for eintrag in caplog.records)
        # Nur einmalig: die Notiz ist danach verbraucht.
        caplog.clear()
        with caplog.at_level(logging.INFO):
            engine.reload_config()
        assert not any("1.5.x" in e.message for e in caplog.records)
    finally:
        engine.stop()
