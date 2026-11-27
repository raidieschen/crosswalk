"""Abnahmetests Crosswalk 0.2.7 (ergänzt 0.2.12, 0.3.0, 0.3.7) – Installation darf das Icon-Thema des
Systems nicht verändern – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befund (Auftraggeber, 22.11.2026): Seit 0.2.2 liegt im Paket
``icons/hicolor/index.theme`` mit unvollständiger ``Directories=``-Liste
(nur feste PNG-Größen). ``install.sh`` kopiert den Ordner nach
``~/.local/share/icons/`` – und überschreibt dabei auch eine vorhandene
Datei. GTK nimmt die erste gefundene ``index.theme`` eines Themas für
alle Basisverzeichnisse; alle nur als SVG vorliegenden App-Icons des
Systems fallen dadurch auf das Ersatz-Icon zurück.

Grundsatz: Crosswalk legt Icon-Dateien ab und entfernt nur eigene
Icon-Dateien. Am Thema selbst (``index.theme``, fremde Dateien) ändert es
nichts – außer die eigene Altlast aus 0.2.2–0.2.6 zu beseitigen.

0.3.7: Das eigene Symbol heißt ``de.f43.Crosswalk`` (wie die Kennung),
der Menüeintrag ``de.f43.Crosswalk.desktop``.

Die Tests führen das echte ``install.sh``/``uninstall.sh`` aus, mit einem
leeren Home im Testordner. Systemwerkzeuge werden durch Platzhalter
ersetzt (kein apt, kein sudo, kein GTK nötig).
"""
from __future__ import annotations

import hashlib
import os
import stat
import subprocess
import textwrap
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parent.parent
GROESSEN = (16, 24, 32, 48, 64, 128, 256, 512)
SYMBOL = "de.f43.Crosswalk"          # 0.3.7 (E1), bis 0.3.6 „crosswalk“
MENUE = "de.f43.Crosswalk.desktop"   # 0.3.7, bis 0.3.6 „org.crosswalk.Crosswalk.desktop“

# Die von 0.2.2 bis 0.2.6 mitgelieferte Datei (byte-genau).
ALTLAST = (
    "[Icon Theme]\n"
    "Name=Hicolor\n"
    "Comment=Oberstes Ausweich-Thema (freedesktop-Standard)\n"
    "Hidden=true\n"
    "Directories=16x16/apps,24x24/apps,32x32/apps,48x48/apps,64x64/apps,"
    "128x128/apps,256x256/apps,512x512/apps\n"
)
ALTLAST_SHA256 = (
    "380e464acd07db275df8bbbdb21754ebb76e89ad3c024e4e0b2bbaf8b24e55b6"
)
EIGENE_THEME = (
    "[Icon Theme]\nName=Hicolor\nComment=vom Nutzer angelegt\n"
    "Directories=48x48/apps,scalable/apps\n\n"
    "[48x48/apps]\nSize=48\nType=Fixed\n\n"
    "[scalable/apps]\nSize=128\nType=Scalable\nMinSize=8\nMaxSize=512\n"
)


def _altlast_bytes() -> bytes:
    """Kopf + ein Abschnitt je Größe, gegen die Prüfsumme der
    ausgelieferten Datei geprüft."""
    teile = [ALTLAST]
    for g in GROESSEN:
        teile.append(f"\n[{g}x{g}/apps]\nSize={g}\nType=Fixed\n")
    daten = "".join(teile).encode()
    assert hashlib.sha256(daten).hexdigest() == ALTLAST_SHA256, (
        "Prüfer-Fehler: Rekonstruktion der Altlast stimmt nicht")
    return daten


def _ausfuehrbar(p: Path, inhalt: str) -> None:
    p.write_text(inhalt)
    p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


@pytest.fixture(params=["xdg-icon-resource", "ohne-xdg-utils"])
def umgebung(request, tmp_path):
    """Leeres Home + Platzhalter für Systemwerkzeuge.

    Variante „xdg-icon-resource“: Platzhalter verhält sich wie das echte
    Werkzeug (verweigert Namen ohne Herstellerkürzel ohne --novendor,
    installiert ohne --mode user als root systemweit – hier: Fehler).
    Variante „ohne-xdg-utils“: Werkzeug fehlt (Ausweichweg Kopieren).
    """
    home = tmp_path / "home"
    (home / "Dokumente").mkdir(parents=True)  # ein echtes Home hat Ordner
    bin_ = tmp_path / "stub-bin"
    bin_.mkdir()
    log = tmp_path / "aufrufe.log"
    for name in ("dpkg", "update-desktop-database", "pkill"):
        _ausfuehrbar(bin_ / name, f'#!/bin/sh\necho "{name} $*" >> "{log}"\nexit 0\n')
    for name in ("sudo", "apt-get", "pkexec"):
        _ausfuehrbar(bin_ / name, f'#!/bin/sh\necho "VERBOTEN {name} $*" >> "{log}"\nexit 1\n')
    # gtk-update-icon-cache: protokolliert, ob beim Aufruf eine
    # index.theme im Zielordner lag (Pflicht laut Auftrag).
    _ausfuehrbar(bin_ / "gtk-update-icon-cache", textwrap.dedent(f"""\
        #!/bin/sh
        ziel=""
        for a in "$@"; do case "$a" in -*) ;; *) ziel="$a";; esac; done
        if [ -f "$ziel/index.theme" ]; then
            echo "gtk-update-icon-cache MIT-INDEX $*" >> "{log}"
        else
            echo "VERBOTEN gtk-update-icon-cache OHNE-INDEX $*" >> "{log}"
        fi
        exit 0
        """))
    if request.param == "xdg-icon-resource":
        _ausfuehrbar(bin_ / "xdg-icon-resource", textwrap.dedent(f"""\
            #!/bin/sh
            echo "xdg-icon-resource $*" >> "{log}"
            mode=""; novendor=""; size=""; aktion="$1"; shift
            while [ $# -gt 0 ]; do
              case "$1" in
                --mode) mode="$2"; shift 2;;
                --novendor) novendor=1; shift;;
                --size) size="$2"; shift 2;;
                --context|--theme) shift 2;;
                --noupdate) shift;;
                *) break;;
              esac
            done
            [ "$aktion" = "forceupdate" ] && exit 0
            if [ "$mode" != "user" ]; then
              echo "VERBOTEN xdg-icon-resource ohne --mode user" >> "{log}"; exit 1
            fi
            if [ "$aktion" = "install" ]; then
              datei="$1"; name="${{2:-$(basename "$1" .png)}}"
              case "$name" in *-*) ;; *) [ -n "$novendor" ] || exit 1;; esac
              d="$HOME/.local/share/icons/hicolor/${{size}}x${{size}}/apps"
              mkdir -p "$d" && cp "$datei" "$d/$name.png"
            elif [ "$aktion" = "uninstall" ]; then
              name="$1"
              case "$name" in *-*) ;; *) [ -n "$novendor" ] || exit 1;; esac
              rm -f "$HOME/.local/share/icons/hicolor/${{size}}x${{size}}/apps/$name.png"
            fi
            exit 0
            """))
    else:
        _ausfuehrbar(bin_ / "xdg-icon-resource", "#!/bin/sh\nexit 127\n")
    # Platzhalter-GTK für den Selbsttest in install.sh
    gi = tmp_path / "stub-py" / "gi"
    (gi / "repository").mkdir(parents=True)
    (gi / "__init__.py").write_text("def require_version(*a, **k):\n    pass\n")
    (gi / "repository" / "__init__.py").write_text(textwrap.dedent("""\
        class _V:
            @staticmethod
            def get_major_version(): return 4
            @staticmethod
            def get_minor_version(): return 14
        Gtk = _V
        Adw = _V
        class GIRepository:
            class Repository:
                @staticmethod
                def get_default():
                    class R:
                        def enumerate_versions(self, n): return []
                    return R()
        """))
    env = {
        "HOME": str(home),
        "PATH": f"{bin_}:{os.environ['PATH']}",
        "PYTHONPATH": str(tmp_path / "stub-py"),
        "LANG": "C.UTF-8",
    }
    return home, env, log


def _lauf(skript: str, env: dict) -> subprocess.CompletedProcess:
    r = subprocess.run(
        ["bash", str(WURZEL / skript)], env=env, cwd=env["HOME"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=180,
    )
    assert r.returncode == 0, f"{skript} fehlgeschlagen:\n{r.stdout}\n{r.stderr}"
    return r


def _icons(home: Path) -> Path:
    return home / ".local" / "share" / "icons"


def _keine_verbote(log: Path) -> None:
    inhalt = log.read_text() if log.exists() else ""
    verbote = [z for z in inhalt.splitlines() if z.startswith("VERBOTEN")]
    assert not verbote, "Unzulässige Aufrufe:\n" + "\n".join(verbote)


# ================================================================ Paket
def test_paket_enthaelt_keine_index_theme():
    funde = sorted(str(p.relative_to(WURZEL))
                   for p in (WURZEL / "icons").rglob("index.theme"))
    assert funde == [], f"index.theme im Paket: {funde}"


# ========================================================== Installation
def test_installation_legt_keine_index_theme_an(umgebung):
    home, env, log = umgebung
    _lauf("install.sh", env)
    hicolor = _icons(home) / "hicolor"
    assert not (hicolor / "index.theme").exists(), (
        "install.sh hat ~/.local/share/icons/hicolor/index.theme angelegt")
    vorhanden = [g for g in GROESSEN
                 if (hicolor / f"{g}x{g}" / "apps" / f"{SYMBOL}.png").is_file()]
    assert 48 in vorhanden and len(vorhanden) >= 3, (
        f"App-Icon fehlt in hicolor (vorhanden: {vorhanden})")
    assert not (_icons(home) / "crosswalk.png").exists(), (
        "Lose crosswalk.png direkt unter ~/.local/share/icons/ entfällt")
    # 0.2.12 (C9): Der Menüeintrag heißt wie die Anwendungskennung.
    desktop = (home / ".local/share/applications" / MENUE).read_text()
    assert f"Icon={SYMBOL}\n" in desktop
    _keine_verbote(log)


def test_vorhandene_index_theme_bleibt_unveraendert(umgebung):
    home, env, log = umgebung
    hicolor = _icons(home) / "hicolor"
    hicolor.mkdir(parents=True)
    (hicolor / "index.theme").write_text(EIGENE_THEME)
    _lauf("install.sh", env)
    assert (hicolor / "index.theme").read_text() == EIGENE_THEME, (
        "Eine index.theme des Nutzers wurde verändert")
    _keine_verbote(log)


def test_altlast_aus_0_2_2_bis_0_2_6_wird_entfernt(umgebung):
    """Bereits betroffene Geräte: Die von Crosswalk verteilte Datei (exakt
    dieser Inhalt) und die nur durch sie entstandene icon-theme.cache
    werden bei der Installation entfernt."""
    home, env, log = umgebung
    hicolor = _icons(home) / "hicolor"
    hicolor.mkdir(parents=True)
    (hicolor / "index.theme").write_bytes(_altlast_bytes())
    (hicolor / "icon-theme.cache").write_bytes(b"alter cache")
    (_icons(home) / "crosswalk.png").write_bytes(b"alt")
    _lauf("install.sh", env)
    assert not (hicolor / "index.theme").exists(), "Altlast nicht entfernt"
    assert not (hicolor / "icon-theme.cache").exists(), (
        "Zur Altlast gehörige icon-theme.cache nicht entfernt")
    assert not (_icons(home) / "crosswalk.png").exists()
    _keine_verbote(log)


# ======================================================== Deinstallation
def test_deinstallation_entfernt_nur_eigene_dateien(umgebung):
    home, env, log = umgebung
    hicolor = _icons(home) / "hicolor"
    fremd = hicolor / "48x48" / "apps" / "fremde-app.png"
    fremd.parent.mkdir(parents=True)
    fremd.write_bytes(b"fremd")
    (hicolor / "index.theme").write_text(EIGENE_THEME)
    _lauf("install.sh", env)
    _lauf("uninstall.sh", env)
    assert fremd.read_bytes() == b"fremd", "Fremdes Icon entfernt"
    assert (hicolor / "index.theme").read_text() == EIGENE_THEME
    reste = sorted(str(p.relative_to(_icons(home)))
                   for muster in ("crosswalk*", f"{SYMBOL}*")
                   for p in _icons(home).rglob(muster))
    assert reste == [], f"Eigene Icons nicht entfernt: {reste}"
    _keine_verbote(log)


def test_deinstallation_entfernt_altlast(umgebung):
    home, env, log = umgebung
    hicolor = _icons(home) / "hicolor"
    (hicolor / "48x48" / "apps").mkdir(parents=True)
    (hicolor / "48x48" / "apps" / "crosswalk.png").write_bytes(b"x")
    (hicolor / "index.theme").write_bytes(_altlast_bytes())
    (hicolor / "icon-theme.cache").write_bytes(b"alter cache")
    _lauf("uninstall.sh", env)
    assert not (hicolor / "index.theme").exists()
    assert not (hicolor / "icon-theme.cache").exists()
    _keine_verbote(log)


# ================================================================= Doku
def test_nur_aktuelle_abnahmebilder_in_docs():
    """C4: Bildordner früherer Versionen liegen in docs/historie/."""
    import crosswalk
    ordner = sorted(p.name for p in (WURZEL / "docs").glob("abnahme-*")
                    if p.is_dir())
    assert ordner in ([], [f"abnahme-{crosswalk.__version__}"]), (
        f"In docs/ nur der Bildordner der aktuellen Version: {ordner}")


# ---------------------------------------------------------------- 0.2.12 (C9)
def test_c9_installation_echter_lauf_menueintrag_umbenannt(umgebung):
    """Echter Lauf: Ein alter ``crosswalk.desktop`` aus früheren Versionen
    verschwindet, der neue Eintrag heißt wie die Kennung (seit 0.3.7
    ``de.f43.Crosswalk.desktop``) und trägt ``StartupWMClass``;
    ``uninstall.sh`` entfernt ihn wieder."""
    home, env, log = umgebung
    apps = home / ".local/share/applications"
    apps.mkdir(parents=True, exist_ok=True)
    (apps / "crosswalk.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Crosswalk\n")
    _lauf("install.sh", env)
    assert not (apps / "crosswalk.desktop").exists(), (
        "alter Menüeintrag crosswalk.desktop nach dem Update noch vorhanden")
    neu = apps / MENUE
    assert neu.is_file(), "neuer Menüeintrag fehlt"
    assert "StartupWMClass=de.f43.Crosswalk\n" in neu.read_text()
    _lauf("uninstall.sh", env)
    assert not neu.exists(), "uninstall.sh lässt den Menüeintrag liegen"


# ---------------------------------------------------------------- 0.3.0 (A4/A5)
def test_030_lizenz_und_sprachkataloge_werden_installiert(umgebung):
    """Echter Lauf: LICENSE liegt neben README/CHANGELOG, die übersetzten
    Kataloge (.mo) liegen in der installierten Anwendung."""
    home, env, log = umgebung
    _lauf("install.sh", env)
    app = home / ".local/share/crosswalk"
    lizenz = app / "LICENSE"
    assert lizenz.is_file(), "install.sh legt LICENSE nicht ab"
    assert "Version 3, 29 June 2007" in lizenz.read_text(encoding="utf-8")
    for sprache in ("en", "fr", "es"):
        mo = (app / "app/crosswalk/locale" / sprache / "LC_MESSAGES"
              / "crosswalk.mo")
        assert mo.is_file(), f"Katalog {sprache} nicht installiert"
    _keine_verbote(log)
