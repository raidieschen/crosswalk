"""Abnahmetests Crosswalk 1.0.7, Nachtrag 2 – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befund (Stefan, 15.12.2026, Praxistest der Paketquelle): Im Software-Store
erscheint Crosswalk mit Namen und Beschreibung, aber ohne Symbol.

Ursache (vom Prüfer nachgestellt, AppStream 1.0.2, GNOME Software 46):

1. Dem Katalog fehlt der YAML-Dokumentanfang ``---`` in der ersten Zeile.
   AppStream findet dann die Herkunft nicht („No origin found for file …“)
   und entpackt das Symbolarchiv nicht. Name und Beschreibung liest es
   trotzdem – darum fiel es nicht auf.
2. Den Symbolen fehlt ``height``; ``appstreamcli`` verwirft sie.
3. ``ContentRating: type: oars-1.1`` wird als Schema „type“ gelesen.

Lücke beim Prüfer: Der Auftrag 1.0.7 nannte 1 und 2 nicht, und der
Ende-zu-Ende-Test prüfte nur, dass apt die Symbole LÄDT – nicht, dass
AppStream sie ENTPACKT.

Werkzeuge: ``dpkg-deb`` (Pflicht); ``appstreamcli`` und ``unshare``
(sonst werden die beiden Werkzeug-Tests übersprungen). Am echten System
wird nichts verändert: Der Entpack-Test läuft in einem eigenen
Mount-Namensraum mit leerem ``/var/lib`` und ``/var/cache``.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tarfile

import pytest

from test_abnahme_paketquelle import (  # noqa: F401  (Fixtures)
    ARCHS, KENNUNG, SYMBOLNAME, WURZEL, _dists, _katalog, pakete, repo,
)

LISTEN_NAME = "crosswalk.f43.de_apt_dists_stable_main_dep11_"
ENV = dict(os.environ, LC_ALL="C.UTF-8")


# ============================================================== Katalog
@pytest.mark.parametrize("arch", ARCHS)
def test_katalog_beginnt_mit_dokumentanfang(repo, arch):
    """Ohne ``---`` in Zeile 1 findet AppStream ``Origin`` nicht."""
    zeilen = _katalog(repo, arch).splitlines()
    assert zeilen[0] == "---", f"Erste Zeile ist „{zeilen[0]}“, erwartet „---“"
    assert zeilen.count("---") == 2, "Genau zwei YAML-Dokumente: Kopf und Crosswalk"
    kopf = zeilen[1:zeilen.index("---", 1)]
    assert "File: DEP-11" in kopf
    assert "Origin: crosswalk" in kopf, (
        "Origin ohne Anführungszeichen – AppStream übernimmt sie sonst in den Ordnernamen")


def test_symbole_mit_breite_und_hoehe(repo):
    block = re.search(r"^  cached:\n((?:    .*\n)+)", _katalog(repo), re.MULTILINE)
    assert block, "Abschnitt Icon/cached fehlt"
    eintraege = [e for e in re.split(r"^    - ", block.group(1), flags=re.MULTILINE) if e]
    assert len(eintraege) == 4
    gefunden = set()
    for e in eintraege:
        f = dict(re.findall(r"^\s*(\w+): (\S+)\s*$", e, re.MULTILINE))
        assert f.get("name") == SYMBOLNAME
        assert f.get("height") == f.get("width"), f"height fehlt oder ≠ width: {f}"
        gefunden.add((int(f["width"]), int(f.get("scale", 1))))
    assert gefunden == {(64, 1), (128, 1), (64, 2), (128, 2)}


def test_altersfreigabe_nach_dep11(repo):
    block = re.search(r"^ContentRating:\n((?:  .*\n)+)", _katalog(repo), re.MULTILINE)
    assert block and block.group(1).strip() == "oars-1.1: {}", (
        f"ContentRating: {block.group(1).strip() if block else 'fehlt'} – "
        "erwartet „oars-1.1: {}“")


# ============================================================ AppStream
def test_appstream_versteht_katalog(repo, tmp_path):
    """AppStream selbst liest den Katalog und gibt ihn als XML zurück."""
    cli = shutil.which("appstreamcli")
    if not cli:
        pytest.skip("appstreamcli fehlt – Prüfer führt den Test aus")
    xml = tmp_path / "katalog.xml"
    r = subprocess.run([cli, "convert", str(
        _dists(repo) / "main/dep11/Components-amd64.yml"), str(xml)],
        capture_output=True, text=True, env=ENV)
    assert r.returncode == 0, r.stdout + r.stderr
    text = xml.read_text(encoding="utf-8")
    assert 'origin="crosswalk"' in text
    assert re.search(r'<icon type="cached" width="64" height="64">', text), (
        "AppStream sieht kein Symbol 64×64 mit Breite und Höhe")
    assert '<content_rating type="oars-1.1"' in text, "Altersfreigabe nicht erkannt"


def test_store_bekommt_symbol(repo, tmp_path):
    """Kern des Befunds: Was apt lädt, muss AppStream auch entpacken.
    Nachgestellt wird der Schritt nach ``apt update``."""
    cli, unshare = shutil.which("appstreamcli"), shutil.which("unshare")
    if not (cli and unshare):
        pytest.skip("appstreamcli/unshare fehlen – Prüfer führt den Test aus")
    ns = [unshare, "--mount"] if os.geteuid() == 0 else [
        unshare, "--user", "--map-root-user", "--mount"]
    lib, cache = tmp_path / "lib", tmp_path / "cache"
    listen = lib / "apt" / "lists"
    listen.mkdir(parents=True)
    cache.mkdir()
    probe = subprocess.run(
        [*ns, "sh", "-c", 'mount --bind "$1" /var/lib', "sh", str(lib)],
        capture_output=True, text=True)
    if probe.returncode != 0:
        pytest.skip(f"Kein eigener Mount-Namensraum möglich: {probe.stderr.strip()}")
    for name in ("Components-amd64.yml.gz", "icons-64x64.tar.gz"):
        shutil.copyfile(_dists(repo) / "main/dep11" / name, listen / (LISTEN_NAME + name))
    r = subprocess.run(
        [*ns, "sh", "-ec",
         'mount --bind "$1" /var/lib; mount --bind "$2" /var/cache; '
         f'"$3" refresh-cache --force; "$3" dump {KENNUNG}',
         "sh", str(lib), str(cache), cli],
        capture_output=True, text=True, env=ENV, timeout=120)
    ausgabe = r.stdout + r.stderr
    assert "No origin found" not in ausgabe, f"AppStream findet Origin nicht:\n{ausgabe[-800:]}"
    assert r.returncode == 0, ausgabe[-1500:]
    symbol = lib / "swcatalog/icons/crosswalk/64x64" / SYMBOLNAME
    assert symbol.is_file(), "AppStream hat das Symbol nicht entpackt – im Store fehlt es"
    with tarfile.open(_dists(repo) / "main/dep11/icons-64x64.tar") as tar:
        assert symbol.read_bytes() == tar.extractfile(SYMBOLNAME).read()
    assert re.search(r'<icon type="cached"[^>]*height="64"', r.stdout), (
        "AppStream verwirft das Symbol beim Laden des Katalogs")


# ================================================================= Doku
def test_doku_nennt_fallen():
    text = " ".join((WURZEL / "docs" / "PAKETQUELLE.md").read_text(encoding="utf-8").split())
    assert "/var/lib/swcatalog/icons/crosswalk/64x64/" in text, (
        "PAKETQUELLE.md: Gegenprobe, ob das Symbol auf dem Rechner angekommen ist")
    assert re.search(r"nicht neu bauen|nie neu bauen", text), (
        "PAKETQUELLE.md: bereits veröffentlichte Pakete nicht neu bauen "
        "(gleiche Version, andere Prüfsumme)")
