"""Abnahmetests Crosswalk 0.3.7 – Anwendungskennung ``de.f43.Crosswalk``
und Umzug der bestehenden Installation – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess", Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Anlass (D6, Stefan 25.11.2026): Die Kennung ``org.crosswalk.Crosswalk``
setzt eine fremde Domain voraus. Neu: ``de.f43.Crosswalk`` (eigene
Domain f43.de). Entscheidungen E1–E3 (Prüfer-Empfehlung, Auftrag 0.3.7):
Symbol und Autostart-Datei heißen ebenfalls wie die Kennung, alles in
einer Lieferung.

Grundsatz für den Umzug: Alte und neue Instanz erkennen sich bei
verschiedener Kennung nicht (GApplication-Einzelinstanz über D-Bus).
``install.sh`` muss eine laufende Instanz deshalb beenden, BEVOR es den
Programmordner anfasst – sonst sichern zwei Instanzen gleichzeitig in
dieselbe Zustandsdatenbank. Einstellungen, Datenbank und Protokolle
bleiben unter ``~/.config/crosswalk/`` und ``~/.local/share/crosswalk/``.

Die Installationstests nutzen die Umgebung aus
``test_abnahme_installation.py`` (leeres Home, Platzhalter für
Systemwerkzeuge).
"""
from __future__ import annotations

import json
import re
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from test_abnahme_installation import (  # noqa: F401 – Fixture
    GROESSEN, _keine_verbote, _lauf, umgebung,
)

WURZEL = Path(__file__).resolve().parent.parent
PAKET = WURZEL / "crosswalk"
KENNUNG = "de.f43.Crosswalk"
OBJEKTPFAD = "/de/f43/Crosswalk"
STATUS = "de.f43.Crosswalk.Status"
ALT_KENNUNG = "org.crosswalk.Crosswalk"

APPS = ".local/share/applications"
AUTOSTART = ".config/autostart"
HICOLOR = ".local/share/icons/hicolor"

# So laufen die beiden Prozesse auf dem Notebook (Starter-Skript bzw.
# gui/app.py startet die Leiste).
BEFEHL_HAUPT = "/usr/bin/python3 -m crosswalk --hidden"
BEFEHL_LEISTE = "/usr/bin/python3 -m crosswalk.gui.tray"


def _text(rel: str) -> str:
    return (WURZEL / rel).read_text(encoding="utf-8")


def _konstante(datei: str, name: str) -> str | None:
    m = re.search(rf'^{name}\s*=\s*["\']([^"\']+)["\']', _text(datei), re.M)
    return m.group(1) if m else None


# ======================================================== Kennung im Code
def test_kennung_der_anwendung_und_der_leiste():
    assert _konstante("crosswalk/gui/app.py", "APP_ID") == KENNUNG
    assert _konstante("crosswalk/gui/tray.py", "APP_ID") == KENNUNG


def test_dbus_schnittstelle_und_objektpfad():
    """Der Objektpfad muss zu dem passen, den GApplication aus der
    Kennung ableitet – sonst erreicht die Leiste die Aktionen nicht."""
    assert _konstante("crosswalk/gui/app.py", "STATUS_IFACE") == STATUS
    assert _konstante("crosswalk/gui/tray.py", "STATUS_IFACE") == STATUS
    assert _konstante("crosswalk/gui/tray.py", "OBJECT_PATH") == OBJEKTPFAD
    assert OBJEKTPFAD == "/" + KENNUNG.replace(".", "/")


def test_alte_kennung_kommt_im_programm_nicht_mehr_vor():
    funde = []
    for p in sorted(PAKET.rglob("*.py")):
        for nr, zeile in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if "org.crosswalk" in zeile or "org/crosswalk" in zeile:
                funde.append(f"{p.relative_to(WURZEL)}:{nr}: {zeile.strip()}")
    assert not funde, "Alte Kennung im Programm:\n" + "\n".join(funde)


def test_alte_kennung_in_den_skripten_nur_zum_aufraeumen():
    """In install.sh/uninstall.sh darf die alte Kennung nur noch in
    Zeilen stehen, die Altbestand entfernen (``rm -…``), und in
    Kommentaren."""
    funde = []
    for skript in ("install.sh", "uninstall.sh"):
        for nr, zeile in enumerate(_text(skript).splitlines(), 1):
            z = zeile.strip()
            if "org.crosswalk" not in z or z.startswith("#"):
                continue
            if not re.search(r"\brm\s+-", z):
                funde.append(f"{skript}:{nr}: {z}")
    assert not funde, "Alte Kennung außerhalb von Aufräumzeilen:\n" + "\n".join(funde)


def test_symbolname_im_fenster():
    """Fenster und Über-Fenster nutzen das Symbol unter dem neuen Namen."""
    funde = []
    for p in sorted((PAKET / "gui").glob("*.py")):
        text = p.read_text(encoding="utf-8")
        for m in re.finditer(r'icon_name\(\s*["\']crosswalk["\']', text):
            funde.append(f"{p.name}: {m.group(0)}")
    assert not funde, f"Altes Symbol „crosswalk“ im Fenster: {funde}"
    window = _text("crosswalk/gui/window.py")
    assert "set_icon_name" in window


def test_paket_liefert_symbole_unter_der_kennung():
    vorhanden = [g for g in GROESSEN
                 if (WURZEL / "icons" / "hicolor" / f"{g}x{g}" / "apps"
                     / f"{KENNUNG}.png").is_file()]
    assert 48 in vorhanden and len(vorhanden) >= 3, (
        f"Symbole {KENNUNG}.png im Paket: {vorhanden}")
    alt = sorted(str(p.relative_to(WURZEL))
                 for p in (WURZEL / "icons").rglob("crosswalk.png"))
    assert alt == [], f"Alte Symboldateien im Paket: {alt}"


# ================================================ Pfade bleiben, wo sie sind
def _python(home: Path, code: str) -> str:
    r = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code)],
        env={"HOME": str(home), "PYTHONPATH": str(WURZEL),
             "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
        capture_output=True, text=True, timeout=60,
    )
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_ordner_fuer_einstellungen_und_daten_unveraendert(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    aus = json.loads(_python(home, """
        import json, crosswalk
        from crosswalk import config, i18n
        print(json.dumps({"cfg": str(config.CONFIG_DIR),
                          "data": str(config.DATA_DIR),
                          "app": crosswalk.APP_ID,
                          "domaene": i18n._DOMAENE}))
    """))
    assert aus["cfg"] == str(home / ".config" / "crosswalk")
    assert aus["data"] == str(home / ".local" / "share" / "crosswalk")
    assert aus["app"] == "crosswalk"
    assert aus["domaene"] == "crosswalk"


# ================================================================ Autostart
def _autostart(home: Path, schritte: str) -> dict:
    return json.loads(_python(home, f"""
        import json
        from pathlib import Path
        from crosswalk import autostart
        {schritte}
        d = Path.home() / ".config" / "autostart"
        print(json.dumps({{
            "an": autostart.is_enabled(),
            "dateien": sorted(p.name for p in d.iterdir()) if d.is_dir() else [],
            "inhalt": (d / "{KENNUNG}.desktop").read_text()
                      if (d / "{KENNUNG}.desktop").exists() else "",
        }}))
    """))


def _alter_autostart(home: Path) -> None:
    d = home / AUTOSTART
    d.mkdir(parents=True, exist_ok=True)
    (d / "crosswalk.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Crosswalk\n"
        "Exec=crosswalk --hidden\nIcon=crosswalk\n")
    (d / "fremd.desktop").write_text("[Desktop Entry]\nName=Fremd\n")


def test_autostart_einschalten_schreibt_neu_und_entfernt_alt(tmp_path):
    home = tmp_path / "home"
    _alter_autostart(home)
    aus = _autostart(home, "autostart.enable()")
    assert aus["dateien"] == sorted([f"{KENNUNG}.desktop", "fremd.desktop"]), (
        f"Autostart-Ordner nach enable(): {aus['dateien']}")
    assert aus["an"] is True
    assert f"Icon={KENNUNG}\n" in aus["inhalt"]
    assert "--hidden" in aus["inhalt"]


def test_autostart_ausschalten_entfernt_beide(tmp_path):
    home = tmp_path / "home"
    _alter_autostart(home)
    aus = _autostart(home, "autostart.enable()\n        autostart.disable()")
    assert aus["dateien"] == ["fremd.desktop"]
    assert aus["an"] is False
    _alter_autostart(home)
    aus = _autostart(home, "autostart.disable()")
    assert aus["dateien"] == ["fremd.desktop"], (
        "disable() lässt den alten Eintrag stehen")


def test_autostart_gilt_auch_mit_altem_eintrag_als_an(tmp_path):
    """Zwischen Update und erstem Schalten zeigt die Einstellung den
    wirklichen Zustand: Ein alter Eintrag startet Crosswalk ja noch."""
    home = tmp_path / "home"
    _alter_autostart(home)
    assert _autostart(home, "pass")["an"] is True
    leer = tmp_path / "leer"
    leer.mkdir()
    assert _autostart(leer, "pass")["an"] is False


# ========================================== Umzug einer bestehenden Version
def _altbestand(home: Path) -> None:
    """Installation 0.3.6 wie auf Stefans Notebook, dazu Einstellungen
    und Datenbank."""
    apps = home / APPS
    apps.mkdir(parents=True, exist_ok=True)
    (apps / f"{ALT_KENNUNG}.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Crosswalk\n"
        f"Icon=crosswalk\nStartupWMClass={ALT_KENNUNG}\n")
    (apps / "crosswalk.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Crosswalk\n")
    (apps / "fremd.desktop").write_text("[Desktop Entry]\nName=Fremd\n")
    _alter_autostart(home)
    for g in (16, 48, 256):
        d = home / HICOLOR / f"{g}x{g}" / "apps"
        d.mkdir(parents=True, exist_ok=True)
        (d / "crosswalk.png").write_bytes(b"alt")
    (home / ".local/share/icons/crosswalk.png").write_bytes(b"alt")
    app = home / ".local/share/crosswalk/app/crosswalk"
    app.mkdir(parents=True)
    (app / "__init__.py").write_text('__version__ = "0.3.6"  # ALTBESTAND\n')
    (home / ".config/crosswalk").mkdir(parents=True)
    (home / ".config/crosswalk/config.json").write_text('{"target": "/mnt/nas"}')
    (home / ".local/share/crosswalk/state.db").write_bytes(b"DATENBANK")


def _eigene(home: Path) -> dict:
    def namen(rel: str, muster: str) -> list[str]:
        d = home / rel
        return sorted(p.name for p in d.glob(muster)) if d.is_dir() else []
    return {
        "apps": namen(APPS, "*.desktop"),
        "autostart": namen(AUTOSTART, "*.desktop"),
        "symbole": sorted(str(p.relative_to(home / ".local/share/icons"))
                          for muster in ("crosswalk.png", f"{KENNUNG}.png")
                          for p in (home / ".local/share/icons").rglob(muster)),
    }


def test_umzug_hinterlaesst_nur_neue_eintraege(umgebung):
    home, env, log = umgebung
    _altbestand(home)
    _lauf("install.sh", env)
    e = _eigene(home)
    assert e["apps"] == sorted([f"{KENNUNG}.desktop", "fremd.desktop"]), (
        f"Menüeinträge nach dem Umzug: {e['apps']}")
    assert e["autostart"] == sorted([f"{KENNUNG}.desktop", "fremd.desktop"]), (
        f"Autostart nach dem Umzug (genau ein Crosswalk-Eintrag): {e['autostart']}")
    alt = [s for s in e["symbole"] if s.endswith("/crosswalk.png") or s == "crosswalk.png"]
    assert alt == [], f"Alte Symbole nach dem Umzug: {alt}"
    neu = [s for s in e["symbole"] if s.endswith(f"{KENNUNG}.png")]
    assert len(neu) >= 3, f"Neue Symbole fehlen: {e['symbole']}"
    autostart = (home / AUTOSTART / f"{KENNUNG}.desktop").read_text()
    assert f"Icon={KENNUNG}\n" in autostart and "--hidden" in autostart
    _keine_verbote(log)


def test_umzug_laesst_einstellungen_und_daten_unangetastet(umgebung):
    home, env, log = umgebung
    _altbestand(home)
    _lauf("install.sh", env)
    assert (home / ".config/crosswalk/config.json").read_text() == '{"target": "/mnt/nas"}'
    assert (home / ".local/share/crosswalk/state.db").read_bytes() == b"DATENBANK"


def test_umzug_beendet_laufende_instanz_vor_dem_kopieren(umgebung):
    """Der Platzhalter für ``pkill`` schreibt mit, ob der alte
    Programmordner beim Aufruf noch unberührt war. Mindestens ein
    Aufruf vor dem Anfassen muss Hauptanwendung und Leiste treffen."""
    home, env, log = umgebung
    _altbestand(home)
    stub = home.parent / "stub-bin" / "pkill"
    init = home / ".local/share/crosswalk/app/crosswalk/__init__.py"
    stub.write_text(textwrap.dedent(f"""\
        #!/bin/sh
        if grep -q ALTBESTAND "{init}" 2>/dev/null; then stand=VORHER; else stand=NACHHER; fi
        muster=""
        for a in "$@"; do case "$a" in -*) ;; *) muster="$a";; esac; done
        printf 'PKILL %s\\t%s\\n' "$stand" "$muster" >> "{log}"
        exit 1
        """))
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    _lauf("install.sh", env)
    aufrufe = [z.split("\t", 1) for z in log.read_text().splitlines()
               if z.startswith("PKILL ")]
    vorher = [m for stand, m in aufrufe if stand == "PKILL VORHER"]
    assert vorher, (f"install.sh beendet keine laufende Instanz, bevor es den "
                    f"Programmordner anfasst (pkill-Aufrufe: {aufrufe})")
    for befehl in (BEFEHL_HAUPT, BEFEHL_LEISTE):
        assert any(re.search(m, befehl) for m in vorher), (
            f"Kein pkill-Muster vor dem Kopieren trifft „{befehl}“: {vorher}")
    # Darf die eigene Installation nicht treffen
    for m in vorher:
        assert not re.search(m, "bash install.sh"), (
            f"pkill-Muster {m!r} träfe das Installationsskript selbst")


def test_deinstallation_entfernt_alt_und_neu(umgebung):
    home, env, log = umgebung
    _altbestand(home)
    _lauf("install.sh", env)
    # Altbestand, der nach dem Update doch noch auftaucht (Sicherung
    # zurückgespielt, Hand-Kopie): Auch der muss weg.
    (home / APPS / f"{ALT_KENNUNG}.desktop").write_text(
        "[Desktop Entry]\nName=Crosswalk\n")
    _alter_autostart(home)
    _lauf("uninstall.sh", env)
    e = _eigene(home)
    assert e["apps"] == ["fremd.desktop"], f"Menü nach Deinstallation: {e['apps']}"
    assert e["autostart"] == ["fremd.desktop"], (
        f"Autostart nach Deinstallation: {e['autostart']}")
    assert e["symbole"] == [], f"Symbole nach Deinstallation: {e['symbole']}"
    _keine_verbote(log)
