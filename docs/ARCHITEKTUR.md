# Architektur

Diese Übersicht beschreibt Aufbau und Zusammenspiel von Crosswalk
(Stand: 0.2.5). Zielgruppe: Entwicklerinnen und Entwickler, die den
Code lesen oder ändern wollen. Anwender-Dokumentation steht in der
`README.md`, alle Konfigurationsschlüssel in `docs/KONFIGURATION.md`.

## Leitplanken

1. **Das Ziel wird niemals angelegt.** Kein Codepfad legt die
   Zielwurzel neu an – ein weggebrochenes Netzlaufwerk darf nicht
   durch einen lokal nachgebauten Ordner verdeckt werden.
2. **Prüfpunkt vor jedem Schreibzugriff.** Ist `expected_mount`
   gesetzt, wird `os.path.ismount(expected_mount)` vor **jedem**
   Schreiben geprüft; andernfalls würde in einen Schattenordner auf
   der lokalen Platte geschrieben.
3. **Schattenkopien nur durch das Bind-Fenster löschen.** Lokal
   zurückgebliebene Kopien unter dem Einbindeort werden nur über ein
   Bind-Fenster (`mount --bind`) erreicht und entfernt – niemals
   direkt unter `/mnt`, solange das Netzlaufwerk eingebunden ist.
4. **Die Oberfläche berührt das Netzlaufwerk nie im GUI-Faden.** Jeder
   Zugriff auf den Sicherungsordner läuft in Hintergrund-Fäden; der
   Reiter Wiederherstellung liest ausschließlich die
   Zustandsdatenbank.
5. **Keine Versionsnummern-Vergleiche im Code.** Verhalten hängt nie
   an der eigenen oder einer fremden Versionsnummer.

## Überblick

```
┌──────────────────────────── GUI (GTK4/libadwaita) ───────────────────────────┐
│ window.py  5 Reiter (pages.py)  Assistenten (wizard.py, restore_wizard.py)   │
│ app.py  Aktionen/D-Bus  │  tray.py (eigener Prozess, AppIndicator)           │
└──────────────┬───────────────────────────────▲──────────────────────────────┘
               │ Aufrufe                       │ Snapshots (add_listener)
┌──────────────▼───────────────────────────────┴──────────────────────────────┐
│ engine.py – SyncEngine                                                       │
│  Arbeitsfaden: Warteschlange zuerst, dann Scans; täglicher Pflegelauf        │
│  Wächterfaden: Stillstand am Netzlaufwerk wird zum Fehler statt zum Hängen   │
│  Beobachtung: watch_linux.py (eine inotify-Instanz) bzw. watchdog-Fallback   │
└───┬───────────────┬───────────────┬───────────────┬───────────────┬─────────┘
    │               │               │               │               │
config.py     state.py        selection.py     versioning.py    presets.py
config.json   state.db        Auswahlmodell    ältere Stände,   Baustein-
              (Warteschlange,  (sichtbar/       Papierkorb,     definitionen
               Übertragungs-   versteckt,       Aufbewahrung,   + Gruppen
               liste, Staende, Ausschluesse)    Restore         + Drosselung
               Statistiken)
```

## Zustandsdatenbank (`state.db`)

Eine SQLite-Datenbank (`~/.local/share/crosswalk/state.db`) hält alles
Flüchtige und Dauerhafte, was nicht in die Konfiguration gehört:

- **Warteschlange** (`queue`): anstehende Schreib-/Löschaufträge,
  überlebt Neustarts (Offline-Puffer). Aufträge enthalten relativen
  Pfad, Operation, Gruppenstempel und Zeitpunkt.
- **Übertragungsliste** (`transferred`): Pfade, die diese Installation
  am Ziel „besitzt", samt Größe und Änderungszeit der Quelle zum
  Übertragungszeitpunkt. Zwei Aufgaben: (a) Nur solche Pfade werden
  je automatisch gelöscht; (b) der stündliche Abgleich vergleicht
  rein lokal gegen diese Werte, statt das Netzlaufwerk zu lesen.
- **Wiederherstellungs-Bestand** (`backup_files`, `staende`): aktuelle
  Dateiliste des Sicherungsordners und alle aufbewahrten älteren
  Stände/Papierkorb-Einträge. Wird im selben Moment mitgeführt, in dem
  übertragen, versioniert, gelöscht oder ausgedünnt wird – der Reiter
  Wiederherstellung liest nur hier.
- **Statistiken/Merker** (`stats`): Zähler, `last_sync`,
  `last_maintenance`, `initial_scan_done`, `timeline_index_built`.

## Arbeitsreihenfolge der Engine

Der Arbeitsfaden (`_run`) arbeitet in einem Zyklus (Takt
`poll_seconds`):

1. **Warteschlange zuerst** – wartende Aufträge haben immer Vorrang
   vor jedem Scan. So gehen auch während des Erstabgleichs neue
   Änderungen sofort raus.
2. **Stündlicher Abgleich** (`full_scan_minutes`): vergleicht die
   Auswahl lokal gegen die Übertragungsliste; tiefe Inhaltsprüfung nur
   beim ersten Lauf, bei Übernahme einer bestehenden Sicherung und im
   täglichen Ruhefenster.
3. **Täglicher Pflegelauf** (`run_maintenance()`, Merker
   `last_maintenance`, 24 Stunden): räumt Papierkorb und verwaiste
   ältere Stände auf und baut den Wiederherstellungs-Bestand einmal
   aus dem
   Sicherungsordner neu auf – mit Abgleich in beide Richtungen:
   Verschwundenes wird ausgetragen, neu Hinzugekommenes eingetragen.
   Um kurz vor der Wartung am Ziel geänderte Daten nicht zu
   verlieren, wird der Datenbank-Bestand vor dem Durchlauf
   gemerkt und danach gegen den Ist-Stand verglichen (alt/jetzt-Diff).
   Im Arbeitsfaden werden währenddessen in kurzen Abständen wartende
   Übertragungen zwischendurch abgearbeitet – ein großer Bestand
   blockiert die Sicherung nicht. Der Pflegelauf startet nie direkt
   beim ersten Programmstart (Merker wird dann gesetzt), sondern erst
   nach Ablauf der 24 Stunden; manuell ist er jederzeit anstoßbar.
   **Ausdünnung läuft ausschließlich hier** (0.2.2, Nachtrag 1) –
   beim Übertragen wird nichts gelöscht: Nach dem Bestands-Abgleich
   (die Datenbank ist dann die verlässliche Grundlage) werden
   gewöhnliche Dateien zeitgestaffelt ausgedünnt
   (`_thin_normale_staende`, `version_days`, Standard 14: letzte
   24 Stunden vollständig, je älterem Kalendertag der jüngste Stand,
   darüber hinaus nichts; 0.2.3, Abschnitt 1: der jüngste ältere
   Stand einer Datei bleibt als Mindestbestand immer – bei gelöschten
   Dateien bis zum Ende der Papierkorb-Frist) und danach die
   Baustein-Stände nach der Stichtage-Regel (`_thin_preset_versions`,
   `baustein_tage`). Ausgedünnte Stände werden im selben Lauf aus der
   Datenbank ausgetragen. Scheitert der Pflegelauf, sperrt ihn eine
   Retry-Marke für eine Stunde, statt ihn bei jedem Schleifen-
   durchlauf neu zu starten (0.2.3, Abschnitt 3).
   **Lösch-Grundsatz (0.2.4):** Gelöscht wird nur, was nachweislich
   fehlt – „konnte nicht gelesen werden" ist kein Nachweis. Der
   Durchlauf des Sicherungsordners meldet Vollständigkeit: Jeder
   Lesefehler (nicht lesbarer Ordner, Dateiabfrage mit anderem Fehler
   als „existiert nicht") macht ihn unvollständig – dann werden
   Übertragungsliste und Wiederherstellungs-Bestand nicht ersetzt, das
   Ausdünnen entfällt in diesem Lauf (der Pflegelauf läuft trotzdem
   normal zu Ende), und eine Warnung mit Ort und Fehler steht im
   Protokoll. Bevor der jüngste Stand einer als gelöscht geltenden
   Datei entfernt wird, prüft `datei_nachweislich_weg` die Datei
   direkt nach; dieselbe Helferin nutzt das Aufräumen verwaister
   Stände. Und in `_process` wird bei jedem Löschauftrag (Typ 2) die
   Quelle unmittelbar vor dem Verschieben geprüft: Existiert sie
   (wieder), wird der Auftrag verworfen – ohne Papierkorb, ohne
   Zählung für die Notbremse.
4. **Erstaufbau des Wiederherstellungs-Bestands** (`_ensure_timeline_index`):
   Der allererste Zugriff (Neugerät, Übernahme) baut den Bestand
   einmal aus dem Sicherungsordner auf. Neuinstallationen mit leerem
   Sicherungsordner markieren den Bestand sofort als aufgebaut – dort
   gibt es nichts zu finden, und der Reiter Wiederherstellung liest
   auch beim ersten Öffnen nicht am Netzlaufwerk.

## Beobachtung

`watch_linux.py` kapselt die Linux-Beobachtung mit genau **einer**
inotify-Instanz für alle Beobachtungspunkte (per ctypes auf
`inotify_init1`/`inotify_add_watch`/`read`): Rekursion wird selbst
verwaltet (neue Unterordner werden sofort nachgemeldet, inklusive
bereits vorhandenem Inhalt), Umbenennungen werden per Cookie gepaart,
`IN_Q_OVERFLOW` stößt einen lokalen Abgleich an. Scheitern einzelne
Beobachtungspunkte (Systemlimit), bleiben alle anderen aktiv; nicht
beobachtete Ordner werden gezählt und alle 5 Minuten per lokalem
Abgleich geprüft, und die Oberfläche zeigt das ehrlich an. Außerhalb
von Linux bleibt `watchdog` der Fallback.

## Auswahlmodell (`selection.py`)

„Was du im Dateimanager siehst, wird gesichert": sichtbare oberste
Ordner ja (minus `excluded_toplevel`), versteckte nein – außer
angekreuzten Bausteinen. Markierungsdateien (`.nobackup`,
`CACHEDIR.TAG`) nehmen Ordner heraus, wenn `respect_nobackup` gesetzt
ist. Ausschluss-Muster: die Standardliste gilt **nicht** innerhalb von
Bausteinen (ein Baustein drückt bewusst aus, was zum Programm gehört –
ein Standardmuster darf ihm nichts wieder wegnehmen); selbst ergänzte
Muster gelten überall, auch in Bausteinen.

## Bausteine und Drosselung (`presets.py`, Engine)

Bausteine beschreiben Programmdaten als verständliche Einheiten
(Einschlussliste, Beschreibung, Gruppen zusammengehörender Dateien,
Prozessname für die Wiederherstellungs-Prüfung). Fest eingebaute
Ausschlüsse entfernen kurzlebige Arbeitsdateien an jeder Stelle:
LevelDB-Journale (`[0-9]*.log`, `LOG`, `LOG.old`, `LOCK`), Flatpak-
`logs/` und `*.log`, SQLite-Beiwartedateien (`-wal`, `-shm`,
`-journal`).

Die Drosselung (`preset_min_interval_seconds`) arbeitet je
**Drossel-Schlüssel**: Gruppenmitglieder teilen sich einen Schlüssel,
Einzeldateien haben ihren eigenen. Läuft eine Übertragung innerhalb
des Abstands erneut an, wird sie auf das Intervallende vorgemerkt
(nachlaufende Übertragung – der letzte Stand geht nie verloren).
Übertragen wird die Gruppe als Ganzes mit gemeinsamem Stempel: Beim
Durchlauf werden Gruppenpartner unabhängig von eigenem
Änderungsstand/Queue-Lage mitgezogen, damit nie ein geteilter
Gruppenstand entsteht. Die Oberfläche zeigt gedrosselte Dateien nicht
als Einzelereignisse in „Gerade eben", sondern höchstens die eine
Zeile „Programmdaten: nächste Sicherung um …" (`preset_next_sync` im
Snapshot).

## Sicheres Schreiben und Löschen

- **Atomar:** Überschreiben = Temp-Datei im Zielverzeichnis →
  bisherigen Stand als älteren Stand ablegen → `os.replace`.
  Liegengebliebene Temp-Dateien (Strom weg) werden beim nächsten
  Besuch des Ordners aufgeräumt.
- **Ruhezeit:** Eine Datei wird erst übertragen, wenn Größe und
  Änderungszeit `settle_seconds` stillstehen; Dateien, die noch
  geschrieben werden, wandern ans Ende der Warteschlange.
- **Inhaltsprüfung:** Gleiche Größe, aber abweichende Änderungszeit →
  SHA-256-Vergleich, bevor „unverändert" angenommen wird.
- **Notbremse:** Wandern innerhalb von
  `delete_guard_window_minutes` mehr als `delete_guard_percent`
  (mindestens `delete_guard_min`) Dateien in den Papierkorb, wird
  pausiert und nachgefragt; wartende Löschaufträge können verworfen
  werden. Gezählt wird nur tatsächlich Verschobenes.
- **Ehrlicher Zustand:** Die Engine kennt u. a. „prüfe Dateien" –
  während Arbeit läuft, zeigt die Oberfläche nie „Gestoppt";
  `last_sync` übersteht den Neustart; `sync_now()` meldet zurück, ob
  wirklich ein neuer Abgleich begann.
- **Absturzschreiber:** Ein Laufzeit-Merker plus `faulthandler`
  schreiben bei einem harten Abbruch die letzte Position nach
  `absturz.log` im Datenverzeichnis.

## Wiederherstellung

- **Einzeldatei** über den Reiter Wiederherstellung: Der gewählte
  Stand wird an seinem ursprünglichen Ort wiederhergestellt. Liegt
  dort noch eine Datei, wird sie zuvor als älterer Stand aufbewahrt –
  die Wiederherstellung ist umkehrbar. Geschrieben wird ausschließlich
  über `restore_version` (die dconf-Sperre gilt dort). Datenbanken
  werden nur als Satz behandelt (Hauptdatei + `-wal`/`-journal`;
  `-shm` wird nie zurückgeholt, SQLite baut sie neu).
- **Baustein:** „Letzte Sicherung" spielt den aktuellen Bestand
  zurück, ältere Stichtage den jeweiligen Stand. Vorher wird jede
  benötigte Datei am Netzlaufwerk geprüft; fehlen Dateien, wird klar
  gemeldet, welche – und nichts wird halb zurückgespielt. Bisherige
  lokale Daten des Programms werden aufbewahrt (Ordner
  `.crosswalk-aufbewahrt-*` im Programmordner) statt gelöscht; ihr
  Aufräumen passiert nur auf ausdrücklichen Wunsch (Einstellungen →
  Erweitert). Läuft das Programm gerade, wird vor dem Zurückspielen
  gewarnt.
- **Gesamt** über den Wiederherstellungs-Assistenten: Ordner und
  Bausteine ankreuzen; die Programmdaten-Liste kommt aus der
  Zustandsdatenbank (bei Bedarf vorher über den Pflegelauf
  abgleichen).

## Oberfläche

Fünf Reiter (Status, Auswahl, Wiederherstellung, Einstellungen,
Protokoll; interner Seitenschlüssel des dritten Reiters bleibt
`zeitleiste`) plus Einrichtungs- und Wiederherstellungs-Assistent.
Grundsätze:

- **Kein Netzlaufwerk-Zugriff im GUI-Faden.** Aufbau des
  Wiederherstellungs-Baums, Größen, Zählungen: alles in
  Hintergrund-Fäden mit Ladezustand („Sicherung wird gelesen …") und
  `GLib.idle_add` zurück.
- **Wiederherstellung:** aufklappbarer Ordnerbaum mit faul geladenen
  Ordnern; liest nur die Zustandsdatenbank über genau vier
  Schnittstellen – `wiederherstellung_inhalt(ordner)`,
  `wiederherstellung_programmdaten()`,
  `wiederherstellung_staende(rel)` und `wiederherstellen(rel, stand)`
  – dazu `wiederherstellung_suche(begriff)` für die Suche im
  Speicher (liefert Trefferlisten-Einträge mit Weg). `.crosswalk` ist
  für den Baum nie sichtbar; Bausteine und versteckte Wurzel-Einträge
  liegen zusammengefasst unter dem einen Knoten „Programmdaten".
  Beim Blättern und Suchen wird das Netzlaufwerk nie berührt; ein
  Zugriff darauf passiert erst beim eigentlichen Wiederherstellen
  (über `restore_version`) sowie bei der Erreichbarkeitsprüfung des
  Sicherungsordners. Zustände der Seite: Laden (große Darstellung mit
  beruhigendem Satz nach ~3 s), „Noch nichts gesichert",
  „Sicherungsordner nicht erreichbar" (mit Knopf „Erneut versuchen")
  und Inhalt – nie ein leeres Listenfenster. Neu geladen wird beim
  Öffnen des Reiters, über den Aktualisieren-Knopf und nach einer
  Wiederherstellung.
- **Tray:** eigener Prozess (AppIndicator), gekoppelt über D-Bus;
  zeigt denselben Snapshot-Status wie das Fenster.
- **Begriffe:** Die Oberfläche spricht von „Netzlaufwerk",
  „Sicherungsordner", „ältere Stände", „Papierkorb" und
  „Programmdaten"; technische Begriffe bleiben unter „Erweitert".

## Tests

- `tests/` – eigene Tests: Engine Ende-zu-Ende, Auswahlmodell,
  Integration, Bausteine/Drosselung, Wiederherstellungs-Bestand/
  Pflegelauf, Wiederherstellung (Baum, Satz-Logik, Suche),
  Oberflächen-Smoke (GTK4, unter `xvfb`).
- `acceptance/` – gestellte Abnahmetests, unverändert übernommen;
  Integrität per `sha256sum -c acceptance/SHA256SUMS` (aus dem
  `acceptance/`-Ordner heraus) nachweisbar.

## Datenablage

| Ort | Inhalt |
|---|---|
| `~/.config/crosswalk/config.json` | Konfiguration (siehe `docs/KONFIGURATION.md`) |
| `~/.local/share/crosswalk/state.db` | Warteschlange, Übertragungsliste, Wiederherstellungs-Bestand, Statistiken |
| `~/.local/share/crosswalk/crosswalk.log` | Laufendes Protokoll |
| `~/.local/share/crosswalk/last_start.log` | Startfehler der Oberfläche |
| `~/.local/share/crosswalk/absturz.log` | Absturzschreiber (faulthandler) |
| `<Sicherungsordner>/.crosswalk/` | `versionen/` (ältere Stände), `papierkorb/` – mit Zeitstempel im Dateinamen |
