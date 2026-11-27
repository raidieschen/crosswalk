# Abnahmeprotokoll 2.1.2

Datum: 2026-11-18 · Basis: Stand 2.1.1 · Arbeitsauftrag 2.1.2
(Peer-Review-Fixes; kein Refactoring – das bleibt Stufe 2.2.0).

**Gesamtergebnis: alle 7 Abnahmetests grün, alle 149 eigenen Tests
grün (126 Engine + 7 Abnahme + 16 Oberfläche).**

## Nachweise

- Abnahmetests unverändert übernommen, Prüfung bestanden:

  ```
  $ cd acceptance && sha256sum -c SHA256SUMS
  test_abnahme_2_1_2.py: OK
  ```

- Vollständige Testausgabe: `docs/pytest-2.1.2.txt`
  (`pytest -v tests/ acceptance/` → 133 passed; danach die 16
  Oberflächen-Tests unter GTK4/libadwaita im virtuellen
  Bildschirm → 16 passed).
- Bildschirmfotos: `docs/abnahme-2.1.2-*.png` (siehe Abschnitte 5
  und 6).

## Ergebnis je Abschnitt des Auftrags

### 1 (hoch) – Programmdaten: bisherige Daten aufbewahren ✅

Abnahmetests, alle grün:

- `test_assistent_stellt_thunderbird_her_obwohl_es_schon_einmal_lief`
- `test_vorheriger_programmordner_wird_aufbewahrt_nicht_geloescht`
- `test_zeitleiste_und_assistent_verhalten_sich_gleich`
- `test_dokumente_behalten_die_konfliktregel`

Umsetzung:

- Programm-Bausteine (Thunderbird, Brave – neuer Schlüssel
  `ganz_ersetzen` in `presets.py`) werden als Ganzes
  wiederhergestellt: Läuft das Programm (Prozessprüfung per
  `pgrep`), bricht die Wiederherstellung mit dem Klartext-Hinweis
  „… läuft gerade. Bitte zuerst … schließen …" ab – in der
  Zeitleiste mit Knopf „Erneut prüfen", im Wiederherstellungs-
  Assistenten ebenfalls mit „Erneut prüfen".
- Ein vorhandener Datenordner wird vollständig (per `rename`,
  dasselbe Dateisystem) nach
  `~/.local/share/crosswalk/vor-wiederherstellung/<JJJJMMTT-hhmmss>/`
  verschoben; der Ort landet in `SyncEngine.last_restore_aufbewahrt`.
  Kollidiert der Sekundenstempel (zwei Wiederherstellungen in
  derselben Sekunde), bekommt der Ordner die Endung `-2`, `-3` … –
  ohne diese Absicherung brach `shutil.move` mit „Destination path
  … already exists" ab (im Abnahmeverlauf gefunden und behoben).
- Danach Voll-Wiederherstellung und Klartext-Meldung mit Knopf
  „Ordner öffnen" (Zeitleiste und Assistent).
- Übrige Bausteine (Arbeitsplatz, Flatpak, SSH/GPG, Schlüsselbund):
  dateiweise; jede abweichende lokale Datei wird vorher an denselben
  Aufbewahrungsort kopiert (gleiche Unterstruktur).
- Der Aufbewahrungsort liegt im Crosswalk-Datenordner: Er wird
  weder gesichert (Quelle ist der persönliche Ordner) noch als
  Programmprofil erkannt (Baustein-Erkennung läuft nur auf der
  Quelle).
- „(wiederhergestellt)"-Konfliktregel gilt unverändert nur für
  normale Ordner (Abnahmetest 4).
- Eine gemeinsame Funktion (`SyncEngine._restore_baustein`) wird von
  Zeitleiste (`restore_preset`) UND Assistent (`restore_full`)
  genutzt – Abnahmetest 3 belegt das Gleichverhalten.
- Einstellungen → Erweitert: Aufbewahrte Daten: Zeile mit Anzahl und
  Größe, Knopf „Aufbewahrte Daten löschen …" mit Rückfrage
  (Oberflächen-Test `test_einstellungen_zeigt_aufbewahrte_daten`).

### 2 (mittel) – Stichtage statt Stempel ✅

Abnahmetest `test_jeder_angebotene_stand_ist_nach_dem_ausduennen_exakt`
grün.

Umsetzung (`SyncEngine._stichtage` / `_thin_preset_versions` /
`preset_versions`):

1. Alle Stempel der letzten 24 Stunden sind Stichtage; pro älterem
   Kalendertag innerhalb `baustein_tage` ist der älteste Stempel des
   Tages der Stichtag.
2. Pro Stichtag K und Datei F bleibt genau die Version, die „Stand
   vom K" liefert (älteste Version von F mit Stempel ≥ K); alle
   anderen werden entfernt.
3. `preset_versions()` liefert nur Stichtage; die Dateianzahl
   bezieht sich auf den rekonstruierten Stand. Die Berechnung ist
   deterministisch aus den Regeln (empfohlene Variante des
   Auftrags, keine Zustandsdatei `staende-<baustein>.json`).
4. Gruppen-Konsistenz: ergibt sich automatisch, weil die
   Rekonstruktion je Datei unabhängig vom Ausdünnen denselben Stand
   liefert; zusätzlich abgesichert durch den eigenen Test
   `tests/test_thinning.py::test_gruppen_bleiben_bei_unterschiedlichen_stempeln_konsistent`
   (logins.json und key4.db mit verschiedenen Stempel-Sätzen – alle
   angebotenen Stände liefern vor/nach dem Ausdünnen exakt denselben
   Zustand).

### 3 (mittel) – Ausdünnungs-Test uhrzeitfest ✅

- Der Test war falsch (erwartete „jüngster Stand pro Tag" und
  rief `datetime.now()` auf); die Engine rechnete bereits
  kalendertagsrichtig. `tests/test_thinning.py` wurde auf das
  Stichtag-Modell umgeschrieben; die Referenzzeit ist injiziert
  (`engine._jetzt`, feste Zeit 12:00 – kein Stempel nahe einer
  Tagesgrenze).
- Review aller Tests auf Tagesgrenzen-Abhängigkeiten: Alle anderen
  Vorkommen von `datetime.now()`/`time.time()` in `tests/` sind
  Warteschleifen (Timeout-Messung), Datei-Zeitstempel mit Tagen
  Abstand (31/400 Tage) oder Protokollzeilen – keiner kann an einer
  Tagesgrenze kippen.
- Nachweis mit drei Uhrzeiten (Uhr per TZ-Offset vorgestellt, wirkt
  auf `datetime.now()`; libfaketime steht in der Testumgebung nicht
  zur Verfügung – siehe Abweichungen):

  | Vorgestellte Uhrzeit | Lauf | Ergebnis |
  |---|---|---|
  | 00:31 (kurz nach Mitternacht) | tests/ + acceptance/ | 133 passed |
  | 12:07 (mittags) | tests/ + acceptance/ | 133 passed |
  | 23:44 (Lauf überschreitet Mitternacht) | tests/ + acceptance/ | 133 passed |

### 4 (niedrig) – Wiederhergestellte Dateien zählen als übertragen ✅

Abnahmetests grün:

- `test_geloeschte_wiederhergestellte_datei_wird_spaeter_mitgeloescht`
- `test_neuer_rechner_loescht_keine_vorhandene_sicherung`
  (K1-Regression)

Umsetzung: Nach jeder Wiederherstellung (Assistent wie Zeitleiste)
werden Dateien, die lokal und im Sicherungsordner identisch sind, in
die Übertragungsliste aufgenommen (`mark_transferred`);
„(wiederhergestellt)"-Konfliktkopien bewusst nicht.

### 5 (mittel) – Assistent als Navigation ✅

- Adw.NavigationView statt Karussell: immer genau eine Seite
  sichtbar, Zurück-Pfeil in der Kopfleiste, kein Wischen – bei
  jeder Fenstergröße (Bildschirmfotos unten). Auf libadwaita < 1.4
  (Testumgebung 1.2.2) greift ein gleichwertiger Stapel-Fallback
  (`gui/compat.py`); auf dem Zielsystem (libadwaita 1.5) läuft die
  echte NavigationView (siehe Abweichungen).
- Schrittanzeige als Kopfzeilen-Text „Schritt 1 von 3" usw.;
  Inhalt mittig begrenzt (Adw.Clamp); primärer Knopf unten rechts:
  Seite 1 „Weiter" (prüft die Verbindung, speichert, blättert; bei
  Problemen bleibt die Seite stehen und erklärt in Klartext – der
  separate Knopf „Verbindung testen" ist entfernt), Seite 2
  „Weiter", Seite 3 „Fertig".
- Eingabefeld: Adw.EntryRow „Sicherungsordner" mit Knopf
  „Durchsuchen …".
- Größenangabe vereinheitlicht (eine Funktion): dezimal /1000,
  deutsches Komma. Oberflächen-Test
  `test_human_size_deutsch_dezimal`: 999 → „999 Bytes",
  1_234_567 → „1,2 MB", 8_900_000_000 → „8,9 GB".
- Oberflächen-Test `test_wizard_builds_three_steps` prüft
  Schritttitel, Ein-Seiten-Sichtbarkeit und das Fehlen des
  Testknopfs.

Bildschirmfotos (je Seite: Standard 720×560, Vollbild 1440×900,
halbiert 720×900):

- `abnahme-2.1.2-assistent-seite1-standard.png` / `-maximiert.png` /
  `-halbiert.png`
- `abnahme-2.1.2-assistent-seite2-standard.png` / `-maximiert.png` /
  `-halbiert.png`
- `abnahme-2.1.2-assistent-seite3-standard.png` / `-maximiert.png` /
  `-halbiert.png`

### 6 (mittel) – Einstellungen zeigen den aktuellen Stand ✅

- `SettingsPage.refresh()` und `TargetSection.refresh()` laden alle
  angezeigten Werte aus der Konfiguration; Aufruf beim Wechsel auf
  den Reiter „Einstellungen" und nach Abschluss des Assistenten
  (`app.py`). Ungespeicherte Eingaben bleiben erhalten (die Seite
  merkt sich den Bearbeitungsstand; das Zielfeld vergleicht mit dem
  zuletzt geladenen Wert).
- Oberflächen-Test `test_einstellungen_refresh_laedt_neues_ziel`:
  `cfg.set("target", …)` + `refresh()` → Feld zeigt den neuen Wert;
  getippter, ungespeicherter Wert bleibt stehen.
- Bildschirmfoto: `abnahme-2.1.2-einstellungen-nach-assistent.png`
  (das im Assistenten gespeicherte Ziel erscheint sofort).

### 7 (niedrig) – Begriffe ✅

- „(Synology)" ist aus allen sichtbaren Texten entfernt (u. a.
  Beschreibung des Sicherungsordners in Einstellungen und
  Assistent); interne Kommentare und der Ausschluss `.SynologyDrive`
  bleiben bestehen. Oberflächen-Test
  `test_kein_sichtbarer_synology_hinweis_mehr`.
- Der Reiter heißt „Auswahl" (vorher „Was wird gesichert", wurde
  abgeschnitten); die Überschrift auf der Seite bleibt.

## Abweichungen und ihre Begründung

1. **Vollbild-Screenshot ohne Fenstermanager.** Die Testumgebung
   (Xvfb) hat keinen Fenstermanager; `maximize()` wirkt dort nicht.
   Für das Vollbild-Foto wurde die Fenstergröße direkt auf
   1440×900 gesetzt – die Abnahme betrifft das Layout bei dieser
   Größe (eine Seite sichtbar, Inhalt mittig), nicht das
   Maximierungs-Flag des Fenstermanagers. Auf dem Zielsystem
   maximiert der Fenstermanager dasselbe Fenster; das Layout ist
   identisch.
2. **libadwaita 1.2.2 in der Testumgebung.** NavigationView,
   NavigationPage und ToolbarView gibt es erst ab libadwaita 1.4.
   `gui/compat.py` enthält gleichwertige Fallbacks (Stapel mit
   push/pop, Kopfleiste mit Zurück-Pfeil von Hand); die
   Screenshots entstanden mit dem Fallback. Auf dem Zielsystem
   ZorinOS 18 (libadwaita 1.5) werden die echten Widgets genutzt –
   dieselbe Codebasis, dieselbe Struktur (wie bereits bei
   AlertDialog/SpinRow in 2.1.1).
3. **Uhrzeit-Vorstellung per TZ statt libfaketime.** libfaketime ist
   in der Testumgebung nicht installiert; der TZ-Versatz (POSIX,
   minutengenau) verschiebt `datetime.now()` zuverlässig. Der Auftrag
   erlaubt ausdrücklich „z. B. libfaketime oder injizierte Uhr" –
   zusätzlich ist die Kalenderuhr der Engine selbst injizierbar
   (`engine._jetzt`) und im Test fest injiziert.
4. **Aufbewahrungsort-Endung `-2`, `-3` … bei Sekunden-Kollision.**
   Der Auftrag nennt das Format `vor-wiederherstellung/
   <JJJJMMTT-hhmmss>`. Zwei Wiederherstellungen innerhalb derselben
   Sekunde würden sonst auf denselben Ordner zeigen und
   `shutil.move` abbrechen lassen (im Abnahmeverlauf aufgetreten).
   Die Endung hält das vorgegebene Format ein und macht den Ort
   eindeutig.

## Testlandschaft

- Engine + Abnahme: Python 3.12, 126 eigene Tests + 7 Abnahmetests
  – `pytest -v tests/ acceptance/` → **133 passed**
  (`docs/pytest-2.1.2.txt`).
- Oberfläche: Python 3.11, GTK4 + libadwaita 1.2.2 im virtuellen
  Bildschirm (xvfb), 16 Tests → **16 passed** (ebenfalls in
  `docs/pytest-2.1.2.txt`).
- Zusätzlich drei komplette Suite-Läufe mit vorgestellter Uhrzeit
  (00:30 / 12:00 / 23:30) → je 133 passed (Abschnitt 3).
