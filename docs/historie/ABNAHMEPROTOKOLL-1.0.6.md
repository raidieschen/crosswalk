# Abnahmeprotokoll 1.0.6 – Einrichtung abbrechen

Version: **1.0.6** (Paketversion **1.0.6-1**) · Vorgänger: 1.0.5
(abgenommen: Abnahmepaket byte-gleich, Paket-SHA-256
`3925ccfc…4246` bestätigt, Volllauf 669 grün / 1 übersprungen,
lintian ohne E/W, groff ohne Warnung, Praxistest bestanden) ·
Auftrag: `Crosswalk-Auftrag-1.0.6.md` + `acceptance-1.0.6.zip`
(Archiv-SHA256
`4d44c2038f94cf5a88692858b71829a74b3d21a54ae4613a4048bfeaa0190613`,
vor Beginn verifiziert; `acceptance/` vollständig ersetzt,
`SHA256SUMS` 29/29 OK)

## 1. Umsetzung

| Soll | Änderung | Dateien |
|---|---|---|
| `Einrichtung.abbrechen()` (2.1) | Neue Methode: nimmt alle Vormerkungen zurück, stellt von „Zurückholen" gesetzte Speicherwerte wieder her (wie `ziel_verwerfen()`), speichert nichts, lädt nichts neu, setzt kein `setup_ts`; eine angehaltene Sicherung bleibt angehalten; mehrfacher Aufruf harmlos, danach `abschliessen()` → `ValueError` | `crosswalk/einrichtung.py` |
| Knopf „Abbrechen" (2.2) | Auf jeder Seite unten links im gemeinsamen Rumpf `_seite` gebaut (alle drei Seiten laufen über `_seite`), Beschriftung aus dem Katalog, bewusst ohne `suggested-action`; Referenzen in `self._abbruch_knoepfe` | `crosswalk/gui/wizard.py` |
| Escape (2.2) | `Gtk.ShortcutController` am Fenster, Auslöser `Escape` – wirkt wie „Abbrechen", außer der Knopf ist gerade gesperrt | `crosswalk/gui/wizard.py` |
| Wirkung (2.2) | `_abbrechen`: laufende Suche abgebrochen (`abbruch.set()`), Laufnummer erhöht, `einrichtung.abbrechen()`, Fenster zu, `app.quit()` – ganz beenden wie „Beenden" in der Leiste; keine Rückfrage | `crosswalk/gui/wizard.py` |
| Rückfrage nach „Zurückholen" (2.2) | `_zurueckgeholt` wird im Rückruf des Wiederherstellungs-Assistenten gesetzt; erst dann kommt ein Dialog (`compat.show_alert`): Überschrift „Einrichtung abbrechen?", Auftragstext wortgleich, Knöpfe „Weiter einrichten" (bleibt) und „Beenden" (destruktiv → beendet wie oben) | `crosswalk/gui/wizard.py` |
| Sperre während „Fertig" (2.2) | `_abbruch_sperren()` bei „Prüfe Systemeinstellung …" und bei „Richte Sicherung ein …" – kein Abbruch zwischen Prüfung und `abschliessen()` | `crosswalk/gui/wizard.py` |
| Hinweistext (2.3) | `mount_warning` kompakt-verzweigt: Assistent „… ermittelt Crosswalk bei „Fertig“ selbst; ändern lässt sie sich später in den Einstellungen unter „Erweitert“.", Einstellungen-Seite behält wörtlich den bisherigen Text | `crosswalk/gui/pages.py` |
| Texte (2.4) | Neu: „Einrichtung abbrechen?", Dialogtext, „Weiter einrichten", kompakter Hinweis; vorhanden: „Abbrechen", „Beenden"; Kataloge en/fr/es nachgezogen (510 Einträge; EN mit „Done"/„Advanced" wie in der Oberfläche), `.mo` neu | `crosswalk/locale/**` |
| GUI-Rauchtest (2.5) | Neu `test_wizard_abbrechen_auf_allen_seiten`: drei Knöpfe, keiner hervorgehoben; Klick ruft `einrichtung.abbrechen()` und beendet (nachgebildetes `app.quit`), kein Dialog; mit `_zurueckgeholt` kommt der Dialog – „Weiter einrichten" lässt alles offen, „Beenden" beendet | `tests/test_gui_smoke.py` |
| Paket/Doku (3) | `__version__ = "1.0.6"`, `REVISION` bleibt `1`; `.TH` beider Handbuchseiten auf `"2026-12-11" "Crosswalk 1.0.6"`, Abbrechen/Cancel in beiden Beschreibungen erwähnt; `packaging/deb/changelog` Eintrag 1.0.6-1 oben; README Stand 1.0.6 mit Paket/Quellarchiv-Namen (auch im `sha256sum`-Beispiel), Satz zu Abbrechen/Escape im Einrichtungs-Abschnitt, Paketquelle auf 1.0.7 korrigiert; CHANGELOG `## 1.0.6 – Einrichtung abbrechen` mit `1.0.6-1`; AppStream-`release` 1.0.6 als erster Eintrag; 1.0.5-Protokoll + Nachweise nach `docs/historie/` | diverse |

Nicht Teil des Auftrags (unverändert, Auftrag §4): eigene Paketquelle
und AppStream-Katalog (1.0.7), Selbst-Neustart nach Update,
`install.sh`/`uninstall.sh`, Aufräumen der Benutzerdaten beim
Deinstallieren (entschieden: nein); keine Änderung an
Sicherungslogik, Wiederherstellungs-Assistent, Einstellungen-Seite
(Text bleibt).

## 2. Abnahmetests

- Neu: `acceptance/test_abnahme_abbruch.py` (7 Tests: Modul-Vertrag,
  Abbruch nach „Zurückholen", Live-Lauf gegen die echte Engine,
  statische Prüfungen zum Assistenten und zum Hinweistext).
- Geändert: `test_abnahme_basis.py` (`VERSION = "1.0.6"`,
  `VORGAENGER = "1.0.5"`). Alle übrigen Dateien unverändert.
- `acceptance/` unverändert gelassen; `sha256sum -c acceptance/SHA256SUMS`
  aus dem Ordner: 29/29 OK.

## 3. Testergebnisse

| Lauf | Ergebnis |
|---|---|
| Basislauf (1.0.5 + dieses Abnahmepaket, kombiniert `pytest acceptance/ tests/`) | **13 failed, 660 passed, 5 skipped** – `docs/abnahme-1.0.6/basislauf.txt`; Rotzahl exakt das Soll (13: abbruch 7, basis 5, freigabe 1); Grün-Differenz 660 statt 663 = die drei Werkzeugläufe, siehe §5 |
| Abnahmepaket (`pytest acceptance/`) | **405 grün, 3 übersprungen** (408 Läufe; groff ×2, lintian – Werkzeuge fehlen hier) – `docs/abnahme-1.0.6/volllauf.txt` |
| Projekttests (`pytest tests/`, ohne GTK) | **268 grün, 2 übersprungen** – `docs/abnahme-1.0.6/projekttests.txt` |
| GUI-Rauchtest (`tests/test_gui_smoke.py`, xvfb) | **36 grün** – `docs/abnahme-1.0.6/gui-smoke.txt` |
| Belastung (`tests/test_baum_stress.py`, xvfb) | **3 grün** – `docs/abnahme-1.0.6/stress.txt` |

Alle Suiten sequenziell gefahren (Hinweis des Prüfers:
`test_watch_linux.py::test_umbenennung_wird_gepaart` ist zeitkritisch).
Abnahme unter demselben bwrap-Overlay wie in 1.0.4/1.0.5.

## 4. Nachweise

### 4.1 Basislauf

`docs/abnahme-1.0.6/basislauf.txt` – gegen die extrahierte 1.0.5 mit
dem Abnahmepaket 1.0.6: **13 failed, 660 passed, 5 skipped**. Die 13
Roten sind exakt die erwarteten (7 abbruch, 5 basis, 1 freigabe –
Aufschlüsselung geprüft); alle gründen ausschließlich im noch nicht
umgesetzten Auftrag. Die fünf Übersprungenen: 2 groff + 1 lintian
(Werkzeuge fehlen hier) + 2 GUI-Module (Headless-Lauf, §5).

### 4.2 Volllauf, Projekttests, GUI-Rauchtest, Belastung

Abnahmepaket **405 grün + 3 übersprungen** (`volllauf.txt`),
Projekttests **268 grün, 2 übersprungen** (`projekttests.txt`),
GUI-Rauchtest **36/36 grün** (`gui-smoke.txt`), Belastung **3/3 grün**
(`stress.txt`). Summe aus Abnahmepaket und Projekttests hier:
**673 grün + 5 übersprungen**. Referenz des Prüfers (Wegwerf-Kopie):
676 grün + 1 übersprungen – die drei fehlenden Grünen sind die
Werkzeug-Läufe (beim Prüfer grün); bei den Übersprungenen liegt hier
zusätzlich das Belastungs-Modul bei, das beim Prüfer nicht im
kombinierten Lauf mitgezählt wird (separater Xvfb-Lauf, dort 3/3
grün). Dasselbe Umgebungsbild wie in 1.0.5, dort so abgenommen.

### 4.3 Paket

`crosswalk_1.0.6-1_all.deb` (eigene Datei neben dem Quellarchiv),
SHA-256 in `paket-sha256.txt`; `dpkg-deb -I` als `paket-info.txt`,
`dpkg-deb -c` als `paket-inhalt.txt`. Das Paket liegt nicht im
Quellarchiv (Beleg im Archiv-Listing: 0 Treffer für
`pytest-cache|__pycache__|\.pyc|\.deb$`).

### 4.4 lintian und groff

Beide Werkzeuge sind in der Entwicklungsumgebung weiterhin nicht
verfügbar und nicht installierbar – Stellungnahme und
Ersatzprüfungen in `lintian.txt` bzw. `groff.txt` (gegenüber 1.0.5
unveränderte Lage; die `.TH`-Zeilen sind auf 1.0.6 nachgezogen).

### 4.5 Bildschirmfotos

`bildschirmfotos.txt` in `docs/abnahme-1.0.6/` mit vier Aufnahmen
unter Xvfb: Seite 1, 2 und 3 mit „Abbrechen" unten links sowie der
Rückfrage-Dialog nach „Zurückholen".

## 5. Einwände und Beobachtungen

- **Skip-Bild zum Prüfer-Soll.** Wie in 1.0.5: Die Grün-Zahl des
  Basislaufs (660 statt 663) und des Volllaufs (673 statt 676)
  differiert nur um die drei Werkzeug-Läufe groff ×2/lintian, die hier
  überspringen statt grün zu werden, plus die zwei GUI-Module, die im
  Headless-Lauf beim Einsammeln überspringen und separat unter Xvfb
  grün laufen. Keine inhaltliche Abweichung.
- **Beobachtung am Rand (nicht geändert, Auftrag §1):** Der Hinweis
  „Netzlaufwerk-Prüfung fehlt" erscheint im Assistenten erst, wenn ein
  Ziel unter `/mnt` oder `/media` eingetragen ist und die Prüfung
  fehlschlägt – der neue Text ist also genau dort wirksam, wo Stefans
  Befund herkam; auf der Einstellungen-Seite bleibt bewusst alles wie
  bisher.
- **Escape-Sperre während „Fertig".** Escape prüft die Empfindlichkeit
  des Abbrechen-Knopfs und tut nichts, solange der Abschluss läuft –
  so gilt §2.2.5 auch für die Taste, nicht nur für den Knopf.
- **Beobachtung am Rand (nicht geändert, Auftrag §1):** In der
  Aufnahmeumgebung (libadwaita 1.2.2) zeigt sich der Rückfrage-Dialog
  als eigenes Fenster oben links statt zentriert über dem Assistenten.
  Grund ist der `MessageDialog`-Fallback in `compat.show_alert`, der
  ohne Eltern-Bezug präsentiert – das gilt für alle Hinweisdialoge
  (Löschsicherung, Systemgrenze) und bestand schon vor 1.0.6; auf dem
  Zielsystem (libadwaita 1.5, `Adw.AlertDialog`) tritt es nicht auf.
  Nur gemeldet, nicht behoben – der Fallback-Pfad ist nicht Teil
  dieses Auftrags; für ein späteres `set_transient_for(parent)` im
  Fallback notiert.
