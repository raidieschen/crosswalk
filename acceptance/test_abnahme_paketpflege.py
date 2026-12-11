"""Abnahmetests Crosswalk 1.0.5 – Paketpflege (lintian, Handbuchseite,
Debian-Änderungsprotokoll) – gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Befunde (lintian auf ``crosswalk_1.0.4-1_all.deb``, Stefan 10.12.2026):

  E: multiline-field Depends
  E: no-changelog usr/share/doc/crosswalk/changelog.Debian.gz (non-native package)
  W: no-manual-page [usr/bin/crosswalk]

Festlegung (Stefan, 10.12.2026): Handbuchseite mit vernünftigem Text,
alles zusammen in Paket ``1.0.5-1``. Handbuchseiten Englisch (Pflicht
bei Debian) und Deutsch. Quellen liegen lesbar unter
``packaging/deb/man/`` und ``packaging/deb/changelog``; ``build.sh``
packt sie mit ``gzip -9n`` (wiederholbarer Bau).

Steht ``lintian`` bzw. ``groff`` in der Prüfumgebung nicht bereit,
werden die betreffenden Tests übersprungen – der Prüfer führt sie aus.
"""
from __future__ import annotations

import email.utils
import gzip
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import crosswalk
from test_abnahme_paket import (  # noqa: F401  (Fixtures)
    REVISION, WURZEL, _feld, deb, inhalt, liste, steuer,
)

MAN_EN = "usr/share/man/man1/crosswalk.1.gz"
MAN_DE = "usr/share/man/de/man1/crosswalk.1.gz"
CHANGELOG = "usr/share/doc/crosswalk/changelog.Debian.gz"
QUELLE_MAN = WURZEL / "packaging" / "deb" / "man"
QUELLE_CHANGELOG = WURZEL / "packaging" / "deb" / "changelog"

ABSCHNITTE = {
    "en": ("NAME", "SYNOPSIS", "DESCRIPTION", "OPTIONS", "FILES",
           "SEE ALSO", "AUTHOR"),
    "de": ("BEZEICHNUNG", "ÜBERSICHT", "BESCHREIBUNG", "OPTIONEN", "DATEIEN",
           "SIEHE AUCH", "AUTOR"),
}
BESCHREIBUNG = {"en": "DESCRIPTION", "de": "BESCHREIBUNG"}
OPTIONEN = {"en": "OPTIONS", "de": "OPTIONEN"}
DATEIEN = {"en": "FILES", "de": "DATEIEN"}


def _entpackt(inhalt: Path, rel: str) -> str:
    p = inhalt / rel
    assert p.is_file(), f"{rel} fehlt im Paket"
    return gzip.decompress(p.read_bytes()).decode("utf-8")


def _gzip_kopf_ohne_name_und_zeit(p: Path) -> None:
    kopf = p.read_bytes()[:10]
    assert kopf[:2] == b"\x1f\x8b", f"{p.name}: kein gzip"
    assert not kopf[3] & 0x08, f"{p.name}: Dateiname im gzip-Kopf (gzip -n)"
    assert kopf[4:8] == b"\0\0\0\0", f"{p.name}: Zeitstempel im gzip-Kopf (gzip -n)"


def _abschnitte(roff: str) -> dict[str, str]:
    teile: dict[str, str] = {}
    name = None
    for zeile in roff.splitlines():
        m = re.match(r'^\.SH\s+"?([^"]+?)"?\s*$', zeile)
        if m:
            name = m.group(1).strip()
            teile[name] = ""
        elif name is not None:
            teile[name] += zeile + "\n"
    return teile


def _klartext(roff: str) -> str:
    text = re.sub(r"^\.\\\".*$", "", roff, flags=re.MULTILINE)
    text = re.sub(r"^\.[A-Za-z]+\s?", "", text, flags=re.MULTILINE)
    text = text.replace("\\-", "-").replace("\\(em", "—")
    return re.sub(r"\\f[BIRP]", "", text)


def _optionen_im_programm() -> set[str]:
    text = (WURZEL / "crosswalk" / "__main__.py").read_text(encoding="utf-8")
    return set(re.findall(r'add_argument\(\s*"(--[a-z-]+)"', text)) | {"--help"}


# ==================================================== Steuerdaten (Depends)
def test_steuerfelder_einzeilig(steuer):
    """E: multiline-field Depends – nur Description darf Folgezeilen haben."""
    feld = None
    falsch = []
    for zeile in (steuer / "control").read_text(encoding="utf-8").splitlines():
        if zeile[:1] in (" ", "\t"):
            if feld != "Description":
                falsch.append(feld)
        else:
            feld = zeile.split(":", 1)[0]
    assert not falsch, f"Mehrzeilige Felder: {sorted(set(falsch))}"


# ============================================= Debian-Änderungsprotokoll
def test_debian_changelog_im_paket(inhalt, liste):
    pfade = {p for _, _, p in liste}
    assert CHANGELOG in pfade, f"{CHANGELOG} fehlt (lintian: no-changelog)"
    _gzip_kopf_ohne_name_und_zeit(inhalt / CHANGELOG)
    assert QUELLE_CHANGELOG.is_file(), "packaging/deb/changelog fehlt"
    assert _entpackt(inhalt, CHANGELOG) == QUELLE_CHANGELOG.read_text(encoding="utf-8")


def test_debian_changelog_format(inhalt):
    text = _entpackt(inhalt, CHANGELOG)
    koepfe = re.findall(
        r"^crosswalk \(([^)]+)\) [a-z][a-z0-9-]*; urgency=(?:low|medium|high|emergency|critical)$",
        text, re.MULTILINE)
    soll = f"{crosswalk.__version__}-{REVISION}"
    assert koepfe and koepfe[0] == soll, (
        f"Oberster Eintrag {koepfe[:1]}, erwartet {soll}")
    assert "1.0.4-1" in koepfe, "Eintrag für das erste Paket 1.0.4-1 fehlt"
    schluesse = re.findall(r"^ -- (.+?) <([^>]+)>  (.+)$", text, re.MULTILINE)
    assert len(schluesse) == len(koepfe), "Jeder Eintrag braucht eine Schlusszeile „ -- Name <Adresse>  Datum“"
    for name, adresse, datum in schluesse:
        assert name == "Stefan Fehr"
        assert adresse.endswith("@users.noreply.github.com"), (
            "Öffentliche Adresse wie Maintainer (noreply), keine private")
        assert email.utils.parsedate_to_datetime(datum), f"Datum „{datum}“ nicht RFC 2822"
    assert re.search(r"^  \* ", text, re.MULTILINE), "Einträge als „  * …“"


# ========================================================= Handbuchseiten
def test_handbuchseiten_im_paket(inhalt, liste):
    pfade = {p for _, _, p in liste}
    for rel, quelle in ((MAN_EN, QUELLE_MAN / "crosswalk.1"),
                        (MAN_DE, QUELLE_MAN / "crosswalk.de.1")):
        assert rel in pfade, f"{rel} fehlt (lintian: no-manual-page)"
        _gzip_kopf_ohne_name_und_zeit(inhalt / rel)
        assert quelle.is_file(), f"Quelle {quelle.relative_to(WURZEL)} fehlt"
        assert _entpackt(inhalt, rel) == quelle.read_text(encoding="utf-8"), (
            f"{rel} entspricht nicht {quelle.relative_to(WURZEL)}")


@pytest.mark.parametrize("sprache,rel", [("en", MAN_EN), ("de", MAN_DE)])
def test_handbuchseite_aufbau(inhalt, sprache, rel):
    roff = _entpackt(inhalt, rel)
    th = re.search(r'^\.TH\s+"?CROSSWALK"?\s+"?1"?\s+"?(\d{4}-\d{2}-\d{2})"?\s+"([^"]+)"',
                   roff, re.MULTILINE)
    assert th, f"{sprache}: .TH CROSSWALK 1 \"JJJJ-MM-TT\" \"Crosswalk <Version>\" fehlt"
    assert th.group(2) == f"Crosswalk {crosswalk.__version__}", (
        f"{sprache}: .TH nennt „{th.group(2)}“")
    teile = _abschnitte(roff)
    fehlend = [a for a in ABSCHNITTE[sprache] if a not in teile]
    assert not fehlend, f"{sprache}: Abschnitte fehlen: {fehlend}"
    name = _klartext(teile[ABSCHNITTE[sprache][0]]).strip()
    assert re.match(r"crosswalk - \S", name), f"{sprache}: Namenszeile „{name}“"
    assert not re.search(r"\bsync", _klartext(roff), re.IGNORECASE), (
        "Backup-Werkzeug, kein Sync (Grundsatz 25.11.2026)")
    assert "https://crosswalk.f43.de" in roff


@pytest.mark.parametrize("sprache,rel", [("en", MAN_EN), ("de", MAN_DE)])
def test_handbuchseite_vernuenftiger_text(inhalt, sprache, rel):
    teile = _abschnitte(_entpackt(inhalt, rel))
    woerter = re.findall(r"\w+", _klartext(teile.get(BESCHREIBUNG[sprache], "")))
    assert len(woerter) >= 60, (
        f"{sprache}: Beschreibung mit {len(woerter)} Wörtern – zu knapp")
    optionen = _klartext(teile.get(OPTIONEN[sprache], ""))
    fehlend = sorted(o for o in _optionen_im_programm() if o not in optionen)
    assert not fehlend, f"{sprache}: Optionen nicht beschrieben: {fehlend}"
    dateien = _klartext(teile.get(DATEIEN[sprache], ""))
    for name in ("config.json", "crosswalk.log", "state.db",
                 "60-crosswalk-inotify.conf", ".crosswalk"):
        assert name in dateien, f"{sprache}: {name} fehlt unter {DATEIEN[sprache]}"


def test_handbuchseiten_ohne_private_angaben():
    from test_abnahme_veroeffentlichung import _treffer
    muster = re.compile(r"172\.30\.|192\.168\.|/home/[a-z]", re.IGNORECASE)
    for quelle in sorted(QUELLE_MAN.glob("*")) + [QUELLE_CHANGELOG]:
        text = quelle.read_text(encoding="utf-8")
        assert not _treffer(text) and not muster.search(text), (
            f"Private Angaben in {quelle.relative_to(WURZEL)}")


@pytest.mark.parametrize("quelle", ["crosswalk.1", "crosswalk.de.1"])
def test_handbuchseite_setzt_ohne_warnung(quelle):
    groff = shutil.which("groff")
    if not groff:
        pytest.skip("groff fehlt – Prüfer setzt die Seite")
    r = subprocess.run([groff, "-k", "-man", "-Tutf8", "-ww", "-z",
                        str(QUELLE_MAN / quelle)],
                       capture_output=True, text=True, timeout=60,
                       env={"LC_ALL": "C.UTF-8", "PATH": "/usr/bin:/bin"})
    assert r.returncode == 0 and not r.stderr.strip(), (
        f"groff meldet:\n{r.stderr[:800]}")


# ================================================================= lintian
def test_lintian_ohne_fehler_und_warnungen(deb):
    lintian = shutil.which("lintian")
    if not lintian:
        pytest.skip("lintian fehlt – Prüfer führt es aus")
    r = subprocess.run([lintian, "--fail-on", "error,warning", str(deb)],
                       capture_output=True, text=True, timeout=600)
    befunde = [z for z in r.stdout.splitlines() if re.match(r"^[EW]: ", z)]
    assert r.returncode == 0 and not befunde, (
        "lintian:\n" + "\n".join(befunde or [r.stdout[-800:], r.stderr[-800:]]))


# ==================================================================== Doku
def test_readme_erklaert_die_store_warnung():
    """Der Software-Store warnt bei jedem .deb ohne Paketquelle (bis 1.0.6
    die eigene Paketquelle kommt). Das README sagt, was zu tun ist."""
    text = (WURZEL / "README.md").read_text(encoding="utf-8")
    abschnitt = text.split("## Installation", 1)[1].split("\n## ", 1)[0]
    assert re.search(r"[Ww]arn", abschnitt), "README erklärt die Warnung des Software-Stores nicht"
    assert "sha256sum" in abschnitt, "README zeigt nicht, wie man die Prüfsumme vergleicht"
    assert "man crosswalk" in text, "README verweist nicht auf die Handbuchseite"
