"""Abnahmetests Crosswalk 1.0.0 – Freigabe: Dokumentation zur ersten
stabilen Version und F6 (Symbol nach dem Update) – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess", Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Teil A – Freigabe: 1.0.0 ist die erste stabile Version. README und
CHANGELOG sagen das; das Nummernschema ab 1.0 steht im CHANGELOG-Kopf;
„Komplettes Recovery“ ist als 1.1 angekündigt, nicht mehr als 0.4.0.

Teil B – F6 (Stefan, 26.11.2026, nach dem Update auf 0.3.7): GNOME
zeigte für Crosswalk das Ersatzsymbol. Die Datei
``hicolor/48x48/apps/de.f43.Crosswalk.png`` lag richtig, aber
``install.sh`` legt Symbole ohne Aktualisierung ab
(``xdg-icon-resource --noupdate`` bzw. Kopie). Die Änderungszeit des
Ordners ``~/.local/share/icons/hicolor`` blieb deshalb alt: Laufende
Programme (GNOME Shell) lesen das Thema nur neu ein, wenn sich diese
Zeit ändert, und GTK verwirft einen vorhandenen ``icon-theme.cache``
nur, wenn er älter ist als dieser Ordner. Ein ``touch`` auf den Ordner
behob es bei Stefan sofort. Soll: ``install.sh`` und ``uninstall.sh``
stoßen den Ordner an, NACHDEM sie die Symbole abgelegt bzw. entfernt
haben. Die Regeln aus 0.2.7 (keine eigene ``index.theme``, fremde
Dateien unangetastet) gelten weiter.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from test_abnahme_installation import (  # noqa: F401 – Fixture
    GROESSEN, _keine_verbote, _lauf, umgebung,
)

WURZEL = Path(__file__).resolve().parent.parent
SYMBOL = "de.f43.Crosswalk"
ALT = 1_700_000_000  # 14.11.2023 – „lange her“


def _text(rel: str) -> str:
    return (WURZEL / rel).read_text(encoding="utf-8")


# ================================================================ Teil A
def _changelog_kopf() -> str:
    text = _text("CHANGELOG.md")
    m = re.search(r"^##\s", text, re.MULTILINE)
    return text[: m.start()] if m else text


def test_readme_nennt_1_0_0_als_aktuellen_stand_ohne_beta():
    # 1.0.1: Der Stand folgt der jeweiligen Version (test_abnahme_basis).
    from test_abnahme_basis import VERSION
    text = _text("README.md")
    m = re.search(r"Aktueller Stand:\s*\*\*([^*]+)\*\*", text)
    assert m, "README: Zeile „Aktueller Stand: **…**“ fehlt"
    assert m.group(1).strip() == VERSION, (
        f"README: aktueller Stand ist „{m.group(1)}“, erwartet „{VERSION}“")
    absatz = text[m.start(): text.find("\n\n", m.start())]
    assert "Beta" not in absatz, f"README: Stand-Absatz nennt noch „Beta“: {absatz!r}"


def test_readme_hat_abschnitt_bekannte_grenzen():
    text = _text("README.md")
    m = re.search(r"^#{2,3}\s*Bekannte Grenzen\s*$", text, re.MULTILINE)
    assert m, "README: Abschnitt „## Bekannte Grenzen“ fehlt"
    rest = text[m.end():]
    n = re.search(r"^#{1,2}\s", rest, re.MULTILINE)
    abschnitt = rest[: n.start()] if n else rest
    assert "1.1" in abschnitt and re.search(r"[Kk]omplett", abschnitt), (
        "„Bekannte Grenzen“ nennt nicht, dass das komplette Zurückholen "
        "erst mit 1.1 kommt")
    punkte = re.findall(r"^\s*(?:[-*]|\d+\.)\s+\S", abschnitt, re.MULTILINE)
    assert len(punkte) >= 4, (
        f"„Bekannte Grenzen“ mit nur {len(punkte)} Punkten – erwartet "
        "die Liste aus dem Auftrag")


def test_changelog_kopf_nennt_das_schema_ab_1_0():
    kopf = _changelog_kopf()
    for alt in ("0.4.0", "0.4.1", "0.5.0"):
        assert alt not in kopf, f"CHANGELOG-Kopf nennt noch „{alt}“"
    assert "MAJOR.MINOR.PATCH" in kopf, "CHANGELOG-Kopf: Schema ab 1.0 fehlt"
    assert "1.1" in kopf, "CHANGELOG-Kopf: Komplettes Recovery als 1.1 fehlt"
    assert "0.MINOR.PATCH" in kopf, (
        "CHANGELOG-Kopf: Die Beta-Reihe 0.MINOR.PATCH soll als Vorgeschichte "
        "erwähnt bleiben")


def test_changelog_eintrag_1_0_0_als_erste_stabile_version():
    text = _text("CHANGELOG.md")
    m = re.search(r"^##\s*1\.0\.0\b(.*)$", text, re.MULTILINE)
    assert m, "CHANGELOG: Eintrag „## 1.0.0“ fehlt"
    assert re.search(r"stabil", m.group(1), re.IGNORECASE), (
        f"CHANGELOG: Überschrift 1.0.0 nennt nicht „stabil“: {m.group(0)!r}")


def test_keine_beta_in_der_anwendung():
    funde = []
    for p in sorted((WURZEL / "crosswalk").rglob("*")):
        if p.suffix not in (".py", ".po"):
            continue
        for nr, zeile in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\bBeta\b", zeile):
                funde.append(f"{p.relative_to(WURZEL)}:{nr}")
    assert not funde, f"„Beta“ in der Anwendung: {funde}"


# ================================================================ Teil B
def _hicolor(home: Path) -> Path:
    return home / ".local/share/icons/hicolor"


def _bestand_mit_fremden(home: Path) -> Path:
    """Wie auf Stefans Notebook: hicolor mit allen Größenordnern, darin
    fremde Symbole und Crosswalks altes Symbol; Ordnerzeiten alt."""
    h = _hicolor(home)
    for g in GROESSEN:
        d = h / f"{g}x{g}" / "apps"
        d.mkdir(parents=True, exist_ok=True)
        (d / "fremde-app.png").write_bytes(b"fremd")
        (d / "crosswalk.png").write_bytes(b"alt")
        os.utime(d, (ALT, ALT))
        os.utime(d.parent, (ALT, ALT))
    os.utime(h, (ALT, ALT))
    return h


def _juengste_eigene(h: Path) -> float:
    return max(p.stat().st_mtime for p in h.rglob(f"{SYMBOL}.png"))


def test_f6_update_stoesst_den_symbolordner_an(umgebung):
    home, env, log = umgebung
    h = _bestand_mit_fremden(home)
    _lauf("install.sh", env)
    assert list(h.rglob(f"{SYMBOL}.png")), "Symbole nicht abgelegt"
    zeit = h.stat().st_mtime
    assert zeit > ALT, (
        "install.sh hat ~/.local/share/icons/hicolor nicht angestoßen – "
        "die laufende Shell zeigt das Ersatzsymbol (F6)")
    assert zeit >= _juengste_eigene(h), (
        "Der Ordner wurde VOR dem Ablegen der Symbole angestoßen")
    _keine_verbote(log)


def test_f6_veralteter_zwischenspeicher_wird_nicht_benutzt(umgebung):
    """Ein vorhandener icon-theme.cache (von einem anderen Programm, ohne
    index.theme) kennt den neuen Namen nicht. Nach der Installation muss
    er entweder älter sein als der Ordner (GTK verwirft ihn dann) oder
    neu erzeugt worden sein – ein Aufruf von gtk-update-icon-cache ohne
    index.theme bleibt dabei verboten (0.2.7)."""
    home, env, log = umgebung
    h = _bestand_mit_fremden(home)
    cache = h / "icon-theme.cache"
    cache.write_bytes(b"alter cache ohne de.f43.Crosswalk")
    os.utime(cache, (ALT + 10, ALT + 10))
    os.utime(h, (ALT, ALT))
    _lauf("install.sh", env)
    assert cache.read_bytes() == b"alter cache ohne de.f43.Crosswalk", (
        "Fremder Zwischenspeicher verändert")
    assert cache.stat().st_mtime < h.stat().st_mtime, (
        "Veralteter icon-theme.cache ist nicht älter als der Ordner – GTK "
        "würde ihn weiter nutzen und das Symbol nicht finden (F6)")
    _keine_verbote(log)


def test_f6_deinstallation_stoesst_den_symbolordner_an(umgebung):
    """Fremde Symbole halten die Größenordner am Leben – der Basisordner
    ändert sich nur durch das Anstoßen."""
    home, env, log = umgebung
    _lauf("install.sh", env)
    h = _bestand_mit_fremden(home)
    _lauf("uninstall.sh", env)
    assert not list(h.rglob(f"{SYMBOL}.png")), "Eigene Symbole nicht entfernt"
    assert all((h / f"{g}x{g}" / "apps" / "fremde-app.png").is_file()
               for g in GROESSEN), "Fremde Symbole entfernt"
    assert h.stat().st_mtime > ALT, (
        "uninstall.sh hat ~/.local/share/icons/hicolor nicht angestoßen")
    _keine_verbote(log)


def test_f6_frische_installation_ohne_icons_ordner(umgebung):
    """Kein hicolor-Ordner vorher (neues Notebook): Installation läuft
    durch, Symbole liegen da, keine eigene index.theme."""
    home, env, log = umgebung
    _lauf("install.sh", env)
    h = _hicolor(home)
    assert (h / "48x48" / "apps" / f"{SYMBOL}.png").is_file()
    assert not (h / "index.theme").exists()
    _keine_verbote(log)
