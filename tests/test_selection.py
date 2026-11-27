"""Tests für das Auswahlmodell (Arbeitsauftrag 2.1.0, Abschnitt 2).

Jede Regel aus Abschnitt 2.2 bekommt einen eigenen Testfall:
1. Interne Pfade niemals.
2. Sichtbare Einträge der obersten Ebene ja (außer abgewählt/markiert).
3. Versteckte Einträge der obersten Ebene nur über Bausteine.
4. Versteckte Dateien INNERHALB sichtbarer Ordner werden gesichert.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from crosswalk import presets
from crosswalk.selection import SelectionModel, is_selected


@pytest.fixture()
def home(tmp_path):
    """Miniatur-Home: sichtbarer Ordner, lose Datei, versteckte Ordner."""
    h = tmp_path / "home"
    h.mkdir()
    (h / "Dokumente").mkdir()
    (h / "Dokumente" / "brief.txt").write_text("x", encoding="utf-8")
    (h / "lose-notiz.txt").write_text("x", encoding="utf-8")
    (h / ".cache").mkdir()
    (h / ".cache" / "müll.bin").write_text("x", encoding="utf-8")
    (h / ".config").mkdir()
    (h / ".config" / "irgendein-programm.conf").write_text("x", encoding="utf-8")
    return h


def modell(home: Path, **kwargs) -> SelectionModel:
    return SelectionModel(source=home, **kwargs)


# ------------------------------------------------------------- Regel 1
def test_interne_pfade_niemals(home):
    m = modell(home)
    assert not m.is_selected(".crosswalk/irgendwas.db")
    assert not m.is_selected(".SynologyDrive/temp/x")
    m2 = SelectionModel(source=home, internal_prefixes=[".local/share/crosswalk"])
    assert not m2.is_selected(".local/share/crosswalk/state.db")
    assert not m2.is_selected(".local/share/crosswalk")


# ------------------------------------------------------------- Regel 2
def test_sichtbarer_ordner_wird_gesichert(home):
    m = modell(home)
    assert m.is_selected("Dokumente/brief.txt")
    assert m.is_selected("Dokumente/unterordner/tief/datei.txt")


def test_lose_datei_im_home_wird_gesichert(home):
    m = modell(home)
    assert m.is_selected("lose-notiz.txt")


def test_abgewaehlter_ordner_nicht(home):
    m = modell(home, excluded_toplevel=["Dokumente"])
    assert not m.is_selected("Dokumente/brief.txt")
    assert m.is_selected("lose-notiz.txt")  # Rest bleibt drin


def test_marker_nobackup_sperrt_ordner(home):
    (home / "Dokumente" / ".nobackup").write_text("", encoding="utf-8")
    m = modell(home)
    assert not m.is_selected("Dokumente/brief.txt")
    assert m.is_selected("lose-notiz.txt")


def test_marker_cachedirtag_sperrt_ordner(home):
    (home / "Dokumente" / "CACHEDIR.TAG").write_text("sig", encoding="utf-8")
    m = modell(home)
    assert not m.is_selected("Dokumente/brief.txt")


def test_marker_im_unterordner_sperrt_nur_darunter(home):
    (home / "Dokumente" / "rohdaten").mkdir()
    (home / "Dokumente" / "rohdaten" / ".nobackup").write_text("", encoding="utf-8")
    m = modell(home)
    assert not m.is_selected("Dokumente/rohdaten/bild.cr2")
    assert m.is_selected("Dokumente/brief.txt")  # daneben bleibt drin


def test_marker_kann_abgeschaltet_werden(home):
    (home / "Dokumente" / ".nobackup").write_text("", encoding="utf-8")
    m = modell(home, respect_nobackup=False)
    assert m.is_selected("Dokumente/brief.txt")


def test_markerdatei_selbst_wird_nie_gesichert(home):
    """Die Markierungsdatei landet nicht am Sicherungsort."""
    (home / "Dokumente" / ".nobackup").write_text("", encoding="utf-8")
    m = modell(home)
    # Ihr Elternordner ist markiert → sie selbst ist nicht ausgewählt.
    assert not m.is_selected("Dokumente/.nobackup")
    assert m.ist_markerdatei("Dokumente/.nobackup")
    assert m.ist_markerdatei("irgendwo/CACHEDIR.TAG")
    assert not m.ist_markerdatei("Dokumente/brief.txt")


# ------------------------------------------------------------- Regel 3
def test_versteckter_ordner_nicht_ohne_baustein(home):
    m = modell(home)
    assert not m.is_selected(".cache/müll.bin")
    assert not m.is_selected(".config/irgendein-programm.conf")


def test_versteckte_datei_oberster_ebene_nicht(home):
    (home / ".versteckt.txt").write_text("x", encoding="utf-8")
    m = modell(home)
    assert not m.is_selected(".versteckt.txt")


def test_baustein_waehlt_verstecktes_aus(home):
    # Thunderbird-Profil anlegen
    profil = home / ".thunderbird" / "abc.default-release"
    profil.mkdir(parents=True)
    (profil / "prefs.js").write_text("x", encoding="utf-8")
    (home / ".thunderbird" / "profiles.ini").write_text("x", encoding="utf-8")
    m = modell(home, enabled_presets=["thunderbird"])
    assert m.is_selected(".thunderbird/profiles.ini")
    assert m.is_selected(".thunderbird/abc.default-release/prefs.js")
    assert not m.is_selected(".cache/müll.bin")  # Rest bleibt draußen


def test_baustein_ausgeschaltet_waehlt_nichts_aus(home):
    profil = home / ".thunderbird" / "abc.default-release"
    profil.mkdir(parents=True)
    (profil / "prefs.js").write_text("x", encoding="utf-8")
    m = modell(home)  # thunderbird NICHT aktiviert
    assert not m.is_selected(".thunderbird/abc.default-release/prefs.js")


# ------------------------------------------------------------- Regel 4
def test_verstecktes_in_sichtbarem_ordner_wird_gesichert(home):
    """.obsidian/ und .git/ innerhalb sichtbarer Ordner gehören dazu."""
    (home / "Dokumente" / ".obsidian").mkdir()
    (home / "Dokumente" / ".obsidian" / "config.json").write_text("x", encoding="utf-8")
    (home / "Dokumente" / "projekt" ).mkdir()
    (home / "Dokumente" / "projekt" / ".git").mkdir()
    (home / "Dokumente" / "projekt" / ".git" / "HEAD").write_text("x", encoding="utf-8")
    m = modell(home)
    assert m.is_selected("Dokumente/.obsidian/config.json")
    assert m.is_selected("Dokumente/projekt/.git/HEAD")


# ------------------------------------------------------------- Übersicht
def test_ausgewaehlte_ordner_und_zusammenfassung(home):
    (home / "Bilder").mkdir()
    (home / "snap").mkdir()
    m = modell(home, excluded_toplevel=["snap"])
    assert m.ausgewaehlte_ordner() == ["Bilder", "Dokumente"]
    ordner, bausteine = m.zusammenfassung()
    assert ordner == 2
    assert bausteine == 0  # nichts Erkennbares vorhanden


def test_scan_wurzeln_deckt_nur_auswahl_ab(home):
    (home / "Bilder").mkdir()
    profil = home / ".thunderbird" / "abc.default-release"
    profil.mkdir(parents=True)
    (profil / "prefs.js").write_text("x", encoding="utf-8")
    m = modell(home, enabled_presets=["thunderbird"])
    wurzeln = dict()
    for art, rel in m.scan_wurzeln():
        wurzeln.setdefault(art, []).append(rel)
    assert set(wurzeln["baum"]) == {"Bilder", "Dokumente"}
    assert wurzeln["datei"] == ["lose-notiz.txt"]
    assert "baustein:thunderbird" in wurzeln
    # .cache taucht nirgends auf
    assert all(".cache" not in rel for rels in wurzeln.values() for rel in rels)


def test_modulfunktion_is_selected(home):
    assert is_selected("Dokumente/brief.txt", home)
    assert not is_selected(".cache/müll.bin", home)


# ------------------------------------------------------------- Marker-Cache
def test_marker_cache_wird_ungueltig(home):
    m = modell(home)
    assert m.is_selected("Dokumente/brief.txt")
    (home / "Dokumente" / ".nobackup").write_text("", encoding="utf-8")
    m.invalidate_marker_cache("Dokumente")
    assert not m.is_selected("Dokumente/brief.txt")


# ------------------------------------------------------------- H1
def test_baustein_gewinnt_vor_abgewaehltem_ordner(home):
    """H1: „snap“ ist standardmäßig abgewählt – der Thunderbird-Baustein
    unter snap/thunderbird/common/.thunderbird muss TROTZDEM gesichert
    werden. Ein Baustein-Treffer gewinnt immer."""
    profil = (
        home / "snap" / "thunderbird" / "common"
        / ".thunderbird" / "abc.default-release"
    )
    profil.mkdir(parents=True)
    (profil / "prefs.js").write_text("x", encoding="utf-8")
    (home / "snap" / "anderes-programm").mkdir()
    (home / "snap" / "anderes-programm" / "daten.bin").write_text(
        "x", encoding="utf-8")
    m = modell(
        home, excluded_toplevel=["snap"], enabled_presets=["thunderbird"]
    )
    assert m.is_selected(
        "snap/thunderbird/common/.thunderbird/abc.default-release/prefs.js"
    ) is True
    # Andere Dateien unter snap/ bleiben ausgeschlossen.
    assert m.is_selected("snap/anderes-programm/daten.bin") is False
    assert m.is_selected("snap") is False


def test_baustein_gewinnt_vor_markierungsdatei(home):
    """H1: Auch eine Markierungsdatei im übergeordneten Ordner darf
    einen Baustein-Treffer nicht aushebeln."""
    profil = (
        home / "snap" / "thunderbird" / "common"
        / ".thunderbird" / "abc.default-release"
    )
    profil.mkdir(parents=True)
    (profil / "prefs.js").write_text("x", encoding="utf-8")
    (home / "snap" / ".nobackup").write_text("", encoding="utf-8")
    m = modell(
        home, excluded_toplevel=["snap"], enabled_presets=["thunderbird"]
    )
    assert m.is_selected(
        "snap/thunderbird/common/.thunderbird/abc.default-release/prefs.js"
    ) is True


# ------------------------------------------------------------- N: Muster
def test_muster_segmentweise():
    """N: „*“ steht für genau EIN Pfadsegment, „**“ für beliebig viele.
    (fnmatch ließ „*“ auch über „/“ greifen – zu breit.)"""
    from crosswalk.presets import _segment_match

    # Ein Segment
    assert _segment_match("abc.default/prefs.js", "*/prefs.js")
    assert not _segment_match("tief/abc.default/prefs.js", "*/prefs.js")
    assert _segment_match("prefs.js", "*/prefs.js") is False
    # ** = beliebig viele Segmente, auch keines
    assert _segment_match("a/b/c/prefs.js", "**/prefs.js")
    assert _segment_match("prefs.js", "**/prefs.js")
    # Reale Baustein-Muster
    assert _segment_match(
        "org.foo.bar/config/gtk-4.0/settings.ini", "*/config/**")
    assert not _segment_match(
        "org.foo.bar/config/gtk-4.0/settings.ini", "*/config/*")
    assert _segment_match(
        "profil/ImapMail/server/msgFilterRules.dat",
        "*/ImapMail/*/msgFilterRules.dat")
    assert not _segment_match(
        "profil/ImapMail/server/zu/tief/msgFilterRules.dat",
        "*/ImapMail/*/msgFilterRules.dat")
    assert _segment_match("profil/cache2/eintraege/x", "*/cache2/**")
    # „**“ in der Mitte
    assert _segment_match(
        "org.foo/config/tief/noch-tiefer/Cache/datei", "*/config/**/Cache/**")
    assert not _segment_match(
        "org.foo/config/tief/Cache2/datei", "*/config/**/Cache/**")
    # ? und Zeichenklassen innerhalb eines Segments bleiben erlaubt
    assert _segment_match("abook-1.sqlite", "abook*.sqlite")
    assert _segment_match("abook1.sqlite", "abook?.sqlite")
    assert _segment_match("abook2.sqlite", "abook[0-9].sqlite")
    assert not _segment_match("abookx.sqlite", "abook[0-9].sqlite")


# ------------------------------------------------------------- Bausteine
def test_thunderbird_gruppenmitglieder(home):
    """H3: key4.db steht in ZWEI Gruppen (Zugänge + OpenPGP) – geliefert
    wird die Vereinigung, transitiv geschlossen (alle fünf Dateien)."""
    profil = home / ".thunderbird" / "abc.default-release"
    profil.mkdir(parents=True)
    for name in ("prefs.js", "logins.json", "key4.db"):
        (profil / name).write_text("x", encoding="utf-8")
    mitglieder = presets.gruppenmitglieder(
        ".thunderbird/abc.default-release/key4.db", home, ["thunderbird"]
    )
    assert set(mitglieder) == {
        f".thunderbird/abc.default-release/{name}"
        for name in (
            "key4.db",
            "logins.json",
            "secring.gpg",
            "pubring.gpg",
            "encrypted-openpgp-passphrase.txt",
        )
    }


def test_gruppen_vereinigung_transitiv_von_jedem_mitglied(home):
    """H3: Transitiv geschlossen – von JEDEM der fünf Mitglieder aus
    muss dieselbe Gesamtgruppe herauskommen (logins.json zieht über
    key4.db die OpenPGP-Gruppe mit)."""
    profil = home / ".thunderbird" / "abc.default-release"
    profil.mkdir(parents=True)
    erwartet = {
        f".thunderbird/abc.default-release/{name}"
        for name in (
            "key4.db",
            "logins.json",
            "secring.gpg",
            "pubring.gpg",
            "encrypted-openpgp-passphrase.txt",
        )
    }
    for name in (
        "key4.db", "logins.json", "secring.gpg",
        "pubring.gpg", "encrypted-openpgp-passphrase.txt",
    ):
        mitglieder = presets.gruppenmitglieder(
            f".thunderbird/abc.default-release/{name}", home, ["thunderbird"]
        )
        assert set(mitglieder) == erwartet, name
    # prefs.js gehört zu keiner Gruppe
    assert presets.gruppenmitglieder(
        ".thunderbird/abc.default-release/prefs.js", home, ["thunderbird"]
    ) == []


def test_thunderbird_erkennung_und_groesse(home):
    assert not presets.ist_erkannt(presets.get_preset("thunderbird"), home)
    profil = home / ".thunderbird" / "abc.default-release"
    profil.mkdir(parents=True)
    (profil / "prefs.js").write_text("12345", encoding="utf-8")
    preset = presets.get_preset("thunderbird")
    assert presets.ist_erkannt(preset, home)
    assert presets.groesse_des_bausteins(preset, home) >= 5


def test_thunderbird_ausschluss_gewinnt(home):
    """Caches im Thunderbird-Profil bleiben draußen (Ausschluss > Einschluss)."""
    profil = home / ".thunderbird" / "abc.default-release"
    (profil / "cache2" / "entries").mkdir(parents=True)
    (profil / "cache2" / "entries" / "ABC").write_text("x", encoding="utf-8")
    (profil / "prefs.js").write_text("x", encoding="utf-8")
    preset = presets.get_preset("thunderbird")
    dateien = list(presets.dateien_des_bausteins(preset, home))
    assert any(d.endswith("prefs.js") for d in dateien)
    assert not any("cache2" in d for d in dateien)


def test_flatpak_schließt_browserdaten_aus(home):
    """Flatpak-Baustein: Thunderbird/Brave-Flatpaks laufen über die
    eigenen Bausteine, nicht doppelt über .var/app."""
    cfg = home / ".var" / "app" / "org.mozilla.Thunderbird" / "config"
    cfg.mkdir(parents=True)
    (cfg / "irgendwas.conf").write_text("x", encoding="utf-8")
    preset = presets.get_preset("flatpak_config")
    dateien = list(presets.dateien_des_bausteins(preset, home))
    assert dateien == []


def test_alle_bausteine_haben_pflichtfelder():
    for preset in presets.PRESETS:
        for feld in (
            "id", "name", "beschreibung", "standard_aktiv",
            "erkennung", "wurzeln", "wiederherstellen_hinweis",
        ):
            assert feld in preset, f"{preset.get('id')}: Feld {feld} fehlt"
