# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Programmdaten-Bausteine (Abschnitt 4 des Auswahlmodells).

Bausteine sind **Positivlisten**: Es wird nur gesichert, was hier steht –
kein „alles außer“. Die Definitionen liegen als Daten in diesem Modul
und werden mit der App versioniert; die Engine enthält keinerlei
baustein-spezifisches Wissen.

Datenmodell je Baustein:

- ``id``                     – stabiler Schlüssel (steht in der config.json)
- ``name``                   – Klartext für die Oberfläche
- ``beschreibung``           – ein Satz für Laien
- ``mehr_erfahren``          – optionaler längerer Hinweistext
- ``standard_aktiv``         – Voreinstellung für neue Installationen
- ``prozess``                – Programmname für die Läuft-gerade-Prüfung
- ``erkennung``              – Pfade (relativ zum Home); der Baustein wird
                               nur angeboten, wenn mind. einer existiert
- ``wurzeln``                – zu sichernde Wurzelpfade (relativ zum Home).
                               Entweder Text (dann gilt alles darunter) oder
                               ``{"pfad": …, "einschliessen": […],
                               "ausschliessen": […]}``. Die Muster sind
                               relativ zur jeweiligen Wurzel; die obersten
                               ``einschliessen``/``ausschliessen`` des
                               Bausteins gelten für Text-Wurzeln.
- ``einschliessen``          – Muster relativ zur Wurzel (Positivliste)
- ``ausschliessen``          – Muster relativ zur Wurzel (Vorrang!)
- ``gruppen``                – Dateinamen, die nur gemeinsam gesichert
                               werden dürfen (relativ zum Profilordner,
                               also zum ersten Ordner unter der Wurzel)
- ``wiederherstellen_hinweis`` – Klartext für den Wiederherstellen-Dialog
"""
from __future__ import annotations

import fnmatch
import os
from functools import lru_cache
from pathlib import Path

# 0.3.0 (A4): N_ markiert die Baustein-Texte für den Katalog – sie
# bleiben deutsche Schlüssel; die Anzeige übersetzt bei der Nutzung
# mit _().
from .i18n import N_

# ---------------------------------------------------------------------------
# Gemeinsame Ausschlüsse (0.2.2, Befund 7a)
# ---------------------------------------------------------------------------
#: Ständig neu geschriebene Journale, Sperrdateien und Protokolle gehören
#: in KEINEN Baustein: Sie ändern sich im Sekundentakt, erzeugen einen
#: älteren Stand pro Übertragung und sind bei einer Wiederherstellung
#: entbehrlich (höchstens die Änderungen seit dem letzten
#: Journal-Zusammenführen fehlen – für Einstellungen unerheblich).
#: Die eigentlichen Datenbankdateien (``*.ldb``, ``MANIFEST-*``,
#: ``CURRENT``, ``*.sqlite``) bleiben selbstverständlich gesichert.
#: Die Muster gelten relativ zur jeweiligen Wurzel in beliebiger Tiefe.
JOURNAL_AUSSCHLUESSE: list[str] = [
    # LevelDB-Journale (Zahlen-Journal, Sammelprotokoll, Sperre)
    "**/[0-9]*.log",
    "**/LOG",
    "**/LOG.old",
    "**/LOCK",
    # Programm-Protokollordner (z. B. Signal: logs/app.log)
    "**/logs/**",
    # SQLite-Begleitdateien (Write-Ahead-Log, Shared Memory, Journal)
    "**/*-wal",
    "**/*-shm",
    "**/*-journal",
]

# ---------------------------------------------------------------------------
# Baustein-Definitionen (Daten)
# ---------------------------------------------------------------------------
PRESETS: list[dict] = [
    {
        "id": "thunderbird",
        # 2.1.2: Programmprofil – bei der Wiederherstellung wird die
        # Wurzel als Ganzes ersetzt (vorherige Daten in die
        # Aufbewahrung), nicht dateiweise danebengelegt.
        "ganz_ersetzen": True,
        "name": N_("E-Mail-Programm (Thunderbird)"),
        "beschreibung": (
            N_("Deine Konten, Einstellungen, Filter, Add-ons und Adressbücher. "
            "Die E-Mails selbst liegen auf dem Mailserver und werden nach "
            "einer Wiederherstellung neu geladen.")
        ),
        "standard_aktiv": True,
        "prozess": "thunderbird",
        "erkennung": [
            ".thunderbird",
            ".var/app/org.mozilla.Thunderbird/.thunderbird",
            "snap/thunderbird/common/.thunderbird",
        ],
        "wurzeln": [
            ".thunderbird",
            ".var/app/org.mozilla.Thunderbird/.thunderbird",
            "snap/thunderbird/common/.thunderbird",
        ],
        "einschliessen": [
            # Wurzelebene: Profil-Verzeichnisse
            "profiles.ini",
            "installs.ini",
            # je Profilordner (*/):
            "*/prefs.js",
            "*/user.js",
            "*/logins.json",
            "*/key4.db",
            "*/cert9.db",
            "*/extensions/**",
            "*/extensions.json",
            "*/extension-settings.json",
            "*/extension-preferences.json",
            "*/addons.json",
            "*/xulstore.json",
            "*/abook*.sqlite",
            "*/pubring.gpg",
            "*/secring.gpg",
            "*/openpgp.sqlite",
            "*/encrypted-openpgp-passphrase.txt",
            # Nachrichtenfilter liegen in den Mail-Ordnern:
            "*/ImapMail/*/msgFilterRules.dat",
            "*/Mail/*/msgFilterRules.dat",
            "*/calendar-data/local.sqlite",
        ],
        "ausschliessen": [
            "*/cache2/**",
            "*/crashes/**",
            "*/datareporting/**",
            "*.msf",
            "*/panacea.dat",
            "*/session*.json",
            "*/global-messages-db.sqlite*",
        ] + JOURNAL_AUSSCHLUESSE,
        "gruppen": [
            ["logins.json", "key4.db"],
            [
                "secring.gpg",
                "pubring.gpg",
                "encrypted-openpgp-passphrase.txt",
                "key4.db",
            ],
        ],
        # M2: Diese Ordner sind riesig und ändern sich ständig – sie
        # bekommen keine Beobachtungspunkte (die Filter-Dateien darin
        # kommen über den regelmäßigen Abgleich mit).
        "beobachten_aussparen": ["*/ImapMail", "*/Mail"],
        "wiederherstellen_hinweis": (
            N_("Thunderbird installieren, aber nicht starten. Ist es geöffnet, "
            "bitte schließen. Dann wiederherstellen und Thunderbird "
            "starten – die E-Mails werden vom Server neu geladen.")
        ),
    },
    {
        "id": "brave",
        # 2.1.2: Programmprofil – wie Thunderbird (s. oben).
        "ganz_ersetzen": True,
        "name": N_("Browser (Brave)"),
        "beschreibung": (
            N_("Lesezeichen, Einstellungen und Erweiterungen deines Browsers. "
            "Verlauf und Zwischenspeicher werden nicht gesichert.")
        ),
        "mehr_erfahren": (
            N_("Gespeicherte Browser-Passwörter sind mit einem Schlüssel aus "
            "dem GNOME-Schlüsselbund verschlüsselt und lassen sich ohne "
            "diesen nicht wiederherstellen. Sie werden deshalb nicht "
            "gesichert – nutze für Passwörter einen Passwort-Manager "
            "oder Brave Sync.")
        ),
        "standard_aktiv": True,
        "prozess": "brave",
        "erkennung": [
            ".config/BraveSoftware/Brave-Browser",
            ".var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser",
        ],
        "wurzeln": [
            ".config/BraveSoftware/Brave-Browser",
            ".var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser",
        ],
        "einschliessen": [
            "Local State",
            "*/Bookmarks",
            "*/Bookmarks.bak",
            "*/Preferences",
            "*/Secure Preferences",
            "*/Custom Dictionary.txt",
            "*/Extensions/**",
            "*/Local Extension Settings/**",
            "*/Sync Extension Settings/**",
        ],
        "ausschliessen": [
            "*/Cache/**",
            "*/Code Cache/**",
            "*/GPUCache/**",
            "*/Service Worker/**",
            "*/History*",
            "*/Visited Links",
            "*/Top Sites*",
            "*/Favicons*",
            "*/Sessions/**",
            "*/IndexedDB/**",
            "*/Local Storage/**",
            "*/Cookies*",
            "*/Login Data*",
        ] + JOURNAL_AUSSCHLUESSE,
        "gruppen": [],
        "wiederherstellen_hinweis": (
            N_("Brave schließen, wiederherstellen, Brave starten.")
        ),
    },
    {
        "id": "desktop",
        "name": N_("Desktop-Einstellungen und eigene Starter"),
        "beschreibung": (
            N_("Hintergrundbild, Tastenkürzel, Erweiterungen der Oberfläche, "
            "Autostart-Einträge, selbst angelegte Programmstarter und "
            "eigene Skripte.")
        ),
        "standard_aktiv": True,
        "prozess": "",
        "erkennung": [".config/dconf", ".local/share/applications"],
        "wurzeln": [
            # dconf: die Binärdatei „user" plus die von Crosswalk selbst
            # abgelegte Textausgabe (dconf dump), aus der bei der
            # Wiederherstellung per „dconf load" eingespielt wird.
            {
                "pfad": ".config/dconf",
                "einschliessen": ["user", "dconf-sicherung.txt"],
            },
            # Bewusst EINZELNE Wurzeln statt „ganz .config": Nur so
            # bleibt die Echtzeit-Überwachung auf die Auswahl begrenzt
            # (Abschnitt 3) und der Rest von .config bleibt draußen.
            {"pfad": ".local/share/gnome-shell/extensions"},
            {"pfad": ".config/autostart"},
            {"pfad": ".local/share/applications"},
            {"pfad": ".local/bin"},
            {"pfad": ".config/monitors.xml"},
            {"pfad": ".config/gtk-3.0/bookmarks"},
            {"pfad": ".config/gtk-4.0"},
        ],
        "einschliessen": [],
        "ausschliessen": list(JOURNAL_AUSSCHLUESSE),
        # H2: Binärdatei und lesbarer Abzug gehören ZUSAMMEN – nur mit
        # identischem Stempel passt der eingespielte Abzug garantiert
        # zur Datenbank desselben Stands. „user" steht vorne: Seine
        # Verarbeitung frischt den Abzug an (siehe Engine).
        "gruppen": [["user", "dconf-sicherung.txt"]],
        "wiederherstellen_hinweis": (
            N_("Bitte abmelden, wiederherstellen und wieder anmelden. Die "
            "Desktop-Einstellungen werden erst beim Anmelden vollständig "
            "übernommen.")
        ),
    },
    {
        "id": "flatpak_config",
        "name": N_("Einstellungen deiner Programme (Software-Store)"),
        "beschreibung": (
            N_("Einstellungen der Programme aus dem Software-Store, "
            "z. B. OnlyOffice. Ohne Zwischenspeicher.")
        ),
        "standard_aktiv": True,
        "prozess": "",
        "erkennung": [".var/app"],
        "wurzeln": [".var/app"],
        "einschliessen": ["*/config/**"],
        "ausschliessen": [
            "*/config/**/Cache/**",
            "*/config/**/cache/**",
            # 2.1.3 (Befund 6): Zwischenspeicher von Electron-/Chromium-
            # Programmen (Signal & Co.) – in beliebiger Tiefe unter
            # config/. Das sind keine Einstellungen, sondern regenerier-
            # bare Caches und Sperr-/Laufzeitdateien.
            "*/config/**/GPUCache/**",
            "*/config/**/Code Cache/**",
            "*/config/**/DawnCache/**",
            "*/config/**/DawnGraphiteCache/**",
            "*/config/**/GrShaderCache/**",
            "*/config/**/ShaderCache/**",
            "*/config/**/Crashpad/**",
            "*/config/**/blob_storage/**",
            "*/config/**/Service Worker/CacheStorage/**",
            "*/config/**/Service Worker/ScriptCache/**",
            "*/config/**/IndexedDB/**",
            "*/config/**/Session Storage/**",
            "*/config/**/LOCK",
            "*/config/**/LOG",
            "*/config/**/LOG.old",
            "*/config/**/*.lock",
            "*/config/**/SingletonLock",
            "*/config/**/SingletonSocket",
            "*/config/**/SingletonCookie",
            "*/config/**/pulse/cookie",
            # Brave und Thunderbird haben eigene Bausteine:
            "*/config/BraveSoftware/**",
            "org.mozilla.Thunderbird/**",
            # 0.2.2 (Befund 7a): Programm-Protokolle generell – nicht
            # nur in den bekannten Electron-Strukturen.
            "**/*.log",
        ] + JOURNAL_AUSSCHLUESSE,
        "gruppen": [],
        "wiederherstellen_hinweis": (
            N_("Das betreffende Programm schließen, wiederherstellen, "
            "Programm starten.")
        ),
    },
    {
        "id": "ssh_gpg",
        "name": N_("Schlüssel für Server und Verschlüsselung (SSH, GPG)"),
        "beschreibung": (
            N_("Für Anwender, die sich per SSH mit Servern verbinden oder "
            "E-Mails außerhalb von Thunderbird verschlüsseln. Wenn du "
            "nicht weißt, was das ist, brauchst du es nicht.")
        ),
        "mehr_erfahren": (
            N_("Private Schlüssel liegen danach auf dem Netzlaufwerk. Nur "
            "aktivieren, wenn das Netzlaufwerk entsprechend geschützt ist.")
        ),
        "standard_aktiv": False,
        "prozess": "",
        "erkennung": [".ssh", ".gnupg"],
        "wurzeln": [".ssh", ".gnupg"],
        "einschliessen": ["**"],
        "ausschliessen": [
            "agent*",
            "S.*",
            "*.lock",
            "random_seed",
        ] + JOURNAL_AUSSCHLUESSE,
        "gruppen": [],
        "wiederherstellen_hinweis": (
            N_("Nach dem Wiederherstellen die Rechte prüfen: Der Ordner "
            ".ssh darf nur für dich lesbar sein.")
        ),
    },
    {
        "id": "keyrings",
        "name": N_("Gespeicherte Passwörter des Systems (Schlüsselbund)"),
        "beschreibung": (
            N_("Passwörter, die Programme im System-Schlüsselbund ablegen, "
            "z. B. WLAN- oder Netzlaufwerk-Zugänge. Lässt sich nur mit "
            "demselben Anmeldepasswort wieder öffnen.")
        ),
        "standard_aktiv": False,
        "prozess": "",
        "erkennung": [".local/share/keyrings"],
        "wurzeln": [".local/share/keyrings"],
        "einschliessen": ["**"],
        "ausschliessen": list(JOURNAL_AUSSCHLUESSE),
        "gruppen": [],
        "wiederherstellen_hinweis": (
            N_("Abmelden, wiederherstellen, wieder anmelden.")
        ),
    },
]

_BY_ID = {p["id"]: p for p in PRESETS}


# ---------------------------------------------------------------------------
# Grundfunktionen
# ---------------------------------------------------------------------------
def get_preset(preset_id: str) -> dict | None:
    return _BY_ID.get(preset_id)


def _norm(rel: str) -> str:
    return rel.replace(os.sep, "/").strip("/")


def wurzeln_des_bausteins(preset: dict) -> list[dict]:
    """Wurzeln vereinheitlicht: {pfad, einschliessen, ausschliessen}."""
    result = []
    for eintrag in preset.get("wurzeln", []):
        if isinstance(eintrag, str):
            result.append(
                {
                    "pfad": _norm(eintrag),
                    "einschliessen": preset.get("einschliessen") or ["**"],
                    "ausschliessen": preset.get("ausschliessen") or [],
                }
            )
        else:
            result.append(
                {
                    "pfad": _norm(eintrag["pfad"]),
                    "einschliessen": eintrag.get("einschliessen")
                    or preset.get("einschliessen")
                    or ["**"],
                    "ausschliessen": eintrag.get("ausschliessen")
                    or preset.get("ausschliessen")
                    or [],
                }
            )
    return result


def erkannte_wurzeln(preset: dict, home: Path) -> list[dict]:
    """Nur die Wurzeln, die auf diesem Rechner wirklich existieren."""
    home = Path(home)
    return [
        w for w in wurzeln_des_bausteins(preset) if (home / w["pfad"]).exists()
    ]


def ist_erkannt(preset: dict, home: Path) -> bool:
    """Baustein wird nur angeboten, wenn ein Erkennungspfad existiert."""
    home = Path(home)
    return any((home / _norm(p)).exists() for p in preset.get("erkennung", []))


@lru_cache(maxsize=200_000)
def _segment_match(pfad: str, muster: str) -> bool:
    """Pfadsegmentweiser Mustervergleich.

    ``*`` steht für genau EIN Segment (beliebige Zeichen außer „/“),
    ``**`` für beliebig viele Segmente (auch keines). Innerhalb eines
    Segments bleiben ``?`` und Zeichenklassen (``[0-9]``) erlaubt.

    Hintergrund: ``fnmatch`` lässt ``*`` auch über „/“ greifen –
    ``*/prefs.js`` traf dann auch ``tief/verschachtelt/prefs.js``.
    Für Positivlisten ist das zu breit (Befund N).

    0.2.2 (Befund 3a): gecacht – die Zeitleiste prüft tausende Pfade
    gegen dieselben Muster; die Funktion ist rein, das Ergebnis hängt
    nur von den beiden Zeichenketten ab.
    """
    p_teile = _norm(pfad).split("/")
    m_teile = _norm(muster).split("/")

    def ab(i: int, j: int) -> bool:
        if j == len(m_teile):
            return i == len(p_teile)
        teil = m_teile[j]
        if teil == "**":
            # ** frisst 0..n Segmente
            return any(ab(k, j + 1) for k in range(i, len(p_teile) + 1))
        if i == len(p_teile):
            return False
        return fnmatch.fnmatchcase(p_teile[i], teil) and ab(i + 1, j + 1)

    return ab(0, 0)


def _passt(rel_in_wurzel: str, einschliessen: list[str],
           ausschliessen: list[str]) -> bool:
    """Positivlisten-Logik: Treffer in einschliessen, keiner in ausschliessen."""
    rel_in_wurzel = _norm(rel_in_wurzel)
    for muster in ausschliessen:
        if _segment_match(rel_in_wurzel, muster):
            return False
    for muster in einschliessen:
        if _segment_match(rel_in_wurzel, muster):
            return True
    return False


def wurzel_matcht(preset: dict, wurzel: dict, rel: str) -> bool:
    """True, wenn ``rel`` (home-relativ) unter dieser Wurzel ausgewählt ist."""
    rel = _norm(rel)
    pfad = wurzel["pfad"]
    if rel == pfad:
        # Die Wurzel selbst ist eine Datei (z. B. .config/dconf/user).
        return True
    if not rel.startswith(pfad + "/"):
        return False
    return _passt(
        rel[len(pfad) + 1:], wurzel["einschliessen"], wurzel["ausschliessen"]
    )


def matcht_baustein(preset: dict, rel: str, home: Path) -> bool:
    """True, wenn ``rel`` zu diesem Baustein gehört und gesichert wird."""
    for wurzel in erkannte_wurzeln(preset, home):
        if wurzel_matcht(preset, wurzel, rel):
            return True
    return False


def baustein_fuer_pfad(rel: str, home: Path,
                       aktive_ids: list[str]) -> dict | None:
    """Welcher aktivierte Baustein deckt diesen Pfad ab? (oder None)"""
    for preset_id in aktive_ids:
        preset = get_preset(preset_id)
        if preset and matcht_baustein(preset, rel, home):
            return preset
    return None


# ---------------------------------------------------------------------------
# Gruppen (Abschnitt 4.3)
# ---------------------------------------------------------------------------
def gruppenmitglieder(rel: str, home: Path, aktive_ids: list[str]) -> list[str]:
    """Alle Gruppen-Dateien desselben Profils (inkl. ``rel`` selbst).

    Gruppen-Namen sind relativ zum Profilordner – dem ersten Ordner
    unterhalb der Wurzel (z. B. ``.thunderbird/xyz.default/``); bei
    Dateien direkt in der Wurzel (z. B. ``.config/dconf/user``) ist
    die Wurzel selbst der Profilordner. Ändert sich ``key4.db``,
    gehört ``logins.json`` aus demselben Profilordner zwingend dazu.
    Leere Liste, wenn ``rel`` zu keiner Gruppe gehört.

    Steht eine Datei in MEHREREN Gruppen (z. B. ``key4.db`` bei den
    Zugängen und bei OpenPGP), wird die Vereinigung aller Gruppen
    geliefert – transitiv geschlossen, also inklusive der Mitglieder
    von Mitgliedern. Nur so entsteht ein wirklich konsistenter Stand.
    """
    rel = _norm(rel)
    for preset_id in aktive_ids:
        preset = get_preset(preset_id)
        if not preset or not preset.get("gruppen"):
            continue
        for wurzel in erkannte_wurzeln(preset, home):
            pfad = wurzel["pfad"]
            if not rel.startswith(pfad + "/"):
                continue
            rest = rel[len(pfad) + 1:]
            teile = rest.split("/")
            name = teile[-1]
            # Gruppen-Namen sind relativ zum Profilordner – dem ersten
            # Ordner unterhalb der Wurzel (z. B. .thunderbird/xyz.default/).
            # Liegt die Datei DIREKT in der Wurzel (z. B. .config/dconf/
            # user im Desktop-Baustein, H2), ist die Wurzel selbst der
            # „Profilordner".
            praefix = f"{pfad}/{teile[0]}" if len(teile) >= 2 else pfad
            # Transitiver Abschluss: jede Gruppe, die ein bereits
            # erfasstes Mitglied enthält, wird komplett aufgenommen.
            betroffen = {name}
            geaendert = True
            while geaendert:
                geaendert = False
                for gruppe in preset["gruppen"]:
                    if betroffen.intersection(gruppe):
                        neu = set(gruppe) - betroffen
                        if neu:
                            betroffen |= neu
                            geaendert = True
            if len(betroffen) == 1:
                continue  # keine Gruppe getroffen
            # Deterministische Reihenfolge: wie in den Gruppen notiert.
            reihenfolge = [
                mitglied
                for gruppe in preset["gruppen"]
                for mitglied in gruppe
                if mitglied in betroffen
            ]
            einmalig = list(dict.fromkeys(reihenfolge))
            einmalig.extend(sorted(betroffen - set(einmalig)))
            return [f"{praefix}/{mitglied}" for mitglied in einmalig]
    return []


# ---------------------------------------------------------------------------
# Aufzählung (Scan, Größenanzeige, Wiederherstellung)
# ---------------------------------------------------------------------------
def dateien_des_bausteins(preset: dict, home: Path):
    """Liefert alle ausgewählten Dateien des Bausteins (home-relativ)."""
    home = Path(home)
    for wurzel in erkannte_wurzeln(preset, home):
        basis = home / wurzel["pfad"]
        if basis.is_file():
            yield wurzel["pfad"]
            continue
        if not basis.is_dir():
            continue
        for root, dirs, files in os.walk(basis):
            # Ausschluss-Ordner gar nicht erst betreten (z. B. Cache).
            rel_dir = os.path.relpath(root, basis)
            kandidaten = _ordner_muster(wurzel["ausschliessen"])
            if kandidaten:
                dirs[:] = [
                    d for d in dirs
                    if not any(
                        _segment_match(
                            d if rel_dir == "." else f"{rel_dir}/{d}", m
                        )
                        for m in kandidaten
                    )
                ]
            for name in files:
                rel_in_wurzel = (
                    name if rel_dir == "." else f"{rel_dir}/{name}"
                )
                if _passt(rel_in_wurzel, wurzel["einschliessen"],
                          wurzel["ausschliessen"]):
                    yield f"{wurzel['pfad']}/{rel_in_wurzel}"


def _ordner_muster(ausschliessen: list[str]) -> list[str]:
    """Macht aus Datei-Ausschlüssen Ordner-Ausschlüsse („a/**" → „a")."""
    muster = []
    for m in ausschliessen:
        if m.endswith("/**"):
            muster.append(m[:-3])
    return muster


# ---------------------------------------------------------------------------
# Beobachtungs-Verengung (M2, Arbeitsauftrag 2.1.1)
# ---------------------------------------------------------------------------
def relevante_unterordner(wurzel: dict) -> set[str] | None:
    """Unterordner der Profilebene, die gesicherte Dateien enthalten
    können – abgeleitet aus der Positivliste.

    Beispiel Brave: „*/Extensions/**" → {„Extensions"} – Cache & Co.
    tauchen in keiner Positiv-Regel auf und brauchen daher keinen
    Beobachtungspunkt. ``None`` = nicht eingrenzbar (Positivliste
    „**" oder Platzhalter-Ebene) → Wurzel rekursiv beobachten.
    """
    einschliessen = wurzel.get("einschliessen") or ["**"]
    if "**" in einschliessen:
        return None
    relevant: set[str] = set()
    for muster in einschliessen:
        teile = muster.split("/")
        rest = teile[1:] if teile and teile[0] == "*" else teile
        if not rest:
            continue
        if rest[0] == "**":
            return None
        if len(rest) >= 2:
            if any(zeichen in rest[0] for zeichen in "*?["):
                return None  # Platzhalter-Ebene → nicht eingrenzbar
            relevant.add(rest[0])
        # len(rest) == 1 → Datei im Profilordner bzw. in der Wurzel,
        # wird von der flachen Beobachtung erfasst.
    return relevant


def beobachten_aussparungen(preset: dict, wurzel: dict) -> list[str]:
    """Ordner-Muster, die NICHT beobachtet werden: die Ordner-
    Ausschlüsse des Bausteins plus explizite Aussparungen (z. B. die
    großen Mail-Ablagen bei Thunderbird, M2)."""
    return _ordner_muster(wurzel.get("ausschliessen") or []) + list(
        preset.get("beobachten_aussparen", []))


def ausgespart(unterordner_name: str, aussparungen: list[str]) -> bool:
    """Trifft eine Aussparung auf den Profil-Unterordner?  Der Abgleich
    nutzt einen Platzhalter für die Profilebene („x/Cache" trifft das
    Muster „*/Cache")."""
    return any(
        _segment_match(f"x/{unterordner_name}", m) for m in aussparungen
    )


def groesse_des_bausteins(preset: dict, home: Path) -> int:
    """Summe der Dateigrößen in Bytes (0 bei Fehlern)."""
    home = Path(home)
    total = 0
    for rel in dateien_des_bausteins(preset, home):
        try:
            total += (home / rel).stat().st_size
        except OSError:
            pass
    return total
