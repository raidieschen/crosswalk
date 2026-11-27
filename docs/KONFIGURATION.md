# Konfiguration

Alle Einstellungen liegen in einer einzigen Datei:

```
~/.config/crosswalk/config.json
```

Crosswalk liest sie beim Start und nach jedem Speichern in den
Einstellungen. Änderungen per Texteditor werden beim nächsten Start
oder über „Einstellungen speichern" wirksam. Fehlt die Datei, wird sie
mit den Standardwerten angelegt. Diese Referenz beschreibt **jeden**
Schlüssel; die Standardwerte stehen im Quellcode in
`crosswalk/config.py` (`DEFAULTS`).

> **Hinweis:** Werte, die du in der App einstellst, werden beim
> Speichern in diese Datei geschrieben – manuelle Änderungen an
> solchen Werten überschreibt die App beim nächsten Speichern.

## Grundlegendes

| Schlüssel | Typ | Standard | Bedeutung |
|---|---|---|---|
| `source` | Text | `""` | Quellordner, der gesichert wird. Im empfohlenen Modus (`selection_mode` = `home_smart`) der persönliche Ordner; ein abweichender Ort nur für Sonderfälle (Einstellungen → Erweitert). |
| `target` | Text | `""` | Sicherungsordner auf dem Netzlaufwerk. Dieser Ordner wird von Crosswalk **niemals neu angelegt** – existiert er nicht, gilt das Ziel als nicht erreichbar. |
| `expected_mount` | Text | `""` | Prüfpunkt: ein Ort, der ein eingebundenes Laufwerk sein muss (z. B. `/mnt/server/home`). Vor **jedem** Schreibzugriff prüft Crosswalk, dass dieser Ort wirklich eine Einbindung ist – sonst würde bei abgebrochener Verbindung lokal in einen Schattenordner geschrieben. Leer = keine Pflichtprüfung (nicht empfohlen). |
| `delete_mode` | Text | `"trash"` | Lösch-Art: `"trash"` = Gelöschtes wandert im Sicherungsordner in den Papierkorb; `"keep"` = am Ziel wird nie etwas gelöscht. |
| `start_minimized` | Wahr/Falsch | `true` | Reserviert für künftige Stufen. Der Autostart-Eintrag startet die App derzeit grundsätzlich ohne Fenster (`--hidden`); dieses Verhalten ist nicht von diesem Schlüssel abhängig. |
| `theme` | Text | `"system"` | Erscheinungsbild: `"system"` (folgt dem Desktop), `"light"` oder `"dark"`. |
| `sprache` | Text | `"system"` | Sprache der Oberfläche (0.3.0, A4): `"system"` (folgt `LANGUAGE` → `LC_ALL` → `LC_MESSAGES` → `LANG`; nicht unterstützt → Englisch) oder `"de"`, `"en"`, `"fr"`, `"es"`. Wirkt nach Neustart von Crosswalk. |

## Übertragung und Abgleich

| Schlüssel | Typ | Standard | Bedeutung |
|---|---|---|---|
| `settle_seconds` | Zahl | `2.0` | Ruhezeit in Sekunden: Eine Datei wird erst übertragen, wenn sich Größe und Änderungszeit so lange nicht mehr bewegt haben (Schutz vor halb geschriebenen Dateien). |
| `poll_seconds` | Zahl | `5.0` | Takt der Engine-Hauptschleife in Sekunden – wie oft auf neue Aufträge, fällige Arbeiten und Statuswechsel geprüft wird. |
| `full_scan_minutes` | Zahl | `60` | Abstand des kompletten Abgleichs in Minuten. Er vergleicht rein lokal (Größe und Änderungszeit vom Übertragungszeitpunkt) und belastet das Netzlaufwerk nicht. |
| `hang_minutes` | Zahl | `5` | Übertragungs-Wächter: Bleibt ein Zugriff auf das Netzlaufwerk länger als so viele Minuten ohne Fortschritt stehen, wird das als Fehler gemeldet statt endlos zu warten. `0` oder negativ = Standardwert. |

## Ältere Stände und Papierkorb

Regel für ältere Stände gewöhnlicher Dateien in einem Satz: **Alle
Fassungen der letzten 24 Stunden bleiben; für jeden älteren
Kalendertag innerhalb der Frist bleibt die jeweils letzte Fassung des
Tages; was älter ist, entfällt.** Beispiel: „Heute geändert: jede
Fassung bleibt. Vorgestern: die letzte Fassung des Tages. Älter als
14 Tage: entfällt." Ausgedünnt wird nur im täglichen Pflegelauf,
niemals beim Übertragen. **Mindestbestand (0.2.3):** Der jüngste
ältere Stand einer Datei bleibt immer erhalten, egal wie alt –
solange die Datei im Sicherungsordner liegt. Bei gelöschten Dateien
gilt das bis zum Ende der Papierkorb-Frist (`trash_days`, gemessen
am Stempel des Stands); danach entfällt auch der jüngste Stand.
Weitere Stände gelöschter Dateien folgen der Tages-Regel.
Programmdaten-Bausteine folgen der Stichtage-Regel (`baustein_tage`).

| Schlüssel | Typ | Standard | Bedeutung |
|---|---|---|---|
| `version_days` | Zahl | `14` | Wie viele Tage ältere Stände gewöhnlicher Dateien aufbewahrt werden (zeitgestaffelt, s. o.). `0` = Ausdünnung aus. Löst die frühere Anzahl-Regel `keep_versions` ab – ein vorhandener alter Wert wird ignoriert und beim Speichern entfernt. Der jüngste ältere Stand jeder gesicherten Datei bleibt unabhängig davon immer erhalten (Mindestbestand). |
| `trash_days` | Zahl | `30` | Wie viele Tage Einträge im Papierkorb bleiben (gemessen am Löschdatum), bevor der Pflegelauf sie endgültig entfernt. Bei gelöschten Dateien begrenzt diese Frist auch den Mindestbestand: Ihr jüngster älterer Stand bleibt bis hierhin erhalten und entfällt danach. |

## Notbremse bei Massenlöschungen

| Schlüssel | Typ | Standard | Bedeutung |
|---|---|---|---|
| `delete_guard_percent` | Zahl | `20` | Schwelle in Prozent: Verschwinden mehr als dieser Anteil der gesicherten Dateien, greift die Notbremse. |
| `delete_guard_min` | Zahl | `50` | Absolute Mindestschwelle: Erst ab so vielen gelöschten Dateien kann die Notbremse überhaupt auslösen. |
| `delete_guard_window_minutes` | Zahl | `10` | Gleitendes Zeitfenster in Minuten, in dem die Löschungen gezählt werden. |

## Auswahl: Was wird gesichert

| Schlüssel | Typ | Standard | Bedeutung |
|---|---|---|---|
| `selection_mode` | Text | `"home_smart"` | Auswahl-Modus: `"home_smart"` = persönlicher Ordner, sichtbare Ordner automatisch (empfohlen); `"folder"` = fester Quellordner aus `source` (Sonderfall). |
| `excluded_toplevel` | Liste | `["snap"]` | Sichtbare oberste Ordner, die **nicht** gesichert werden (Schalter im Reiter „Auswahl"). |
| `known_toplevel` | Liste | `[]` | Bereits bekannte oberste Ordner – dient dem einmaligen Hinweis bei neuen Ordnern. Wird von der App gepflegt, nicht von Hand ändern. |
| `new_folder_notify_gb` | Zahl | `5` | Neue Ordner ab dieser Größe in GB werden einmalig gemeldet, damit du Bescheid weißt, dass jetzt viel gesichert wird. |
| `respect_nobackup` | Wahr/Falsch | `true` | Markierungsdateien beachten: Eine leere Datei `.nobackup` in einem Ordner nimmt ihn aus der Sicherung; ebenso `CACHEDIR.TAG`. |
| `excludes` | Liste | s. `DEFAULT_EXCLUDES` | Ausschluss-Muster (`*` steht für beliebige Zeichen, z. B. `*.tmp`). Die eingebaute Standardliste lässt Zwischenspeicher, Temp-Dateien, Synchronisier-Arbeitsordner und Ähnliches aus und gilt für gewöhnliche Ordner; innerhalb angekreuzter Programmdaten-Bausteine gelten bewusst nur die Muster, die **du selbst** ergänzt hast (abzüglich der Standardliste). Kategorien der Standardliste: Temp-/Sperrdateien (`*.tmp`, `*.swp`, `*~`, `~$*`, `.~lock.*`, `*.part`, `*.crdownload`), Systemdateien (`.DS_Store`, `Thumbs.db`, `desktop.ini`), Zwischenspeicher (`*/.cache/*`, Browser-Caches, Flatpak-/Snap-Caches, `*/.thumbnails/*`), Paket-/Arbeitsordner (`*/node_modules/*`, `*/__pycache__/*`, `*/.svn/*`), Papierkörbe des Systems (`*/.local/share/Trash/*`, `*/.Trash-*/*`), der Arbeitsordner von Synchronisier-Clients sowie `*/.thunderbird/*/ImapMail/*` (IMAP-Zwischenspeicher; **nicht** innerhalb des E-Mail-Bausteins). Vollständige Liste: `DEFAULT_EXCLUDES` in `crosswalk/config.py`. |

## Programmdaten-Bausteine

| Schlüssel | Typ | Standard | Bedeutung |
|---|---|---|---|
| `presets_enabled` | Liste | `["thunderbird", "brave", "desktop", "flatpak_config"]` | Angekreuzte Programmdaten-Bausteine. Welche Bausteine es gibt und was sie enthalten: `crosswalk/presets.py`; die App zeigt sie im Reiter „Auswahl". Kurzlebige Arbeitsdateien (LevelDB-Journale wie `000123.log`, `LOG`, `LOG.old`, `LOCK`, Ordner `logs/`, `*.log` in Flatpak-Konfigurationen sowie die SQLite-Beiwartedateien `-wal`/`-shm`/`-journal`) werden in keinem Baustein gesichert – diese Ausschlüsse sind fest eingebaut. |
| `preset_min_interval_seconds` | Zahl | `900` | Mindestabstand in Sekunden zwischen zwei Sicherungen derselben Programmdaten (Standard: 900 = 15 Minuten; Einstellungen → Erweitert: „Programmdaten höchstens alle … Minuten sichern"). Zusammengehörende Dateien (Gruppen, z. B. Zugangsdaten und Schlüssel des Browsers) werden gemeinsam gedrosselt und gemeinsam übertragen. Der letzte Stand eines Abstands geht nie verloren – er wird automatisch nachgeholt. `0` = sofort sichern, keine Drosselung. |
| `baustein_tage` | Zahl | `14` | Wie viele Tage ältere Stände von Programmdaten aufbewahrt werden: Die letzten 24 Stunden bleiben vollständig erhalten, danach ein Stand pro Tag (Einstellungen → Erweitert: „Baustein-Stände behalten für (Tage)"). Steht nicht in `DEFAULTS`, weil die App ihn erst beim Speichern schreibt; ohne Eintrag gilt 14. |

## Automatisch gepflegte Werte

Diese Schlüssel schreibt die App selbst; sie sind hier nur der
Vollständigkeit halber aufgeführt und nicht zum Ändern gedacht:

- `excludes_hint_pending` – internes Merkflag: Es gibt einen Hinweis
  auf neue Standard-Ausschlüsse, den du noch bestätigen sollst.
- `adopt_existing_on_start` – internes Merkflag des
  Einrichtungs-Assistenten (bestehende Sicherung fortführen).
- `initial_setup_done` – der Einrichtungs-Assistent war fertig.

Laufzeitdaten (Warteschlange, Übertragungsliste, Bestandslisten der
Zeitleiste, Zähler) liegen **nicht** hier, sondern in
`~/.local/share/crosswalk/state.db`.
