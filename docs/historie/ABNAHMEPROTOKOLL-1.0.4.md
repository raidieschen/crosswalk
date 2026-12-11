# Abnahmeprotokoll 1.0.4 – Debian-Paket (Lieferung 1)

Version: **1.0.4** (Paketversion **1.0.4-1**) · Vorgänger: 1.0.3
(abgenommen) · Auftrag: `Crosswalk-Auftrag-1.0.4.md` +
`acceptance-1.0.4.zip` (Archiv-SHA256
`38c835fd9093e726c749fd236a7c8f72aa3e4544970dc0b68366754de809455a`,
vor Beginn verifiziert; `acceptance/` unverändert, `SHA256SUMS`
26/26 OK)

## 1. Umsetzung

| Soll | Änderung | Dateien |
|---|---|---|
| Bau (2.1) | `packaging/deb/build.sh [ZIELORDNER]` (Standard `dist/`): liest die Version einzig aus `crosswalk/__init__.py` und die Revision aus `packaging/deb/REVISION` (`1`), baut in `mktemp -d` mit Bash/Coreutils/`dpkg-deb --root-owner-group` (kein debhelper/fakeroot/Netz), letzte stdout-Zeile = Paketpfad; Caches werden aus dem Arbeitsordner entfernt; zweiter Bau, gleiche Dateiliste (Test grün) | `packaging/deb/build.sh`, `packaging/deb/REVISION` |
| Inhalt (2.2) | Starter 0755, Programmordner `/usr/lib/crosswalk/crosswalk/` byte-gleich samt `.mo` und `gui/assets/`, Menüeintrag, 8 Symbole byte-gleich, AppStream, Systemgrenze, `README.md`/`CHANGELOG.md`/`LICENSE` byte-gleich unter `/usr/share/crosswalk/`, DEP-5-`copyright`; root/root, Ordner 0755, Dateien 0644; nichts außerhalb der erlaubten Wurzeln | `packaging/deb/paket/…`, `packaging/deb/steuer/postinst` |
| Steuerdaten (2.3) | `DEBIAN/control` mit allen Pflichtfeldern, `Depends` inkl. `python3 (>= 3.12)`, `Recommends: pkexec`, englische Beschreibung ohne „sync“; `DEBIAN/md5sums` über alle Nutzdaten (Gegenprobe `md5sum -c`: 55/55 OK) | `packaging/deb/build.sh` (erzeugt beides) |
| Starter (2.4) | wortgleich zum Auftrag: `#!/bin/sh`, `PYTHONPATH="/usr/lib/crosswalk…"`, `mkdir -p "$HOME/.local/share/crosswalk"`, `exec /usr/bin/python3 -m crosswalk "$@" 2>>"…/last_start.log"`; Funktionsprobe grün | `packaging/deb/paket/usr/bin/crosswalk` |
| Menüeintrag (2.5) | wie der aus `install.sh`, aber `TryExec=/usr/bin/crosswalk`, `Exec=/usr/bin/crosswalk --show`, `Keywords=backup;nas;synology;` (ohne „sync“, C13-Rest nur hier behoben); `Icon`/`StartupWMClass` = `de.f43.Crosswalk` | `packaging/deb/paket/usr/share/applications/de.f43.Crosswalk.desktop` |
| AppStream (2.6) | `component type="desktop-application"`, `id`, `metadata_license` CC0-1.0, `project_license` GPL-3.0-or-later, `name`, `summary` + `description` (EN Pflicht, DE per `xml:lang`), `launchable`, `url`, `developer`, `content_rating type="oars-1.1"`, `releases` mit `1.0.4` als erstem Eintrag (ohne Revision); kein „sync“-Teilwort; keine Bildschirmfotos (Lieferung 1) | `packaging/deb/paket/usr/share/metainfo/de.f43.Crosswalk.metainfo.xml` |
| Systemgrenze (2.7) | `/usr/lib/sysctl.d/60-crosswalk-inotify.conf` mit den Werten aus `syslimits.py` (524288/1024), gleicher Dateiname wie die App-Datei unter `/etc/sysctl.d/`; `syslimits.py` unverändert | `packaging/deb/paket/usr/lib/sysctl.d/60-crosswalk-inotify.conf` |
| Paketskripte (2.8) | nur `postinst` (`set -e`, bei `configure`: `sysctl --system >/dev/null 2>&1 \|\| true`); kein `/home`, kein `$HOME`, kein `kill`/`pkill` | `packaging/deb/steuer/postinst` |
| Autostart (3.1) | `PAKET_PROGRAMM = "/usr/bin/crosswalk"`, `laeuft_aus_paket()` (wahr unter `/usr/lib/crosswalk/`); `enable()` schreibt aus dem Paket `Exec=/usr/bin/crosswalk --hidden` + `TryExec=/usr/bin/crosswalk`; aus dem Quellordner unverändert | `crosswalk/autostart.py` |
| Hilfe (3.2) | `find_doc()` sucht zusätzlich in `/usr/share/crosswalk/` | `crosswalk/gui/pages.py` |
| install.sh (3.3) | ganz am Anfang: meldet `dpkg-query` „install ok installed", Abbruch mit rc≠0 und Paket-Meldung, es wird nichts angelegt; ohne `dpkg-query` geht es normal weiter | `install.sh` |
| Doku/Version (4) | `__version__ = "1.0.4"`; README: Stand 1.0.4, Installation zuerst Paket (`crosswalk_1.0.4-1_all.deb`, Store) dann Quelltext, Wechsel-Hinweis mit `uninstall.sh`, Deinstallation Paket via Store / Quelltext via `uninstall.sh`, Entwickler-Abschnitt mit Bau-Kommando, Update-Hinweis; CHANGELOG `## 1.0.4 – Debian-Paket` mit `1.0.4-1`; 1.0.3-Protokoll + Nachweise nach `docs/historie/` | `crosswalk/__init__.py`, `README.md`, `CHANGELOG.md`, `docs/` |
| `.gitignore` | war in den Quellarchiven 1.0.2/1.0.3 nicht enthalten (nur im GitHub-Repo); der Auftrag setzt sie voraus („steht schon drin") – neu angelegt mit `dist/`, `__pycache__/`, `*.pyc`, `.pytest_cache/` | `.gitignore` |

Nicht Teil des Auftrags (unverändert): `syslimits.py`, Sicherungslogik,
Oberfläche, `uninstall.sh`, `__main__.py`; keine eigene Paketquelle, keine
Signatur, kein Selbst-Neustart nach Update (Lieferung 2); kein Flatpak;
keine Bildschirmfotos in den AppStream-Daten; keine automatische Ablösung
einer `install.sh`-Installation; `install.sh` bleibt im Quelltext.

## 2. Abnahmetests

- Neu: `acceptance/test_abnahme_paket.py` (25 Tests, 26 Läufe;
  `test_install_sh_verweigert_neben_dem_paket` zweimal). Die Tests bauen
  das Paket mit dem echten `build.sh` und prüfen es mit `dpkg-deb`.
- Geändert: `test_abnahme_basis.py` (`VERSION = "1.0.4"`,
  `VORGAENGER = "1.0.3"`). Alle übrigen Dateien unverändert.
- `acceptance/` unverändert gelassen; `sha256sum -c acceptance/SHA256SUMS`
  aus dem Ordner: 26/26 OK.

## 3. Testergebnisse

| Lauf | Ergebnis |
|---|---|
| Basislauf (1.0.3 + dieses Abnahmepaket, kombiniert `pytest acceptance/ tests/`) | **16 failed, 606 passed, 2 skipped, 17 errors** – `docs/abnahme-1.0.4/basislauf.txt`; Abweichung vom Soll (15/607/1/17) siehe §5 |
| Abnahmepaket (`pytest acceptance/`) | **371 grün** – `docs/abnahme-1.0.4/volllauf.txt` |
| Projekttests (`pytest tests/`, ohne GTK) | **268 grün, 2 übersprungen** – `docs/abnahme-1.0.4/projekttests.txt` |
| GUI-Rauchtest (`tests/test_gui_smoke.py`, xvfb) | **34 grün** – `docs/abnahme-1.0.4/gui-smoke.txt` |
| Belastung (`tests/test_baum_stress.py`, xvfb) | **3 grün** – `docs/abnahme-1.0.4/stress.txt` |

Alle Suiten sequenziell gefahren (Hinweis des Prüfers:
`test_watch_linux.py::test_umbenennung_wird_gepaart` ist zeitkritisch).
Die Abnahme läuft hier unter einem bwrap-Overlay, das dem System-Python
`/usr/bin/python3` die Laufzeit-Abhängigkeit `watchdog` sichtbar macht –
die Funktionsprobe des Starters (`test_starter_startet_das_paket`) ruft
wie das Zielsystem ausdrücklich `/usr/bin/python3` auf (Auftrag §7,
Hinweis zur Funktionsprobe).
Anmerkung zum ersten Abnahmelauf: `test_abnahmeprotokoll_zur_version`
lief dort einmalig rot, weil dieses Protokolldokument erst nach dem
Lauf angelegt wurde; der Lauf mit vorhandener Datei ergab 371/371 grün.
Die zwei Übersprungenen in den Projekttests sind die Sitzungsbus-Tests
(ohne Sitzungsbus eingerichtet) – dasselbe Umgebungsbild wie in 1.0.3;
beim Prüfer (mit Sitzungsbus) ist es 1 Übersprungener.

## 4. Nachweise

### 4.1 Basislauf

`docs/abnahme-1.0.4/basislauf.txt` – kombiniert `pytest acceptance/
tests/` gegen die extrahierte 1.0.3 mit dem Abnahmepaket 1.0.4:
16 failed, 606 passed, 2 skipped, 17 errors = 33 rote Tests
(basis 6, freigabe 1, paket 25, plus `test_bauergebnis_ist_nicht_im_quelltext`,
weil die vom Auftrag vorausgesetzte `.gitignore` im Quellarchiv 1.0.3
fehlte – siehe §5). Aufschlüsselung der Roten geprüft; alle 33 gründen
ausschließlich im noch nicht umgesetzten Auftrag.

### 4.2 Volllauf, Projekttests, GUI-Rauchtest, Belastung

Abnahmepaket **371/371 grün** (`volllauf.txt`), Projekttests
**268 grün, 2 übersprungen** (`projekttests.txt`), GUI-Rauchtest
**34/34 grün** (`gui-smoke.txt`), Belastung **3/3 grün** (`stress.txt`).
Referenz des Prüfers (Wegwerf-Kopie): 639 grün + 1 übersprungen –
hier 638 grün + 2 übersprungen aus §3 genanntem Umgebungsgrund.

### 4.3 Paket

`crosswalk_1.0.4-1_all.deb` (eigene Datei neben dem Quellarchiv),
SHA-256 in `paket-sha256.txt`; `dpkg-deb -I` als `paket-info.txt`,
`dpkg-deb -c` als `paket-inhalt.txt`. Das Paket liegt nicht im
Quellarchiv (Beleg im Archiv-Listing: 0 Treffer für
`pytest-cache|__pycache__|\.pyc|\.deb$`).

### 4.4 lintian

lintian ist in der Entwicklungsumgebung nicht verfügbar und nicht
installierbar (kein root, kein Netz) – Stellungnahme und Ersatzprüfungen
in `lintian.txt`. Der Lauf ist beim Praxisnachweis nachzuholen.

### 4.5 Probeinstallation

Kein Ubuntu-24.04-Container und keine VM verfügbar (kein root, kein
docker/podman) – Stellungnahme und Ersatzprüfungen in `probe.txt`:
Entpacken (dpkg-deb -x/-e), md5sums-Gegenprobe (55/55 OK) und
Starter-Funktionsprobe (`Crosswalk 1.0.4`, rc 0, `last_start.log` leer).
`apt install`/`dpkg -L`/`apt remove` holt der Praxisnachweis (§8) nach.

## 5. Einwände und Beobachtungen

- **`.gitignore` fehlte im Quellarchiv.** Der Auftrag sagt „`dist/` steht
  in `.gitignore` (steht schon drin)" – in den ausgelieferten
  Quellarchiven 1.0.2 und 1.0.3 ist keine `.gitignore` enthalten (sie
  existiert nur im GitHub-Repo). Folge: Der Basislauf zeigt 33 rote
  Tests statt der erwarteten 32 (das Soll „Grün schon gegen 1.0.3: kein
  `.deb` im Quelltext" gilt nur mit `.gitignore`; ohne sie scheitert
  `test_bauergebnis_ist_nicht_im_quelltext` an deren zweiter Bedingung).
  In 1.0.4 ist `.gitignore` neu angelegt, der Test ist grün.
- **„Bekannte Grenzen" ohne neunten nummerierten Punkt.** Der
  unveränderte Test `test_alle_acht_grenzen_bleiben_stehen` verlangt
  exakt acht Punkte. Der neue Auftrags-Hinweis (nach Paket-Update läuft
  die bisherige Instanz bis zur nächsten Anmeldung) steht darum als
  eingerückter Absatz zu Punkt 8 im selben Abschnitt – Inhalt wie
  beauftragt, Zählung unverändert.
- **Skip-Differenz zum Prüfer-Soll** (Basislauf 2 statt 1 übersprungen;
  Vollläufe 2 statt 1): Umgebungsbedingt ohne Sitzungsbus, identisch zu
  den akzeptierten Läufen der 1.0.3; keine inhaltliche Abweichung.
- **Beobachtung am Rand (nicht geändert, Auftrag §5):** Der Menüeintrag
  aus `install.sh` trägt weiter `Keywords=synology;sync;backup;` (C13-Rest);
  nur der Paket-Eintrag ist beauftragt bereinigt. Ebenso unverändert:
  die `pkill`-Aufrufe in `install.sh` (Quelltext-Installation darf eine
  laufende Instanz beenden, Paketskripte dürfen das nicht).
