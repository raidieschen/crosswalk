#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Baut die Crosswalk-Paketquelle (apt-Repository) unter ``--ziel``.

Aufruf:
    python3 packaging/apt/paketquelle.py --pakete ORDNER --ziel ORDNER
                                         [--schluessel FINGERABDRUCK]

- ``--pakete``: Ordner mit den .deb-Paketen. Erlaubt ist nur
  ``crosswalk`` (seit 1.0.8 trägt das Programm Paketquellen-Eintrag
  und Schlüssel selbst ein) – jedes fremde Paket bricht mit Fehler ab.
- ``--ziel``: Wurzel der Paketquelle. Es entstehen ``pool/main/c/crosswalk/``
  mit den Paketen sowie ``dists/stable/`` mit Packages-Dateien
  (binary-amd64, binary-arm64), DEP-11-Katalog und Symbolen und der
  Release-Datei.
- ``--schluessel``: Fingerabdruck des Signierschlüssels. Nur dann werden
  InRelease und Release.gpg erzeugt; gpg fragt bei Bedarf selbst über
  seinen Agenten – kein Kennwort im Skript. Ohne Angabe bleibt die
  Paketquelle unsigniert (Warnung auf stderr), gut zum Ausprobieren.

Werkzeuge: Python-Standardbibliothek, dpkg-deb, dpkg, gpg. Kein Netz.
Der Bau ist wiederholbar: gzip ohne Namen und Zeitstempel, tar mit
mtime 0 und root/root; einzig das Datum der Release-Datei läuft mit.
"""
from __future__ import annotations

import argparse
import email.utils
import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ERLAUBTE_PAKETE = ("crosswalk",)
KENNUNG = "de.f43.Crosswalk"
ARCHS = ("amd64", "arm64")
POOL_PFAD = "pool/main/c/crosswalk"
# Symbol-Tarballs: Ordnername → Kantenlänge der Quelldatei in
# icons/hicolor (…@2 = doppelte Dichte, also die nächstgrößere Datei).
SYMBOLE = {"64x64": 64, "128x128": 128, "64x64@2": 128, "128x128@2": 256}
SYMBOLNAME = f"crosswalk_{KENNUNG}.png"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


# ------------------------------------------------------------ Hilfen
def _felder(stanza: str) -> dict[str, str]:
    """Erste Ebene eines deb822-Absatzes als dict (Fortsetzungszeilen
    bleiben im Rohtext erhalten, hier interessieren nur Einzeiler)."""
    felder: dict[str, str] = {}
    for zeile in stanza.splitlines():
        if not zeile.strip() or zeile[:1] in (" ", "\t"):
            continue
        name, _, wert = zeile.partition(":")
        felder[name.strip()] = wert.strip()
    return felder


def _steuersatz(deb: Path) -> str:
    """Roher control-Absatz eines Pakets (dpkg-deb -f)."""
    return subprocess.run(
        ["dpkg-deb", "-f", str(deb)], check=True,
        capture_output=True, text=True).stdout.strip()


def _gzip_schreiben(roh: Path) -> None:
    """<roh>.gz ohne Namen und Zeitstempel – wiederholbarer Bau."""
    with open(str(roh) + ".gz", "wb") as datei:
        with gzip.GzipFile(filename="", mode="wb", fileobj=datei,
                           mtime=0) as g:
            g.write(roh.read_bytes())


def _tar_schreiben(pfad: Path, name: str, daten: bytes) -> None:
    """tar mit genau einer Datei, feste Zeit/Eigentümer – wiederholbar."""
    info = tarfile.TarInfo(name)
    info.size = len(daten)
    info.mtime = 0
    info.uid = info.gid = 0
    info.uname = info.gname = "root"
    info.mode = 0o644
    with tarfile.open(pfad, "w", format=tarfile.USTAR_FORMAT) as tar:
        tar.addfile(info, io.BytesIO(daten))


def _plain(wert: str) -> str:
    """YAML-Einfachskalar, wenn ungefährlich – sonst mit Anführungs-
    zeichen (JSON-Schreibweise ist gültiges YAML)."""
    if (re.fullmatch(r"[A-Za-z0-9][\w. +/@()€-]*", wert)
            and wert.lower() not in ("yes", "no", "true", "false",
                                     "null", "~", "on", "off")
            and not re.search(r":\s", wert)):
        return wert
    return json.dumps(wert, ensure_ascii=False)


# ------------------------------------------------------------ Pakete
def _pakete_lesen(ordner: Path) -> list[tuple[Path, dict[str, str], str]]:
    """Liest alle .deb im Ordner. Fremde Pakete → Abbruch (die Quelle
    enthält ausschließlich crosswalk)."""
    pakete = []
    for deb in sorted(ordner.glob("*.deb")):
        roh = _steuersatz(deb)
        felder = _felder(roh)
        name = felder.get("Package", "")
        if name not in ERLAUBTE_PAKETE:
            raise SystemExit(
                f"FEHLER: {deb.name} gehört nicht in die Paketquelle "
                f"(Paket „{name}“) – erlaubt: {', '.join(ERLAUBTE_PAKETE)}")
        for pflicht in ("Version", "Architecture", "Maintainer", "Description"):
            if pflicht not in felder:
                raise SystemExit(
                    f"FEHLER: {deb.name}: Steuerfeld {pflicht} fehlt")
        pakete.append((deb, felder, roh))
    if not pakete:
        raise SystemExit(f"FEHLER: keine .deb-Pakete in {ordner}")
    return pakete


def _neuestes_crosswalk(
        pakete: list[tuple[Path, dict[str, str], str]]) -> tuple[Path, dict[str, str], str]:
    """Das crosswalk-Paket mit der höchsten Version (dpkg vergleicht)."""
    kandidaten = [p for p in pakete if p[1]["Package"] == "crosswalk"]
    if not kandidaten:
        raise SystemExit("FEHLER: kein crosswalk-Paket im Ordner – ohne "
                         "das Programm kein AppStream-Katalog")
    neueste = kandidaten[0]
    for kandidat in kandidaten[1:]:
        if subprocess.run(
                ["dpkg", "--compare-versions", kandidat[1]["Version"],
                 "gt", neueste[1]["Version"]]).returncode == 0:
            neueste = kandidat
    return neueste


# ------------------------------------------------------------ Packages
def _packages_schreiben(dists: Path, pakete) -> None:
    strophen = []
    for deb, felder, roh in sorted(pakete, key=lambda p: p[1]["Package"]):
        daten = deb.read_bytes()
        strophen.append(
            roh + "\n"
            f"Filename: {POOL_PFAD}/{deb.name}\n"
            f"Size: {len(daten)}\n"
            f"MD5sum: {hashlib.md5(daten).hexdigest()}\n"
            f"SHA256: {hashlib.sha256(daten).hexdigest()}")
    text = "\n\n".join(strophen) + "\n"
    for arch in ARCHS:
        ordner = dists / "main" / f"binary-{arch}"
        ordner.mkdir(parents=True, exist_ok=True)
        packages = ordner / "Packages"
        packages.write_text(text, encoding="utf-8")
        _gzip_schreiben(packages)


# -------------------------------------------------------- DEP-11
def _lokalisiert(wurzel: ET.Element, tag: str) -> dict[str, str]:
    """Elemente ohne Sprache → „C“, mit xml:lang → der Sprache; „C“
    zuerst, Rest alphabetisch."""
    werte: dict[str, str] = {}
    for element in wurzel.findall(tag):
        sprache = element.get(XML_LANG, "C")
        werte[sprache] = " ".join("".join(element.itertext()).split())
    return dict(sorted(werte.items(), key=lambda p: (p[0] != "C", p[0])))


def _katalog_text(metainfo: Path, desktop: Path) -> str:
    """DEP-11-Katalog (YAML) aus Metainfo und Menüeintrag des Pakets."""
    wurzel = ET.parse(metainfo).getroot()
    typ = wurzel.get("type", "desktop-application")
    kennung = wurzel.findtext("id", KENNUNG).strip()
    namen = _lokalisiert(wurzel, "name")
    if "de" not in namen:
        namen["de"] = namen["C"]  # Programmname ist sprachfest
    zusammenfassung = _lokalisiert(wurzel, "summary")
    beschreibung: dict[str, str] = {}
    besch = wurzel.find("description")
    if besch is not None:
        for absatz in besch.findall("p"):
            sprache = absatz.get(XML_LANG, "C")
            text = " ".join("".join(absatz.itertext()).split())
            beschreibung[sprache] = f"<p>{text}</p>"
        beschreibung = dict(sorted(
            beschreibung.items(), key=lambda p: (p[0] != "C", p[0])))
    lizenz = wurzel.findtext("project_license", "").strip()
    entwickler_el = wurzel.find("developer")
    entwickler = (entwickler_el.findtext("name", "").strip()
                  if entwickler_el is not None else "")
    startbar = wurzel.findtext("launchable", f"{KENNUNG}.desktop").strip()
    adresse = ""
    for u in wurzel.findall("url"):
        if u.get("type") == "homepage":
            adresse = (u.text or "").strip()
    bewertung_el = wurzel.find("content_rating")
    bewertung = (bewertung_el.get("type", "oars-1.1")
                 if bewertung_el is not None else "oars-1.1")
    staende = [(r.get("version", ""), r.get("date", ""))
               for r in wurzel.findall("releases/release")]
    kategorien: list[str] = []
    for zeile in desktop.read_text(encoding="utf-8").splitlines():
        if zeile.startswith("Categories="):
            kategorien = [t for t in zeile.partition("=")[2].split(";") if t]

    z: list[str] = []
    # Führender Dokumentanfang: Ohne „---" erkennt AppStream die Datei
    # nicht als DEP-11-Katalog („No origin found") und entpackt das
    # Symbolarchiv nie – der Store zeigt dann kein Symbol.
    z.append("---")
    z.append("File: DEP-11")
    z.append("Version: '0.16'")
    z.append("Origin: crosswalk")
    z.append("---")
    z.append(f"Type: {_plain(typ)}")
    z.append(f"ID: {_plain(kennung)}")
    # „Package“ verbindet den Store-Eintrag mit dem Paket – ohne das
    # Feld kann der Store das Programm nicht deinstallieren.
    z.append("Package: crosswalk")
    z.append("Name:")
    for sprache, wert in namen.items():
        z.append(f"  {sprache}: {_plain(wert)}")
    z.append("Summary:")
    for sprache, wert in zusammenfassung.items():
        z.append(f"  {sprache}: {_plain(wert)}")
    z.append("Description:")
    for sprache, wert in beschreibung.items():
        z.append(f"  {sprache}: >-")
        z.append(f"      {wert}")
    z.append(f"ProjectLicense: {_plain(lizenz)}")
    z.append("Developer:")
    z.append(f"  C: {_plain(entwickler)}")
    z.append("Categories:")
    for kategorie in kategorien:
        z.append(f"  - {_plain(kategorie)}")
    z.append("Launchable:")
    z.append("  desktop-id:")
    z.append(f"    - {_plain(startbar)}")
    z.append("Url:")
    z.append(f"  homepage: {_plain(adresse)}")
    z.append("Icon:")
    z.append(f"  stock: {_plain(kennung)}")
    z.append("  cached:")
    for breite, dichte in ((64, 1), (128, 1), (64, 2), (128, 2)):
        z.append(f"    - name: {SYMBOLNAME}")
        z.append(f"      width: {breite}")
        # Ohne height verwirft appstreamcli das Symbol beim Laden.
        z.append(f"      height: {breite}")
        if dichte != 1:
            z.append(f"      scale: {dichte}")
    # Schema als Schlüssel, leere Map als Wert (DEP-11) – „type:" würde
    # als Schema „type" gelesen und die Altersfreigabe wäre unbekannt.
    z.append("ContentRating:")
    z.append(f"  {bewertung}: {{}}")
    z.append("Releases:")
    for version, datum in staende:
        z.append(f"  - version: '{version}'")
        z.append(f"    date: {datum}")
    return "\n".join(z) + "\n"


def _dep11_schreiben(dists: Path, pakete) -> None:
    """Katalog und Symbol-Tarballs aus dem neuesten crosswalk-Paket."""
    deb, _felder_dict, _roh = _neuestes_crosswalk(pakete)
    dep11 = dists / "main" / "dep11"
    dep11.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as auspack:
        subprocess.run(["dpkg-deb", "-x", str(deb), auspack], check=True)
        basis = Path(auspack)
        katalog = _katalog_text(
            basis / f"usr/share/metainfo/{KENNUNG}.metainfo.xml",
            basis / f"usr/share/applications/{KENNUNG}.desktop")
        for arch in ARCHS:
            yml = dep11 / f"Components-{arch}.yml"
            yml.write_text(katalog, encoding="utf-8")
            _gzip_schreiben(yml)
        for ordner, kante in SYMBOLE.items():
            symbol = (basis / f"usr/share/icons/hicolor/{kante}x{kante}"
                      f"/apps/{KENNUNG}.png").read_bytes()
            tar = dep11 / f"icons-{ordner}.tar"
            _tar_schreiben(tar, SYMBOLNAME, symbol)
            _gzip_schreiben(tar)


# ------------------------------------------------------------ Release
def _release_schreiben(dists: Path) -> None:
    """Release-Datei mit MD5Sum und SHA256 über alle Index-Dateien.
    Bewusst ohne Valid-Until: Die Quelle darf nach keiner Frist brechen,
    Aktualität stellt allein die Signatur eines Neubaus her."""
    dateien = sorted(
        p for p in dists.rglob("*")
        if p.is_file() and p.name not in ("Release", "InRelease", "Release.gpg"))
    z = [
        "Origin: Crosswalk",
        "Label: Crosswalk",
        "Suite: stable",
        "Codename: stable",
        f"Date: {email.utils.formatdate(usegmt=True)}",
        "Architectures: " + " ".join(ARCHS),
        "Components: main",
        "Description: Crosswalk package repository",
        "MD5Sum:",
    ]
    for p in dateien:
        daten = p.read_bytes()
        rel = p.relative_to(dists).as_posix()
        z.append(f" {hashlib.md5(daten).hexdigest()} {len(daten):16d} {rel}")
    z.append("SHA256:")
    for p in dateien:
        daten = p.read_bytes()
        rel = p.relative_to(dists).as_posix()
        z.append(f" {hashlib.sha256(daten).hexdigest()} {len(daten):16d} {rel}")
    (dists / "Release").write_text("\n".join(z) + "\n", encoding="utf-8")


def _signieren(dists: Path, fingerabdruck: str) -> None:
    """InRelease (Klartext-Signatur) und Release.gpg (losgelöst, ASCII).
    Das Kennwort kennt nur gpg selbst – das Skript reicht nichts durch."""
    release = dists / "Release"
    subprocess.run(
        ["gpg", "--local-user", fingerabdruck, "--digest-algo", "SHA512",
         "--output", str(dists / "InRelease"), "--clearsign", str(release)],
        check=True)
    subprocess.run(
        ["gpg", "--local-user", fingerabdruck, "--digest-algo", "SHA512",
         "--armor", "--detach-sign", "--output", str(dists / "Release.gpg"),
         str(release)],
        check=True)


# ------------------------------------------------------------ Ablauf
def _argumente(argv) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Baut die Crosswalk-Paketquelle (pool + dists).")
    parser.add_argument("--pakete", required=True, type=Path,
                        help="Ordner mit den .deb-Paketen")
    parser.add_argument("--ziel", required=True, type=Path,
                        help="Wurzel der Paketquelle (wird neu aufgebaut)")
    parser.add_argument("--schluessel", metavar="FINGERABDRUCK", default=None,
                        help="Signierschlüssel; ohne Angabe bleibt die Quelle "
                             "unsigniert")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = _argumente(argv)
    pakete = _pakete_lesen(args.pakete)
    ziel = args.ziel
    # Nur das neu aufbauen, was dieses Skript selbst angelegt hat.
    shutil.rmtree(ziel / "dists", ignore_errors=True)
    shutil.rmtree(ziel / "pool", ignore_errors=True)
    dists = ziel / "dists" / "stable"
    pool = ziel / POOL_PFAD
    pool.mkdir(parents=True, exist_ok=True)
    for deb, _felder_dict, _roh in pakete:
        ziel_deb = pool / deb.name
        shutil.copyfile(deb, ziel_deb)
        ziel_deb.chmod(0o644)
    _packages_schreiben(dists, pakete)
    _dep11_schreiben(dists, pakete)
    _release_schreiben(dists)
    if args.schluessel:
        _signieren(dists, args.schluessel)
    else:
        print("Warnung: ohne --schluessel bleibt die Paketquelle "
              "unsigniert (kein InRelease/Release.gpg) – nur zum "
              "Ausprobieren gedacht.", file=sys.stderr)
    print(f"Paketquelle gebaut: {ziel}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as exc:
        print(f"FEHLER: Werkzeug-Aufruf fehlgeschlagen: {exc.cmd}",
              file=sys.stderr)
        sys.exit(1)
