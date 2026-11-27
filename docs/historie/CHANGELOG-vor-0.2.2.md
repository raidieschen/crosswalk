# Änderungsprotokoll

Alle nennenswerten Änderungen an Crosswalk werden hier festgehalten.
Schema: [Semantic Versioning](https://semver.org/lang/de/) (MAJOR.MINOR.PATCH).

## [2.1.3] – 2026-11-19

Zuverlässigkeits-Version aus dem ersten Praxistest von 2.1.2 auf
ZorinOS 18 (Arbeitsauftrag 2.1.3, im Verlauf um Praxisbefund 7 =
Befund 0 und Befund 6 erweitert). Sieben Befunde (2 kritisch, 2 hoch,
2 mittel, 1 niedrig). Kein Refactoring – das bleibt Stufe 2.2.0.
203 Tests grün (173 Engine + 13 Abnahme + 17 Oberfläche),
Abnahmeprotokoll unter `docs/ABNAHMEPROTOKOLL-2.1.3.md`.

### Behoben
- **B0 (kritisch) – Echtzeit-Überwachung fällt nicht mehr komplett
  aus:** Die bisherige Beobachtungs-Bibliothek (watchdog ≤ 6, als
  Systempaket auf dem Zielsystem) legte für JEDEN Beobachtungspunkt
  eine eigene inotify-Instanz an – mit den verengten Punkten seit
  2.1.1 (pro Programm, Baustein-Unterordner und sichtbarem Ordner
  einer) wurden auf dem Praxisgerät 152 Instanzen angelegt, das
  Linux-Limit (Standard: 128 je Benutzer, geteilt mit allen
  Programmen) war erreicht, und die Echtzeit-Überwachung fiel
  lautlos komplett aus – bei gleichzeitiger Anzeige „Alles aktuell“.
  - **0a:** Neue eigene, schlanke Linux-Überwachungsschicht
    (`crosswalk/watch_linux.py`): genau EINE inotify-Instanz für alle
    Beobachtungspunkte (per ctypes auf `inotify_init1`/
    `inotify_add_watch`/`read`). Rekursion wird selbst verwaltet
    (neue Unterordner werden sofort nachgemeldet – inklusive ihres
    bereits vorhandenen Inhalts, entfernte bei `IN_IGNORED`
    ausgetragen), Umbenennungen werden per Cookie gepaart
    (ungepaart = gelöscht/neu), `IN_Q_OVERFLOW` stößt sofort einen
    lokalen Abgleich an. Ereignisse landen in denselben
    Engine-Methoden wie bisher; watchdog bleibt nur noch der
    Fallback außerhalb von Linux.
  - **0b:** Teilausfall statt Totalausfall: Scheitert das Anlegen
    einzelner Beobachtungspunkte (z. B. Watch-Limit), bleiben alle
    anderen aktiv. Nicht beobachtete Ordner werden gezählt und über
    den (lokalen, schnellen) Abgleich alle 5 Minuten geprüft statt
    stündlich. Ein gescheiterter Aufbau wird mit Abklingzeit
    wiederholt – das Limit kann sich ja ändern.
  - **0c:** Ehrliche Anzeige: Ist die Überwachung ganz oder
    teilweise aus, heißt der Status nie nur „Alles aktuell“,
    sondern z. B. „Alles gesichert – Echtzeit-Überwachung
    eingeschränkt“ (Unterzeile in Klartext, Tray gelb, Knopf
    „Mehr erfahren …“ mit Erklärung und Angebot aus 0d).
  - **0d:** `install.sh` und der Einrichtungs-Assistent prüfen die
    Systemgrenzen der Dateiüberwachung gegen die Ordnerzahl der
    Auswahl (mit Reserve ×2) bzw. gegen mindestens 512 Instanzen.
    Reicht es nicht, bietet ein Klartext-Dialog die einmalige
    Anhebung per Passwort (`/etc/sysctl.d/60-crosswalk-inotify.conf`
    via pkexec + `sysctl --system`) an. Ablehnen ist möglich –
    dann gelten 0b/0c. Abnahme: 10 Ordner × 15 Unterordner + 60
    Flatpak-Programme → 1 inotify-Instanz (Grenze: 4), neue Datei
    in Sekunden gesichert. Gegenprobe mit dem alten Stand und der
    Zielsystem-Bibliothek: 126 Instanzen, Test schlägt mit exakt
    der Praxis-Warnung „inotify instance limit reached“ fehl
    (`docs/pytest-baseline-2.1.3.txt`).
- **B6 (niedrig) – Programm-Einstellungen sichern keine
  Zwischenspeicher von Electron-Programmen mehr:** Der Baustein
  „Einstellungen deiner Programme (Software-Store)“ schließt jetzt
  in beliebiger Tiefe unter `config/` aus: `GPUCache`, `Code Cache`,
  `DawnCache`, `DawnGraphiteCache`, `GrShaderCache`, `ShaderCache`,
  `Crashpad`, `blob_storage`, `Service Worker/CacheStorage`,
  `Service Worker/ScriptCache`, `IndexedDB`, `Session Storage`,
  die Dateien `LOCK`, `LOG`, `LOG.old`, `*.lock`, `SingletonLock`,
  `SingletonSocket`, `SingletonCookie` sowie `pulse/cookie`.
  Getestet mit nachgebauter Signal-Struktur.
- **B1 (kritisch) – Echtzeit-Änderungen warten nicht mehr auf das Ende
  des Abgleichs:** Während eines laufenden Abgleichs wird die
  Warteschlange jetzt laufend abgearbeitet – spätestens alle 2 Sekunden
  und nach jedem Verzeichnis (Abgleich und Übertragung laufen im selben
  Arbeitsfaden nacheinander, dieselbe Datei wird nie gleichzeitig
  angefasst; die Queue dedupliziert). Der regelmäßige Abgleich
  (stündlich und nach dem Programmstart) vergleicht jede Quelldatei nur
  noch mit ihrem Eintrag in der Übertragungsliste – Größe und
  Änderungszeit der Quelle zum Übertragungszeitpunkt werden seit dieser
  Version bei jeder Übertragung, Übernahme (K1) und Wiederherstellung
  mitgespeichert – ganz ohne Netzlaufwerk-Zugriff. Nur Dateien ohne
  Eintrag oder mit Abweichung werden eingereiht; die Löscherkennung
  läuft ebenfalls gegen die Übertragungsliste statt per Durchlauf des
  Sicherungsordners. Der bisherige Tiefenabgleich bleibt erhalten und
  läuft beim Erstabgleich, nach „Sicherung auf diesem Rechner
  fortführen“ und einmal täglich im Leerlauf; er ergänzt dabei Alt-
  Einträge ohne Größe/Zeit (Migration – bis dahin wird „wie heute“
  gegen das Ziel geprüft). Messwerte der Abnahme (6.000 Dateien,
  8 ms je Zugriff): neue Datei während des Abgleichs in wenigen
  Sekunden gesichert (Grenze 15 s), regelmäßiger Abgleich ohne
  nennenswerte Netzlaufwerk-Zugriffe (Grenze 10 s).
- **B2 (hoch) – Anzeige zeigt nie „Gestoppt“, solange Crosswalk
  arbeitet:** Neuer Zustand „Prüfe Dateien“ (Unterzeile: „Crosswalk
  vergleicht deine Dateien mit der Sicherung. Neue Änderungen werden
  trotzdem sofort gesichert.“) für jeden Abgleich nach dem
  Erstabgleich; `start()` setzt den Zustand sofort auf „Prüfe Dateien“
  bzw. „Erster Abgleich (Indizierung)“, „Gestoppt“ erscheint nur noch
  nach „Stopp“. Tray-Farbe wie „Synchronisiere“ (gelb). „Letzte
  Übertragung“ wird in der Zustandsdatenbank abgelegt und übersteht
  damit den Neustart.
- **B3 (hoch) – Zeitleiste friert das Programm nicht mehr ein:** Die
  Daten der Zeitleiste entstehen aus EINEM Durchlauf durch den
  Versionsordner (Index „Datei → Stände“), beschränkt auf die
  Unterordner der Baustein-Wurzeln – 20.000 ältere Stände normaler
  Dateien bremsen die Baustein-Zeitleiste nicht mehr (Abnahme:
  12 Stichtage in höchstens 3 s, zuvor 26,7 s lokal). Stichtage,
  Rekonstruktionspläne und Dateianzahlen nutzen denselben Index;
  `preset_versions()` und `preset_backup_state()` akzeptieren einen
  vorberechneten Index (ohne bauen sie ihn genau einmal). Die
  Zeitleiste lädt im Hintergrund und zeigt währenddessen „Stände
  werden geladen …“ – kein zweiter Ladevorgang läuft parallel, der
  GUI-Faden greift auf keinem Reiter mehr auf das Netzlaufwerk zu.
  Auch `VersionStore.list_versions()`/`list_trash()` lesen bei einer
  Datei nur noch deren Unterordner.
- **B4 (mittel) – „Jetzt synchronisieren“ mit ehrlicher Rückmeldung:**
  Läuft gerade ein Abgleich, erscheint „Crosswalk prüft gerade deine
  Dateien – neue Änderungen werden trotzdem sofort gesichert.“ statt
  „Starte jetzt …“. `sync_now()` liefert dazu zurück, ob ein neuer
  Abgleich gestartet wurde oder bereits einer läuft.
- **B5 (mittel) – Unsaubere Beendigung wird erkannt:** Beim Start
  legt Crosswalk die Markierungsdatei `~/.local/share/crosswalk/
  running` an und entfernt sie beim ordnungsgemäßen Beenden; liegt sie
  beim Start noch vor, steht im Protokoll „Crosswalk wurde beim
  letzten Mal nicht ordnungsgemäß beendet (<Zeitpunkt der
  Markierung>).“. Zusätzlich schreibt `faulthandler` harte Abstürze
  nach `~/.local/share/crosswalk/absturz.log`.

## [2.1.2] – 2026-11-18

Korrektur-Version aus dem Peer-Review von 2.1.1 (Arbeitsauftrag
2.1.2). Sieben Befunde (1 hoch, 4 mittel, 2 niedrig). Kein
Refactoring – das bleibt Stufe 2.2.0. 149 Tests grün (126 Engine +
7 Abnahme + 16 Oberfläche), Abnahmeprotokoll unter
`docs/ABNAHMEPROTOKOLL-2.1.2.md`.

### Behoben
- **B1 (hoch) – Wiederherstellung von Programmdaten bewahrt bisherige
  Daten:** Programm-Bausteine (Thunderbird, Brave) werden als Ganzes
  wiederhergestellt. Vorher wird geprüft, ob das Programm läuft
  (Klartext-Hinweis mit „Erneut prüfen“, auch im Assistenten); ein
  vorhandener Datenordner des Rechners wird komplett nach
  `~/.local/share/crosswalk/vor-wiederherstellung/<Datum-Uhrzeit>/`
  verschoben statt gelöscht oder überschrieben – danach Klartext-
  Meldung mit „Ordner öffnen“. Die übrigen Bausteine stellen
  dateiweise wieder her und legen jede abweichende lokale Datei vorher
  am selben Aufbewahrungsort ab. Der Aufbewahrungsort wird weder
  gesichert noch als Programmprofil erkannt. Unter
  „Einstellungen → Erweitert: Aufbewahrte Daten“ zeigt eine Zeile
  Anzahl und Größe; „Aufbewahrte Daten löschen …“ (mit Rückfrage)
  räumt auf. Zeitleiste und Assistent nutzen dieselbe
  Wiederherstellungsfunktion. Neue öffentliche Schnittstellen:
  `SyncEngine.run_full_scan()`, `SyncEngine.run_maintenance()`,
  `SyncEngine.last_restore_aufbewahrt`.
- **B2 (mittel) – Stichtage statt Stempel:** Die Ausdünnung der
  Baustein-Stände arbeitet mit Stichtagen: Alle Stempel der letzten
  24 Stunden bleiben; pro älterem Kalendertag innerhalb der
  Aufbewahrungsfrist ist der älteste Stempel des Tages der Stichtag
  (Stand vor der ersten Änderung des Tages). Pro Stichtag und Datei
  bleibt genau die Version, die „Stand vom <Stichtag>“ liefert – jeder
  angebotene Stand ist nach dem Ausdünnen exakt derselbe wie vorher.
  Die Zeitleiste bietet nur noch Stichtage an; die angezeigte
  Dateianzahl bezieht sich auf den rekonstruierten Stand.
- **B3 (mittel) – Ausdünnungs-Test uhrzeitfest:** Die Kalenderuhr der
  Engine ist injizierbar (`engine._jetzt`); der Test legt die
  Referenzzeit fest und hängt nicht mehr von der Tageszeit ab.
  Zusätzlicher Test: Gruppen bleiben auch bei unterschiedlichen
  Stempel-Sätzen der Mitgliedsdateien konsistent. Die ganze Suite
  wurde mit vorgestellter Uhrzeit 00:30, 12:00 und 23:30 grün
  durchlaufen (Beleg im Abnahmeprotokoll).
- **B4 (niedrig) – Wiederhergestellte Dateien gelten als übertragen:**
  Dateien, die nach einer Wiederherstellung lokal und im
  Sicherungsordner identisch sind, stehen in der Übertragungsliste –
  ein späteres lokales Löschen erzeugt korrekt einen Löschauftrag.
  „(wiederhergestellt)“-Konfliktkopien werden bewusst NICHT
  übernommen.
- **B5 (mittel) – Einrichtungs-Assistent als Navigation:** Statt des
  Karussells zeigt der Assistent immer genau eine Seite (Zurück-Pfeil
  in der Kopfleiste, kein Wischen, keine Nachbarseite – bei jeder
  Fenstergröße). Inhalt mittig begrenzt, Schrittanzeige „Schritt n
  von 3“, primärer Knopf unten rechts: Seite 1 „Weiter“ (prüft die
  Verbindung, speichert und blättert; bei Problemen bleibt die Seite
  mit Klartext-Hinweis stehen – der separate Knopf „Verbindung
  testen“ entfällt), Seite 2 „Weiter“, Seite 3 „Fertig“. Das
  Eingabefeld heißt „Sicherungsordner“ mit Knopf „Durchsuchen …“.
  Größenangaben sind vereinheitlicht: dezimal (/1000) mit deutschem
  Komma (1_234_567 → „1,2 MB“, 999 → „999 Bytes“, 8_900_000_000 →
  „8,9 GB“).
- **B6 (mittel) – Einstellungen zeigen immer den aktuellen Stand:**
  Beim Wechsel auf den Reiter „Einstellungen“ und nach dem
  Einrichtungs-Assistenten lädt die Seite alle angezeigten Werte neu
  aus der Konfiguration (ungespeicherte Eingaben bleiben erhalten) –
  der frisch gespeicherte Sicherungsordner erscheint sofort.
- **B7 (niedrig) – Begriffe:** „(Synology)“ steht in keinem sichtbaren
  Text mehr; der Reiter „Was wird gesichert“ heißt jetzt „Auswahl“
  (die Überschrift auf der Seite bleibt).

## [2.1.1] – 2026-11-18

Korrektur-Version aus dem Peer-Review von 2.1.0 (Arbeitsauftrag
2.1.1/2.2.0, Stufe A). Zwei kritische Befunde (K1, K2), drei hohe
(H1–H3), vier mittlere (M1–M4) und die Niedrig-Punkte. Kein
Refactoring, keine Verhaltensänderung außerhalb der Befunde.
137 Tests grün (125 Engine + 12 Oberfläche), Abnahmeprotokoll unter
`docs/ABNAHMEPROTOKOLL-2.1.1.md`.

### Kritisch
- **K1 – Neuinstallation löscht keine fremde Sicherung mehr:** Neue
  Übertragungsliste (`transferred`-Tabelle in der Zustandsdatenbank):
  Nur Pfade, die diese Installation selbst übertragen hat, dürfen je
  automatisch gelöscht werden. Der Assistent erkennt eine bestehende
  Sicherung im gewählten Ordner und bietet drei Wege an: Daten
  zurückholen (Wiederherstellungs-Assistent), Sicherung fortführen
  (identische Dateien werden übernommen, alles andere bleibt
  unangetastet) oder anderen Ordner wählen. Wird die Notbremse in den
  ersten 24 Stunden nach Einrichtung ausgelöst, ist „Löschaufträge
  verwerfen“ die hervorgehobene Standard-Antwort. Bestehende
  Installationen übernehmen beim ersten Start einmalig alle lokal
  identischen Zieldateien in die Übertragungsliste (Protokollzeile).
- **K2 – Bausteine aus der aktuellen Sicherung wiederherstellbar:**
  Die Zeitleiste zeigt je Baustein als ersten Eintrag „Letzte
  Sicherung“ (alle Dateien, wie sie gerade im Sicherungsordner
  liegen). Historische „Stände vom T“ liefern je Datei den ältesten
  Stand mit Stempel ≥ T, sonst die aktuelle Datei, sonst einen
  ehrlichen Hinweis. Wiederherstellen auf einem frischen System legt
  die Ordnerstruktur neu an (inkl. `profiles.ini`/`installs.ini`/
  „Local State“). Neuer Wiederherstellungs-Assistent (Ordner und
  Bausteine ankreuzen, Fortschritt, Ergebnis); Konfliktregel: die
  vorhandene Datei bleibt, die gesicherte kommt als
  „Name (wiederhergestellt).ext“ daneben.

### Hoch
- **H1 – Snap-Bausteine werden gesichert:** Die Baustein-Zuordnung
  greift jetzt vor den Ausblendungen der obersten Ebene – ein
  angekreuzter Snap-Baustein wird auch gesichert, obwohl `snap/`
  sonst ausgeblendet ist. Andere Dateien unter `snap/` bleiben
  ausgeschlossen.
- **H2 – Arbeitsplatz-Einstellungen wirken wieder:** `dconf/user`
  und der lesbare Abzug `dconf-sicherung.txt` bilden eine Gruppe; der
  Abzug wird einmal pro Übertragungslauf frisch geschrieben, BEVOR
  das erste Gruppenmitglied übertragen wird (gleicher Stempel,
  gleicher Inhalt-Zeitpunkt). Die Wiederherstellung spielt den Abzug
  DES GEWÄHLTEN STANDS per `dconf load` ein – nie den gerade
  aktuellen, nie die Binärdatei roh. Meldungen nennen nur, was
  tatsächlich eingespielt wurde; schlägt `dconf load` fehl, gibt es
  eine klare Fehlermeldung statt Erfolgstoast.
- **H3 – Gruppen vollständig auch bei Überschneidungen:**
  Gruppenmitglieder werden transitiv bestimmt – eine Datei in
  mehreren Gruppen (z. B. `key4.db`) zieht alle Partner in denselben
  Stand. Zusätzlich können jetzt auch Dateien auf Wurzelebene Gruppen
  bilden (Grundlage für H2).

### Mittel
- **M1 – Zeitbasierte Aufbewahrung für Baustein-Stände:** Alle Stände
  der letzten 24 Stunden bleiben; danach maximal ein Stand pro Tag
  (der jüngste) für 14 Tage (einstellbar unter Einstellungen →
  Erweitert, 1–90 Tage). Gruppen werden geschlossen ausgedünnt:
  Ein gemeinsamer Stempel bleibt ganz oder geht ganz. Für normale
  Dateien gilt unverändert die Anzahl-Regel (`keep_versions`).
- **M2 – Engere Überwachung der Baustein-Wurzeln:** Flatpak-Programme
  werden über einen flachen Punkt auf `.var/app` (erkennt neue
  Programme) plus je einen rekursiven Punkt auf `config/` beobachtet –
  nicht mehr der ganze App-Ordner inklusive Zwischenspeicher. Brave
  und Thunderbird: Wurzel und Profilordner flach, nur Unterordner mit
  gesichertem Inhalt rekursiv (z. B. „Extensions“); `Cache`, „Code
  Cache“, `GPUCache`, „Service Worker“, `cache2`, `ImapMail` und
  `Mail` bekommen keinen Beobachtungspunkt mehr (Filter-Dateien darin
  kommen über den regelmäßigen Abgleich mit). 1.000 neue Dateien im
  Brave-Zwischenspeicher lösen nachweislich kein einziges Ereignis
  aus. Die Gruppenmitglieder werden zudem im Auswahlmodell
  zwischengespeichert.
- **M3 – Alte Ausschlusslisten aus 1.x:** Steht in der Konfiguration
  noch exakt die 1.5.x-Standardliste, wird sie einmalig automatisch
  durch die verbesserte Standardliste ersetzt (Protokollzeile). Wer
  die Liste damals selbst geändert hat, behält sie – und bekommt
  unter Einstellungen → Erweitert einen einmaligen Hinweis mit
  „Übernehmen“/„Behalten“.
- **M4 – „Gerade eben“ auf dem Status-Reiter:** Die Engine führt
  einen Ringpuffer der letzten 50 Datei-Aktionen in Klartext
  („gesichert“, „älterer Stand angelegt“, „in den Papierkorb“,
  „wiederhergestellt“, „übersprungen (wird noch geschrieben)“) samt
  aktuellem Vorgang („Prüfe Ordner: …“, „Übertrage: …“) und
  gleitendem Durchsatz (Dateien/Minute und MB/s über 30 Sekunden).
  Der Status-Reiter zeigt darunter die letzten acht Einträge (neueste
  oben, lange Namen mittig gekürzt) und im Ruhezustand „Alles
  aktuell. Zuletzt gesichert: … um …“. Aktualisierung weiterhin
  höchstens 2× pro Sekunde.

### Niedrig
- Toten Code entfernt (`_enqueue_settled` – verwies auf die längst
  entfernte Einzeltimer-Logik und wäre bei Aufruf mit
  `AttributeError` gescheitert).
- `Config.validate()`: Fehlermeldungen ohne Fachbegriffe und ohne
  Synology-Bezug („Der Sicherungsordner ist gerade nicht erreichbar.
  Ist der Rechner im Heimnetz?“).
- Mustervergleich der Baustein-Listen auf pfadsegmentweisen Vergleich
  umgestellt (`_segment_match`: `*` = genau ein Segment, `**` =
  beliebig viele) – `fnmatch` ließ `*` auch über Verzeichnisgrenzen
  greifen, sodass `*/prefs.js` unbeabsichtigt tiefere Pfade traf.
- `requirements.txt`: Mindestversion `watchdog>=3.0` – die Version,
  die Ubuntu 24.04 als Systempaket liefert und gegen die die Tests
  laufen (statt `>=4.0`).
- `install.sh`: pip-Fallback entfernt (Ubuntu 24.04 sperrt
  `pip install --user` per PEP 668); die Fehlermeldung verweist
  direkt auf `sudo apt install python3-watchdog`.
- Veralteten Kommentar in `config.py` (Verweis auf den entfernten
  Reiter „Ausschlüsse“) korrigiert.
- GUI-Testdatei überspringt jetzt sauber, wenn die
  PyGObject-Installation kaputt ist (ImportError innerhalb von `gi`),
  statt mit Sammelfehler abzubrechen.

## [2.1.0] – 2026-11-18

„Was wird gesichert?“ – Auswahlmodell für Laien (verbindlicher Auftrag,
Abschnitte 1–10). Leitprinzip: Was du im Dateimanager siehst, wird
gesichert; versteckte Arbeitsdaten der Programme bleiben außen vor –
außer den Programmdaten-Bausteinen, die du ausdrücklich ankreuzt.

### Neu
- **`selection.py` – zentrales Auswahlmodell** (`is_selected` als erste
  Prüfung vor jeder Übertragung und jedem Löschvorgang): interne Pfade
  nie; sichtbare Ordner der obersten Ebene ja (abwählbar, zusätzlich
  per Markierungsdatei `.nobackup`/`CACHEDIR.TAG`); versteckte Ordner
  nur über angekreuzte Bausteine; allgemeine Ausschlüsse danach.
  Versteckte Dateien INNERHALB sichtbarer Ordner kommen mit.
- **`presets.py` – Programmdaten-Bausteine als positive Listen:**
  Thunderbird, Brave, Arbeitsplatz-Einstellungen und
  Software-Store-Einstellungen (Standard: an) sowie SSH/GPG und
  Schlüsselbund (Standard: aus). Je Baustein: Erkennung, Wurzeln,
  Ein-/Ausschlüsse (Ausschluss gewinnt), Gruppen und ein Hinweis fürs
  Wiederherstellen. Baustein-Ausschlüsse sind verbindlich – die
  allgemeine Musterliste gilt für Baustein-Dateien nicht.
- **Gruppen-Konsistenz (Abschnitt 4.3):** Zusammengehörige Dateien
  (z. B. `key4.db` + `logins.json`) werden mit identischem
  Zeitstempel versioniert und in der Zeitleiste als EIN Stand gezeigt –
  der Schlüssel passt so immer zu den gespeicherten Zugangsdaten.
  Gilt auf allen Pfaden: Ereignis (watchdog), Vollabgleich und
  Mischfälle (mehrere Mitglieder gleichzeitig geändert).
- **Selektive Echtzeit-Überwachung (Abschnitt 3):** Der persönliche
  Ordner wird nur flach beobachtet (Erkennung neuer Ordner), ausgewählte
  Ordner und Baustein-Wurzeln gezielt rekursiv. `.cache` & Co. lösen
  keinerlei Ereignisse mehr aus; die Zahl der Beobachtungspunkte steht
  im Protokoll.
- **Neue Ordner (Abschnitt 5):** werden sofort mitgesichert; ab 5 GB
  (einstellbar) erscheint genau ein Hinweis mit den Knöpfen
  „In Ordnung“ / „Nicht sichern“ – Letzteres nimmt den Ordner dauerhaft
  aus der Auswahl, Gesichertes bleibt erhalten.
- **Einrichtungs-Assistent** beim ersten Start (drei Schritte:
  Sicherungsordner mit automatischer Netzlaufwerk-Suche und Test,
  eigene Ordner mit Größen, erkannte Bausteine mit Erklärung).
- **Zeitleiste mit Baustein-Ständen:** Programmdaten erscheinen als
  Eintrag mit gemeinsamem Stand („E-Mail-Programm (Thunderbird) – Stand
  vom …“). Vor dem Wiederherstellen prüft Crosswalk, ob das Programm
  gerade läuft (mit Knopf „Erneut prüfen“) und zeigt den
  Baustein-Hinweis. Arbeitsplatz-Einstellungen (dconf) werden nicht
  stumpf als Binärdatei überschrieben, sondern über einen lesbaren
  Abzug eingespielt.
- **Migration (Abschnitt 7):** Beim Umstieg auf 2.1.0 wird die bisherige
  Quelle „persönlicher Ordner“ automatisch zur neuen Auswahl; eigene
  Ausschluss-Muster bleiben. Nicht mehr ausgewählte Dateien am Ziel
  gelten NICHT als Löschungen (die Notbremse bleibt stumm) und lassen
  sich über Einstellungen → Erweitert → „Nicht mehr ausgewählte Daten
  im Sicherungsordner aufräumen“ gesammelt in den Papierkorb legen.

### Geändert
- **Reiterstruktur:** „Ordner“ heißt jetzt „Was wird gesichert“ und
  zeigt Ordner + Bausteine mit Schaltern; der Sicherungsordner wandert
  in die Einstellungen; der Reiter „Ausschlüsse“ entfällt und liegt als
  Bereich „Erweitert“ in den Einstellungen (fünf Reiter statt sechs).
- **Status** zeigt die Auswahl in einem Satz, z. B. „Gesichert werden:
  9 Ordner und 4 Programmdaten-Bausteine.“
- **Sprache:** In der normalen Oberfläche kommen keine Fachbegriffe
  mehr vor (kein „Pfad“, „Mountpunkt“, „Muster“, „Versionierung“ …) –
  stattdessen „Netzlaufwerk“, „Sicherungsordner“, „ältere Stände“,
  „Papierkorb“. Technische Eingriffe bleiben unter „Erweitert“.
- **Vollabgleich** läuft nur noch über ausgewählte Bereiche; das
  Lösch-Erkennen am Ziel greift nur innerhalb der aktuellen Auswahl.

### Behoben
- Gruppen-Stempel auf dem Ereignis-Pfad: Reiht die Echtzeit-Überwachung
  alle Gruppenmitglieder in die Warteschlange, bekam bisher nur die
  geänderte Datei einen Stand – jetzt entsteht garantiert EIN
  gemeinsamer Stempel (Regressionstest
  `test_gruppe_ueber_ereignis_pfad`).
- Baustein „Arbeitsplatz-Einstellungen“ beobachtet nicht mehr pauschal
  den ganzen `.config`-Baum, sondern nur die echten Wurzeln.
- Größenprüfung neuer Ordner läuft erst nach einer Ruhephase, damit der
  Hinweis die echte Größe kennt (keine Doppelmeldungen).

### Tests & Abnahme
- 23 neue Tests für Auswahlmodell und Bausteine
  (`tests/test_selection.py`), 13 Integrations-Tests Engine + Auswahl
  (`tests/test_engine_selection.py`); gesamt **83 Tests grün**
  (75 Engine/Auswahl + 8 Oberfläche).
- **Abnahmeprotokoll** (`docs/ABNAHMEPROTOKOLL-2.1.0.md`) mit echter
  Engine: Dateianzahlen vorher/nachher, Beobachtungspunkte
  vorher (25 Kernel-Watches) / nachher (6), Wiederherstellung
  Thunderbird + Brave, Hinweis bei neuem Ordner mit realer 6-GB-Datei –
  12/12 Prüfpunkte bestanden.

## [2.0.0] – 2026-11-18

Oberfläche vollständig auf **GTK4 + libadwaita (PyGObject)** umgestellt
(verbindlicher Auftrag, Stufe 2). Die Engine (engine.py, state.py,
versioning.py, config.py, exclusions.py, logger.py, autostart.py) ist
unverändert – alle 39 Engine-Tests laufen unverändert grün.

### Neu
- **Native Oberfläche aus Systempaketen:** `Adw.ApplicationWindow` mit
  `HeaderBar`, `ViewStack` + `ViewSwitcher` (sechs Seiten, bei schmalem
  Fenster automatisch `ViewSwitcherBar` unten), `PreferencesGroup`,
  `ActionRow`, `EntryRow`, `ComboRow`, `ToastOverlay` für alle
  Rückmeldungen (statt Statusleiste).
- **Theming über `Adw.StyleManager`:** Hell/Dunkel/System, folgt der
  Systemeinstellung live ohne Neustart.
- **Tray als eigener Prozess** (`crosswalk.gui.tray`): GTK3 +
  AyatanaAppIndicator3 (Qt6-Konflikt existiert bei GTK nicht, aber GTK3
  und GTK4 dürfen nie im selben Prozess laufen). Kommunikation über
  D-Bus: App-Aktionen (`show`, `show-tab`, `sync-now`, `toggle-pause`,
  `show-docs`, `show-changelog`, `about`, `quit`) und Status-Signal
  `org.crosswalk.Status.Changed` (Zustand, Farbe, Ausstehend, Pausiert).
  Menü und Farblogik 1:1 wie bisher.
- **`gui/compat.py`:** Dialog- und Zeilen-Helfer mit sanften Ausweichen –
  `Adw.AlertDialog` (ab libadwaita 1.5, ZorinOS 18) bzw. `MessageDialog`
  (ältere Versionen), Spin-Zeilen als `Adw.SpinRow` oder
  `ActionRow`+`SpinButton`. Crosswalk läuft damit ab libadwaita 1.2.
- **GUI-Smoke-Test** `tests/test_gui_smoke.py`: baut Fenster und alle
  sechs Seiten real auf (xvfb + D-Bus), prüft Status-Updates,
  Tab-Wechsel, Theme-Umschaltung und dass keinerlei Qt-Abhängigkeit mehr
  im Code steht. Läuft ohne GTK-Voraussetzungen als „übersprungen“ mit.

### Entfernt
- **PySide6/Qt6 komplett** (`gui/main_window.py`, `gui/styles.py`,
  `theming.py` gelöscht). Keine pip-Abhängigkeit für die Oberfläche
  mehr, kein venv, kein `--system-site-packages`.
- `install.sh` installiert nun Systempakete (`python3-gi`,
  `gir1.2-gtk-4.0`, `gir1.2-adw-1`, `gir1.2-ayatanaappindicator3-0.1`,
  `adwaita-icon-theme`, `python3-watchdog`), entfernt alte venvs aus
  Installationen vor 2.0 und prüft GTK/libadwaita per Selbsttest.

### Hinweise zur Migration
- Beim Update übernimmt `install.sh` alles automatisch: Konfiguration,
  Warteschlange und Protokolle bleiben, das alte venv wird entsorgt.
- Fehlt das AppIndicator-Typelib, startet die App ohne Tray-Symbol und
  öffnet stattdessen das Fenster (Verhalten wie bisher).

## [1.6.1] – 2026-11-18

Erweiterung des Arbeitsauftrags (Einsatzszenario präzisiert: Die Quelle
ist bewusst das gesamte Home-Verzeichnis; alle Lösungen sind für
100.000–150.000 Dateien ausgelegt).

### Neu
- **Neues App-Icon** (Zebrastreifen-Motiv mit Sync-Pfeil) für Fenster,
  Tray und Starter.

### Verbessert
- **Standard-Ausschlüsse für das ganze Home erweitert:** zusätzlich
  ausgeschlossen sind Flatpak-Benutzerinstallationen
  (`*/.local/share/flatpak/*`), Brave-Caches (explizit), Steam
  (`*/.steam/*`, `*/.local/share/Steam/*`), Miniaturbilder
  (`*/.thumbnails/*`), die „zuletzt verwendet“-Liste
  (`recently-used.xbel`) und Snap-Caches (`*/snap/*/common/.cache/*`).
  Bestehende Konfigurationen bleiben unverändert; „Standard
  wiederherstellen“ im Reiter „Ausschlüsse“ liefert die neue Liste.

### Entfernt
- **Großquellen-Hinweis im Reiter „Ordner“ wieder entfernt:** Das
  ganze Home-Verzeichnis als Quelle ist eine bewusste Entscheidung
  (neue Ordner dürfen nicht vergessen werden können) – ein Hinweis,
  der davon abrät, widerspricht dem Einsatzszenario. Der Hinweis auf
  einen fehlenden Mountpunkt bleibt.

## [1.6.0] – 2026-11-18

Wartungs-Release nach externem Code-Review von 1.5.1 (Befunde 1–7;
Befund 8 „GUI-Toolkit“ ist eine offene Architektur-Entscheidung und
bewusst nicht Teil dieses Release).

### Behoben
- **Papierkorb löscht keine alten Dateien mehr sofort (kritisch):**
  `purge_trash()` bemaß die Aufbewahrungsfrist an der mtime der
  Papierkorb-Datei. Da `shutil.move` die mtime des Originals erhält,
  wurde eine vor 400 Tagen zuletzt geänderte, heute gelöschte Datei
  beim nächsten stündlichen Aufräumen sofort endgültig entfernt.
  Maßgeblich ist jetzt ausschließlich der Lösch-Stempel im Dateinamen
  (`…​.dJJJJMMTT-hhmmss`); Einträge ohne lesbaren Stempel bleiben
  liegen und werden nur protokolliert.
- **Gelöschte Ordner werden jetzt am Ziel entfernt:** Wurde ein Ordner
  aus der Quelle herausbewegt (z. B. „In den Papierkorb“ außerhalb des
  Home), meldete watchdog nur das Ordner-Ereignis – die enthaltenen
  Dateien blieben bei Typ 2 für immer am Ziel. Ordner-Ereignisse reihen
  jetzt alle am Ziel darunterliegenden Dateien als Löschauftrag ein,
  und der Vollabgleich erkennt zusätzlich Zieldateien ohne Quelle
  (Löschung bei ausgeschalteter App). Beides läuft über die Notbremse;
  leer gewordene Ordner am Ziel werden aufgeräumt. Eigene Temp-Dateien
  (`.crosswalk-tmp-*`) sind von der Löscherkennung ausgenommen.
- **Notbremse schlägt keinen falschen Alarm mehr:** Gezählt wird nur,
  was am Ziel tatsächlich in den Papierkorb wandert – Programme, die
  per Temp-Datei + Umbenennen speichern (z. B. KeePassXC), erzeugten
  sonst bei jedem Speichern einen Phantom-Löschauftrag. Die Schwelle
  bezieht sich auf die aktuelle Dateianzahl am Ziel (wird beim
  Vollabgleich ermittelt und persistent abgelegt) statt auf die
  unbegrenzt wachsende Summe aller Übertragungen. Und die Zählung
  läuft in einem gleitenden Zeitfenster (`delete_guard_window_minutes`,
  Standard: 10) – über Tage verteilte normale Löschungen summieren
  sich nicht mehr auf.
- **Kein Thread-Stau bei Massen-Ereignissen:** Jedes Datei-Ereignis
  startete einen eigenen Timer-Thread; beim Einfügen eines Ordners mit
  tausenden Dateien konnte `Thread.start()` scheitern und die
  Echtzeit-Überwachung unbemerkt beenden. Jetzt merkt sich der Handler
  nur noch die Fälligkeit, ein einziger Hintergrund-Thread reiht
  fällige Dateien gebündelt ein. Zusätzlich sind alle
  Ereignis-Handler abgesichert (ein Fehler darf watchdogs Dispatcher
  nie töten), und der Wächter erkennt einen gestorbenen
  Observer-Thread, meldet ihn als Fehler und startet ihn neu.
- **Verwaiste Versionen wachsen nicht mehr unbegrenzt:** Der
  stündliche Pflegelauf entfernt jetzt auch Versionen, deren
  Originaldatei am Ziel nicht mehr existiert und deren Stempel älter
  als `trash_days` ist; leere Versionsordner werden aufgeräumt.
- Der „übertragen“-Zähler zählt nur noch erfolgreich verarbeitete
  Aufträge (nicht mehr jeden Versuch).

### Verbessert
- **Standard-Ausschlüsse präzisiert:** `*/.git/*` entfernt (die
  Projekt-Historie gehört mit ins Backup); die Cache-Muster gelten nur
  noch für bekannte Browser-/App-Pfade (`*/.config/*/Cache/*` u. a.),
  ein Nutzerordner namens „Cache“ bleibt erhalten; neu ausgeschlossen:
  `*/.local/share/Trash/*`, `*/.var/app/*/cache/*`,
  `*/.thunderbird/*/ImapMail/*`. Bestehende Konfigurationen bleiben
  unangetastet – „Standard wiederherstellen“ im Reiter „Ausschlüsse“
  liefert die neue Liste.
- **Neue Hinweise im Reiter „Ordner“:** sichtbare Warnung, wenn das
  Ziel unter `/mnt`/`/media` liegt, aber kein Mountpunkt eingetragen
  ist; Hinweis bei sehr großer Quelle (> 50.000 Dateien), dass
  einzelne Datenordner statt des ganzen Home-Verzeichnisses empfohlen
  sind.

## [1.5.1] – 2026-11-18

### Behoben
- **`.SynologyDrive` wird jetzt grundsätzlich nie synchronisiert** –
  fest eingebaut, unabhängig von der gespeicherten Ausschluss-Liste,
  und rückwirkend auch für Aufträge, die bereits in der Warteschlange
  lagen. Behebt, dass bei bestehenden Installationen zehntausende
  Arbeitsdateien des Synology-Drive-Clients die echten Nutzdaten in
  der Warteschlange nach hinten drängten.
- **Sichtbare Dateien zuerst:** Beim Vollabgleich werden normale
  Dateien und Ordner vor Punktdateien eingereiht – Dokumente, Bilder
  & Co. sind beim Erstabgleich dadurch deutlich früher am Ziel
  sichtbar.
- **Temp-Leichen räumen sich selbst weg:** Wurde Crosswalk mitten im
  atomaren Kopiervorgang abgewürgt (z. B. Reboot), blieb eine
  `.crosswalk-tmp-*`-Datei liegen. Solche Reste (älter als eine
  Stunde) werden jetzt automatisch entfernt.
- Ausschlüsse greifen jetzt auch bei Aufträgen, die schon vor der
  Änderung der Ausschluss-Liste in der Warteschlange standen.

### Verbessert
- Weniger Netzwerk-Roundtrips bei großen Warteschlangen: Die
  Existenzprüfung des Ziels wird zwei Sekunden gecacht (die
  Schreibroutine prüft die Zielwurzel trotzdem unmittelbar vor jedem
  Schreibzugriff erneut – der Schattenordner-Schutz bleibt voll
  erhalten).

## [1.5.0] – 2026-11-18

Härtungs-Release nach externem Code-Audit (8 Punkte).

### Neu
- **Notbremse gegen Massenlöschungen (Typ 2):** Löscht die Quelle
  ungewöhnlich viele Dateien auf einmal (Schwelle: 20 % der bekannten
  Dateien, mindestens 50 – einstellbar über `delete_guard_percent` /
  `delete_guard_min`), pausiert Crosswalk hart und fragt per Dialog
  nach: „Löschungen zulassen" oder „Löschaufträge verwerfen". Schützt
  das Ziel, wenn die Quelle nur *scheinbar* leer ist (verschobener
  Ordner, nicht entschlüsselter Pfad, Fehlkonfiguration).
- **Stabilitätsprüfung vor dem Kopieren:** Frisch geänderte Dateien
  (z. B. KeePass im Moment des Speicherns, laufende Downloads) werden
  zweimal im Abstand von 0,5 s gelesen; wächst die Datei noch, wandert
  der Auftrag ans Ende der Warteschlange statt eine halbe Datei zu
  kopieren. Ältere Dateien werden ohne Wartezeit kopiert, damit der
  Erstabgleich schnell bleibt.
- **Ruhigeres Protokoll:** Einzelne Übertragungen stehen nur noch im
  Debug-Log (`crosswalk --verbose`); das normale Log bekommt eine
  Zusammenfassung pro Übertragungslauf („Übertragungslauf: 240
  übertragen, 12 in den Papierkorb verschoben · 0 ausstehend.").

### Behoben
- **Atomares Überschreiben:** Neue Datei wird zuerst als Temp-Datei ins
  Zielverzeichnis kopiert (Zeitstempel bleiben erhalten) und auf die
  Platte gedrückt, dann die alte Datei in den Versionen-Ordner
  gesichert, dann die Temp-Datei atomar umbenannt. Ein Verbindungsabriss
  hinterlässt nie wieder eine halb geschriebene Datei unter dem finalen
  Namen – nur den alten Stand oder eine aufräumbare Temp-Datei.
- **Schattenordner-Rennen endgültig geschlossen:** Die
  Ziel-Verfügbarkeit wird jetzt *nach* der Stabilitätsprüfung und
  *unmittelbar vor jedem Schreibzugriff* erneut geprüft, und weder
  Schreibprobe noch Kopiervorgang legen die Zielwurzel jemals selbst
  an. Bricht der Mount genau in diesem Fenster weg, wird der Auftrag
  sauber zurückgestellt statt lokal weiterzuschreiben. (Reproduzierbar
  getestet: 0 von 10 Rennen erzeugen noch einen Schattenordner.)

### Bereits vorhanden – im Audit verifiziert
- Pflicht-Mountpunkt-Prüfung per `os.path.ismount()` vor jedem
  Schreibvorgang (jetzt zusätzlich direkt in der Schreibroutine).
- `shutil.copy2` mit Zeitstempel-Erhalt und 2-Sekunden-Toleranz beim
  Abgleich (plus SHA-256 bei Abweichungen).
- Vollabgleich beim Start und stündlich gegen inotify-Blindflüge.
- Persistente SQLite-Warteschlange (WAL) als reboot-sicherer
  Offline-Puffer.
- Log-Rotation (2 MB × 3 Dateien) seit 1.0.

## [1.4.1] – 2026-11-18

### Behoben
- **„Zielordner öffnen" (und alle anderen Öffnen-Aktionen) wirken
  nicht mehr tot:** Der Klick gibt sofort Rückmeldung, das eigentliche
  Öffnen läuft im Hintergrund (ein hängendes Netzlaufwerk kann das
  Fenster nicht mehr einfrieren), der Rückgabecode von xdg-open/gio
  wird ausgewertet und ein Misserfolg ehrlich gemeldet („…lässt sich
  nicht öffnen – ist die Synology eingehängt?"). Bisher passierte bei
  einem nicht erreichbaren Ziel schlicht gar nichts. Betrifft ebenso
  „Im Dateimanager zeigen" (Zeitleiste), das Protokoll und die
  Hilfe-Dokumente.

## [1.4.0] – 2026-11-18

### Neu
- **Übertragungs-Watchdog:** Hängt der Zugriff aufs Ziel mitten in der
  Übertragung (z. B. toter CIFS-Mount, der im Kernel blockiert), meldet
  Crosswalk das nach wenigen Minuten (Standard: 5, einstellbar über
  `hang_minutes` in der config.json) als sichtbaren **Fehler** – statt
  dauerhaft „Synchronisiere" vorzutäuschen. Läuft die Übertragung
  wieder, erholt sich der Status von selbst.
- **Start-Logzeile mit Pfaden:** Beim Engine-Start stehen jetzt Quelle,
  Zielordner und erwarteter Mount im Protokoll („Quelle: … |
  Zielordner: … | Mount: …"), zusätzlich „Zielordner erreichbar: …",
  sobald das Ziel greifbar ist. Damit ist bei Fehldiagnosen sofort
  sichtbar, wohin Crosswalk tatsächlich schreibt.

### Behoben
- **Eigene Arbeitsdateien werden nie mehr synchronisiert:** Liegt das
  Daten- oder Konfigverzeichnis von Crosswalk innerhalb der Quelle
  (Standard: Quelle = Home-Verzeichnis), werden `crosswalk.log`,
  `state.db` & Co. jetzt grundsätzlich übersprungen. Bisher konnten
  sie eine Endlosschleife auslösen: Log-Zeile geschrieben → Datei
  geändert → synchronisiert → Log-Zeile geschrieben …
- **Synology-Drive-Client-Müll standardmäßig ausgeschlossen:**
  `.SynologyDrive` (Arbeits-/Tempverzeichnis des Synology-Drive-Clients
  mit tausenden Signatur-Dateien) steht jetzt in den
  Standard-Ausschlüssen. **Hinweis für bestehende Installationen:**
  Den Eintrag `.SynologyDrive` bitte einmalig im Reiter „Ausschlüsse"
  ergänzen – vorhandene Konfigurationen werden nicht automatisch
  verändert.

## [1.3.0] – 2026-11-18

### Neu
- **Fortschrittsbalken auf der Statusseite:** Bei Indizierung und
  Übertragung jetzt mit Prozentanzeige und Zähler („x von ~y geprüft" /
  „x übertragen, y ausstehend") – man sieht auf einen Blick, wo Crosswalk
  steht.

### Verbessert
- **„Jetzt synchronisieren" wirkt sofort:** Wartende Übertragungen haben
  jetzt Vorrang vor dem Vollabgleich. Bereits vorgemerkte Dateien (auch
  aus früheren Läufen) gehen sofort raus, statt auf einen kompletten
  Neuscan zu warten.
- **GUI-Thread weiter entlastet:** Status-Icons werden gecacht,
  Status-Updates auf 2 pro Sekunde gedämpft, die Protokoll-Ansicht
  zeichnet nur bei echten neuen Einträgen neu, und die
  System-Theme-Erkennung läuft nicht mehr blockierend im Fenster-Thread.

## [1.2.0] – 2026-11-18

### Neu
- **Initialphase sichtbar:** Der erste Abgleich heißt jetzt ehrlich
  „Erster Abgleich (Indizierung)" und zeigt live, wie viele Dateien
  bereits geprüft und wie viele zur Übertragung vorgemerkt sind. Die
  Markierung ist dauerhaft gespeichert und übersteht Neustarts.
- **Hilfe-Menü:** Neue Menüleiste im Fenster und Untermenü „Hilfe" im
  Tray – mit „Dokumentation öffnen" (README.md), „Änderungsprotokoll"
  (CHANGELOG.md) und „Über Crosswalk" (Version · optimiert für ZorinOS).
  Beide Markdown-Dateien werden jetzt mitinstalliert.

### Behoben
- **Kein Einfrieren mehr beim Speichern/Start:** Das Registrieren der
  Echtzeit-Überwachung (inotify) bei großen Quellen läuft jetzt im
  Hintergrund und blockiert weder Fenster noch Sync-Worker.

## [1.1.1] – 2026-11-18

### Neu
- **Mountpunkt-Erkennung:** Neuer Knopf „Automatisch" am Mountpunkt-Feld
  ermittelt den tatsächlichen Einhängepunkt aus dem Zielpfad (z. B.
  `/mnt/nas/home` statt `/mnt/nas`). Die Warnung „nicht
  eingehängt" nennt jetzt ebenfalls den erkannten Mountpunkt.

## [1.1.0] – 2026-11-18

### Behoben
- **Fenster friert nicht mehr ein** („»python« antwortet nicht"): Alle
  Prüfungen von Quelle/Ziel/Mount („Verbindung testen" und „Speichern")
  laufen jetzt im Hintergrund. Ein träger oder toter SMB-Mount blockiert
  die Bedienoberfläche nicht mehr.
- **Sync-Worker mit Timeout-Schutz:** Hängt das Ziel (Netzwerk weg,
  Synology im Standby), läuft der Worker nicht mehr endlos fest, sondern
  meldet „Ziel nicht erreichbar" und versucht es weiter.
- **Erstabgleich sichtbar:** Während des ersten (großen) Abgleichs zeigt
  der Status jetzt „Synchronisiere · n ausstehend" mit hochzählendem
  Zähler statt irreführend „Nicht eingerichtet".
- **Speichern bricht nicht mehr ab**, wenn die Echtzeit-Überwachung
  (inotify) nicht starten kann – z. B. am Kernel-Limit bei sehr großen
  Quellen. Crosswalk nutzt dann den regelmäßigen Vollabgleich.
- **Verbindungstest prüft den Mountpunkt jetzt so streng wie die Engine**
  (`os.path.ismount`) und zeigt die Prüfzeit an – Momentaufnahme und
  Dauerstatus sind klar unterscheidbar.

### Neu
- **Versionspflege:** Version im Fenstertitel, in den Einstellungen,
  im Tray-Menü („Über Crosswalk") und per `crosswalk --version` abrufbar.
- Warteschlange nutzt SQLite WAL-Modus und gebündelte Schreibvorgänge
  (spürbar schnellerer Erstabgleich bei vielen Dateien).

## [1.0.0] – 2026-11-17

Erste veröffentlichte Version: Echtzeit-Überwachung der Quelle,
dauerhafte Offline-Warteschlange, Versionierung mit Zeitleiste,
Papierkorb (30 Tage), zwei Lösch-Typen, Ausschlüsse, Tray-Icon mit
Status, helles/dunkles Erscheinungsbild (folgt dem System), GTK-Integration
unter ZorinOS/GNOME, Autostart, Deinstallations-Skript.
