"""Abnahmetests Crosswalk 0.2.12 (umgestellt 0.3.7) – Symbol und Name in der Taskleiste (C9) – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befund C9 (Praxistest 0.2.11, 24.11.2026): Wird das Fenster über das
Leistensymbol geöffnet, zeigt die Taskleiste ein Allerwelts-Symbol und
als Namen die rohe Kennung „org.crosswalk.Crosswalk“. Ursache: Die
Anwendung meldet sich als ``org.crosswalk.Crosswalk`` (GTK-Kennung =
Wayland-app_id), der Menüeintrag heißt aber ``crosswalk.desktop``. Die
Shell ordnet Fenster über den Dateinamen ``<app_id>.desktop`` zu; ohne
Start aus dem Menü (Startbenachrichtigung) findet sie keinen Eintrag.

0.3.7 (D6): Kennung ``de.f43.Crosswalk`` statt ``org.crosswalk.Crosswalk``;
das Symbol heißt wie die Kennung (E1). Der Grundsatz von C9 bleibt:
Menüeintrag ``<Kennung>.desktop``, ``StartupWMClass`` = Kennung, alte
Einträge werden entfernt.

Geprüft wird statisch an ``install.sh``/``uninstall.sh`` und an den
Kennungen im Code, damit kein GTK nötig ist.
"""
from __future__ import annotations

import configparser
import re
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
KENNUNG = "de.f43.Crosswalk"
NEU = f".local/share/applications/{KENNUNG}.desktop"
ALTE = (
    ".local/share/applications/crosswalk.desktop",            # bis 0.2.11
    ".local/share/applications/org.crosswalk.Crosswalk.desktop",  # 0.2.12–0.3.6
)


def _text(name: str) -> str:
    return (WURZEL / name).read_text(encoding="utf-8")


def _heredocs(skript: str) -> dict[str, str]:
    """``cat > "<ziel>" <<MARKE … MARKE`` → {ziel: inhalt}."""
    ergebnis = {}
    muster = re.compile(
        r'cat\s*>\s*"?([^"\s]+)"?\s*<<-?\s*[\'"]?(\w+)[\'"]?\s*\n(.*?)\n\2\s*$',
        re.S | re.M,
    )
    for ziel, _marke, inhalt in muster.findall(skript):
        ergebnis[ziel] = inhalt
    return ergebnis


def _menueintrag() -> configparser.ConfigParser:
    docs = _heredocs(_text("install.sh"))
    treffer = [z for z in docs if z.endswith(NEU)]
    assert treffer, (
        f"install.sh schreibt keinen Menüeintrag ~/{NEU} "
        f"(gefunden: {sorted(docs)})")
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    cp.read_string(docs[treffer[0]])
    return cp


def _kennung_in(datei: str) -> str | None:
    m = re.search(r'^APP_ID\s*=\s*["\']([^"\']+)["\']', _text(datei), re.M)
    return m.group(1) if m else None


def test_menueintrag_heisst_wie_die_anwendungskennung():
    _menueintrag()


def test_menueintrag_ordnet_auch_unter_x11_zu():
    eintrag = _menueintrag()["Desktop Entry"]
    assert eintrag.get("StartupWMClass") == KENNUNG


def test_menueintrag_name_symbol_und_aufruf():
    eintrag = _menueintrag()["Desktop Entry"]
    assert eintrag.get("Type") == "Application"
    assert eintrag.get("Name") == "Crosswalk"
    assert eintrag.get("Icon") == KENNUNG
    assert "--show" in eintrag.get("Exec", "")


def test_install_entfernt_die_alten_menueintraege():
    """Sonst stehen nach dem Update zwei Einträge im Menü."""
    text = _text("install.sh")
    for alt in ALTE:
        assert re.search(r'rm\s+-f[^\n]*' + re.escape(alt), text), (
            f"install.sh entfernt ~/{alt} nicht")
        assert not any(z.endswith(alt) for z in _heredocs(text)), (
            f"install.sh schreibt weiterhin ~/{alt}")


def test_uninstall_entfernt_alte_und_neuen_eintrag():
    text = _text("uninstall.sh")
    assert NEU in text, f"uninstall.sh entfernt ~/{NEU} nicht"
    for alt in ALTE:
        assert alt in text, f"uninstall.sh entfernt ~/{alt} nicht mehr"


def test_kennungen_im_code_stimmen_mit_dem_menueintrag_ueberein():
    """Fenster (gui/app.py) und Leistensymbol (gui/tray.py) melden sich
    mit derselben Kennung, nach der der Menüeintrag benannt ist."""
    assert _kennung_in("crosswalk/gui/app.py") == KENNUNG
    assert _kennung_in("crosswalk/gui/tray.py") == KENNUNG
