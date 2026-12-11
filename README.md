# Crosswalk

**Deine Dateien aufs Netzlaufwerk – automatisch, mit älteren Ständen und Papierkorb.**

Crosswalk ist eine Anwendung für Linux-Desktops (entwickelt und geprüft
auf ZorinOS): Sie wacht über deinen persönlichen Ordner und überträgt
jede Änderung zeitnah in deinen Sicherungsordner auf dem Netzlaufwerk –
z. B. der Heimserver oder die NAS-Box, die du im Dateimanager
eingebunden hast. Kein Konto, keine Cloud, kein Herstellerzwang: Der
Sicherungsordner ist ein ganz normaler Ordner, den du auch ohne
Crosswalk mit jedem Dateimanager lesen kannst.

Aktueller Stand: **1.0.7** – stabile Version. Crosswalk
sichert deine Auswahl fortlaufend aufs Netzlaufwerk, behält ältere
Stände und einen Papierkorb vor und holt einzelne Dateien und Ordner
im Reiter „Wiederherstellung" zurück. Was noch fehlt, steht unter
„Bekannte Grenzen".

---

## Das kann Crosswalk

| Funktion | Beschreibung |
|---|---|
| **Autostart** | Startet bei jeder Anmeldung automatisch im Hintergrund. |
| **Tray-Symbol** | Farbiger Status im Benachrichtigungsfeld: grün = alles aktuell, gelb = es wird übertragen, grau = Ziel nicht erreichbar oder pausiert, rot = Fehler. Per Klick öffnest du das Fenster. |
| **Sofort-Sicherung** | Neue und geänderte Dateien werden nach kurzer Ruhezeit (Standard: 2 Sekunden) übertragen. |
| **Offline-Puffer** | Ist das Netzlaufwerk nicht erreichbar (unterwegs, Verbindung weg), sammelt Crosswalk alle Änderungen lokal und holt sie **sofort nach, sobald die Verbindung wieder steht** – auch über einen Neustart hinweg. |
| **Ältere Stände** | Bevor eine Datei im Sicherungsordner überschrieben wird, landet ihr bisheriger Stand als älterer Stand daneben. Aufbewahrt wird zeitgestaffelt: Von heute bleibt jede Fassung, von jedem älteren Tag die jeweils letzte – für so viele Tage, wie du einstellst (Standard: 14). |
| **Wiederherstellung** | Im Reiter „Wiederherstellung" blätterst du durch deine Sicherung wie im Dateimanager, wählst eine Datei und einen Stand und holst dir genau diesen zurück – auch gelöschte Dateien aus dem Papierkorb. |
| **Zwei Lösch-Arten** | **Am Ziel aufheben:** Dort wird nie etwas gelöscht. **Papierkorb:** Was du zu Hause löschst, wandert im Sicherungsordner in einen Papierkorb und wird erst nach einstellbarer Frist (Standard: 30 Tage) endgültig entfernt. |
| **Automatische Auswahl** | Alles, was du im Dateimanager siehst, wird gesichert – die versteckten Arbeitsdaten der Programme bleiben außen vor, bis auf die Programmdaten-Bausteine, die du ankreuzt (z. B. E-Mail-Programm, Browser). |
| **Ausschlüsse** | Zwischenspeicher der Browser, Temp-Dateien u. v. m. werden automatisch ausgelassen; eigene Muster ergänzt du unter Einstellungen → Erweitert. |
| **Schonende Programmdaten-Sicherung** | Programmdaten ändern sich ständig – Crosswalk sichert sie höchstens im eingestellten Abstand (Standard: alle 15 Minuten), den letzten Stand immer. |
| **Protokoll** | Im Reiter „Protokoll" siehst du jede Aktion und kannst bei Problemen nachlesen, was passiert ist. |

---

## Was wird gesichert?

Die Regel ist einfach:

> **Was du im Dateimanager siehst, wird gesichert.**
> Was versteckt ist, gehört den Programmen und wird nicht gesichert –
> außer den Programmdaten, die du ausdrücklich ankreuzt.

Im Einzelnen:

- **Deine sichtbaren Ordner** (Dokumente, Bilder, Musik …) werden
  komplett gesichert – inklusive allem, was darin liegt. Legst du einen
  **neuen Ordner** an, wird er automatisch mitgesichert. Ist er größer
  als 5 GB, meldet sich Crosswalk einmal kurz, damit du Bescheid weißt.
- **Versteckte Ordner** (Namen mit Punkt am Anfang, z. B. `.cache`)
  enthalten die Arbeitsdaten der Programme – die bleiben außen vor.
  Sie ändern sich ständig, brauchen viel Platz und sind beim
  Wiederherstellen keine Hilfe.
- **Ausnahmen kannst du ankreuzen:** Für wichtige Programmdaten gibt es
  fertige **Bausteine** im Reiter „Auswahl", z. B. „E-Mail-Programm
  (Thunderbird)" oder „Browser (Brave)". Angekreuzt sichert Crosswalk
  Konten, Einstellungen, Adressbücher und Lesezeichen gleich mit.
  Bei jedem Baustein steht dabei, was er enthält und was bewusst
  ausgelassen wird (z. B. Zwischenspeicher). Im Reiter
  „Wiederherstellung" erscheinen die Bausteine unter „Programmdaten"
  als eigene Einträge – beim Wiederherstellen prüft Crosswalk, ob das
  Programm gerade geschlossen ist, und sagt dir, was danach zu tun
  ist.
- **Einen Ordner ausnehmen** kannst du jederzeit: Schalter am Ordner
  umlegen – oder lege eine leere Datei mit dem Namen `.nobackup` in den
  Ordner. Was schon im Sicherungsordner liegt, bleibt dabei erhalten;
  es kommt nur nichts Neues mehr dazu.

Was genau gesichert wird, siehst du jederzeit oben im Reiter **Status**,
z. B.: „Gesichert werden: 9 Ordner und 4 Programmdaten-Bausteine."

## Installation

### Als Paket (empfohlen)

Crosswalk kommt aus der eigenen Paketquelle: Einmal eingerichtet,
bekommst du neue Versionen wie bei jedem anderen Programm über die
Aktualisierungen des Software-Stores.

1. Die Datei **`crosswalk-apt-source_1.0-1_all.deb`** herunterladen
   und per Doppelklick öffnen – der Software-Store zeigt das Paket
   an, auf **„Installieren"** klicken. Das Paket trägt genau zwei
   Dinge ein: die Paketquelle und ihren öffentlichen Schlüssel.
2. Den Software-Store einmal **aktualisieren** (bei den
   Aktualisierungen nachsehen oder den Store neu starten) – danach
   findest du **Crosswalk** dort und installierst es mit einem
   Klick.
3. **Abmelden und wieder anmelden** – danach läuft Crosswalk
   automatisch. Du erkennst es am Symbol im Benachrichtigungsfeld
   (Tray) oben rechts.

Das Paket richtet alles ein: Programm, Starter, Menüeintrag, Symbol
und die Systemgrenze für die Echtzeit-Überwachung. Es gilt für alle
Benutzerkonten des Rechners.

> **Die Warnung des Software-Stores:** Nur die eine Paketdatei aus
> Schritt 1 warnt der Store, weil sie nicht aus einer bereits
> eingerichteten Paketquelle kommt. Prüfe sie vorher:
> `sha256sum crosswalk-apt-source_1.0-1_all.deb` im Terminal
> aufrufen und die Zahl mit der Prüfsumme auf der Download-Seite
> vergleichen. Stimmt sie, kannst du die Warnung bestätigen; stimmt
> sie nicht, die Datei nicht installieren. Crosswalk selbst kommt
> danach aus der signierten Paketquelle – ohne Warnung.

> **Warum zwei Pakete?** Eine Debian-Regel erlaubt nur Paketen, die
> auf „-apt-source" enden, eine Paketquelle einzutragen. Darum bringt
> `crosswalk-apt-source` Quelle und Schlüssel mit, und das Programm
> `crosswalk` empfiehlt es. Wer die Paketquelle nicht will, lädt
> stattdessen `crosswalk_1.0.7-1_all.deb` herunter und öffnet sie per
> Doppelklick – dann allerdings ohne Aktualisierungen über den Store,
> und der Store kann das so installierte Paket nicht wieder
> entfernen.

> **Umstieg von einer früheren Installation aus dem Quelltext:**
> Wer Crosswalk bisher mit `install.sh` eingerichtet hat, entfernt das
> vorher einmal mit `bash uninstall.sh` (Einstellungen und Sicherungen
> bleiben erhalten) und installiert danach das Paket. `install.sh`
> verweigert sich neben einem installierten Paket.

### Aus dem Quelltext

1. Das Quellcode-Paket `Crosswalk-Quellcode-1.0.7.zip` entpacken,
   z. B. nach `~/Crosswalk`.
2. Terminal im entpackten Ordner öffnen und ausführen:

   ```bash
   bash install.sh
   ```

   Das Skript richtet alles ein: Systempakete für die Oberfläche
   (GTK4/libadwaita), Menüeintrag, Symbol und Autostart. Es fragt
   höchstens einmal nach dem sudo-Passwort (für die Systempakete).
   Crosswalk braucht **keine** eigene Python-Umgebung und keine
   pip-Pakete für die Oberfläche – die App nutzt die Bibliotheken
   des Systems. Am Ende prüft ein Selbsttest, ob alles vorhanden ist,
   und meldet die installierte Versionsnummer.

3. **Abmelden und wieder anmelden** – danach läuft Crosswalk
   automatisch. Du erkennst es am Symbol im Benachrichtigungsfeld
   (Tray) oben rechts.

> **Für die ganze Familie:** Die Installation aus dem Quelltext gilt
> pro Benutzerkonto. Auf jedem Rechner und Konto einmal
> `bash install.sh` ausführen – fertig. Das Paket (oben) gilt dagegen
> für alle Konten.

## Erste Einrichtung (2 Minuten)

Beim ersten Start begrüßt dich ein **Einrichtungs-Assistent** in drei
Schritten:

1. **Sicherungsordner** – wohin gesichert werden soll, z. B. dein
   Ordner auf dem Netzlaufwerk. Crosswalk sucht das Netzlaufwerk auf
   Wunsch selbst; mit **Weiter** prüfst du, ob alles erreichbar ist.
2. **Deine Ordner** – alle sichtbaren Ordner deines persönlichen
   Ordners mit Schalter und Größe. Neue Ordner werden später
   automatisch mitgesichert.
3. **Programmdaten** – erkannte Bausteine (z. B. E-Mail-Programm,
   Browser) zum Ankreuzen, jeweils mit kurzer Erklärung.

Der Assistent sammelt in den drei Schritten nur deine Angaben und
schreibt dabei nichts – eingerichtet wird erst mit **Fertig** am
Ende. Möchtest du vorher aufhören, genügt **Abbrechen** (unten links
auf jeder Seite) oder die **Escape-Taste**: Crosswalk endet dann, ohne
etwas einzurichten, und fragt beim nächsten Start erneut. Danach läuft
die Sicherung von allein. Alles Weitere (Lösch-Art,
Aufbewahrung älterer Stände) ist sinnvoll voreingestellt und lässt
sich in den **Einstellungen** anpassen.

**Liegt im gewählten Sicherungsordner bereits eine Sicherung** (z. B.
von einem anderen Rechner), meldet der Assistent das und bietet drei
Wege an: **Daten zurückholen** (Wiederherstellungs-Assistent: Ordner
und Programmdaten ankreuzen – vorhandene lokale Dateien bleiben
unangetastet, zurückgeholte kommen als „Name (wiederhergestellt).ext"
daneben; bevor irgendetwas kopiert wird, prüft Crosswalk jede Datei
des Stands am Netzlaufwerk und nennt dir fehlende Dateien beim Namen –
nichts wird halb zurückgespielt), **Sicherung fortführen** (identische
Dateien werden übernommen, alles andere im Sicherungsordner bleibt
unangetastet) oder **anderen Ordner wählen**.

## Die Reiter im Überblick

- **Status** – Ampel, Statistik, „Jetzt sichern", Pause.
  Darunter der Bereich **„Gerade eben"**: welche Datei gerade
  übertragen wird (mit Durchsatz in Dateien/Minute und MB/s) und die
  letzten acht Aktionen in Klartext – „gesichert", „älterer Stand
  angelegt", „in den Papierkorb", „wiederhergestellt". Gedrosselte
  Programmdaten tauchen dort nicht einzeln auf; stattdessen steht
  höchstens eine Zeile wie „Programmdaten: nächste Sicherung um
  23:05". Im Ruhezustand steht dort, was zuletzt gesichert wurde.
- **Auswahl** – deine Ordner und die Programmdaten-Bausteine mit
  Schaltern; hier legst du fest, was gesichert wird.
- **Wiederherstellung** – deine Sicherung als aufklappbarer
  Ordnerbaum, wie im Dateimanager. Links wählst du eine Datei, rechts
  erscheinen der aktuelle Stand auf dem Netzlaufwerk, die älteren
  Stände und – farblich abgesetzt – gelöschte Dateien im Papierkorb.
  Ganz unten liegt der Ordner „Programmdaten" mit den versteckten
  Dateien und den Programm-Bausteinen. Die Suche („Datei suchen …")
  findet jede Datei im Speicher – sie läuft ab zwei Zeichen nach einer
  kurzen Tipp-Pause und zeigt höchstens 200 Treffer (mit Hinweis, wenn
  es mehr sind); Treffer im Dateinamen stehen vor Treffern, die nur im
  Ordner passen. Einen Stand wiederherstellen: Datei auswählen – der
  neueste ältere Stand ist schon vorgewählt – → „Wiederherstellen"
  legt ihn wieder an seinem ursprünglichen Ort ab;
  ein Bestätigungsdialog sagt vorher genau, was passiert. Details
  stehen im Kapitel [Wiederherstellung](#wiederherstellung).
- **Einstellungen** – Sicherungsordner, Lösch-Art, Aufbewahrung älterer
  Stände, Papierkorb-Dauer, Erscheinungsbild (System/Hell/Dunkel),
  Autostart. Darunter der Bereich **Erweitert** für Sonderfälle:
  eigener Quellordner statt des persönlichen Ordners, Ausschluss-Muster
  (`*` steht für beliebige Zeichen, z. B. `*.tmp`), die Aufbewahrung
  der Baustein-Stände, der Sicherungsabstand für Programmdaten
  („Programmdaten höchstens alle … Minuten sichern", Standard: 15)
  und das Aufräumen nicht mehr ausgewählter Daten im Sicherungsordner.
- **Protokoll** – Live-Ansicht aller Aktionen; bei Problemen zuerst
  hier schauen. Die vollständige Protokolldatei liegt unter
  `~/.local/share/crosswalk/crosswalk.log`.

## Ältere Stände und gelöschte Dateien

**Ältere Stände** entstehen, bevor eine Datei im Sicherungsordner
überschrieben wird – die bisherige Fassung bleibt mit Zeitstempel im
Dateinamen erhalten. Aufbewahrt wird zeitgestaffelt: **Alle Fassungen
der letzten 24 Stunden bleiben; für jeden älteren Tag innerhalb der
eingestellten Frist bleibt die jeweils letzte Fassung des Tages; was
älter ist, entfällt.** Zum Beispiel: „Heute geändert: jede Fassung
bleibt. Vorgestern: die letzte Fassung des Tages. Älter als 14 Tage:
entfällt." Die Frist stellst du unter Einstellungen ein („Ältere
Stände aufbewahren", Standard: 14 Tage). Ausgedünnt wird einmal
täglich im Pflegelauf – beim Übertragen selbst wird nie etwas
gelöscht, damit geht auch bei vielen schnellen Änderungen hintereinander
kein Stand verloren. **Der letzte ältere Stand einer Datei bleibt
immer:** Solange die Datei im Sicherungsordner liegt, wird ihr
jüngster älterer Stand nie ausgedünnt, egal wie alt er ist – eine
versehentlich überschriebene Datei bleibt so zurückholbar.

**Gelöschte Dateien** wandern (je nach Lösch-Art) in den Papierkorb
des Sicherungsordners und bleiben dort 30 Tage (einstellbar). Bei
einer gelöschten Datei bleibt auch ihr letzter älterer Stand bis zum
Ende dieser Papierkorb-Frist erhalten – danach entfällt er; ältere
Stände davor folgen der Tages-Regel.
**Programmdaten-Bausteine** haben ihre eigene Regel (Stichtage),
damit ein Programmstand über alle seine Dateien hinweg
wiederherstellbar bleibt.

## Wiederherstellung

Im Reiter **„Wiederherstellung"** holst du frühere Stände deiner
Dateien zurück und findest gelöschte Dateien wieder. Links blätterst
du durch deine Sicherung wie im Dateimanager – ganz unten liegt der
Ordner „Programmdaten" mit den versteckten Dateien und den
Programm-Bausteinen. Gelöschte Dateien stehen abgesetzt an ihrem
früheren Platz, solange sie noch im Papierkorb liegen. Klickst du
eine Datei an, zeigt die rechte Seite den aktuellen Stand und alle
älteren Stände mit Datum und Uhrzeit; der neueste ältere Stand ist
gleich vorgewählt, damit „Wiederherstellen" sofort bereitsteht. Mit
der Suche oben findest du jede Datei auch direkt über ihren Namen –
sie läuft ab zwei Zeichen und zeigt höchstens 200 Treffer; der
Hinweis „Mehr als 200 Treffer" bittet dich dann, genauer zu suchen.
Der Knopf
„Wiederherstellen" legt den gewählten Stand an seinem ursprünglichen
Ort ab – vorher sagt dir ein Hinweisfenster genau, was passiert. Gehört
die Datei zu einem Programm (z. B. eine Datenbank), weist dich
Crosswalk darauf hin, dass das Programm dabei geschlossen sein muss –
in der Ansicht und im Hinweisfenster, egal ob du die Datei im Baum
oder über die Suche gefunden hast.
Ist der Sicherungsordner nicht erreichbar, sagt dir das der Reiter
deutlich, und du kannst es mit einem Klick erneut versuchen.

## Wie Crosswalk arbeitet

```
Dein Rechner (Quelle)                 Sicherungsordner (Netzlaufwerk)
┌──────────────────┐                  ┌────────────────────────────┐
│ Überwachung      │   geändert       │ datei.txt        (aktuell) │
│ (sofort, direkt  │ ───────────────▶ │ .crosswalk/                 │
│  im System)      │                  │   ├─ versionen/… (ältere    │
│        │         │                  │   │   Stände mit Zeitstempel)│
│        ▼         │                  │   └─ papierkorb/…           │
│ Warteschlange ◀──┼── offline?       └────────────────────────────┘
│ (lokale Datenbank)     sammeln &
└──────────────────┘       später nachholen
```

- **Jede Änderung landet zuerst in einer lokalen Warteschlange**
  (`~/.local/share/crosswalk/state.db`). So übersteht sie sogar einen
  Neustart, und unterwegs geht nichts verloren.
- **Ältere Stände und Papierkorb liegen im Sicherungsordner** unter
  `.crosswalk/…` mit Zeitstempel im Dateinamen. Selbst ohne App
  findest du jeden Stand per Dateimanager wieder.
- **Einmal pro Stunde** (und per Knopfdruck) läuft ein kompletter
  Abgleich, der auch Änderungen erwischt, die ohne laufende App
  passiert sind. Er vergleicht dabei rein lokal (Größe und
  Änderungszeit vom Übertragungszeitpunkt) und belastet das
  Netzlaufwerk nicht.
- **Einmal täglich läuft der Pflegelauf:** Er räumt Papierkorb und
  verwaiste ältere Stände auf, dünnt die älteren Stände zeitgestaffelt
  aus (siehe „Ältere Stände und gelöschte Dateien") und gleicht die
  interne Bestandsliste in beiden Richtungen mit dem Sicherungsordner
  ab – was dort verschwunden ist, wird ausgetragen, was neu
  hinzugekommen ist, eingetragen. Er läuft im Hintergrund und darf
  dauern.
- **Vergleich mit Inhaltsprüfung:** Bei gleicher Dateigröße und
  abweichendem Zeitstempel prüft Crosswalk den Inhalt (SHA-256) –
  auch schnelle, kleine Korrekturen kommen zuverlässig an.
- **Sicher schreiben:** Überschreiben läuft atomar – erst
  Zwischendatei, dann bisherigen Stand sichern, dann umbenennen.
  Frisch geänderte Dateien (z. B. eine KeePass-Datenbank im Moment
  des Speicherns) werden erst kopiert, wenn Größe und Zeitstempel
  ruhen. Und vor jedem Schreibzugriff prüft Crosswalk, dass der
  eingetragene Prüfpunkt wirklich ein eingebundenes Laufwerk ist und
  die Zielwurzel existiert – ein Schattenordner auf der lokalen
  Platte ist damit ausgeschlossen. Die Zielwurzel selbst legt
  Crosswalk niemals an.
- **Notbremse bei Massenlöschungen:** Verschwinden innerhalb von
  10 Minuten ungewöhnlich viele Dateien von deinem Rechner (über
  20 % der gesicherten Dateien, mindestens 50), pausiert Crosswalk
  und fragt nach, bevor auch nur eine weitere Datei im
  Sicherungsordner in den Papierkorb wandert. Gezählt wird nur, was
  wirklich verschoben wurde – kurzlebige Zwischendateien lösen die
  Bremse nicht aus. So kann ein Irrtum auf deinem Rechner den
  Sicherungsordner nicht spiegelnd leeren.
- **Ordner-Löschungen kommen an:** Wird ein ganzer Ordner von deinem
  Rechner herausbewegt oder gelöscht, wandern seine Dateien im
  Sicherungsordner in den Papierkorb und der leere Ordner verschwindet –
  auch wenn das bei ausgeschalteter App passiert ist (erkennt der
  stündliche Abgleich).
- **Programmdaten schonend:** Bausteine (Browser, E-Mail-Programm …)
  ändern sich ständig. Crosswalk sichert sie höchstens im eingestellten
  Abstand (Standard: 15 Minuten) – zusammengehörende Dateien immer
  gemeinsam, damit kein halber Programmstand entsteht. Der letzte
  Stand geht dabei nie verloren: Er kommt automatisch nach, sobald
  der Abstand abgelaufen ist. Kurzlebige Arbeitsdateien der Programme
  (Journale, Sperrdateien, Zwischenspeicher) werden gar nicht erst
  gesichert.
- **Was Crosswalk niemals sichert:** seine eigenen Arbeitsdateien
  (Protokoll + Datenbank, falls sie innerhalb der Quelle liegen) und
  den Meta-Ordner `.crosswalk` – beides ist fest eingebaut und gilt
  immer, unabhängig von der Ausschluss-Liste. So ist eine
  Endlosschleife (Protokoll geschrieben → Datei geändert →
  gesichert → Protokoll geschrieben …) ausgeschlossen.

## Einstellungen als Datei

Alle Einstellungen liegen in `~/.config/crosswalk/config.json` und
können zur Not auch per Texteditor angepasst werden. **Jeder Schlüssel
ist in [`docs/KONFIGURATION.md`](docs/KONFIGURATION.md) beschrieben.**
Die wichtigsten im Schnellüberblick:

| Schlüssel | Bedeutung | Standard |
|---|---|---|
| `source` / `target` | Quell- und Sicherungsordner | – |
| `expected_mount` | Prüfpunkt: eingebundenes Laufwerk (Sicherheitscheck) | leer |
| `delete_mode` | `keep` (am Ziel aufheben) oder `trash` (Papierkorb) | `trash` |
| `version_days` | Aufbewahrung älterer Stände in Tagen (zeitgestaffelt) | `14` |
| `trash_days` | Papierkorb-Aufbewahrung in Tagen | `30` |
| `excludes` | Liste der Ausschluss-Muster | s. Datei |
| `presets_enabled` | Angekreuzte Programmdaten-Bausteine | s. Datei |
| `preset_min_interval_seconds` | Sicherungsabstand für Programmdaten (Sekunden) | `900` |

## Deinstallation

**Programm:** im Software-Store bei Crosswalk auf
**„Deinstallieren"** klicken (oder `sudo apt remove crosswalk` im
Terminal).

**Paketquelle und Schlüssel** bleiben dabei erhalten – so kommen
Aktualisierungen weiter an, falls du Crosswalk später erneut
installierst. Wer beides ebenfalls entfernen will:

```bash
sudo apt purge crosswalk-apt-source
```

**Installation aus dem Quelltext:**

```bash
bash uninstall.sh
```

Beide Wege entfernen Programm, Starter und Autostart. Einstellungen
und Protokolle bleiben erhalten. **Deine Daten im
Sicherungsordner – inklusive älterer Stände und Papierkorb – werden
nie angefasst.**

## Für Entwickler: Quellcode & Tests

```
crosswalk/
├── __main__.py        # Startpunkt (Argumente, App-Aufbau)
├── config.py          # Konfiguration (~/.config/crosswalk/config.json)
├── engine.py          # Kern: Überwachung, Warteschlange, Abgleich, Offline-Logik
├── selection.py       # Auswahlmodell: Was wird gesichert?
├── presets.py         # Programmdaten-Bausteine (Daten + Erkennung)
├── state.py           # SQLite: Warteschlange, Bestandslisten, Wiederherstellungs-Tabellen
├── versioning.py      # Ältere Stände, Papierkorb, Aufbewahrung, Restore
├── exclusions.py      # Ausschluss-Muster
├── logger.py          # Protokolldatei + Ringpuffer für die Oberfläche
├── autostart.py       # Autostart-Verwaltung
├── watch_linux.py     # Eigene Linux-Überwachung: eine System-Instanz für alles
└── gui/
    ├── app.py         # Anwendung: Aktionen, D-Bus, Tray-Subprozess
    ├── window.py      # Fenster: Kopfzeile, Reiter, Hinweise, Notbremse
    ├── pages.py       # Die fünf Reiter (Status … Protokoll)
    ├── wizard.py      # Einrichtungs-Assistent beim ersten Start
    ├── restore_wizard.py  # Wiederherstellungs-Assistent
    ├── compat.py      # Komfort-Dialoge/Zeilen je nach libadwaita-Stand
    ├── tray.py        # Tray-Symbol (eigener Prozess)
    ├── icons.py       # Pfade zu App- und Status-Symbolen
    └── assets/        # App-Symbol + Status-Varianten
icons/                 # App-Symbol als hicolor-Themenbaum (8 Größen,
                       # wird von install.sh ins System kopiert)
tests/                 # Eigene Tests (pytest)
acceptance/            # Gestellte Abnahmetests (unverändert, mit SHA256SUMS)
```

Technik und Zusammenspiel der Teile beschreibt
[`docs/ARCHITEKTUR.md`](docs/ARCHITEKTUR.md).

Engine-Tests laufen lassen (brauchen nur `pytest` und `watchdog`):

```bash
pip install watchdog pytest
python3 -m pytest tests/ acceptance/ -v
```

Oberflächen-Test (braucht die GTK-Systempakete und ein Display; läuft
ohne diese Voraussetzungen einfach als „übersprungen" durch):

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 xvfb dbus-x11
xvfb-run -a dbus-run-session -- python3 -m pytest tests/test_gui_smoke.py -v
```

Ohne Fenster starten (nur Dienst, z. B. zum Debuggen):

```bash
PYTHONPATH=. python3 -m crosswalk --verbose
```

Debian-Paket bauen (braucht nur Bash, Coreutils und `dpkg-deb`;
Ergebnis liegt in `dist/`):

```bash
bash packaging/deb/build.sh
```

## Erscheinungsbild & Desktop-Einbindung

Crosswalk ist eine echte **GTK4/libadwaita-App** und fühlt sich damit
wie ein fest eingebauter Teil des Desktops an: Schriften, Farben,
Dialoge und Animationen kommen direkt vom System. In den
**Einstellungen** wählst du unter „Erscheinungsbild" zwischen
**Systemeinstellung (empfohlen)**, **Hell** und **Dunkel**. Bei
„Systemeinstellung" folgt die App der Desktop-Einstellung und wechselt
sofort mit, wenn du das System umstellst – ganz ohne Neustart. Das
Tray-Symbol läuft aus technischen Gründen als eigener kleiner Prozess
(AppIndicator) und spricht über D-Bus mit der App.

Direkt darunter wählst du die **Sprache** der Oberfläche:
**Systemsprache** (Standard), Deutsch, English, Français oder Español.
Die Umstellung wirkt nach dem nächsten Start von Crosswalk und gilt
für Fenster, Leistenmenü, Dialoge, Meldungen und – seit 1.0.3 – auch
für das Protokoll. Dateiorte, Zahlen und Fehlertexte des Systems
bleiben darin unverändert; die Dokumentation bleibt deutsch. Folgt
die Auswahl der Systemsprache und ist diese nicht unterstützt,
erscheinen Oberfläche und Protokoll auf Englisch.

## Version & Updates

Die installierte Versionsnummer steht im **Fenstertitel**, unten im
Reiter **Einstellungen**, im Menü **„Hilfe" → „Über Crosswalk"** (auch
im Tray-Menü) und im Terminal per `crosswalk --version`. Alle
Aufrufoptionen und Ablageorte beschreibt die Handbuchseite
`man crosswalk`. Alle
Änderungen stehen in der `CHANGELOG.md` im Quellcode-Paket; die
Protokolle früherer Entwicklungsstände liegen unter `docs/historie/`.
Ein Update kommt mit eingerichteter Paketquelle von selbst über die
Aktualisierungen des Software-Stores (oder `sudo apt update &&
sudo apt upgrade` im Terminal). Aus dem Quelltext installiert?
Dann `bash install.sh` im neu entpackten Ordner – deine
Konfiguration, Warteschlange und älteren Stände bleiben
erhalten. Nach einem Paket-Update startet sich Crosswalk innerhalb
einer Minute selbst neu (siehe „Bekannte Grenzen").

## Fehlersuche

**Klick auf das Menüsymbol bewirkt nichts / kein Tray-Symbol:**
1. Terminal öffnen und `crosswalk --show` eingeben – Fehlermeldungen
   erscheinen direkt.
2. Zusätzlich schreibt Crosswalk Startfehler in
   `~/.local/share/crosswalk/last_start.log`.
3. Häufigste Ursache: fehlende Systempakete für die Oberfläche.
   Abhilfe: `sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
   gir1.2-ayatanaappindicator3-0.1` (der Installer prüft das
   automatisch per Selbsttest).

**Unerwarteter Abbruch:** Bleibt die App hängen oder stürzt ab,
schreibt ein eingebauter Absturzschreiber die letzte Position nach
`~/.local/share/crosswalk/absturz.log` – diese Datei bitte jeder
Fehlermeldung beilegen.

**Ziel nicht erreichbar (graues Symbol), obwohl „Verbindung testen"
grün war:** Der Test ist eine Momentaufnahme (mit Uhrzeit), der Status
oben wird fortlaufend neu geprüft. Geht die Verbindung nach dem Test
verloren (Standby, WLAN-Wechsel), steht dort „Ziel nicht erreichbar" –
Crosswalk sammelt derweil alle Änderungen und holt sie automatisch
nach. Prüfe, ob das Netzlaufwerk eingebunden ist. Wichtig: Der in den
Einstellungen eingetragene Prüfpunkt muss der *tatsächliche*
Einbindeort sein – „Verbindung testen" prüft das und warnt, wenn der
Ort nur ein normaler Ordner ist. Der Knopf **„Automatisch"** neben dem
Feld ermittelt den echten Einbindeort selbst aus dem Zielpfad.

**Der erste Start dauert – das ist die Indizierung:** Beim ersten
Abgleich (besonders bei einer großen Quelle wie dem ganzen
persönlichen Ordner) erfasst Crosswalk jede Datei einmal. Der Status
heißt dann ehrlich „Erster Abgleich (Indizierung)" und ein
**Fortschrittsbalken** zeigt live, wie viele Dateien bereits geprüft
und wie viele zur Übertragung vorgemerkt sind. Bereits wartende
Übertragungen (z. B. aus einem früheren Lauf) gehen dabei sofort
raus – sie haben Vorrang. Danach läuft die eigentliche Übertragung
(„Sicherung läuft"), ebenfalls mit Balken, und anschließend alles in
Echtzeit. Die Anfangsphase übersteht auch einen Neustart der App.

**Sicherungsordner sieht im Dateimanager leer aus, obwohl
gesichert wurde:** Zwei typische Ursachen. 1) Der Dateimanager
blendet Dateien, die mit einem Punkt beginnen, grundsätzlich aus –
mit **Strg+H** werden sie sichtbar; das Terminal (`ls -la`) lügt nie.
2) Der Dateimanager hält Netzwerk-Ordnerlisten hartnäckig im
Zwischenspeicher – **Strg+R** lädt neu.

**Status zeigt minutenlang „Sicherung läuft", aber es bewegt sich
nichts:** Ein Zugriff auf ein geklemmtes Netzlaufwerk kann im System
hängen bleiben – das lässt sich programmseitig nicht abbrechen, aber
der eingebaute **Übertragungs-Wächter** erkennt den Stillstand und
meldet ihn als Fehler (Standard: nach 5 Minuten, einstellbar über
`hang_minutes` in der `config.json`). Hilfe im Ernstfall: Einbindung
prüfen, ggf. neu einbinden und Crosswalk einmal neu starten.

**Echtzeit-Überwachung eingeschränkt (gelber Hinweis in der App):**
Linux begrenzt, wie viele Ordner gleichzeitig beobachtet werden
können. Crosswalk braucht dafür nur **eine** System-Überwachung für
alle Ordner; reicht das Kontingent für die Ordnerzahl trotzdem nicht
(geteilt mit anderen Programmen), sichert Crosswalk weiterhin alles:
Ordner ohne Sofort-Überwachung werden alle 5 Minuten geprüft, und der
Status zeigt das ehrlich an („Alles gesichert – Echtzeit-Überwachung
eingeschränkt"). Über „Mehr erfahren …" in der Statusansicht (oder
schon im Einrichtungs-Assistenten) lässt sich die Systemeinstellung
einmalig per Passwort anheben.

## Bekannte Probleme

**Symbole anderer Programme fallen auf Ersatzsymbole zurück
(betroffen: 0.2.2 bis 0.2.6):** Diese Versionen legten bei der
Installation eine unvollständige `index.theme` unter
`~/.local/share/icons/hicolor/` ab. Sie brachte die Symbolverwaltung
des Systems durcheinander: Programmsymbole, die es nur als SVG gibt,
wurden seither durch Ersatzsymbole ersetzt. Ab 0.2.7 entfernt der
Installer diese Altlast von selbst (Hinweis im Ablauf: „Entferne
fehlerhafte index.theme aus Crosswalk 0.2.2–0.2.6"); danach einmal
ab- und wieder anmelden. Wer die Bereinigung sofort und ohne
Neuinstallation erledigen will, prüft im Terminal, ob die Datei
wirklich von Crosswalk stammt, und löscht sie samt Zwischenspeicher:

    grep -q "Oberstes Ausweich-Thema" ~/.local/share/icons/hicolor/index.theme && rm ~/.local/share/icons/hicolor/index.theme ~/.local/share/icons/hicolor/icon-theme.cache

Danach einmal ab- und wieder anmelden. Eine `index.theme` mit anderem
Inhalt (eigene Anpassungen, andere Programme) bleibt unangetastet.

## Grenzen & Hinweise

- **Eine Richtung:** Dein Rechner → Sicherungsordner. Änderungen, die
  direkt am Netzlaufwerk passieren, werden nicht zurückgespiegelt.
- **Ziel = eingebundener Ordner** (z. B. per SMB/CIFS). Das Einbinden
  selbst übernimmt dein System (z. B. über den Dateimanager oder
  `/etc/fstab`).
- **Tray:** Der Desktop braucht AppIndicator-Unterstützung. ZorinOS
  bringt sie mit; unter reinem GNOME hilft die Erweiterung
  „AppIndicator".

## Bekannte Grenzen

Diese Grenzen solltest du kennen:

1. **Komplettes Zurückholen** auf ein neues oder neu aufgesetztes
   Notebook gibt es noch nicht. Es kommt mit **1.1**. Einzelne
   Dateien und Ordner holst du im Reiter „Wiederherstellung" zurück.
2. **Programmdaten aus mehreren Dateien** (z. B. Signal: Datenbank
   und Begleitdatei) werden nicht im selben Moment gesichert.
   Zurückgeholt passen sie unter Umständen nicht zueinander.
3. Eine **Datei, die sich nicht lesen lässt**, wird über etwa
   2,5 Stunden mehrfach erneut versucht. In dieser Zeit zeigt der
   Status „Sicherung läuft", danach erscheint sie gelb als
   Problemdatei.
4. Eine **Datei, in die ununterbrochen geschrieben wird** (langer
   Download, Aufnahme), wird erst gesichert, wenn sie fertig ist. So
   lange warten auch der Abgleich und die Pflege.
5. **Hängt das Netzlaufwerk**, während Crosswalk gerade nichts zu
   tun hat, kann „Alles aktuell" stehen bleiben, obwohl neue
   Änderungen nicht ankommen. Im Zweifel ins Protokoll sehen.
6. Nach einem Abgleich bleibt der **Fortschrittsbalken** im
   Ruhezustand stehen. Das ist nur eine Anzeige.
7. **Ältere Stände** bleiben nur so lange, wie eingestellt
   (Standard 14 Tage). Eine unbemerkt beschädigte Datei wird weiter
   gesichert.
8. Nur Linux, geprüft auf Zorin OS. Eine Windows-Version ist nicht
   geplant.

   Nach einem **Paket-Update** startet sich Crosswalk innerhalb
   einer Minute selbst neu – Pakete dürfen laufende Programme nicht
   beenden, darum erkennt die laufende Instanz die neue Version und
   ersetzt sich selbst. Offene Assistenten und Dialoge wartet sie
   ab.

## Lizenz

Crosswalk ist freie Software unter der **GPL-3.0-or-later** (GNU
General Public License, Version 3 oder jede spätere Version). Der
unveränderte Volltext der Lizenz liegt in der Datei **`LICENSE`** im
Quellcode-Paket und wird bei der Installation nach
`~/.local/share/crosswalk/` kopiert.

Entwickler: **Stefan Fehr**, © 2026. Mit KI-Unterstützung entwickelt:
Umsetzung Kimi (Moonshot AI), Prüfung Claude (Anthropic).
