"""Abnahmetests Crosswalk 1.0.7 – eigene Paketquelle – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befund (Stefan, 10.12.2026): Ein per Doppelklick installiertes Paket lässt
sich nach einem Neustart des Software-Stores dort nicht mehr entfernen –
der Store kann die Metainfo-Datei keinem Paket zuordnen („nothing
adopted“). Die Zuordnung liefert erst der AppStream-Katalog einer
Paketquelle (Feld ``Package``).

Festlegungen (Stefan, 10./11.12.2026):
- Paketquelle unter ``https://crosswalk.f43.de/apt``.
- Quell-Eintrag und Schlüssel kommen in ein eigenes Paket
  ``crosswalk-apt-source`` (Debian-Regel: nur Pakete „*-apt-source“ dürfen
  Paketquellen eintragen; lintian „package-installs-apt-sources“).
- Signiert wird nur bei Stefan; der private Schlüssel verlässt seinen
  Rechner nie. Im Quelltext liegt nur der öffentliche Schlüssel.

Werkzeuge: ``dpkg-deb`` und ``dpkg`` (Pflicht); ``gpg``, ``gpgv``,
``apt-get`` (Ende-zu-Ende-Test, sonst übersprungen); ``yaml`` (PyYAML,
sonst vereinfachte Katalogprüfung).
"""
from __future__ import annotations

import base64
import email.utils
import gzip
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

import crosswalk

WURZEL = Path(__file__).resolve().parent.parent
APT = WURZEL / "packaging" / "apt"
QUELLE = WURZEL / "packaging" / "apt-source"
SKRIPT = APT / "paketquelle.py"
BAU_PROGRAMM = WURZEL / "packaging" / "deb" / "build.sh"
BAU_QUELLE = QUELLE / "build.sh"
KENNUNG = "de.f43.Crosswalk"
URL = "https://crosswalk.f43.de/apt"
SCHLUESSEL_PFAD = "/etc/apt/keyrings/crosswalk.asc"
QUELL_PFAD = "/etc/apt/sources.list.d/crosswalk.sources"
ARCHS = ("amd64", "arm64")
SYMBOLE = {"64x64": 64, "128x128": 128, "64x64@2": 128, "128x128@2": 256}
SYMBOLNAME = f"crosswalk_{KENNUNG}.png"


def _dpkg_deb() -> str:
    pfad = shutil.which("dpkg-deb")
    if not pfad:
        pytest.fail("dpkg-deb fehlt in der Prüfumgebung")
    return pfad


def _feld(deb: Path, name: str) -> str:
    return subprocess.run([_dpkg_deb(), "-f", str(deb), name], check=True,
                          capture_output=True, text=True).stdout.strip()


def _bauen(skript: Path, ziel: Path) -> Path:
    vorher = set(ziel.glob("*.deb"))
    r = subprocess.run(["bash", str(skript), str(ziel)], cwd=WURZEL,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, f"{skript.name} fehlgeschlagen:\n{r.stderr[-1500:]}"
    neu = sorted(set(ziel.glob("*.deb")) - vorher)
    assert len(neu) == 1, f"Erwartet genau ein neues .deb: {neu}"
    return neu[0]


@pytest.fixture(scope="module")
def pakete(tmp_path_factory) -> dict[str, Path]:
    if not BAU_QUELLE.is_file():
        pytest.fail("packaging/apt-source/build.sh fehlt")
    ziel = tmp_path_factory.mktemp("pakete")
    return {"crosswalk": _bauen(BAU_PROGRAMM, ziel),
            "crosswalk-apt-source": _bauen(BAU_QUELLE, ziel)}


@pytest.fixture(scope="module")
def quelle_inhalt(pakete, tmp_path_factory) -> Path:
    ziel = tmp_path_factory.mktemp("quelle-inhalt")
    subprocess.run([_dpkg_deb(), "-R", str(pakete["crosswalk-apt-source"]),
                    str(ziel)], check=True)
    return ziel


def _quelle_bauen(pakete_ordner: Path, ziel: Path, *zusatz: str,
                  env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SKRIPT), "--pakete", str(pakete_ordner),
         "--ziel", str(ziel), *zusatz],
        cwd=WURZEL, capture_output=True, text=True, timeout=300, env=env)


@pytest.fixture(scope="module")
def repo(pakete, tmp_path_factory) -> Path:
    if not SKRIPT.is_file():
        pytest.fail("packaging/apt/paketquelle.py fehlt")
    ziel = tmp_path_factory.mktemp("repo")
    r = _quelle_bauen(pakete["crosswalk"].parent, ziel)
    assert r.returncode == 0, f"paketquelle.py fehlgeschlagen:\n{r.stderr[-1500:]}"
    return ziel


def _dists(repo: Path) -> Path:
    return repo / "dists" / "stable"


def _deb822(text: str) -> dict[str, str]:
    felder: dict[str, str] = {}
    for zeile in text.splitlines():
        if not zeile.strip() or zeile.startswith("#"):
            continue
        if zeile[:1] in (" ", "\t"):
            continue
        name, _, wert = zeile.partition(":")
        felder[name.strip()] = wert.strip()
    return felder


def _release(repo: Path) -> tuple[dict[str, str], dict[str, tuple[str, int]]]:
    text = (_dists(repo) / "Release").read_text(encoding="utf-8")
    felder = _deb822(text)
    sha: dict[str, tuple[str, int]] = {}
    im_sha = False
    for zeile in text.splitlines():
        if not zeile.startswith(" "):
            im_sha = zeile.strip() == "SHA256:"
            continue
        if im_sha:
            h, groesse, pfad = zeile.split()
            sha[pfad] = (h, int(groesse))
    return felder, sha


def _katalog(repo: Path, arch: str = "amd64") -> str:
    return gzip.decompress(
        (_dists(repo) / f"main/dep11/Components-{arch}.yml.gz").read_bytes()
    ).decode("utf-8")


# ========================================================= crosswalk-apt-source
def test_apt_source_bau_und_name(pakete):
    deb = pakete["crosswalk-apt-source"]
    version = (QUELLE / "VERSION").read_text().strip()
    assert re.fullmatch(r"[0-9][0-9.]*-[0-9]+", version), (
        f"packaging/apt-source/VERSION „{version}“ – Form <Version>-<Revision>")
    assert deb.name == f"crosswalk-apt-source_{version}_all.deb"
    assert _feld(deb, "Package").endswith("-apt-source"), (
        "Nur Pakete „*-apt-source“ dürfen Paketquellen eintragen")
    assert _feld(deb, "Architecture") == "all"
    assert _feld(deb, "Version") == version
    assert "@users.noreply.github.com" in _feld(deb, "Maintainer")
    assert len(_feld(deb, "Description").splitlines()) >= 2


def test_apt_source_inhalt(quelle_inhalt):
    dateien = sorted(str(p.relative_to(quelle_inhalt)) for p in quelle_inhalt.rglob("*")
                     if p.is_file() and "DEBIAN" not in p.parts)
    pflicht = {
        QUELL_PFAD.lstrip("/"), SCHLUESSEL_PFAD.lstrip("/"),
        "usr/share/doc/crosswalk-apt-source/copyright",
        "usr/share/doc/crosswalk-apt-source/changelog.Debian.gz",
    }
    erlaubt = pflicht | {"usr/share/lintian/overrides/crosswalk-apt-source"}
    assert pflicht <= set(dateien), f"Es fehlt: {sorted(pflicht - set(dateien))}"
    assert set(dateien) <= erlaubt, f"Fremde Dateien: {sorted(set(dateien) - erlaubt)}"
    conffiles = (quelle_inhalt / "DEBIAN" / "conffiles").read_text().split()
    assert sorted(conffiles) == sorted([QUELL_PFAD, SCHLUESSEL_PFAD]), (
        f"conffiles: {conffiles} – beide /etc-Dateien, sonst nichts")


def test_apt_source_eintrag(quelle_inhalt):
    text = (quelle_inhalt / QUELL_PFAD.lstrip("/")).read_text(encoding="utf-8")
    f = _deb822(text)
    assert f.get("Types") == "deb"
    assert f.get("URIs") == URL, f"URIs {f.get('URIs')}"
    assert f.get("Suites") == "stable"
    assert f.get("Components") == "main"
    assert f.get("Signed-By") == SCHLUESSEL_PFAD, "Signed-By auf den mitgelieferten Schlüssel"
    assert sorted(f.get("Architectures", "").split()) == sorted(ARCHS)


def _pakete_im_armor(text: str) -> list[int]:
    """OpenPGP-Pakettypen eines ASCII-Armor-Blocks (RFC 4880/9580)."""
    rumpf = text.split("\n\n", 1)[1].split("-----END", 1)[0]
    zeilen = [z for z in rumpf.split() if not z.startswith("=")]
    daten = base64.b64decode("".join(zeilen))
    typen, i = [], 0
    while i < len(daten):
        kopf = daten[i]
        assert kopf & 0x80, "Kein gültiges OpenPGP-Paket"
        if kopf & 0x40:  # neues Format
            typ = kopf & 0x3F
            l1 = daten[i + 1]
            if l1 < 192:
                laenge, kopflen = l1, 2
            elif l1 < 224:
                laenge, kopflen = ((l1 - 192) << 8) + daten[i + 2] + 192, 3
            else:
                laenge, kopflen = int.from_bytes(daten[i + 2:i + 6], "big"), 6
        else:
            typ = (kopf >> 2) & 0x0F
            art = kopf & 0x03
            n = {0: 1, 1: 2, 2: 4}[art]
            laenge, kopflen = int.from_bytes(daten[i + 1:i + 1 + n], "big"), 1 + n
        typen.append(typ)
        i += kopflen + laenge
    return typen


def test_schluessel_nur_oeffentlich(quelle_inhalt):
    quelle = QUELLE / "crosswalk-archive-keyring.asc"
    text = quelle.read_text(encoding="ascii")
    assert text.startswith("-----BEGIN PGP PUBLIC KEY BLOCK-----")
    assert "PRIVATE" not in text
    typen = _pakete_im_armor(text)
    assert 6 in typen, "Kein öffentlicher Schlüssel (Pakettyp 6)"
    assert not {5, 7} & set(typen), "GEHEIMER SCHLÜSSEL im Quelltext!"
    assert (quelle_inhalt / SCHLUESSEL_PFAD.lstrip("/")).read_bytes() == quelle.read_bytes()
    fpr = (QUELLE / "FINGERPRINT").read_text().strip()
    assert re.fullmatch(r"[0-9A-F]{40}", fpr), "FINGERPRINT: 40 Hex-Zeichen, groß"
    gpg = shutil.which("gpg")
    if gpg:
        r = subprocess.run([gpg, "--show-keys", "--with-colons", str(quelle)],
                           capture_output=True, text=True)
        fprs = re.findall(r"^fpr:+([0-9A-F]{40}):", r.stdout, re.MULTILINE)
        assert fprs and fprs[0] == fpr, f"FINGERPRINT passt nicht zum Schlüssel: {fprs[:1]}"


def test_programm_traegt_keine_quelle_ein(pakete, tmp_path):
    inhalt = subprocess.run([_dpkg_deb(), "-c", str(pakete["crosswalk"])],
                            capture_output=True, text=True, check=True).stdout
    assert "./etc/apt" not in inhalt, "crosswalk selbst trägt keine Paketquelle ein"
    empfohlen = _feld(pakete["crosswalk"], "Recommends")
    assert "crosswalk-apt-source" in empfohlen, "crosswalk empfiehlt crosswalk-apt-source"


# =============================================================== Paketquelle
def test_aufbau(repo, pakete):
    d = _dists(repo)
    soll = ["Release"]
    for arch in ARCHS:
        soll += [f"main/binary-{arch}/Packages", f"main/binary-{arch}/Packages.gz",
                 f"main/dep11/Components-{arch}.yml", f"main/dep11/Components-{arch}.yml.gz"]
    for ordner in SYMBOLE:
        soll += [f"main/dep11/icons-{ordner}.tar", f"main/dep11/icons-{ordner}.tar.gz"]
    fehlt = [s for s in soll if not (d / s).is_file()]
    assert not fehlt, f"Es fehlt in dists/stable: {fehlt}"
    pool = repo / "pool/main/c/crosswalk"
    for deb in pakete.values():
        assert (pool / deb.name).read_bytes() == deb.read_bytes(), f"{deb.name} fehlt im pool"
    for p in d.rglob("*.gz"):
        roh = p.with_suffix("")
        assert gzip.decompress(p.read_bytes()) == roh.read_bytes(), f"{p.name} ≠ {roh.name}"


def test_release(repo):
    felder, sha = _release(repo)
    assert felder.get("Suite") == "stable" and felder.get("Codename") == "stable"
    assert felder.get("Components") == "main"
    assert sorted(felder.get("Architectures", "").split()) == sorted(ARCHS)
    assert email.utils.parsedate_to_datetime(felder["Date"]), "Date nicht RFC 2822"
    assert "Valid-Until" not in felder, "Kein Ablaufdatum – sonst bricht apt nach Frist"
    d = _dists(repo)
    alle = sorted(p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file()
                  and p.name not in ("Release", "InRelease", "Release.gpg"))
    assert sorted(sha) == alle, (
        "SHA256 nennt genau alle Index-Dateien (auch die unkomprimierten – "
        f"sonst lädt apt DEP-11 nicht): fehlt {sorted(set(alle) - set(sha))}")
    for pfad, (h, groesse) in sha.items():
        daten = (d / pfad).read_bytes()
        assert (hashlib.sha256(daten).hexdigest(), len(daten)) == (h, groesse), pfad


def test_packages(repo, pakete):
    for arch in ARCHS:
        text = (_dists(repo) / f"main/binary-{arch}/Packages").read_text(encoding="utf-8")
        eintraege = [_deb822(b) for b in text.strip().split("\n\n")]
        namen = sorted(e["Package"] for e in eintraege)
        assert namen == ["crosswalk", "crosswalk-apt-source"], f"{arch}: {namen}"
        for e in eintraege:
            deb = repo / e["Filename"]
            daten = deb.read_bytes()
            assert int(e["Size"]) == len(daten)
            assert e["SHA256"] == hashlib.sha256(daten).hexdigest()
            assert e["Version"] == _feld(pakete[e["Package"]], "Version")
            assert e["Architecture"] == "all"


def test_katalog_ordnet_dem_paket_zu(repo):
    """Kern des Befunds: ``Package: crosswalk`` verbindet Store-Eintrag
    und Paket – dann funktioniert auch das Deinstallieren."""
    text = _katalog(repo)
    assert text == _katalog(repo, "arm64")
    try:
        import yaml
    except ImportError:  # pragma: no cover - vereinfachte Prüfung
        assert re.search(r"^ID: de\.f43\.Crosswalk$", text, re.MULTILINE)
        assert re.search(r"^Package: crosswalk$", text, re.MULTILINE)
        assert re.search(r"^File: DEP-11$", text, re.MULTILINE)
        return
    kopf, *komponenten = list(yaml.safe_load_all(text))
    assert kopf["File"] == "DEP-11" and kopf.get("Origin"), "DEP-11-Kopf mit Origin"
    assert len(komponenten) == 1
    k = komponenten[0]
    assert k["Type"] == "desktop-application"
    assert k["ID"] == KENNUNG
    assert k["Package"] == "crosswalk"
    assert k["Name"]["C"] == "Crosswalk"
    assert k["Summary"]["C"] and k["Summary"].get("de")
    assert "<p>" in k["Description"]["C"]
    assert k["ProjectLicense"] == "GPL-3.0-or-later"
    assert k["Launchable"]["desktop-id"] == [f"{KENNUNG}.desktop"]
    assert k["Url"]["homepage"] == "https://crosswalk.f43.de"
    gecacht = {(i["width"], i.get("scale", 1)) for i in k["Icon"]["cached"]
               if i["name"] == SYMBOLNAME}
    assert {(64, 1), (128, 1), (64, 2), (128, 2)} <= gecacht, f"Symbole im Katalog: {gecacht}"
    assert str(k["Releases"][0]["version"]) == crosswalk.__version__
    assert not re.search(r"\bsync", text, re.IGNORECASE)


def test_symbole(repo):
    for ordner, kante in SYMBOLE.items():
        tar = tarfile.open(fileobj=io.BytesIO(
            (_dists(repo) / f"main/dep11/icons-{ordner}.tar").read_bytes()))
        namen = tar.getnames()
        assert namen == [SYMBOLNAME], f"icons-{ordner}: {namen}"
        daten = tar.extractfile(SYMBOLNAME).read()
        quelle = WURZEL / f"icons/hicolor/{kante}x{kante}/apps/{KENNUNG}.png"
        assert daten == quelle.read_bytes(), f"icons-{ordner} ≠ {quelle.relative_to(WURZEL)}"


def test_wiederholbar(repo, pakete, tmp_path):
    r = _quelle_bauen(pakete["crosswalk"].parent, tmp_path)
    assert r.returncode == 0
    a, b = _dists(repo), _dists(tmp_path)
    for p in a.rglob("*"):
        if p.is_file() and p.name != "Release":
            assert p.read_bytes() == (b / p.relative_to(a)).read_bytes(), (
                f"{p.relative_to(a)} beim zweiten Bau anders (gzip/tar ohne Zeitstempel)")


def test_fremdes_paket_abgelehnt(pakete, tmp_path):
    fremd = tmp_path / "fremd"
    (fremd / "DEBIAN").mkdir(parents=True)
    (fremd / "DEBIAN/control").write_text(
        "Package: fremd\nVersion: 1\nArchitecture: all\n"
        "Maintainer: X <x@example.org>\nDescription: x\n x\n")
    ordner = tmp_path / "pakete"
    ordner.mkdir()
    subprocess.run([_dpkg_deb(), "--root-owner-group", "--build", str(fremd),
                    str(ordner / "fremd_1_all.deb")], check=True, capture_output=True)
    r = _quelle_bauen(ordner, tmp_path / "repo")
    assert r.returncode != 0, "Fremde Pakete gehören nicht in die Paketquelle"


def test_skript_ohne_passwort():
    text = SKRIPT.read_text(encoding="utf-8")
    for verboten in ("passphrase", "pinentry-mode", "--batch-passphrase"):
        assert verboten not in text, (
            f"paketquelle.py: „{verboten}“ – gpg fragt selbst, kein Passwort im Skript")
    assert "--local-user" in text, "Signieren mit dem angegebenen Schlüssel (--local-user)"
    assert "--schluessel" in text


def test_keine_privaten_angaben():
    from test_abnahme_veroeffentlichung import _treffer
    muster = re.compile(r"172\.30\.|192\.168\.|/home/[a-z]|/mnt/", re.IGNORECASE)
    for ordner in (APT, QUELLE):
        for p in ordner.rglob("*"):
            if p.is_file() and p.suffix != ".asc":
                text = p.read_text(encoding="utf-8")
                assert not _treffer(text) and not muster.search(text), (
                    f"Private Angaben in {p.relative_to(WURZEL)}")


# ===================================================== Ende-zu-Ende mit apt
APPSTREAM_APT = """
Acquire::IndexTargets {
  deb::DEP-11 {
    MetaKey "$(COMPONENT)/dep11/Components-$(NATIVE_ARCHITECTURE).yml";
    ShortDescription "Components-$(NATIVE_ARCHITECTURE)";
    Description "$(RELEASE)/$(COMPONENT) $(NATIVE_ARCHITECTURE) Components";
    KeepCompressed "true"; KeepCompressedAs "gz";
  };
  deb::DEP-11-icons {
    MetaKey "$(COMPONENT)/dep11/icons-64x64.tar";
    ShortDescription "icons-64x64";
    Description "$(RELEASE)/$(COMPONENT) Icons (64x64)";
    KeepCompressed "true"; KeepCompressedAs "gz";
  };
};
"""


def test_signiert_und_apt_liest_alles(pakete, tmp_path):
    """Signieren mit einem Wegwerf-Schlüssel, dann ``apt-get update`` als
    normaler Benutzer gegen die Paketquelle (file://): Signatur gilt,
    crosswalk ist Kandidat, Katalog und Symbole werden geladen."""
    gpg, gpgv, apt_get = (shutil.which(n) for n in ("gpg", "gpgv", "apt-get"))
    if not (gpg and gpgv and apt_get and shutil.which("apt-cache")):
        pytest.skip("gpg/gpgv/apt-get fehlen – Prüfer führt den Test aus")
    heim = tmp_path / "gnupg"
    heim.mkdir(mode=0o700)
    env = dict(os.environ, GNUPGHOME=str(heim))
    subprocess.run([gpg, "--batch", "--passphrase", "", "--quick-generate-key",
                    "Test <test@example.org>", "ed25519", "sign", "never"],
                   env=env, check=True, capture_output=True)
    fpr = re.findall(r"^fpr:+([0-9A-F]{40}):", subprocess.run(
        [gpg, "--with-colons", "--list-keys"], env=env, capture_output=True,
        text=True).stdout, re.MULTILINE)[0]
    repo = tmp_path / "repo"
    r = _quelle_bauen(pakete["crosswalk"].parent, repo, "--schluessel", fpr, env=env)
    assert r.returncode == 0, r.stderr[-1500:]
    d = _dists(repo)
    assert (d / "InRelease").is_file() and (d / "Release.gpg").is_file()
    schluessel = tmp_path / "key.asc"
    schluessel.write_text(subprocess.run([gpg, "--armor", "--export", fpr], env=env,
                                         capture_output=True, text=True).stdout)
    kr = tmp_path / "key.gpg"
    subprocess.run([gpg, "--dearmor", "--output", str(kr), str(schluessel)],
                   env=env, check=True)
    for sig, daten in (("InRelease", None), ("Release.gpg", d / "Release")):
        args = [gpgv, "--keyring", str(kr), str(d / sig)] + ([str(daten)] if daten else [])
        assert subprocess.run(args, capture_output=True).returncode == 0, f"{sig} ungültig"

    wurzel = tmp_path / "apt"
    for unter in ("etc/apt/sources.list.d", "etc/apt/apt.conf.d", "etc/apt/preferences.d",
                  "etc/apt/trusted.gpg.d", "var/lib/apt/lists/partial",
                  "var/cache/apt/archives/partial", "var/lib/dpkg", "var/log/apt"):
        (wurzel / unter).mkdir(parents=True)
    (wurzel / "var/lib/dpkg/status").touch()
    (wurzel / "etc/apt/sources.list").touch()
    quelle = (QUELLE / "crosswalk.sources").read_text(encoding="utf-8")
    quelle = quelle.replace(URL, f"file://{repo}").replace(SCHLUESSEL_PFAD, str(schluessel))
    (wurzel / "etc/apt/sources.list.d/crosswalk.sources").write_text(quelle)
    (wurzel / "etc/apt/apt.conf.d/50appstream").write_text(APPSTREAM_APT)
    konf = wurzel / "apt.conf"
    konf.write_text(
        f'Dir "{wurzel}/";\n'
        f'Dir::State::status "{wurzel}/var/lib/dpkg/status";\n'
        f'Dir::Etc::main "{konf}";\n'
        f'Dir::Etc::Parts "{wurzel}/etc/apt/apt.conf.d";\n'
        f'Dir::Etc::SourceList "{wurzel}/etc/apt/sources.list";\n'
        f'Dir::Etc::SourceParts "{wurzel}/etc/apt/sources.list.d";\n'
        f'Dir::Etc::PreferencesParts "{wurzel}/etc/apt/preferences.d";\n'
        f'Dir::Etc::TrustedParts "{wurzel}/etc/apt/trusted.gpg.d";\n'
        'Debug::NoLocking "true";\nAPT::Architecture "amd64";\n'
        'APT::Architectures { "amd64"; };\nAPT::Sandbox::User "root";\n')
    aenv = dict(os.environ, APT_CONFIG=str(konf))
    r = subprocess.run([apt_get, "update"], env=aenv, capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0 and "W:" not in r.stdout + r.stderr and "E:" not in r.stderr, (
        f"apt-get update:\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    listen = [p.name for p in (wurzel / "var/lib/apt/lists").iterdir()]
    assert any(n.endswith("dep11_Components-amd64.yml.gz") for n in listen), (
        f"apt hat den Katalog nicht geladen: {listen}")
    assert any("icons-64x64" in n for n in listen), f"apt hat die Symbole nicht geladen: {listen}"
    r = subprocess.run(["apt-cache", "policy", "crosswalk", "crosswalk-apt-source"],
                       env=aenv, capture_output=True, text=True)
    kandidaten = re.findall(r"Candidate: (\S+)", r.stdout)
    assert kandidaten == [f"{crosswalk.__version__}-1",
                          (QUELLE / "VERSION").read_text().strip()], r.stdout


# ==================================================================== Doku
def test_ablauf_fuer_stefan():
    p = WURZEL / "docs" / "PAKETQUELLE.md"
    assert p.is_file(), "docs/PAKETQUELLE.md fehlt (Ablauf: Schlüssel, Bauen, Signieren, Hochladen)"
    text = p.read_text(encoding="utf-8")
    for begriff in ("paketquelle.py", "--schluessel", "crosswalk-apt-source", URL,
                    "Content-Encoding", "gpg --armor --export"):
        assert begriff in text, f"docs/PAKETQUELLE.md erwähnt „{begriff}“ nicht"


def test_readme_paketquelle():
    text = (WURZEL / "README.md").read_text(encoding="utf-8")
    assert "apt purge crosswalk-apt-source" in text, (
        "README: wie man die Paketquelle samt Schlüssel wieder entfernt")
    assert "-apt-source" in text.split("## Installation", 1)[1].split("\n## ", 1)[0]
