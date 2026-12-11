# Abnahmeprotokoll 1.0.5 – Einrichtung erst am Ende, Paketpflege

Version: **1.0.5** (Paketversion **1.0.5-1**) · Vorgänger: 1.0.4
(abgenommen: Abnahmepaket byte-gleich, Paket-SHA-256
`f1fe0b61…bd20` bestätigt, Volllauf 639 grün / 1 übersprungen) ·
Auftrag: `Crosswalk-Auftrag-1.0.5.md` + `acceptance-1.0.5.zip`
(Archiv-SHA256
`2713edec98e15703766180279147c215dedfeb0f9e90d2039e7b88ec2c59eaae`,
vor Beginn verifiziert; `acceptance/` unverändert, `SHA256SUMS`
28/28 OK)

## 1. Umsetzung

| Soll | Änderung | Dateien |
|---|---|---|
| Festlegung „erst sammeln, am Ende ausführen" (A2) | Neues, GTK-freies Modul mit Vormerk-API: `ziel_vormerken(ziel, mount)` (nur merken, verwirft Vorheriges), `fortfuehren_vormerken()`, `ziel_verwerfen()` (Vormerkungen weg, gemerkte Speicherwerte zurück), `abschliessen(excluded, presets)` (ohne Ziel `ValueError`; schreibt target/source/listen sortiert, `expected_mount` nur wenn ermittelt und bisher leer, ggf. `adopt_existing_on_start`, **genau einmal** `save()`, `stat_set("setup_ts", …)`, `set_paused(False)`, **genau einmal** `reload_config()`) | `crosswalk/einrichtung.py` (neu) |
| A1: Stillstand ohne Rückmeldung | `bestand_zaehlen(ziel, fortschritt, abbruch) -> Bestand` (anzahl/groesse/neueste/abgebrochen): `.crosswalk` zählt nicht, fehlender Ordner → 0 ohne Ausnahme, Fortschritt frühestens alle 100 / spätestens alle 500 Dateien und zum Schluss die Gesamtzahl, Abbruch-`Event` spätestens alle 100 Dateien geprüft | `crosswalk/einrichtung.py` |
| Assistent Schritt 1 | „Weiter": Knopf aus + „Prüfe …", Statuszeile mit Spinner („Prüfe Verbindung …"), prüft **ohne zu speichern** (neuer Prüf-Modus der TargetSection), dann `ziel_vormerken` + Hintergrundsuche mit laufender Zahl „Suche vorhandene Sicherung … ({anzahl} Datei/Dateien)" (`fmt_count`, `GLib.idle_add`); 0 Dateien → Schritt 2, sonst Karte (Fokus auf erstem Knopf), „Weiter" bleibt aus; Ordner-Änderung bricht ab (`Event` + Laufnummer, überholte Ergebnisse verworfen, Vormerkung/Karte weg, „Weiter" an); Karte samt Knopfreihe entfernbar; Knopfreihe wird nach dem Einblenden in den sichtbaren Ausschnitt gerollt (GTK4 rollt bei programmatischem Fokus nicht von allein – beim Sichtprüf-Nachweis aufgefallen, siehe §5) | `crosswalk/gui/wizard.py` |
| A3: Zurückholen ohne Überschreiben | „Daten auf diesen Rechner zurückholen" ruft **zuerst** `zurueckholen_vorbereiten()` (hält die Sicherung an via `set_paused(True)`, setzt target/ggf. expected_mount/source **nur im Speicher**, merkt die alten Werte), **dann** erst den Wiederherstellungs-Assistenten; danach `fortfuehren_vormerken()`. Reihenfolge per AST-Test abgesichert | `crosswalk/gui/wizard.py`, `crosswalk/einrichtung.py` |
| „Fertig" | Systemgrenze-Prüfung bleibt; danach Knopf aus + „Richte Sicherung ein …", `abschliessen(...)`, Fenster zu, `on_finished` | `crosswalk/gui/wizard.py` |
| TargetSection | Neuer Modus `pruefen(on_fertig)` mit `on_fertig(ok, ziel, ermittelter_mount)`: prüft wie bisher, schreibt nichts, kein `reload_config`, kein `on_saved`. Einstellungen-Seite (`pruefen_speichern`) unverändert | `crosswalk/gui/pages.py` |
| Texte | Neu: „Suche vorhandene Sicherung …", ngettext-Paar „… ({anzahl} Datei)"/„… Dateien)", „Richte Sicherung ein …"; entfallen: „Sicherungsordner gespeichert.", „Sicherung wird fortgeführt – vorhandene Daten bleiben erhalten."; Kataloge en/fr/es nachgezogen (506 Einträge), `.mo` neu gebaut, keine verwaisten Einträge | `crosswalk/locale/**` |
| Eigene Tests | `test_wizard_shows_existing_backup_options` an 1.0.5 angepasst („Fortführen" merkt nur vor, Konfiguration unberührt); neu `test_wizard_zaehlt_bestand_ohne_zu_speichern`: Statuszeile zeigt während der Suche eine Zahl, `config.target` bleibt bis zur Entscheidung leer | `tests/test_gui_smoke.py` (ausdrücklich erlaubt, Auftrag §2.6) |
| Paketpflege: Steuerdaten | `Depends` einzeilig (Inhalt unverändert) | `packaging/deb/build.sh` |
| Paketpflege: Änderungsprotokoll | `packaging/deb/changelog` im Debian-Format: `crosswalk (1.0.5-1) unstable; urgency=medium` mit sechs `  * `-Punkten (englisch), Schlusszeile ` -- Stefan Fehr <4680256+raidieschen@users.noreply.github.com>  Thu, 10 Dec 2026 18:00:00 +0100`; darunter der Eintrag 1.0.4-1 → Paket als `usr/share/doc/crosswalk/changelog.Debian.gz` (`gzip -9n`, 0644) | `packaging/deb/changelog`, `packaging/deb/build.sh` |
| Paketpflege: Handbuchseiten | `crosswalk.1` (EN) + `crosswalk.de.1` (DE), `.TH … "2026-12-10" "Crosswalk 1.0.5"`, alle Pflichtabschnitte (NAME/SYNOPSIS/DESCRIPTION/OPTIONS/FILES/SEE ALSO/AUTHOR bzw. BEZEICHNUNG/ÜBERSICHT/BESCHREIBUNG/OPTIONEN/DATEIEN/SIEHE AUCH/AUTOR), Beschreibung ≥60 Wörter, alle Optionen aus `__main__.py` + `--help`, FILES mit config.json, crosswalk.log, state.db, 60-crosswalk-inotify.conf, `.crosswalk` (plus last_start.log, Autostart-Datei, /etc-Vorrang, `<Sicherungsordner>/.crosswalk/`); ohne „sync"-Teilwort; im Paket als `usr/share/man/man1/crosswalk.1.gz` und `usr/share/man/de/man1/crosswalk.1.gz` (`gzip -9n`, 0644) | `packaging/deb/man/crosswalk.1`, `packaging/deb/man/crosswalk.de.1`, `packaging/deb/build.sh` |
| Doku/Version | `__version__ = "1.0.5"`; README: Stand 1.0.5, `crosswalk_1.0.5-1_all.deb`, `Crosswalk-Quellcode-1.0.5.zip`, Store-**Warnung** mit `sha256sum`-Vergleich im Abschnitt Installation, Verweis auf `man crosswalk`, Einrichtung „eingerichtet wird erst mit **Fertig**"; CHANGELOG `## 1.0.5 – …` nennt `1.0.5-1`; AppStream-`release` 1.0.5 als erster Eintrag; 1.0.4-Protokoll + Nachweise nach `docs/historie/` | `crosswalk/__init__.py`, `README.md`, `CHANGELOG.md`, Metainfo, `docs/` |

Nicht Teil des Auftrags (unverändert, Auftrag §5): eigene Paketquelle
(kommt mit 1.0.6), Handbuchseiten fr/es, übersetzte `--help`-Texte,
Sicherungslogik/`engine.py`/`state.py`/`versioning.py`,
Wiederherstellungs-Assistent, Einstellungen-Seite, `syslimits`,
`install.sh`/`uninstall.sh`. Befund A4 (kleiner Ruckler) ist als
Beobachtung geführt, nicht behebbar gemacht (§5).

## 2. Abnahmetests

- Neu: `acceptance/test_abnahme_einrichtung.py` (17 Tests: Zählen,
  Fortschritts-Taktung 100/500, Abbruch, Vormerken/Verwerfen,
  Zurückholen im Speicher, Abschluss mit genau einem `save()` und
  einem `reload_config()`, zwei Live-Läufe gegen die echte Engine,
  statische Prüfungen zu Strings und Reihenfolge).
- Neu: `acceptance/test_abnahme_paketpflege.py` (13 Läufe:
  einzeilige Steuerfelder, changelog.Debian.gz, Handbuchseiten
  Struktur/Inhalt/private Angaben, groff, lintian,
  README-Warnung/Paketbeschreibung, Metainfo, CHANGELOG).
- Geändert: `test_abnahme_paket.py` (zwei zusätzliche erlaubte
  Wurzeln für die Handbuchseiten), `test_abnahme_basis.py`
  (`VERSION = "1.0.5"`, `VORGAENGER = "1.0.4"`).
- `acceptance/` unverändert gelassen; `sha256sum -c acceptance/SHA256SUMS`
  aus dem Ordner: 28/28 OK.

## 3. Testergebnisse

| Lauf | Ergebnis |
|---|---|
| Basislauf (1.0.4 + dieses Abnahmepaket, kombiniert `pytest acceptance/ tests/`) | **34 failed, 632 passed, 5 skipped** – `docs/abnahme-1.0.5/basislauf.txt`; erwartet waren „34 rot, deren 3 Läufe übersprungen" (plus 1 Bus-Übersprungung) – Abweichung nur bei den Übersprungenen, siehe §5 |
| Abnahmepaket (`pytest acceptance/`) | **398 grün, 3 übersprungen** (401 Läufe; groff ×2, lintian – Werkzeuge fehlen hier) – `docs/abnahme-1.0.5/volllauf.txt` |
| Projekttests (`pytest tests/`, ohne GTK) | **268 grün, 2 übersprungen** – `docs/abnahme-1.0.5/projekttests.txt` |
| GUI-Rauchtest (`tests/test_gui_smoke.py`, xvfb) | **35 grün** – `docs/abnahme-1.0.5/gui-smoke.txt` |
| Belastung (`tests/test_baum_stress.py`, xvfb) | **3 grün** – `docs/abnahme-1.0.5/stress.txt` |

Alle Suiten sequenziell gefahren (Hinweis des Prüfers:
`test_watch_linux.py::test_umbenennung_wird_gepaart` ist zeitkritisch).
Die Abnahme läuft unter demselben bwrap-Overlay wie in 1.0.4, das dem
System-Python `/usr/bin/python3` die Laufzeit-Abhängigkeit `watchdog`
sichtbar macht.

## 4. Nachweise

### 4.1 Basislauf

`docs/abnahme-1.0.5/basislauf.txt` – kombiniert `pytest acceptance/
tests/` gegen die extrahierte 1.0.4 mit dem Abnahmepaket 1.0.5:
**34 failed, 632 passed, 5 skipped**. Aufschlüsselung der 34 Roten
geprüft: basis 6, einrichtung 17, freigabe 1, paketpflege 10
(13 Läufe, davon 3 ohne groff/lintian übersprungen) – exakt das
auftragsgemäße Bild „37 rot, ohne groff+lintian 34 rot, deren 3 Läufe
übersprungen". Alle 34 gründen ausschließlich im noch nicht
umgesetzten Auftrag. Die fünf Übersprungenen: 2 groff + 1 lintian
(Werkzeuge fehlen hier) + 2 GUI-Module (Headless-Lauf, §5).

### 4.2 Volllauf, Projekttests, GUI-Rauchtest, Belastung

Abnahmepaket **398 grün + 3 übersprungen** (`volllauf.txt`),
Projekttests **268 grün, 2 übersprungen** (`projekttests.txt`),
GUI-Rauchtest **35/35 grün** (`gui-smoke.txt`), Belastung **3/3 grün**
(`stress.txt`). Summe aus Abnahmepaket und Projekttests hier:
**666 grün + 5 übersprungen** (398 + 268; 3 Werkzeug-Übersprünge
groff/lintian + 2 GUI-Module, die im Headless-Lauf beim Einsammeln
überspringen und separat unter Xvfb laufen). Referenz des Prüfers
(Wegwerf-Kopie): 669 grün + 1 übersprungen – die drei fehlenden
Grünen sind genau die Werkzeug-Läufe (beim Prüfer grün); bei den
Übersprungenen liegt hier zusätzlich das Belastungs-Modul bei, das
beim Prüfer nicht im kombinierten Lauf mitgezählt wird (separater
Xvfb-Lauf, dort 3/3 grün).

### 4.3 Paket

`crosswalk_1.0.5-1_all.deb` (eigene Datei neben dem Quellarchiv),
SHA-256 in `paket-sha256.txt`; `dpkg-deb -I` als `paket-info.txt`,
`dpkg-deb -c` als `paket-inhalt.txt`. Das Paket liegt nicht im
Quellarchiv (Beleg im Archiv-Listing: 0 Treffer für
`pytest-cache|__pycache__|\.pyc|\.deb$`).

### 4.4 lintian und groff

Beide Werkzeuge sind in der Entwicklungsumgebung nicht verfügbar und
nicht installierbar (kein root, kein Netz) – Stellungnahme und
Ersatzprüfungen in `lintian.txt` bzw. `groff.txt` (u. a. Aufbau der
Handbuchseiten gegen die Pflichtabschnitte, gzip-Header ohne
Namens-Flag und mit nullierter MTIME, Steuerfelder einzeilig). Die
Läufe sind beim Praxisnachweis nachzuholen; erwartet bleibt „lintian
ohne E:/W:" (bewusst stehen bleiben: `I: extra-license-file`,
`I: package-contains-documentation-outside-usr-share-doc`,
`P: image-file-in-usr-lib`, `P: repeated-path-segment`).

### 4.5 Bildschirmfotos des Assistenten

Siehe `bildschirmfotos.txt` in `docs/abnahme-1.0.5/` (Aufnahme unter
Xvfb, falls darstellbar; sonst Begründung dort).

## 5. Einwände und Beobachtungen

- **Skip-Bild zum Prüfer-Soll.** Basislauf hier: **34 failed,
  632 passed, 5 skipped** – die Grün- und Rot-Zahlen entsprechen exakt
  dem auftragsgemäßen Bild (37 rot beim Prüfer, hier 34, weil die
  3 Werkzeug-Läufe groff ×2/lintian ohne die Werkzeuge überspringen
  statt rot zu werden). Die übrigen 2 Übersprungenen sind die
  GUI-Module `test_gui_smoke.py` und `test_baum_stress.py`, die im
  kombinierten Headless-Lauf beim Einsammeln überspringen; beide
  laufen separat unter Xvfb grün (35/35 bzw. 3/3). Beim Prüfer steht
  1 Übersprungener im Soll – dort springt nur eines der beiden
  GUI-Module im kombinierten Lauf (Umgebungsunterschied, kein
  inhaltlicher). Anzumerken der Klarheit halber: Die in den
  Protokollen 1.0.3/1.0.4 als „Sitzungsbus-Tests" bezeichneten
  Übersprungenen sind ebenfalls diese GUI-Modul-Sprünge – die
  damalige Benennung war ungenau, die Zählung stimmte.
- **Protokoll-Test läuft dem Dokument hinterher.** Wie in 1.0.4 gilt:
  `test_abnahmeprotokoll_zur_version` kann erst grün werden, wenn
  dieses Protokoll existiert; Zwischenläufe vor seiner Anlage zeigen
  ihn rot. Der abschließende Volllauf mit vorhandener Datei ist grün.
- **Nachbesserung während der Bildschirmfoto-Nachweise.** Die erste
  Aufnahme der Bestandskarte zeigte die drei Wege-Knöpfe nicht: Bei
  der Standard-Fensterhöhe lag die Knopfreihe unter dem sichtbaren
  Ausschnitt, und GTK4 rollt bei programmatisch gesetztem Fokus
  (`grab_focus`) nicht von allein nach – Fokus lag korrekt auf dem
  ersten Knopf, sichtbar war die Reihe aber nicht. Genau das soll die
  Auftragsstelle „Karte sichtbar (Fokus erster Knopf)" sicherstellen;
  ergänzt wird darum ein einmaliges Nachrollen des Bildlaufs nach dem
  Einblenden (`_bestand_anzeigen`). Danach zeigt die Aufnahme Karte,
  alle drei Knöpfe und den ausgegrauten „Weiter"-Knopf
  (`assistent-bestandskarte.png`). Die Assistenten-Tests blieben grün;
  die komplette Kette wurde nach dieser Änderung erneut gefahren
  (§3/§4.2).
- **Beobachtung A4 (kleiner Ruckler).** Der beobachtete Ruckler beim
  ersten Blättern ließ sich hier nicht sicher reproduzieren; eine
  Ursache ist nicht bewiesen. Auftrag §5 stuft Fundstellen als
  Beobachtungen ein – nichts geändert. Mit 1.0.5 entfällt immerhin der
  bisherige Schreib- und Neuaufbau-Stoß mitten in Schritt 1
  (`save()` + `reload_config()` im Prüf-Rückruf), der als naheliegender
  Kandidat gilt; ob der Ruckler damit beim Anwender verschwindet, ist
  offen.
- **Beobachtung am Rand (unverändert, Auftrag §5):** Der Menüeintrag
  aus `install.sh` trägt weiter `Keywords=synology;sync;backup;`
  (C13-Rest); nur der Paket-Eintrag ist bereinigt. Ebenso unverändert:
  die `pkill`-Aufrufe in `install.sh`.
