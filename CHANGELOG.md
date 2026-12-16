# Änderungsprotokoll

Nummernschema ab 1.0.0: **MAJOR.MINOR.PATCH** – Fehlerbehebungen
erhöhen die dritte Stelle (1.0.x), neue Funktionen die zweite (1.x.0).
Als Nächstes geplant: **1.1.0 Komplettes Recovery** (eigene Dateien,
danach Programmdaten). Die Beta-Reihe **0.MINOR.PATCH** (ab 0.2.2)
bleibt als Vorgeschichte unten erhalten; was vor der Beta geschah,
steht in `docs/historie/CHANGELOG-vor-0.2.2.md`. Crosswalk ist ein
**Backup-Werkzeug**: Es sichert einseitig vom Rechner auf das
Netzlaufwerk und gleicht nichts in zwei Richtungen ab.

## 1.0.8 – Ein Paket, Autostart ab der Einrichtung

Paketversion **1.0.8-1**; es gibt nur noch dieses eine Paket.

- **Ein Paket:** `crosswalk` trägt Quell-Eintrag
  (`/etc/apt/sources.list.d/crosswalk.sources`) und öffentlichen
  Schlüssel (`/etc/apt/keyrings/crosswalk.asc`) jetzt selbst ein –
  `crosswalk-apt-source` entfällt ersatzlos. Beide Dateien sind
  conffiles: `remove` behält sie (der Store findet Crosswalk weiter),
  `purge` entfernt sie. Die lintian-Regel gegen selbst eingetragene
  Paketquellen gilt für Pakete im Debian-Archiv; für dieses
  Drittanbieter-Paket steht genau eine begründete Ausnahme.
- **Autostart ab der Einrichtung:** Nach einer Paket-Installation legte
  bisher niemand den Autostart-Eintrag an – nach dem nächsten Neustart
  lief keine Sicherung, ohne jeden Hinweis. Jetzt richtet „Fertig" im
  Assistenten den Eintrag ein, und jeder Start aus dem Paket holt es
  nach (z. B. beim Umstieg von `install.sh`). Genau einmal: Wer den
  Autostart in den Einstellungen abschaltet, behält ihn abgeschaltet
  (Merker in der Zustandsdatenbank dieses Rechners, nicht in den
  Einstellungen).
- **Schalter ohne Fehlmeldung:** `autostart.enable()`/`disable()`
  liefern jetzt einen Rückgabewert – der Schalter „Automatisch mit dem
  Notebook starten" meldete bisher bei jedem erfolgreichen Schalten
  irrtümlich einen Fehler.

## 1.0.7 – Eigene Paketquelle, Selbst-Neustart

Paketversion **1.0.7-1**; neu daneben **`crosswalk-apt-source_1.0-1_all.deb`**.

- **Eigene Paketquelle** (`https://crosswalk.f43.de/apt`): Das neue
  Paket `crosswalk-apt-source` trägt Quell-Eintrag und öffentlichen
  Schlüssel ein. Damit kann der Software-Store Crosswalk anzeigen,
  aktualisieren und sauber deinstallieren (bisher blieb ein per
  Doppelklick installiertes Paket nach einem Store-Neustart
  „verwaist"). `packaging/apt/paketquelle.py` baut und signiert die
  Quelle samt AppStream-Katalog (DEP-11) und Symbolen – wiederholbar
  und ohne Netz. Signiert wird nur bei Stefan; im Quelltext liegt nur
  der öffentliche Schlüssel.
- **Selbst-Neustart nach einem Paket-Update:** Das Paket legt die
  Programmversion in `/usr/lib/crosswalk/VERSION` ab. Eine aus dem
  Paket laufende Instanz prüft einmal pro Minute und ersetzt sich
  nach einem Update selbst – offene Assistenten und Dialoge wartet
  sie ab, die Sicherung wird vorher sauber beendet. Bis dahin lief
  nach einem Update bis zur nächsten Anmeldung noch die alte Instanz.
- **Doku:** Neu `docs/PAKETQUELLE.md` (Schlüssel erzeugen, Quelle
  bauen und signieren, hochladen); README beschreibt den neuen
  Installationsweg über die Paketquelle.

## 1.0.6 – Einrichtung abbrechen

Paketversion **1.0.6-1**.

- **„Abbrechen" auf jeder Seite des Einrichtungs-Assistenten** (unten
  links), Escape wirkt genauso: Crosswalk endet, ohne etwas zu
  speichern oder zu starten, und fragt beim nächsten Start erneut.
  Eine angehaltene Sicherung bleibt bis zum Programmende angehalten.
- **Einmalige Rückfrage** vor dem Beenden, wenn im Assistenten schon
  Dateien zurückgeholt wurden (sie bleiben auf dem Rechner).
- **Hinweistext korrigiert:** Die „Netzlaufwerk-Prüfung fehlt"-Zeile
  im Assistenten nennt jetzt „Fertig" statt „Speichern"/„Erweitert";
  auf der Einstellungen-Seite bleibt der bisherige Text.
- Handbuchseiten (`man crosswalk`) auf 1.0.6; die eigene Paketquelle
  kommt mit 1.0.7.

## 1.0.5 – Einrichtung erst am Ende, Paketpflege

Der Einrichtungs-Assistent sammelt jetzt nur noch und richtet erst mit
„Fertig" ein: Vorher wird weder gespeichert noch gesichert – die
Sicherung läuft nicht mehr schon nach Schritt 1 mit der
Standardauswahl an, und ein in Schritt 2 abgeschalteter Ordner kommt
nie im Ziel an. Beim „Zurückholen" hält die Sicherung vorher an, das
Ziel steht nur im Speicher. Die Suche nach einer vorhandenen Sicherung
zeigt eine laufende Zahl (vorher: minutenlang ohne Rückmeldung), und
die Karte mit den drei Wegen erscheint sichtbar im Bild. Bricht man
ab, ist nichts eingerichtet und der Assistent kommt beim nächsten
Start wieder. Paket `1.0.5-1`: `Depends` jetzt einzeilig, dazu neu das
Debian-Änderungsprotokoll und Handbuchseiten auf Englisch und Deutsch
(`man crosswalk`) – die drei lintian-Befunde von `1.0.4-1` sind damit
geschlossen. Am Sicherungsverhalten selbst ändert sich nichts.

## 1.0.4 – Debian-Paket

Crosswalk gibt es jetzt als Debian-Paket **`crosswalk_1.0.4-1_all.deb`**:
Doppelklick, im Software-Store „Installieren" – fertig. Das Paket
bringt Programm (`/usr/lib/crosswalk`), Starter (`/usr/bin/crosswalk`),
Menüeintrag, Symbole, AppStream-Daten und die Systemgrenze für die
Echtzeit-Überwachung (`/usr/lib/sysctl.d/60-crosswalk-inotify.conf`)
mit; die Hilfe findet README und Änderungsprotokoll auch im Paket
(`/usr/share/crosswalk`). Bau aus dem Quelltext:
`bash packaging/deb/build.sh` (nur Bash, Coreutils und `dpkg-deb`).
Autostart aus dem Paket heraus verweist auf `/usr/bin/crosswalk`
(mit `TryExec`, damit nach dem Entfernen des Pakets kein Fehlstart
passiert). Keine automatische Ablösung: Wer mit `install.sh`
installiert hat, entfernt das vor dem Paket mit `uninstall.sh`;
`install.sh` verweigert sich neben einem installierten Paket.
Bekannte Grenze: Nach einem Paket-Update läuft bis zur nächsten
Anmeldung noch die vorherige Instanz. Am Sicherungsverhalten selbst
ändert sich nichts.

## 1.0.3 – Protokoll in der eingestellten Sprache

Das Protokoll erscheint in der eingestellten Sprache (Deutsch,
Englisch, Französisch, Spanisch): Alle 110 festen Protokolltexte sind
als Übersetzungsvorlagen markiert und in die Kataloge eingepflegt;
eingebettete Texte (Zustandsnamen, Klartext-Gründe, der Hinweis zur
Ausschluss-Umstellung) werden beim Einsetzen übersetzt. Dateiorte,
Zahlen und Fehlertexte des Systems bleiben unverändert; Stufen-Marken
und Zeitformat des Protokolls ebenso. Die Schlussmeldung des
Installations-Skripts verweist jetzt richtig auf den Assistenten und
den Reiter „Einstellungen" (vorher „Ordner" – den Reiter gibt es
nicht). README und Dokumentation bleiben deutsch. Abnahmeprotokoll:
`docs/ABNAHMEPROTOKOLL-1.0.3.md`.

## 1.0.2 – Veröffentlichung vorbereitet

Vor der Veröffentlichung des Quellcodes sind Geräte- und Ordnernamen aus
dem Haushalt des Entwicklers entfernt worden. Für Anwender sichtbar ist
nur eine Stelle: Das Beispiel beim Prüfpunkt in den Einstellungen
(„Erweitert: Netzlaufwerk-Prüfung“) lautet jetzt `/mnt/nas/home`, in allen
vier Sprachen. Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-1.0.2.md`.

## 1.0.1 – Dokumentation

Der Abschnitt „Bekannte Grenzen" in der README bekommt eine
sachliche Einleitung – der bisherige Rahmentext („Absicht oder auf
dem Plan", „keiner gefährdet deine gesicherten Dateien") stimmte
nicht. Im Eintrag 1.0.0 heißt es jetzt „Hänger-Wächter" statt
„Hänger-Wächter ohne Fehlalarme" – belegt ist der Wächter, nicht
die Abwesenheit jedes Fehlalarms.

## 1.0.0 – erste stabile Version

Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-1.0.0.md`; die Protokolle
der Beta-Reihe liegen unter `docs/historie/`.

Crosswalk 1.0.0 sichert die Auswahl fortlaufend aufs Netzlaufwerk:
Echtzeit-Überwachung mit Abgleich, gestaffelte neue Versuche nach
Fehlern, Problemdateien mit Klartext-Grund, Papierkorb und
Versions-Stände am Ziel, Wiederherstellung einzelner Dateien und
Ordner im eigenen Reiter, Tages-Pflegelauf, Notbremse gegen
Massenlöschungen, Hänger-Wächter. Die Anwendung
läuft unter der Kennung `de.f43.Crosswalk`.

### Behoben

- **Symbol nach dem Update sofort da (F6).** Die Symbole wurden
  bisher abgelegt, ohne den Themenordner anzustoßen – die laufende
  Sitzung las das Thema nicht neu ein und zeigte bis zur
  Neuanmeldung das Ersatzsymbol. `install.sh` und `uninstall.sh`
  stoßen den Ordner jetzt an, nachdem die Symbole liegen bzw.
  entfernt sind.

## 0.3.7 – Anwendungskennung de.f43.Crosswalk

Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-0.3.7.md`; die Protokolle
bis 0.3.6 liegen unter `docs/historie/`.

### Geändert

- **Neue Anwendungskennung `de.f43.Crosswalk`** (bisher
  `org.crosswalk.Crosswalk`, eine fremde Domain). Fenster und
  Leiste melden sich am Bus unter der neuen Kennung; der
  Objektpfad der Leiste folgt daraus (`/de/f43/Crosswalk`).
- **Symbol und Einträge heißen wie die Kennung** (Festlegungen
  E1/E2): Symboldateien `de.f43.Crosswalk.png`, Menüeintrag und
  Autostart-Datei `de.f43.Crosswalk.desktop`. Fenster und
  Über-Fenster nutzen den neuen Symbolnamen.
- **`install.sh` zieht eine bestehende Installation um:** Eine
  laufende Instanz (Hauptanwendung und Leiste) wird beendet, bevor
  der Programmordner ersetzt wird – alte und neue Kennung erkennen
  sich nicht als dieselbe Anwendung, sonst würden zwei Instanzen
  gleichzeitig sichern. Altbestand (beide alten Menüeinträge, alter
  Autostart-Eintrag, Symbole unter altem Namen) wird entfernt.
  `uninstall.sh` entfernt neue und alte Namen.
- Autostart-Schalter in den Einstellungen: „Ein" gilt auch, solange
  noch der alte Eintrag aus der Vorgängerversion existiert;
  Einschalten ersetzt ihn durch den neuen, Ausschalten entfernt
  beide.

### Unverändert

- Einstellungen, Zustandsdatenbank und Protokolle bleiben, wo sie
  sind (`~/.config/crosswalk/`, `~/.local/share/crosswalk/`); Befehl
  (`crosswalk`), Übersetzungsdomäne und Ordnernamen ändern sich
  nicht.

## 0.3.6 – Kein falscher Alarm „Übertragung hängt"

Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-0.3.6.md`; die Protokolle
bis 0.3.5 liegen unter `docs/historie/`.

### Behoben

- **Kein falscher Hänger-Alarm mehr nach einer Ruhephase.** Bisher
  maß der Wächter den Stillstand ab dem letzten Fortschritt – nach
  längerer Ruhe (nichts zu sichern) schlug schon die erste neue
  Datei als „Übertragung hängt" durch, wenn ihre Prüfung etwas
  länger dauerte. Die Uhr läuft jetzt frühestens ab dem Moment, in
  dem Arbeit tatsächlich anliegt.
- **Kein falscher Hänger-Alarm mehr während der Wartezeit.** Nach
  einem Fehlversuch wartet Crosswalk gestaffelt (1/5/30/120 Minuten)
  auf den nächsten Versuch. Diese Wartezeit gilt nicht mehr als
  Stillstand – der Wächter zählt nur noch Arbeit, die jetzt an der
  Reihe wäre. Alle Anzeigen bleiben unverändert.
- **Kein falscher Hänger-Alarm mehr bei einer Datei, die noch
  geschrieben wird.** Das Zurückstellen („wird noch geschrieben")
  und jeder gescheiterte Versuch gelten jetzt als Lebenszeichen –
  eine Aufnahme, die minutenlang wächst, löst keinen Alarm mehr aus.

### Unverändert

- Ein echter Hänger des Netzlaufwerks wird weiterhin gemeldet – mit
  demselben Hinweistext; die genannte Zahl nennt jetzt die Dateien,
  die jetzt an der Reihe wären. Die Erholung nach der Meldung bleibt
  wie bisher.

## 0.3.5 – Tempo im Wiederherstellungs-Baum

Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-0.3.5.md`; die Protokolle
bis 0.3.4 liegen unter `docs/historie/`.

### Geändert

- **Ordner im Reiter „Wiederherstellung" klappen ohne Wartezeit auf.**
  Bisher hat Crosswalk bei jedem Aufklappen, beim Öffnen der
  Programmdaten und bei jeder Suche den gesamten Bestand neu eingelesen
  und jede Datei erneut den Bausteinen zugeordnet. Jetzt liegt der
  aufbereitete Bestand bereit und wird nur erneuert, wenn sich wirklich
  etwas geändert hat – gemessen an 100.000 gesicherten Dateien sinkt
  das Aufklappen von rund zwei Sekunden auf wenige Tausendstelsekunden.
  Das erste Einlesen dauert wie bisher; neu gesicherte oder gelöschte
  Dateien erscheinen im Baum wie gewohnt, sobald sie erfasst sind.

## 0.3.4 – Absturz im Wiederherstellungs-Baum behoben

Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-0.3.4.md`; die Protokolle
bis 0.3.3 liegen unter `docs/historie/`.

### Behoben

- **Kein Absturz mehr beim schnellen Auf- und Zuklappen** im Reiter
  „Wiederherstellung". Ein verspätet eintreffendes Ladeergebnis konnte
  die Kinder eines Ordners einsetzen, dessen Zeile gar nicht mehr in
  der Liste stand; beim erneuten Aufklappen wurden dieselben Zeilen
  ein zweites Mal eingefügt und Crosswalk stürzte ab.

### Geändert

- **Neues GTK-freies Modell `crosswalk/baum.py`.** Welche Zeilen in
  welcher Reihenfolge sichtbar sind, entscheidet allein das Modell
  (`BaumModell.sichtbar()`); die Oberfläche gleicht ihre Liste nach
  jeder Änderung mit dieser Folge ab, statt Zeilen einzeln einzufügen
  oder zu entfernen. Zeilen werden einmal erzeugt und wiederverwendet,
  nie mit Elternteil erneut eingefügt; verspätete Ergebnisse älterer
  Läufe werden verworfen.

## 0.3.3 – „Über Crosswalk" auf einer Seite

Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-0.3.3.md`; die Protokolle
bis 0.3.2 liegen unter `docs/historie/`.

### Geändert

- **Alle Angaben auf einer Seite.** Das Über-Fenster nutzt nicht mehr
  die Vorlage von libadwaita mit den Unterseiten „Details" und
  „Rechtliches". Version, Beschreibung, Copyright mit GPL-Link, die
  freien Projekte, auf denen Crosswalk aufbaut (Python, GTK 4 und
  libadwaita, GTK 3 und Ayatana AppIndicator, PyGObject, SQLite,
  gettext, watchdog), die Quelltext-Adresse, der
  Gewährleistungsausschluss und der KI-Hinweis mit Dank an Zorin OS
  stehen untereinander auf einer Seite – in allen vier Sprachen, alle
  Links anklickbar. Die Texte liegen im ohne GTK prüfbaren
  `crosswalk/ueber.py` (`ueber_absaetze`, `als_pango`); das Fenster
  selbst ist ein schlichtes, modales Fenster mit Kopfleiste und
  Scrollbereich.

## 0.3.2 – „Sichern" statt „synchronisieren", Zahlen im Sprachformat

Abnahmeprotokoll: `docs/historie/ABNAHMEPROTOKOLL-0.3.2.md`; die
Protokolle bis 0.3.1 liegen ebenfalls unter `docs/historie/`.

### Geändert

- **Die Oberfläche sagt konsequent „sichern".** Crosswalk ist ein
  Backup-Werkzeug – es überträgt einseitig vom Rechner auf das
  Netzlaufwerk und gleicht nichts in zwei Richtungen ab. Alle
  sichtbaren Texte in vier Sprachen folgen dem: der Knopf heißt
  „Jetzt sichern" / „Back up now" / „Sauvegarder maintenant" /
  „Hacer copia ahora", der Zustand „Sicherung läuft" / „Backup in
  progress" / „Sauvegarde en cours" / „Copia de seguridad en curso",
  dazu die Hinweise, Toasts, Löschdialoge, der Autostart-Eintrag und
  die Protokolltexte. Interne Namen (Aktionen, Methoden, Kommentare)
  bleiben unverändert.
- **Zahlen, Dezimalwerte und Größen im Format der aktiven Sprache.**
  Neue Funktionen `zahl`, `dezimal` und `groesse` in
  `crosswalk/anzeige.py`: Tausendertrennzeichen („9.253" / „9,253" /
  „9 253" mit schmalem geschütztem Leerzeichen), Dezimalzeichen
  („12,4" / „12.4") und Größen mit übersetzter Byte-Einzahl/Mehrzahl;
  KB/MB/GB bleiben in allen Sprachen gleich. Die Oberfläche formatiert
  keine Zahlen mehr selbst.
- **„Über Crosswalk" ohne Klammerzusatz.** Der KI-Hinweis lautet
  schlicht „Entwickelt mit KI-Unterstützung".

## 0.3.1 – Leistenmenü und restliche Texte in der aktiven Sprache

Abnahmeprotokoll: `docs/historie/ABNAHMEPROTOKOLL-0.3.1.md`; die
Protokolle bis 0.3.0 liegen ebenfalls unter `docs/historie/`.

### Behoben

- **Das Leistenmenü blieb deutsch (P1).** Das Leistensymbol läuft als
  eigener Prozess und hat die eingestellte Sprache nie aktiviert –
  Menü und Statuszeile erschienen in jeder Sprache auf Deutsch. Der
  Prozess aktiviert die Sprache jetzt beim Start selbst; die
  Statuszeile baut das neue Modul `crosswalk/anzeige.py` übersetzt
  („Crosswalk: All up to date", „Crosswalk : Tout est à jour",
  „Crosswalk: Todo actualizado").
- **Texte über Variablen waren unmarkiert (P2).** Die Erklärung der
  eingeschränkten Überwachung, das Angebot zur Systemgrenze im
  Assistenten, der Datenbank-Hinweis in der Wiederherstellung, der
  Fortschritt „12,4 von 80 GB", der Hinweis beim gescheiterten
  Öffnen eines Ordners, die Problemdateien-Meldung der Leiste und
  die Ergebniszeile des Wiederherstellungs-Assistenten gingen als
  Rohtext an die Oberfläche. Alle sieben Stellen kommen jetzt als
  ganze Sätze aus `crosswalk/anzeige.py` (reine Funktionen, ohne
  GTK prüfbar) und sind übersetzt.
- **„Gesichert werden: 1 Ordner und 1 Programmdaten-Bausteine." (P3).**
  Die Statuszeile kannte keine Einzahl – auf Französisch stand
  „1 dossiers". Beide Zahlen bekommen jetzt ihre eigene
  Einzahl/Mehrzahl; der Dateinamenszusatz „(wiederhergestellt)"
  bleibt in allen Sprachen deutsch, weil die Datei im Dateimanager
  wirklich so heißt.

## 0.3.0 – Mehrsprachigkeit, GPL-Lizenz und „Über Crosswalk“

Abnahmeprotokoll: `docs/historie/ABNAHMEPROTOKOLL-0.3.0.md`; das
Protokoll der 0.2.13 liegt ebenfalls unter `docs/historie/`.

### Neu

- **Crosswalk spricht vier Sprachen.** Neu unter „Einstellungen →
  Verhalten → Sprache“: Systemsprache (Standard), Deutsch, English,
  Français, Español. Die Auswahl wirkt nach dem nächsten Start und
  gilt für Fenster, Leistenmenü, Dialoge, Meldungen und den
  Menüeintrag der Anwendung. Die Systemsprache folgt den üblichen
  Umgebungseinstellungen; eine nicht unterstützte Sprache fällt auf
  Englisch zurück. Protokoll, Logdatei, README, CHANGELOG und die
  Dokumentation bleiben bewusst deutsch.
- **Lizenz geklärt: GPL-3.0-or-later.** Der Volltext liegt als
  `LICENSE` im Paket und wird mitinstalliert; jede Quelldatei trägt
  einen SPDX-Kopf. Der bisherige Vermerk „Privates Projekt“ entfällt.
- **„Über Crosswalk“ zeigt die Fakten.** Entwickler (Stefan Fehr),
  die Zeile „© 2026 Stefan Fehr · Entwickelt mit KI-Unterstützung
  (Vibe Coding)“ und die Lizenz (GPL 3.0 oder später) – aufgebaut aus
  dem neuen, ohne Grafik testbaren Modul `crosswalk/ueber.py`.

### Behoben

- **Bestandsdialog im Einrichtungs-Assistenten:** In der Meldung
  „Es liegt bereits eine Sicherung vor“ standen irrtümlich Punkte
  statt Kommas zwischen Anzahl, Größe und Datum, und die Größe trug
  einen Punkt statt eines Kommas (Folge eines zu weit greifenden
  Ersetzens). Satz und Zahlen erscheinen jetzt richtig.
- **Aufräumen-Dialog:** Der Text zeigte die Zeichenfolge „\n\n“
  wörtlich statt eines Absatzes.
- **Zustandszeilen im Wiederherstellungs-Baum:** Die Untertitel
  („gesichert · 1 älterer Stand“, „gelöscht – im Papierkorb“ u. a.)
  erschienen bei englischer, französischer und spanischer Oberfläche
  weiter auf Deutsch – sie werden jetzt mitübersetzt.

### Intern

- Neues Modul `crosswalk/i18n.py` (Sprachwahl, Katalog-Verzeichnis,
  Übersetzungsfunktionen mit später Bindung); die Sprache wird vor dem
  ersten Grafik-Import aktiviert, damit auch Systemdialoge mitziehen.
- Übersetzungskataloge für Englisch, Französisch und Spanisch liegen
  als `.po`/`.mo` im Paket (`crosswalk/locale/…`); verbindliche
  Begriffe folgen dem Glossar des Arbeitsauftrags.
- Neue Konfiguration `sprache` (Standard `system`), dokumentiert in
  `docs/KONFIGURATION.md`.

## 0.2.13 – Statusseite passt ins Fenster, Rückmeldung bei der Suche

Abnahmeprotokoll: `docs/historie/ABNAHMEPROTOKOLL-0.2.13.md` (mit 0.3.0
in die Historie gewandert); das Protokoll der 0.2.12 liegt ebenfalls
unter `docs/historie/`.

### Behoben

- **Die Knöpfe auf der Statusseite sind sofort sichtbar.** „Jetzt
  synchronisieren", „Pausieren" und „Sicherungsordner öffnen" lagen in
  Standardgröße unterhalb des sichtbaren Bereichs – erst nach dem
  Scrollen erreichbar. Die drei Knöpfe stehen jetzt oben in der
  Statuskarte, und der Bereich „Gerade eben" zeigt fünf statt acht
  Einträge (seine feste Höhe aus 0.2.11 bleibt unverändert). Damit
  passt die Seite ab der Standardhöhe vollständig ins Fenster; bei
  kleineren Fenstern stehen die Knöpfe trotzdem oben.
- **Die Suche in der Wiederherstellung meldet sich sofort.** Ab dem
  zweiten Zeichen zeigt die Liste jetzt sofort einen Spinner mit
  „Suche läuft …" – ein alter Hinweis oder alte Treffer bleiben nicht
  stehen. Muss dabei erst einmalig die Sicherung eingelesen werden,
  steht dort ehrlich „Sicherung wird eingelesen …" (gleiches gilt für
  die Ladeanzeige des Baums). Danach erscheinen wie bisher die
  Treffer, „Keine Treffer" oder der Hinweis auf mehr als 200 Treffer.
  Zusätzlich schreibt jede Suche eine DEBUG-Zeile mit Dauer und
  Trefferzahl ins Protokoll – die Wartezeit lässt sich so nachmessen.

## 0.2.12 – Symbol und Name in der Taskleiste

Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-0.2.12.md`; das Protokoll
der 0.2.11 liegt unter `docs/historie/`.

### Behoben

- **Fenster über das Leistensymbol geöffnet: Taskleiste zeigt jetzt
  das Crosswalk-Symbol und den Namen „Crosswalk".** Bislang erschienen
  ein Allerwelts-Symbol und die rohe Kennung „org.crosswalk.Crosswalk".
  Die Shell ordnet ein Fenster über den Menüeintrag
  `<Kennung>.desktop` zu; der Eintrag hieß aber `crosswalk.desktop`,
  und beim Öffnen über das Leistensymbol (ohne Start aus dem Menü)
  fand die Shell keinen passenden Eintrag. Der Menüeintrag heißt jetzt
  `org.crosswalk.Crosswalk.desktop` und trägt zusätzlich
  `StartupWMClass=org.crosswalk.Crosswalk` (Zuordnung auch unter X11)
  sowie `StartupNotify=true`.
- **Nur ein Eintrag im Menü:** Die Installation entfernt einen
  vorhandenen alten Menüeintrag `crosswalk.desktop`; das Entfernen
  (uninstall.sh) räumt neuen und alten Namen ab. Bleibt das alte
  Symbol nach einem Update hängen, hilft einmal Ab- und Wiederanmelden
  (die Shell liest Menüeinträge teils erst beim Anmelden neu).

### Unverändert

- Die Kennung `org.crosswalk.Crosswalk` (Fenster und Leistensymbol),
  der Autostart-Eintrag, die Symbole und das Icon-Thema.

## 0.2.11 – Gelöschte Dateien sicher wiederherstellen, ruhiger Bereich „Gerade eben"

Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-0.2.11.md`; das Protokoll
der 0.2.10 liegt unter `docs/historie/`.

### Behoben

- **Gelöschte Datei: der letzte Inhalt vor dem Löschen ist
  vorgewählt.** Bei einer gelöschten Datei war in der
  Wiederherstellung bislang der neueste ältere Stand vorgewählt –
  nicht der letzte Inhalt, der vor dem Löschen im Papierkorb gelandet
  war. Wer unversehens „Wiederherstellen" drückte, bekam so eine
  veraltete Fassung zurück. Jetzt steht oben der Eintrag „Letzter
  Stand vor dem Löschen" und ist vorgewählt; die übrigen Einträge
  heißen klar „Aktueller Stand auf dem NAS", „Älterer Stand" oder
  „Im Papierkorb". Bei vorhandenen Dateien bleibt alles wie gehabt.
- **Der Bereich „Gerade eben" springt nicht mehr.** Er hat jetzt in
  jedem Zustand dieselbe Höhe – im Ruhezustand, während der
  Übertragung, mit keinem bis acht Einträgen und mit oder ohne
  Programmdaten-Zeile. Lange Dateiangaben in der ersten Zeile werden
  in der Mitte gekürzt („…"); das Übertragungstempo steht ungekürzt
  und ohne Umbruch am rechten Rand. Ein schmales Fenster kürzt die
  Zeilen stärker – die Höhe des Bereichs bleibt.

## 0.2.10 – Ruhe nach Änderungen an den Desktop-Einstellungen

Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-0.2.10.md`; die Protokolle
bis 0.2.9 liegen unter `docs/historie/`.

### Behoben

- **Übertragungsschleife beim Baustein „Desktop-Einstellungen":**
  Eine einzige Änderung (z. B. wenn Nautilus geöffnet wird) löste
  stundenlang alle paar Sekunden einen Lauf aus und legte tausende
  inhaltsgleiche ältere Stände an (Praxistest: 4.501 Stände einer
  Datei, 335 MB). Der lesbare Abzug der Einstellungen wurde bei
  jedem Lauf neu geschrieben und meldete sich so selbst immer wieder
  als „geändert".
- Jetzt gilt: Der Abzug wird nur noch geschrieben, wenn sich sein
  Inhalt wirklich ändert. Während der Wartezeit des Bausteins wird
  gar kein Abzug geschrieben; danach bleibt die Bremse scharf, auch
  wenn nur der Partner mitgezogen wurde. Ohne echte Inhaltsänderung
  in einer Gruppe entsteht weder ein älterer Stand noch eine
  Übertragung – und derselbe Auftrag im selben Lauf legt keinen
  zweiten Stand an.
- **Ehrliche Zählung im Protokoll:** „N übertragen" nennt nur noch
  Dateien, die wirklich kopiert wurden (Partner mitgezählt). Lief
  nichts, erscheint auch keine Zeile – statt wie bisher „3
  übertragen" im Leerlauf.

## 0.2.9 – Problemdateien blockieren nichts mehr

Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-0.2.9.md`; die Protokolle
bis 0.2.8 liegen unter `docs/historie/`.

### Behoben

- **Eine einzelne nicht übertragbare Datei stoppte die ganze
  Sicherung:** Scheiterte eine Datei dauerhaft (z. B. ohne
  Leseberechtigung oder mit einem Namen, den das Netzlaufwerk
  ablehnt), brach der Übertragungslauf bei ihr ab – und versuchte im
  nächsten Lauf sofort wieder genau diese Datei. Alles dahinter kam
  nie an die Reihe: Bei einer Erstsicherung blieben tausende Dateien
  dauerhaft ungesichert, der Zustand blieb „Fehler", und das
  Protokoll füllte sich hundertfach mit derselben Zeile.

### Verbessert

- **Wartezeitstaffel statt Blockade:** Eine fehlerhafte Datei wird
  zurückgestellt – der Lauf macht sofort mit der nächsten weiter.
  Die Versuche staffeln sich (nach 1, 5, 30 und 120 Minuten); je
  Versuch genau eine Protokollzeile. Scheitert auch der fünfte
  Versuch, wird die Datei als **Problemdatei geparkt**: Sie kommt
  automatisch wieder an die Reihe, sobald sie sich ändert, sobald du
  im Fenster „Erneut versuchen" wählst – und der tägliche Pflegelauf
  versucht sie einmal, ohne eine neue Staffel zu beginnen.
- **Ziel-Fehler bleiben Fehler, Datei-Fehler bleiben Dateien:**
  Vor jeder Einstufung als Dateifehler prüft Crosswalk das
  Netzlaufwerk (erreichbar, beschreibbar). Ist das Ziel gestört
  (voll, weggebrochen, nur lesbar), endet der Lauf wie bisher mit
  „Fehler" – ohne dass einer Datei ein Fehlversuch angerechnet wird.
  Zusätzlich fängt ein Sicherheitsnetz Serien ab: Scheitern zehn
  verschiedene Dateien hintereinander, gilt das Ziel als gestört und
  die angerechneten Versuche der Serie werden zurückgenommen.
- **Neuer Hinweis-Zustand:** Dateien, die geparkt sind, meldet
  Crosswalk im Fenster („N Dateien konnten nicht gesichert werden")
  mit Klartext-Grund (z. B. „Keine Leseberechtigung") und Knöpfen
  zum erneuten Versuchen – je Datei und für alle. Auch das
  Leistensymbol zeigt diesen Hinweis (gelb), sichtbar unterschieden
  von „Fehler" (rot) und „Alles gesichert" (grün). Der Zustand
  „Fehler" ist echten Störungen des Netzlaufwerks vorbehalten.
- **Ehrlicher Fortschritt auch hier:** Geparkte Dateien fallen aus
  Zähler und Nenner des Fortschritts – der Balken erreicht 100 %,
  sobald alles andere gelandet ist, und fällt nie zurück. Dateien in
  der Wartezeit zählen weiterhin als ausstehend.

## 0.2.8 – Kopierpfad und Fortschritt

Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-0.2.8.md`; das Protokoll zu
0.2.7 liegt unter `docs/historie/`.

### Behoben

- **Fehlalarm „Zugriff hängt" und träger Rechner bei großen Dateien:**
  Große Dateien (z. B. ein mehrere Gigabyte großes ISO-Abbild über
  WLAN) wurden am Stück kopiert und dabei vollständig im
  Schreibzwischenspeicher des Betriebssystems geparkt. Minutenlang
  meldete die Übertragung keinen Fortschritt – der Wächter schlug
  fälschlich „hängt"-Alarm – und der Rechner wurde spürbar träge,
  weil das System alle Schreibvorgänge drosselte, bis der
  Zwischenspeicher abgebaut war. Crosswalk schreibt jetzt in Blöcken
  und lässt den Zwischenspeicher spätestens alle 32 MB ans Ziel
  leeren; Fortschritt und Rate meldet es nur aus tatsächlich
  angekommenen Daten. Der Rechner bleibt während der Erstsicherung
  normal bedienbar.
- **Beenden und Pausieren wirken sofort**, auch mitten in einer
  großen Datei: Der Abbruch wird zwischen den Blöcken geprüft, die
  angefangene Datei am Ziel wird dabei sauber aufgeräumt.

### Verbessert

- **Ehrlicher Fortschritt nach Datenmenge:** Vor dem Abgleich zählt
  Crosswalk die Auswahl einmal durch – groß und mittig: „Sicherung
  wird vorbereitet … 23.456 Dateien gezählt". Danach steht das
  Gesamtvolumen fest und der Balken folgt den gesicherten Daten:
  „12,4 von 80 GB · 3.210 von 45.000 Dateien · 4,2 MB/s". Der Balken
  läuft nur vorwärts und bleibt am Ende auf dem Endstand stehen.
- **„MB/s" ist jetzt die echte Übertragungsrate** der letzten
  30 Sekunden (gemessen an angekommenen Daten statt an fertigen
  Dateien); „Dateien/Minute" zählt weiterhin fertige Dateien.

## 0.2.7 – Icon-Thema und Kleinigkeiten

Abnahmeprotokoll: `docs/historie/ABNAHMEPROTOKOLL-0.2.7.md`; das Protokoll zu
0.2.6 liegt unter `docs/historie/`.

### Behoben

- **Installation ließ Symbole anderer Programme kaputtgehen**
  (betroffen: 0.2.2 bis 0.2.6): Das Paket legte eine unvollständige
  `index.theme` unter `~/.local/share/icons/hicolor/` ab – danach
  fielen Programmsymbole, die es nur als SVG gibt, auf Ersatzsymbole
  zurück. Die Datei ist nicht mehr im Paket; die Installation richtet
  das eigene Symbol jetzt über das Systemwerkzeug je Größe ein, ohne
  am Thema selbst etwas zu ändern. Installer und Deinstaller
  entfernen die Altlast, wenn sie exakt der früher mitgelieferten
  Datei entspricht (Prüfsumme), samt ihrem Zwischenspeicher. Schon
  betroffene Geräte: einmal ab- und anmelden – oder die
  Sofortmaßnahme unter „Bekannte Probleme" in der Liesmich-Datei.
- **Deinstallation räumt nur noch Eigenes weg:** Sie entfernt die
  eigenen Symbole je Größe und nur leere eigene Ordner. Fremde
  Symbole und eine `index.theme` anderer Herkunft bleiben
  unangetastet; das lose `crosswalk.png` direkt unter
  `~/.local/share/icons/` entfällt.

### Verbessert

- **Rechte Seite beim Wechsel zurückgesetzt:** Wechselst du zwischen
  Suche und Ordneransicht, zeigt die rechte Seite wieder die
  Aufforderung „Wähle links eine Datei …" – statt der zuletzt
  gewählten Datei samt noch aktivem Knopf.
- **Lesbarer Programmname:** Der Hinweis bei Programm-Datenbanken und
  der Wiederherstellungs-Dialog nennen das Programm beim Namen
  („Signal" statt „org.signal.Signal") – gelesen aus der
  .desktop-Datei des Flatpaks; ohne Treffer bleibt der letzte Teil
  der Kennung.
- **Suche reagiert schneller:** Die Tipp-Pause übernimmt das Suchfeld
  selbst – die Suche startet jetzt 300 ms nach dem letzten
  Tastendruck statt erst nach etwa 450 ms.

### Intern

- Bildschirmfotos früherer Abnahmen liegen unter `docs/historie/`;
  in `docs/` steht nur noch der Ordner der aktuellen Version.

## 0.2.6 – Korrektur Wiederherstellung

Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-0.2.6.md`; das Protokoll zu
0.2.5 liegt unter `docs/historie/`.

### Verbessert

- **Suche mit Maß:** Sie läuft erst ab zwei Zeichen und nach einer
  kurzen Tipp-Pause, nicht mehr bei jedem Tastendruck. Sie zeigt
  höchstens 200 Treffer; gibt es mehr, steht darunter „Mehr als 200
  Treffer – bitte genauer suchen.". Treffer im Dateinamen stehen vor
  Treffern, die nur im Ordner passen, beide Gruppen alphabetisch.
- **Datenbank-Warnung auch über die Suche:** Ein Suchtreffer trägt
  dieselben Angaben wie derselbe Eintrag im Ordnerbaum. Deshalb
  erscheint der Hinweis „Programm schließen" jetzt auch dann, wenn du
  eine Datenbank über die Suche findest.
- **Vorauswahl beim Wiederherstellen:** Bei einer Datei mit älteren
  Ständen ist der neueste ältere Stand sofort gewählt – ein Klick
  weniger bis zur Wiederherstellung. Gibt es keinen älteren Stand, ist
  der aktuelle Stand gewählt, bei gelöschten Dateien der neueste
  Eintrag im Papierkorb.
- **Kleinigkeiten:** Ordnerzeilen stehen bündig neben ihrem Symbol;
  die rechte Seite erklärt mit einem Satz, was zu tun ist, solange
  links noch nichts gewählt ist.

## 0.2.5 – Wiederherstellung

Abnahmeprotokoll: `docs/historie/ABNAHMEPROTOKOLL-0.2.5.md`; die
Protokolle zu 0.2.3 und 0.2.4 liegen ebenfalls unter `docs/historie/`.

### Neu

- **Der Reiter „Zeitleiste" heißt jetzt „Wiederherstellung"** – und
  ist komplett neu aufgebaut: Links blätterst du in einem
  aufklappbaren Ordnerbaum durch deine Sicherung, wie im
  Dateimanager. Ganz unten liegt genau ein Ordner „Programmdaten"
  (zugeklappt) mit den versteckten Dateien und den
  Programm-Bausteinen. Gelöschte Dateien stehen abgesetzt an ihrem
  früheren Platz, solange sie im Papierkorb liegen; Ordner, die nur
  noch Gelöschtes enthalten, bleiben sichtbar. Jede Datei trägt eine
  Zustandszeile („gesichert", „gesichert · 3 ältere Stände",
  „gelöscht – im Papierkorb").
- **Rechte Seite:** Zuerst der aktuelle Stand auf dem Netzlaufwerk,
  darunter ältere Stände und Papierkorb (neueste zuerst,
  gekennzeichnet), Datum im Format „18.11.2026 23:38".
- **Suche findet jede Datei** – im Speicher, ohne Nachladen bei jedem
  Tastendruck, als Trefferliste mit dem Ort der Datei.
- **Wiederherstellen ohne Zielort-Frage:** Der Knopf
  „Wiederherstellen" legt den gewählten Stand immer an seinem
  ursprünglichen Ort ab. Ein Hinweisfenster sagt vorher genau, was
  passiert – mit zwei Varianten (Datei ist noch da / Datei fehlt). Da
  der bisherige Stand dabei als älterer Stand aufbewahrt wird, ist
  jede Wiederherstellung umkehrbar.
- **Datenbanken nur als Satz:** `-wal`-/`-journal`-Begleitdateien
  erscheinen nicht als eigene Einträge, sondern werden gemeinsam mit
  der Hauptdatei zurückgeholt (passender Stand je Begleitdatei;
  `-shm` wird nie zurückgeholt – das Programm baut sie selbst neu).
  Ein Hinweis sagt, dass das betreffende Programm dabei geschlossen
  sein muss.
- **Ladeanzeige:** Beim Lesen der Sicherung erscheint mittig eine
  große Anzeige („Sicherung wird gelesen …"), nach etwa drei Sekunden
  ein beruhigender Satz. Ebenso groß und deutlich: „Noch nichts
  gesichert" und „Sicherungsordner nicht erreichbar" (mit Knopf
  „Erneut versuchen"). Keine leeren Listen, kein aufpoppendes Fenster.

### Technik (für Entwicklerinnen und Entwickler)

- Vier neue Engine-Schnittstellen, die die Oberfläche ausschließlich
  nutzt: `wiederherstellung_inhalt(ordner)`,
  `wiederherstellung_programmdaten()`, `wiederherstellung_staende(rel)`
  und `wiederherstellen(rel, stand)` – dazu
  `wiederherstellung_suche(begriff)` für die Suche. Beim Blättern und
  Suchen wird das Netzlaufwerk nie berührt (nur die
  Zustandsdatenbank); `.crosswalk` bleibt unsichtbar.
- `timeline_files()`/`datei_staende()` bleiben erhalten;
  `restore_version` bleibt der einzige Schreibweg (dconf-Sperre
  gilt unverändert).
- Tempo-Messung mit 100.000 Dateien (Wurzel plus Ordner mit 5.000
  Einträgen): langsamster Aufruf 401 ms – Ziel „unter einer Sekunde"
  erreicht. Werte im Abnahmeprotokoll.

## 0.2.4 – Gelöscht wird nur, was nachweislich fehlt

Abnahmeprotokoll: `docs/historie/ABNAHMEPROTOKOLL-0.2.4.md`; das
Protokoll zu 0.2.3 liegt ebenfalls unter `docs/historie/`.

### Kritisch behoben

- **Lesefehler am Netzlaufwerk konnte als „gelöscht" durchgehen.**
  Setzte das Netzlaufwerk während des täglichen Durchlaufs aus
  (SMB-Aussetzer, Rechteproblem), übersprang der Durchlauf den
  betroffenen Ordner still – seine Dateien galten als gelöscht und ihr
  letzter älterer Stand entfiel nach Ablauf der Papierkorb-Frist.
  Jetzt gilt der Grundsatz: Gelöscht wird nur, was nachweislich fehlt;
  „konnte nicht gelesen werden" ist kein Nachweis. Jeder Lesefehler
  macht den Durchlauf unvollständig – Übertragungsliste und
  Zeitleisten-Bestand bleiben dann unverändert, das Ausdünnen entfällt
  in diesem Lauf, und eine Warnung mit Ort und Fehler steht im
  Protokoll. Bevor der jüngste Stand einer als gelöscht geltenden
  Datei entfernt wird, prüft Crosswalk die Datei zusätzlich direkt im
  Sicherungsordner nach; der Pflegelauf läuft trotz eines solchen
  Fehlers normal zu Ende.
- **Veralteter Löschauftrag konnte eine gerade neu gespeicherte Datei
  treffen.** Zwischen der Löscherkennung im Tiefenabgleich und der
  Ausführung des Auftrags lag ein Zeitfenster: Speicherte ein Programm
  die Datei in genau diesem Moment neu (z. B. KeePassXC beim
  automatischen Zwischenspeichern), wanderte die frische Datei in den
  Papierkorb. Jetzt prüft Crosswalk die Quelldatei unmittelbar vor dem
  Verschieben: Ist sie (wieder) da, wird der Löschauftrag verworfen –
  das zählt weder als Löschung noch für die Notbremse, und eine Info
  dazu steht im Protokoll.

## 0.2.3 – Mindestbestand, Kollisions-Stempel, Pflegelauf nach Fehler

Hinweis zur Nummer: 0.2.2 wurde mehrfach unter derselben Nummer
ausgeliefert (Basis, Zwischenstand, Nachtrag 1); 0.2.3 ist der erste
Stand nach der neuen Regel „eine Nummer, eine Lieferung" – jede
Lieferung trägt ab jetzt eine eigene, fortlaufende Nummer.
Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-0.2.3.md`; das Protokoll zu
0.2.2 liegt unter `docs/historie/`.

### Kritisch behoben

- **Der einzige ältere Stand einer Datei konnte entfallen.** Seit
  0.2.2 (Nachtrag 1) entfernte das Ausdünnen Stände gewöhnlicher
  Dateien jenseits von `version_days` (Standard 14) ausnahmslos –
  auch wenn es der einzige ältere Stand war; eine vor Wochen
  versehentlich überschriebene Datei war nicht mehr zurückholbar.
  Neu (Mindestbestand): Der jüngste ältere Stand jeder Datei, die im
  Sicherungsordner liegt, bleibt immer erhalten, egal wie alt. Bei
  gelöschten Dateien gilt das bis zum Ende der Papierkorb-Frist
  (`trash_days`, gemessen am Stempel des Stands) – danach entfällt
  auch dieser Stand. Der Mindestbestand hält keine zusätzlichen
  Stände fest: Gibt es einen jüngeren Stand innerhalb der Frist,
  entfallen ältere wie bisher.
- **Stände mit Kollisions-Suffix liefen nie ab und blieben
  unsichtbar.** Entstehen zwei Stände derselben Datei in derselben
  Sekunde, hängt Crosswalk ein Suffix an (`…v20261115-185017-1`).
  Solche Stände wurden vom Zeitstempel-Lesen nicht erkannt: Sie
  fehlten in der Zeitleiste, wurden nicht ausgedünnt und liefen nie
  ab – auch Papierkorb-Einträge mit Suffix. Eine gemeinsame
  Zerlegefunktion erkennt jetzt beide Stempelformen überall
  (Bestandsaufbau, Zeitleiste, Tages- und Stichtage-Regel,
  Papierkorb-Frist, verwaiste Stände, Wiederherstellung); bei
  gleichem Stempel gilt das höhere Suffix als jüngerer Stand.
- **Pflegelauf-Dauerlauf nach Fehler.** Scheiterte der tägliche
  Pflegelauf, startete ihn die Hauptschleife bei jedem Durchlauf neu
  – jeder Versuch durchläuft das ganze Netzlaufwerk. Jetzt kommt
  frühestens nach einer Stunde ein neuer Versuch; der Fehler steht
  mit Ursache im Protokoll, und die Anzeige bleibt im Normalzustand,
  weil die Echtzeit-Sicherung davon unberührt weiterläuft.

### Neu und geändert

- Dokumentation an den Code angeglichen: README, Konfigurations-
  referenz und der Einstellungen-Text beschreiben Mindestbestand und
  Papierkorb-Frist für Stände gelöschter Dateien jetzt zutreffend.

## 0.2.2 – Basisversion (Beta)

Grundlage ist der ausgelieferte Stand 2.1.3 (siehe
`docs/historie/ABNAHMEPROTOKOLL-2.1.3.md`). Diese Basisversion legt die
Zeitleiste vollständig auf die Zustandsdatenbank, drosselt Programmdaten
als Gruppe und setzt Dokumentation sowie Nummernschema neu auf.
Abnahmeprotokoll: `docs/ABNAHMEPROTOKOLL-0.2.2.md`.

### Kritisch behoben

- **Ältere Stände: Es blieben die ÄLTESTEN liegen statt der
  neuesten.** Behoben: Bis 2.1.3 wurden bei Dateien mit mehr als drei
  Änderungen die neueren älteren Stände gelöscht.
  `list_versions()` liefert die neuesten Stände zuerst,
  `prune_versions()` behandelte die Liste aber wie älteste-zuerst –
  ab der vierten Änderung verschwand jeder neue ältere Stand sofort
  wieder, und es blieben für immer die ersten Fassungen einer Datei.
  Ein Irrtum von heute war damit nicht über die Fassung von gestern
  korrigierbar; die Zeitleiste zeigte dabei scheinbar korrekt
  „Älterer Stand" an. Stände, die der Fehler bereits gelöscht hat,
  sind verloren. Die Abnahmetests ziehen das Verhalten jetzt am
  Inhalt der überlebenden Stände fest.

### Neu und geändert

- **Zeitgestaffelte Aufbewahrung für gewöhnliche Dateien** (Nachtrag 1,
  9a/9b/9c): Die frühere Anzahl-Regel (`keep_versions`, Standard 3)
  entfällt – drei Stände reichen bei automatisch speichernden
  Programmen kaum eine halbe Stunde zurück. Neu gilt `version_days`
  (Standard 14, Einstellungen: „Ältere Stände aufbewahren"): Alle
  Stände der letzten 24 Stunden bleiben; für jeden älteren
  Kalendertag innerhalb der Frist bleibt genau der jüngste Stand des
  Tages; was älter ist, entfällt. Ein vorhandener `keep_versions`-Wert
  in bestehenden Konfigurationen wird ignoriert und beim Speichern
  entfernt. Ausgedünnt wird nur noch im täglichen Pflegelauf – beim
  Übertragen wird nichts mehr gelöscht (das Löschen beim Übertragen
  war die Fehlerstelle). Ausgedünnte Stände werden im selben Lauf aus
  der Zeitleisten-Datenbank ausgetragen. Baustein-Stände bleiben bei
  der Stichtage-Regel, verwaiste Stände gelöschter Dateien bei der
  Papierkorb-Frist.

- **Zeitleiste liest nur noch die Zustandsdatenbank** (Befund 3a–3e):
  Baustein-Stände, Datei-Stände und Dateiliste kommen aus
  `backup_files`/`staende` statt aus Durchsuchungen des
  Sicherungsordners. Neue öffentliche Engine-Abfrage
  `timeline_files()`. Erster Zugriff baut den Bestand einmal aus dem
  Sicherungsordner auf (Neugerät, Übernahme); Neuinstallationen mit
  leerem Sicherungsordner markieren den Bestand sofort.
- **Täglicher Pflegelauf** (`run_maintenance()`): gleicht den
  Datenbestand in beiden Richtungen mit dem Sicherungsordner ab –
  was dort neu ist, wird eingetragen, was dort verschwunden ist, wird
  ausgetragen. Läuft im Hintergrund, einmal pro 24 Stunden
  (gespeicherter Zeitpunkt, kein Start-Stau nach einem Neustart) und
  weiterhin jederzeit manuell anstoßbar.
- **Wiederherstellung prüft vorher** (3b): Vor dem Zurückspielen eines
  Programmstands wird jede benötigte Datei am Netzlaufwerk geprüft;
  fehlt etwas, wird klar gemeldet, welche Dateien fehlen – nichts wird
  halb zurückgespielt.
- **Zeitleisten-Suche filtert im Speicher** (3d): Hintergrund-Laden mit
  „Stände werden geladen …", Hinweis „Keine Treffer für „…"" statt
  leerer Liste, während des Ladens getippter Suchtext wird danach
  angewendet. Ab 300 Treffern steht dauerhaft die Zeile „Weitere
  Dateien – bitte Suche nutzen" am Ende. Neu geladen wird nur über den
  Aktualisieren-Knopf, beim Öffnen des Reiters und nach einer
  Wiederherstellung. Kein Reiter greift im GUI-Faden auf das
  Netzlaufwerk zu.
- **Ausschlüsse für Programmdaten-K journaledateien** (7a/7b):
  LevelDB-Journale (`000123.log`, `LOG`, `LOG.old`, `LOCK`),
  Flatpak-`logs/`-Ordner und `*.log` sowie SQLite-Beiwartedateien
  (`-wal`, `-shm`, `-journal`) werden in keinem Baustein mehr
  gesichert – an keiner Stelle, in keiner Tiefe. `*.ldb`,
  `MANIFEST-*`, `CURRENT` und `*.sqlite` bleiben dabei. Eigene
  Ausschlüsse gelten jetzt auch innerhalb von Bausteinen; die
  eingebaute Standardliste bleibt dort bewusst außen vor.
- **Programmdaten werden gedrosselt** (7c): Neuer Konfigurationswert
  `preset_min_interval_seconds` (Standard 900 = 15 Minuten, unter
  Einstellungen → Erweitert: „Programmdaten höchstens alle … Minuten
  sichern"). Zusammengehörende Dateien (Gruppen) werden gemeinsam
  gedrosselt und gemeinsam übertragen – kein geteilter Gruppenstand.
  Der letzte Stand eines Intervalls geht nie verloren (nachlaufende
  Übertragung). „Gerade eben" zeigt gedrosselte Dateien nicht als
  Einzelereignisse, sondern höchstens eine Zeile „Programmdaten:
  nächste Sicherung um 23:05". Der Beschreibungstext jedes Bausteins
  sagt jetzt zutreffend, was nicht gesichert wird (7d).
- **Nummernschema und Dokumentation neu aufgesetzt** (B8): Version
  0.2.2 an allen Stellen (Fenstertitel, Info-Dialog, Fußzeilen,
  Protokoll-Startzeile, `--version`, Installationshinweis); keine
  Versionsnummern-Vergleiche im Code. Bisheriges Änderungsprotokoll
  und alte Abnahmeunterlagen liegen unter `docs/historie/`. README
  neu geschrieben; neu: `docs/KONFIGURATION.md` (jeder
  Konfigurationsschlüssel beschrieben) und `docs/ARCHITEKTUR.md`.
