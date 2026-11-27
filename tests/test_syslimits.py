"""Tests für die Systemgrenzen-Prüfung (2.1.3, Befund 0d)."""
from __future__ import annotations

from pathlib import Path

from crosswalk import syslimits
from crosswalk.selection import SelectionModel


def test_lese_grenzen_auf_linux():
    grenzen = syslimits.lese_grenzen()
    assert grenzen["watches"] is None or grenzen["watches"] > 0
    assert grenzen["instanzen"] is None or grenzen["instanzen"] > 0


def test_bedarf_pruefen_ok_wenn_genug(monkeypatch):
    monkeypatch.setattr(
        syslimits, "lese_grenzen",
        lambda: {"watches": 65536, "instanzen": 512})
    erg = syslimits.bedarf_pruefen(1000)
    assert erg["ok"] and erg["watches_ok"] and erg["instanzen_ok"]
    assert erg["watches_benoetigt"] == 2000


def test_bedarf_pruefen_watch_limit_zu_klein(monkeypatch):
    monkeypatch.setattr(
        syslimits, "lese_grenzen",
        lambda: {"watches": 1000, "instanzen": 512})
    erg = syslimits.bedarf_pruefen(600)  # 1200 benötigt
    assert not erg["ok"] and not erg["watches_ok"]
    assert erg["instanzen_ok"]


def test_bedarf_pruefen_instanz_limit_zu_klein(monkeypatch):
    monkeypatch.setattr(
        syslimits, "lese_grenzen",
        lambda: {"watches": 524288, "instanzen": 128})
    erg = syslimits.bedarf_pruefen(100)
    assert not erg["ok"] and not erg["instanzen_ok"]
    assert erg["watches_ok"]


def test_bedarf_pruefen_unbekannte_grenzen_kein_alarm(monkeypatch):
    monkeypatch.setattr(
        syslimits, "lese_grenzen",
        lambda: {"watches": None, "instanzen": None})
    assert syslimits.bedarf_pruefen(10_000)["ok"]


def test_vorschlag_mindestens_zielwerte():
    watches, instanzen = syslimits.vorschlag(100)
    assert watches == syslimits.ZIEL_WATCHES
    assert instanzen == syslimits.ZIEL_INSTANZEN
    # Riesige Auswahl: Vorschlag wächst mit Reserve mit
    watches, _ = syslimits.vorschlag(400_000)
    assert watches == 800_000


def test_ordner_zaehlen_realistisch(tmp_path):
    """Sichtbare Ordner komplett, Baustein-Teilbäume verengt (Caches
    zählen nicht) – die Zahl steuert das Angebot, Reserve kommt obendrauf."""
    home = tmp_path / "home"
    # 3 sichtbare Ordner mit je 2 Unterordnern = 3×3 = 9
    for name in ("Dokumente", "Bilder", "Musik"):
        for u in ("a", "b"):
            (home / name / u).mkdir(parents=True)
    # Flatpak: 2 Programme, config mit Cache (ausgespart) und rest
    for app in ("org.example.Eins", "org.example.Zwei"):
        cfg = home / ".var" / "app" / app / "config"
        (cfg / "Cache" / "tief").mkdir(parents=True)
        (cfg / "daten" / "tief").mkdir(parents=True)
    sel = SelectionModel(
        source=home, excluded_toplevel=[],
        enabled_presets=["flatpak_config"], respect_nobackup=False,
    )
    n = syslimits.ordner_in_auswahl_zaehlen(sel)
    # Sichtbar: 9; Baustein: .var/app flach (1) + je Programm Profil
    # flach (1) + config rekursiv (config, Cache, Cache/tief, daten,
    # daten/tief = 5) → 1 + 2×6 = 13; zusammen 22
    assert n == 22
