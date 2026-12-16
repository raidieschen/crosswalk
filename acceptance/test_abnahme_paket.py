"""Abnahmetests Crosswalk 1.0.4 – Debian-Paket (Lieferung 1) – gestellt
vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Auftrag (Stefan, 01.12.2026): Crosswalk wird als .deb ausgeliefert –
Doppelklick, Installation über den Software-Store. Paketversion
``<__version__>-<Revision>``, für diese Lieferung ``1.0.4-1``.

Die Tests bauen das Paket mit dem echten ``packaging/deb/build.sh`` in
einen Testordner und prüfen das Ergebnis mit ``dpkg-deb``.

Keine automatische Ablösung einer Benutzer-Installation (Entscheidung
Stefan, 01.12.2026): Wer mit ``install.sh`` installiert hat, entfernt das
vorher mit ``uninstall.sh``. ``install.sh`` verweigert sich neben dem Paket.

1.0.8 (Prüfer): Ein Paket statt zwei – README nennt wieder die Paketdatei
von crosswalk selbst; Quell-Eintrag, Schlüssel und lintian-Ausnahme sind
erlaubte Paketdateien (Einzelheiten in test_abnahme_paketquelle).

1.0.7 (Prüfer): ``usr/lib/crosswalk/VERSION`` ist im Programmordner erlaubt
(test_programmordner_entspricht_der_quelle, siehe test_abnahme_neustart).

1.0.5 (Prüfer): Handbuchseiten als erlaubte Paketdateien ergänzt; die
übrigen Paket-Anforderungen 1.0.5 stehen in test_abnahme_paketpflege.
"""
from __future__ import annotations

import configparser
import hashlib
import os
import re
import shutil
import stat
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

import crosswalk
from test_abnahme_installation import umgebung  # noqa: F401  (Fixture)
from test_abnahme_veroeffentlichung import _treffer

WURZEL = Path(__file__).resolve().parent.parent
BAU = WURZEL / "packaging" / "deb" / "build.sh"
REVISION = "1"
PROGRAMM = "/usr/bin/crosswalk"
KENNUNG = "de.f43.Crosswalk"
GROESSEN = (16, 24, 32, 48, 64, 128, 256, 512)

PFLICHT_ABHAENGIG = (
    "python3", "python3-gi", "gir1.2-gtk-4.0", "gir1.2-adw-1",
    "gir1.2-ayatanaappindicator3-0.1", "adwaita-icon-theme",
    "python3-watchdog", "dconf-cli",
)
ERLAUBTE_WURZELN = (
    "usr/bin/crosswalk",
    "usr/lib/crosswalk/",
    "usr/lib/sysctl.d/60-crosswalk-inotify.conf",
    "usr/share/applications/de.f43.Crosswalk.desktop",
    "usr/share/icons/hicolor/",
    "usr/share/metainfo/de.f43.Crosswalk.metainfo.xml",
    "usr/share/doc/crosswalk/",
    "usr/share/crosswalk/",
    # 1.0.5: Handbuchseiten (test_abnahme_paketpflege)
    "usr/share/man/man1/crosswalk.1.gz",
    "usr/share/man/de/man1/crosswalk.1.gz",
    # 1.0.8: eigene Paketquelle im selben Paket (test_abnahme_paketquelle)
    "etc/apt/sources.list.d/crosswalk.sources",
    "etc/apt/keyrings/crosswalk.asc",
    "usr/share/lintian/overrides/crosswalk",
)


# ============================================================ Paket bauen
def _dpkg_deb() -> str:
    pfad = shutil.which("dpkg-deb")
    if not pfad:
        pytest.fail("dpkg-deb fehlt in der Prüfumgebung (Paket „dpkg“)")
    return pfad


def _bauen(ziel: Path) -> Path:
    _dpkg_deb()
    r = subprocess.run(["bash", str(BAU), str(ziel)], cwd=WURZEL,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, f"build.sh fehlgeschlagen:\n{r.stdout}\n{r.stderr}"
    pakete = sorted(ziel.glob("*.deb"))
    assert len(pakete) == 1, f"Erwartet genau ein .deb in {ziel}: {pakete}"
    return pakete[0]


@pytest.fixture(scope="module")
def deb(tmp_path_factory) -> Path:
    if not BAU.is_file():
        pytest.fail("packaging/deb/build.sh fehlt")
    return _bauen(tmp_path_factory.mktemp("dist"))


@pytest.fixture(scope="module")
def inhalt(deb, tmp_path_factory) -> Path:
    ziel = tmp_path_factory.mktemp("paketinhalt")
    subprocess.run([_dpkg_deb(), "-x", str(deb), str(ziel)], check=True)
    return ziel


@pytest.fixture(scope="module")
def steuer(deb, tmp_path_factory) -> Path:
    ziel = tmp_path_factory.mktemp("steuerdaten")
    subprocess.run([_dpkg_deb(), "-e", str(deb), str(ziel)], check=True)
    return ziel


@pytest.fixture(scope="module")
def liste(deb) -> list[tuple[str, str, str]]:
    """(Rechte, Besitzer, Pfad ohne führendes ./) je Eintrag."""
    aus = subprocess.run([_dpkg_deb(), "-c", str(deb)], check=True,
                         capture_output=True, text=True).stdout
    eintraege = []
    for zeile in aus.splitlines():
        teile = zeile.split(None, 5)
        pfad = teile[5].split(" -> ")[0]
        eintraege.append((teile[0], teile[1], pfad.removeprefix("./")))
    return eintraege


def _feld(deb: Path, name: str) -> str:
    return subprocess.run([_dpkg_deb(), "-f", str(deb), name], check=True,
                          capture_output=True, text=True).stdout.strip()


def _desktop(pfad: Path) -> dict[str, str]:
    cp = configparser.RawConfigParser(strict=False)
    cp.optionxform = str
    cp.read(pfad, encoding="utf-8")
    assert cp.has_section("Desktop Entry"), f"{pfad.name}: kein [Desktop Entry]"
    return dict(cp["Desktop Entry"])


# ======================================================= Bau und Version
def test_bauskript_und_revision_vorhanden():
    assert BAU.is_file(), "packaging/deb/build.sh fehlt"
    rev = WURZEL / "packaging" / "deb" / "REVISION"
    assert rev.is_file(), "packaging/deb/REVISION fehlt"
    assert rev.read_text().strip() == REVISION, (
        f"REVISION ist „{rev.read_text().strip()}“, erwartet {REVISION}")


def test_dateiname_und_paketversion(deb):
    soll = f"crosswalk_{crosswalk.__version__}-{REVISION}_all.deb"
    assert deb.name == soll, f"Paketdatei heißt {deb.name}, erwartet {soll}"
    assert _feld(deb, "Package") == "crosswalk"
    assert _feld(deb, "Version") == f"{crosswalk.__version__}-{REVISION}", (
        "Paketversion = __version__ + Debian-Revision")
    assert _feld(deb, "Architecture") == "all"


def test_pflichtfelder(deb):
    assert "Stefan Fehr" in _feld(deb, "Maintainer")
    assert re.search(r"<[^@>\s]+@[^>\s]+>", _feld(deb, "Maintainer")), (
        "Maintainer braucht eine Adresse in <…>")
    assert _feld(deb, "Homepage") == "https://crosswalk.f43.de"
    assert _feld(deb, "Section") == "utils"
    assert _feld(deb, "Priority") == "optional"
    beschreibung = _feld(deb, "Description").splitlines()
    assert len(beschreibung) >= 2, "Description braucht Kurz- und Langtext"
    assert not re.search(r"\bsync", " ".join(beschreibung), re.IGNORECASE), (
        "Backup-Werkzeug, kein Sync (Grundsatz 25.11.2026)")


def _namen(feld: str) -> set[str]:
    return {teil.split("(")[0].strip() for teil in feld.split(",") if teil.strip()}


def test_abhaengigkeiten(deb):
    depends = _namen(_feld(deb, "Depends"))
    fehlend = [p for p in PFLICHT_ABHAENGIG if p not in depends]
    assert not fehlend, f"Depends ohne: {fehlend}"
    assert re.search(r"python3 \(>= 3\.12\)", _feld(deb, "Depends")), (
        "python3 (>= 3.12) – geprüft wird auf Ubuntu 24.04")
    empfohlen = _namen(_feld(deb, "Recommends")) | depends
    assert "pkexec" in empfohlen, "pkexec gehört mindestens in Recommends"


def test_bauen_ist_wiederholbar(deb, liste, tmp_path):
    zweites = _bauen(tmp_path)
    assert zweites.name == deb.name
    aus = subprocess.run([_dpkg_deb(), "-c", str(zweites)], check=True,
                         capture_output=True, text=True).stdout
    pfade = sorted(z.split(None, 5)[5].removeprefix("./") for z in aus.splitlines())
    assert pfade == sorted(p for _, _, p in liste), "Zweiter Bau liefert anderen Inhalt"


# ============================================================ Dateiliste
def test_pflichtdateien(liste):
    pfade = {p for _, _, p in liste}
    soll = [
        "usr/bin/crosswalk",
        "usr/lib/crosswalk/crosswalk/__init__.py",
        "usr/lib/crosswalk/crosswalk/__main__.py",
        "usr/share/applications/de.f43.Crosswalk.desktop",
        "usr/share/metainfo/de.f43.Crosswalk.metainfo.xml",
        "usr/lib/sysctl.d/60-crosswalk-inotify.conf",
        "usr/share/doc/crosswalk/copyright",
        "usr/share/crosswalk/README.md",
        "usr/share/crosswalk/CHANGELOG.md",
        "usr/share/crosswalk/LICENSE",
    ]
    soll += [f"usr/lib/crosswalk/crosswalk/locale/{s}/LC_MESSAGES/crosswalk.mo"
             for s in ("en", "fr", "es")]
    soll += [f"usr/share/icons/hicolor/{g}x{g}/apps/{KENNUNG}.png" for g in GROESSEN]
    fehlend = [p for p in soll if p not in pfade]
    assert not fehlend, f"Im Paket fehlen: {fehlend}"


def test_keine_fremden_dateien(liste):
    fremd = []
    for rechte, _, pfad in liste:
        if rechte.startswith("d") or not pfad:
            continue
        if not pfad.startswith(ERLAUBTE_WURZELN):
            fremd.append(pfad)
        if re.search(r"__pycache__|\.pyc$|(^|/)tests/|(^|/)acceptance/|/docs/", pfad):
            fremd.append(pfad)
    assert not fremd, f"Gehört nicht ins Paket: {sorted(set(fremd))}"


def test_rechte_und_besitzer(liste):
    falsch = []
    for rechte, besitzer, pfad in liste:
        if besitzer != "root/root":
            falsch.append(f"{pfad}: Besitzer {besitzer}")
        if rechte.startswith("d"):
            soll = "drwxr-xr-x"
        elif pfad == "usr/bin/crosswalk":
            soll = "-rwxr-xr-x"
        else:
            soll = "-rw-r--r--"
        if rechte != soll:
            falsch.append(f"{pfad}: {rechte} statt {soll}")
    assert not falsch, "Rechte/Besitzer:\n" + "\n".join(falsch[:20])


def test_programmordner_entspricht_der_quelle(inhalt):
    quelle = WURZEL / "crosswalk"
    abweichend = []
    for datei in sorted(quelle.rglob("*")):
        if not datei.is_file() or "__pycache__" in datei.parts or datei.suffix == ".pyc":
            continue
        rel = datei.relative_to(WURZEL)
        im_paket = inhalt / "usr/lib/crosswalk" / rel
        if not im_paket.is_file():
            abweichend.append(f"fehlt: {rel}")
        elif hashlib.sha256(im_paket.read_bytes()).digest() != hashlib.sha256(datei.read_bytes()).digest():
            abweichend.append(f"anders: {rel}")
    zusatz = [str(p.relative_to(inhalt / "usr/lib/crosswalk"))
              for p in (inhalt / "usr/lib/crosswalk").rglob("*")
              if p.is_file() and not (WURZEL / p.relative_to(inhalt / "usr/lib/crosswalk")).is_file()
              # 1.0.7 (Prüfer): Programmversion für den Selbst-Neustart
              and p.relative_to(inhalt / "usr/lib/crosswalk").as_posix() != "VERSION"]
    assert not abweichend and not zusatz, (
        f"Programmordner ≠ Quelle: {abweichend[:10]} Zusätzlich: {zusatz[:10]}")


def test_symbole_entsprechen_der_quelle(inhalt):
    for g in GROESSEN:
        rel = f"{g}x{g}/apps/{KENNUNG}.png"
        assert (inhalt / "usr/share/icons/hicolor" / rel).read_bytes() == \
            (WURZEL / "icons/hicolor" / rel).read_bytes(), f"Symbol {rel} weicht ab"


def test_dokumente_entsprechen_der_quelle(inhalt):
    for name in ("README.md", "CHANGELOG.md", "LICENSE"):
        assert (inhalt / "usr/share/crosswalk" / name).read_bytes() == \
            (WURZEL / name).read_bytes(), f"{name} im Paket weicht von der Quelle ab"


def test_keine_privaten_angaben(inhalt, steuer):
    """Gerätenamen aus dem Praxishaushalt (gleiche Liste wie
    test_abnahme_veroeffentlichung), Heimnetz-Adressen, Home-Pfade."""
    muster = re.compile(r"172\.30\.|192\.168\.|/home/[a-z]", re.IGNORECASE)
    funde = []
    for wurzel in (inhalt, steuer):
        for p in wurzel.rglob("*"):
            if not p.is_file():
                continue
            text = p.read_bytes().decode("utf-8", "replace")
            if _treffer(text) or muster.search(text):
                funde.append(str(p.relative_to(wurzel)))
    assert not funde, f"Private Angaben im Paket: {funde}"


# ======================================================== Starter und Menü
def test_starter_startet_das_paket(inhalt, tmp_path):
    text = (inhalt / "usr/bin/crosswalk").read_text()
    assert text.startswith("#!/bin/sh") or text.startswith("#!/usr/bin/env bash") \
        or text.startswith("#!/bin/bash"), "Starter ohne Shebang"
    assert "/usr/lib/crosswalk" in text, "Starter setzt den Programmordner nicht"
    assert "/usr/bin/python3" in text, (
        "Starter ruft /usr/bin/python3 ausdrücklich auf (keine fremde Python-Umgebung)")
    assert "last_start.log" in text, "Fehlerausgaben gehören in last_start.log"
    # Funktionsprobe: derselbe Starter, auf den entpackten Ordner umgebogen.
    probe = tmp_path / "crosswalk-probe"
    probe.write_text(text.replace("/usr/lib/crosswalk", str(inhalt / "usr/lib/crosswalk")))
    probe.chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    env = {"HOME": str(home), "PATH": os.environ["PATH"], "LANG": "C.UTF-8"}
    r = subprocess.run([str(probe), "--version"], env=env, capture_output=True,
                       text=True, timeout=60)
    assert r.stdout.strip() == f"Crosswalk {crosswalk.__version__}", (
        f"Starter liefert „{r.stdout.strip()}“ / {r.stderr.strip()[-300:]}")


def test_menueintrag(inhalt):
    e = _desktop(inhalt / "usr/share/applications/de.f43.Crosswalk.desktop")
    assert e.get("Type") == "Application"
    assert e.get("Name") == "Crosswalk"
    assert e.get("Exec", "").split()[0] == PROGRAMM, f"Exec={e.get('Exec')}"
    assert "--show" in e.get("Exec", "")
    assert e.get("Icon") == KENNUNG
    assert e.get("StartupWMClass") == KENNUNG
    assert "sync" not in e.get("Keywords", "").lower(), "Suchwort „sync“ (C13-Rest)"
    assert "backup" in e.get("Keywords", "").lower()



def test_metainfo(inhalt):
    wurzel = ET.parse(inhalt / "usr/share/metainfo/de.f43.Crosswalk.metainfo.xml").getroot()
    assert wurzel.tag == "component" and wurzel.get("type") == "desktop-application"
    assert wurzel.findtext("id") == KENNUNG
    assert wurzel.findtext("project_license") == "GPL-3.0-or-later"
    assert wurzel.findtext("metadata_license"), "metadata_license fehlt"
    assert wurzel.findtext("name") == "Crosswalk"
    assert wurzel.findtext("summary"), "summary fehlt"
    assert wurzel.find("description") is not None, "description fehlt"
    starter = wurzel.find("launchable")
    assert starter is not None and starter.get("type") == "desktop-id" and \
        starter.text == "de.f43.Crosswalk.desktop"
    urls = {u.get("type"): u.text for u in wurzel.findall("url")}
    assert urls.get("homepage") == "https://crosswalk.f43.de"
    assert wurzel.find("content_rating") is not None, "content_rating fehlt"
    versionen = [r.get("version") for r in wurzel.findall("releases/release")]
    assert versionen and versionen[0] == crosswalk.__version__, (
        f"Neueste release in metainfo: {versionen[:1]}, erwartet {crosswalk.__version__}")
    assert "sync" not in ET.tostring(wurzel, encoding="unicode").lower()


def test_systemgrenze_wird_mitgeliefert(inhalt):
    from crosswalk import syslimits
    text = (inhalt / "usr/lib/sysctl.d/60-crosswalk-inotify.conf").read_text()
    werte = dict(re.findall(r"^\s*([a-z_.]+)\s*=\s*(\d+)\s*$", text, re.MULTILINE))
    assert werte.get("fs.inotify.max_user_watches") == str(syslimits.ZIEL_WATCHES)
    assert werte.get("fs.inotify.max_user_instances") == str(syslimits.ZIEL_INSTANZEN)
    assert syslimits.SYSCTL_DATEI.name == "60-crosswalk-inotify.conf", (
        "Gleicher Dateiname wie die App – eine Datei in /etc ersetzt dann die des Pakets")


def test_paketskripte(steuer):
    postinst = steuer / "postinst"
    assert postinst.is_file(), "DEBIAN/postinst fehlt"
    assert postinst.stat().st_mode & stat.S_IXUSR, "postinst nicht ausführbar"
    text = postinst.read_text()
    assert re.search(r"^\s*set -e\b", text, re.MULTILINE), "postinst ohne set -e"
    assert "sysctl --system" in text, "postinst lädt die Systemgrenze nicht"
    for name in ("preinst", "postinst", "prerm", "postrm"):
        p = steuer / name
        if not p.is_file():
            continue
        t = p.read_text()
        assert "/home" not in t and "$HOME" not in t, (
            f"{name}: Paketskripte fassen keine Benutzerordner an")
        assert not re.search(r"\b(pkill|killall|kill)\b", t), (
            f"{name}: Paketskripte beenden keine laufenden Programme")


def test_copyright(inhalt):
    text = (inhalt / "usr/share/doc/crosswalk/copyright").read_text()
    assert text.startswith("Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/")
    assert "GPL-3.0-or-later" in text
    assert "Stefan Fehr" in text


# ================================================= Autostart der App selbst
def test_autostart_im_paket(monkeypatch, tmp_path):
    from crosswalk import autostart
    monkeypatch.setattr(autostart, "AUTOSTART_DIR", tmp_path)
    monkeypatch.setattr(autostart, "DESKTOP_FILE", tmp_path / "de.f43.Crosswalk.desktop")
    monkeypatch.setattr(autostart, "DESKTOP_FILE_ALT", tmp_path / "crosswalk.desktop")
    monkeypatch.setattr(autostart, "laeuft_aus_paket", lambda: True)
    autostart.enable()
    e = _desktop(tmp_path / "de.f43.Crosswalk.desktop")
    assert e["Exec"] == f"{PROGRAMM} --hidden"
    assert e.get("TryExec") == PROGRAMM


def test_quelltext_laeuft_nicht_als_paket():
    from crosswalk import autostart
    assert autostart.PAKET_PROGRAMM == PROGRAMM
    assert autostart.laeuft_aus_paket() is False, (
        "Aus dem Quellordner gestartet gilt nicht als Paket")


def test_hilfe_findet_doku_im_paket():
    text = (WURZEL / "crosswalk/gui/pages.py").read_text(encoding="utf-8")
    rumpf = text.split("def find_doc", 1)[1].split("\ndef ", 1)[0]
    assert "/usr/share/crosswalk" in rumpf, (
        "find_doc sucht README/CHANGELOG nicht in /usr/share/crosswalk")


# ================================================ install.sh neben dem Paket
def test_install_sh_verweigert_neben_dem_paket(umgebung):
    home, env, _log = umgebung
    stub = Path(env["PATH"].split(":")[0]) / "dpkg-query"
    stub.write_text("#!/bin/sh\nprintf 'install ok installed'\nexit 0\n")
    stub.chmod(0o755)
    r = subprocess.run(["bash", str(WURZEL / "install.sh")], env=env, cwd=home,
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
    assert r.returncode != 0, "install.sh läuft trotz installiertem Paket"
    assert "Paket" in (r.stdout + r.stderr)
    assert not (home / ".local/bin/crosswalk").exists()
    assert not (home / ".local/share/applications/de.f43.Crosswalk.desktop").exists()


# ================================================================= Doku
def test_readme_beschreibt_das_paket():
    text = (WURZEL / "README.md").read_text(encoding="utf-8")
    abschnitt = text.split("## Installation", 1)[1].split("\n## ", 1)[0]
    # 1.0.8 (Prüfer): ein Paket, ein Download.
    datei = f"crosswalk_{crosswalk.__version__}-{REVISION}_all.deb"
    assert datei in abschnitt, f"README/Installation nennt {datei} nicht"
    assert f"sha256sum {datei}" in abschnitt, "README: Prüfsumme genau dieser Datei"
    assert re.search(r"(?<!un)install\.sh", abschnitt), "Installation aus dem Quelltext bleibt beschrieben"
    assert "uninstall.sh" in abschnitt, (
        "Wer mit install.sh installiert hat, entfernt das vor dem Paket mit uninstall.sh")
    assert "0.2.13" not in abschnitt, "Veraltete Paketangabe im Abschnitt Installation"


def test_changelog_nennt_paketversion():
    text = (WURZEL / "CHANGELOG.md").read_text(encoding="utf-8")
    eintrag = text.split(f"## {crosswalk.__version__}", 1)[1].split("\n## ", 1)[0]
    assert f"{crosswalk.__version__}-{REVISION}" in eintrag


def test_bauergebnis_ist_nicht_im_quelltext():
    funde = [str(p.relative_to(WURZEL)) for p in WURZEL.rglob("*.deb")
             if ".git" not in p.parts]
    assert not funde, f"Gebaute Pakete gehören nicht in den Quelltext: {funde}"
    assert "dist/" in (WURZEL / ".gitignore").read_text()
