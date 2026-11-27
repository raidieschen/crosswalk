# Abnahmeprotokoll 0.2.2 – Basisversion (Beta)

Datum: 2026-11-20 · Grundlage: ausgelieferter Stand 2.1.3
(Protokoll: `docs/historie/ABNAHMEPROTOKOLL-2.1.3.md`) ·
Arbeitsauftrag: `Crosswalk-Arbeitsauftrag-0.2.2.md`

Je Abschnitt ist angegeben, **was in 2.1.3 bereits umgesetzt war** und
**was 0.2.2 neu getan hat**. Abweichungen sind am Ende begründet.
Kein Refactoring außerhalb der genannten Stellen (bleibt 0.3.0).

**Teststand gesamt: 234 Tests grün** – eigene Suite 192, Oberfläche 17,
Abnahme 25 (Basis 5, Echtzeit 11, Wiederherstellung 7, Stände 2).
Abnahme-Integrität: `sha256sum -c acceptance/SHA256SUMS` → alle vier
Dateien OK, unverändert übernommen. Keine Testdatei in `acceptance/`
wurde angefasst; `acceptance/README.md` wurde bewusst **nicht**
angelegt.

---

## Abschnitt 0 – Eine Beobachtungs-Instanz, Teilausfall, ehrliche Anzeige (KRITISCH)

**Bereits in 2.1.3 umgesetzt** (Befund 0a–0d): eigene Linux-
Überwachungsschicht `crosswalk/watch_linux.py` mit genau einer
inotify-Instanz für alle Beobachtungspunkte; Teilausfall statt
Totalausfall (nicht beobachtete Ordner werden gezählt und alle
5 Minuten lokal geprüft); ehrliche Anzeige („Alles gesichert –
Überwachung eingeschränkt" statt „Alles aktuell"); Limit-Prüfung
mit Anhebung per Passwort im Assistenten und im Status-Reiter.

**0.2.2:** nichts zu ändern; durch die Abnahmetests Echtzeit mit
abgedeckt. **Ergebnis: erfüllt (unverändert aus 2.1.3).**

## Abschnitt 1 – Warteschlange hat Vorrang, lokaler Abgleich (KRITISCH)

**Bereits in 2.1.3 umgesetzt:** Wartende Übertragungen gehen vor und
während jedes Abgleichs sofort raus (1a); der regelmäßige Abgleich
vergleicht lokal gegen die Übertragungsliste (Größe + Änderungszeit
der Quelle vom Übertragungszeitpunkt), tiefe Prüfung nur beim
Erstlauf, bei der Übernahme und im täglichen Ruhefenster (1b).

**0.2.2 neu (Wechselwirkung mit Abschnitt 3b):** Der tägliche
Pflegelauf darf die Vorrangregel nicht aushebeln. Abgesichert durch:
Pflegelauf **nie beim ersten Start** (Merker wird gesetzt statt zu
laufen), während des Bestands-Neuaufbaus werden alle 2 Sekunden
wartende Übertragungen zwischendurch abgearbeitet, und der
Abbruch-Check greift nur im Arbeitsfaden. Abgedeckt durch den
Abnahmetest „Neue Datei kommt auch während des Abgleichs schnell an"
(grün, auch mit fälliger Wartung nach Neustart).

**Ergebnis: erfüllt.**

## Abschnitt 2 – Ehrlicher Zustand, `last_sync` persistent (HOCH)

**Bereits in 2.1.3 umgesetzt:** Zustand „Prüfe Dateien" während
laufender Arbeit (nie „Gestoppt", solange gearbeitet wird),
`last_sync` in der Zustandsdatenbank übersteht den Neustart.

**0.2.2:** nichts zu ändern. **Ergebnis: erfüllt (unverändert).**

## Abschnitt 3 – Zeitleiste nur aus der Zustandsdatenbank (HOCH)

**In 2.1.3:** Die Zeitleiste durchsuchte den Sicherungsordner noch
direkt (Speicher-Index, Hintergrund-Laden).

**0.2.2 neu:**

- **3a** – Neue Tabellen `backup_files` (aktueller Bestand) und
  `staende` (ältere Stände + Papierkorb) in der Zustandsdatenbank,
  im selben Moment mitgeführt, in dem übertragen / versioniert /
  gelöscht / ausgedünnt wird. `preset_versions()`,
  `preset_backup_files()` und `preset_backup_state()` lesen nur noch
  daraus; neue öffentliche Engine-Abfrage `timeline_files()` für die
  Dateiliste; die Stände einer einzelnen Datei kommen über
  `datei_staende()` aus der Datenbank (auch in der Oberfläche).
- **3b** – `run_maintenance()` ist der dokumentierte **tägliche
  Pflegelauf**: gespeicherter Zeitpunkt (`last_maintenance`), 24
  Stunden, läuft im Hintergrund und darf dauern. Er gleicht in
  **beide Richtungen** ab: Was im Sicherungsordner verschwunden ist,
  wird ausgetragen; was neu ist, wird eingetragen (alt/jetzt-Diff
  gegen den gemerkten Bestand, damit parallel laufende Übertragungen
  nichts verlieren). Der **erste Zugriff** auf die Zeitleiste baut
  den Bestand einmal aus dem Sicherungsordner auf (Neugerät,
  Übernahme); Neuinstallationen mit leerem Sicherungsordner markieren
  den Bestand sofort. Die **Wiederherstellung prüft vorher jede
  Datei** des Stands am Netzlaufwerk und meldet fehlende Dateien
  klar beim Namen – nichts wird halb zurückgespielt.
- **3c** – Kein Reiter greift im GUI-Faden auf das Netzlaufwerk zu:
  Audit aller fünf Reiter; Größen in der Auswahl und die
  Aufräum-Zählung luden bereits asynchron (2.1.3), die Zeitleiste
  wurde 0.2.2 vollständig auf Hintergrund-Laden umgestellt.
- **3d** – Die Suche filtert die geladene Liste **im Speicher**;
  Hinweis „Keine Treffer für „…"" statt leerer Liste; während des
  Ladens getippter Suchtext wird nach dem Laden angewendet. Neu
  geladen wird nur über den Aktualisieren-Knopf, beim Öffnen des
  Reiters und nach einer Wiederherstellung.
- **3e** – Bei mehr als 300 Dateien steht am Listenende dauerhaft
  „Weitere Dateien – bitte Suche nutzen".

**Ergebnis: erfüllt.** Abgedeckt durch eigene Suite
`tests/test_zeitleiste_0_2_2.py` (8 Tests: Lebenszyklus Stände,
Ausdünnung trägt aus, Trennung Baustein/gewöhnlich, Plan aus der
Datenbank, Neuinstallation ohne Durchsuchen, Erstaufbau nach Update,
Pflegelauf beidseitig, Vorabprüfung mit Fehlermeldung) und die
Abnahmetests Echtzeit/Wiederherstellung.

## Abschnitt 4 – `sync_now()` meldet, ob ein Abgleich begann (MITTEL)

**Bereits in 2.1.3 umgesetzt.** **Ergebnis: erfüllt (unverändert).**

## Abschnitt 5 – Absturzschreiber (MITTEL)

**Bereits in 2.1.3 umgesetzt:** Laufzeit-Merker + `faulthandler`
schreiben nach `absturz.log`. **Ergebnis: erfüllt (unverändert).**

## Abschnitt 6 – Flatpak-Zwischenspeicher (NIEDRIG)

**Bereits in 2.1.3 umgesetzt** (Cache-Ausschlüsse des Bausteins
`flatpak_config`). **Ergebnis: erfüllt (unverändert).**

## Abschnitt 7 – Baustein-Ausschlüsse und Drosselung (MITTEL)

**In 2.1.3:** Bausteine sicherten alles Eingeschlossene sofort;
Journale/Sperrdateien liefen mit.

**0.2.2 neu:**

- **7a** – Fest eingebaute Ausschlüsse in **allen** Bausteinen an
  jeder Stelle und Tiefe: LevelDB-Journale (`[0-9]*.log`, `LOG`,
  `LOG.old`, `LOCK`), bei Flatpak-Konfigurationen zusätzlich Ordner
  `logs/` und `*.log`, überall die SQLite-Beiwartedateien (`-wal`,
  `-shm`, `-journal`). `*.ldb`, `MANIFEST-*`, `CURRENT` und
  `*.sqlite` bleiben gesichert.
- **7b** – Selbst ergänzte Ausschluss-Muster gelten jetzt auch
  **innerhalb** von Bausteinen; die eingebaute Standardliste bleibt
  dort bewusst außen vor (ein Standardmuster darf einem Baustein
  nichts wegnehmen – Abnahmetest „Standardliste nimmt dem Baustein
  die Thunderbird-Filter nicht weg" grün).
- **7c** – Neuer Konfigurationswert `preset_min_interval_seconds`
  (Standard 900 = 15 Minuten; Einstellungen → Erweitert:
  „Programmdaten höchstens alle … Minuten sichern", 0–720 Minuten).
  **Gruppen werden gemeinsam gedrosselt und gemeinsam übertragen** –
  Gruppenpartner werden unabhängig von eigener Queue-Lage mit dem
  gemeinsamen Stempel mitgezogen, ein geteilter Gruppenstand ist
  ausgeschlossen. Der letzte Stand eines Abstands geht nie verloren
  (nachlaufende Übertragung). „Gerade eben" zeigt gedrosselte
  Dateien **nicht als Einzelereignisse**, sondern höchstens eine
  Zeile „Programmdaten: nächste Sicherung um …" (unterdrückt werden
  „gesichert", „älterer Stand angelegt", „in den Papierkorb" für
  gedrosselte Baustein-Dateien).
- **7d** – Beschreibungstexte geprüft und zutreffend: z. B. Browser
  „Verlauf und Zwischenspeicher werden nicht gesichert.",
  Flatpak-Konfigurationen „Ohne Zwischenspeicher." – nach 7a stimmen
  diese Texte, keine Änderung nötig (siehe Abweichungen).

**Ergebnis: erfüllt.** Abgedeckt durch eigene Suite
`tests/test_bausteine_0_2_2.py` (10 Tests: Muster in allen Bausteinen,
Journale bleiben liegen / `MANIFEST-*` kommt an, Flatpak-`logs/`,
eigene Ausschlüsse im Baustein, Standardliste nicht im Baustein,
erste Übertragung sofort, zweite gedrosselt mit Nachlauf und
Anzeige, gewöhnliche Dateien ungedrosselt, Gruppe gemeinsam mit
gemeinsamem Stempel, Abstand 0 schaltet ab) sowie den Abnahmetest
„Baustein-Dateien werden gedrosselt, aber nie verloren" (grün).

## Abschnitt 8 – Basisversion, Nummernschema, Dokumentation

- **Version 0.2.2 an allen Stellen:** zentral in
  `crosswalk/__init__.py`; Fenstertitel, Über-Dialog, Fußzeile in den
  Einstellungen, Protokoll-Startzeile, `--version` und `install.sh`
  lesen daraus. **Keine Versionsnummern-Vergleiche im Code** (geprüft:
  kein Treffer).
- **CHANGELOG.md** beginnt mit `## 0.2.2 – Basisversion (Beta)`;
  das bisherige Protokoll liegt als `docs/historie/CHANGELOG-vor-0.2.2.md`.
- **Historie aufbewahrt:** sämtliche bisherigen Abnahmeprotokolle,
  Prüfskripte, Testausgaben und Bildschirmfotos liegen unter
  `docs/historie/`.
- **README.md neu geschrieben:** laienverständlich, Du-Form,
  herstellerneutral (Netzlaufwerk/Sicherungsordner statt
  Produktbindung), nennt 0.2.2; Oberflächen-Texte zur README
  abgeglichen (Reiter „Auswahl", Zeitleisten-Suche, Endzeile,
  „Programmdaten: nächste Sicherung um …", Einstellungs-Titel
  wörtlich).
- **docs/KONFIGURATION.md neu:** jeder Schlüssel aus
  `config.DEFAULTS` ist beschrieben (Abnahmetest prüft Vollständigkeit
  automatisch – grün).
- **docs/ARCHITEKTUR.md neu:** Leitplanken, Komponenten,
  Zustandsdatenbank, Arbeitsreihenfolge, Drosselung, sicheres
  Schreiben, Wiederherstellung, Oberflächen-Grundsätze, Datenablage.
- **acceptance/README.md wurde nicht angelegt.**
- **Keine Cache-Ordner im Paket** (`__pycache__`, `.pytest_cache`
  werden beim Packen ausgeschlossen und nach dem Packen verifiziert).

**Ergebnis: erfüllt** (Abnahmetests Basis 5/5 grün).

## Abschnitt 9 – Ältere Stände normaler Dateien (Nachtrag 1, KRITISCH)

**War der Fehler in 2.1.3 vorhanden? Ja.** Der betreffende Code –
`prune_versions()` mit `versions[:-keep]` auf der Liste, die
`list_versions()` neueste-zuerst liefert – war in 2.1.3 **unverändert
identisch** zu 2.1.2 (stellenweiser Vergleich des Auslieferungsstands).
Der Fehler bestand also auch in 2.1.3, dem Grundlagencode dieser
Basisversion: Ab der vierten Änderung einer Datei wurde jeder neue
ältere Stand sofort wieder gelöscht; es blieben für immer die ersten
drei Fassungen. In 0.2.2 wurde er zunächst durch Umkehr der
Schnittrichtung behoben; mit Nachtrag 1 entfällt die Anzahl-Regel
vollständig. Stände, die der Fehler bereits gelöscht hat, sind
verloren (9e).

**9a – Zeitgestaffelte Aufbewahrung.** Neue Methode
`_thin_normale_staende` (engine.py): Alle Stände der letzten
24 Stunden bleiben; für jeden älteren Kalendertag innerhalb der
Aufbewahrung bleibt genau der **jüngste** Stand des Tages; ältere
entfallen. Neuer Konfigurationswert `version_days` (Standard **14**)
in `config.py` (aus `DEFAULTS`; `validate()` verlangt eine Zahl ≥ 0;
`0` schaltet das Ausdünnen ab); in den Einstellungen „Ältere Stände
aufbewahren (Tage)", 0–365. **`keep_versions` entfällt:** aus
`DEFAULTS` entfernt; ein vorhandener Wert bestehender Konfigurationen
wird ignoriert und beim nächsten Speichern aus der Datei entfernt
(`save()`). **Bausteine ausgenommen** – Stichtage-Regel aus 2.1.2;
die Abgrenzung ist exakt dieselbe wie in `_thin_preset_versions`
(Baustein-Wurzel in Quelle ODER Sicherungsordner erkannt; einmalig
bestimmt, danach reiner Stringvergleich – kein Netzlaufwerk-Zugriff
je Datei). Verwaiste Stände gelöschter Dateien bleiben unverändert
bei der Papierkorb-Frist (`trash_days`, `purge_orphan_versions`).

**9b – Ausdünnen nur im Pflegelauf.** Der Ausdünn-Aufruf beim
Übertragen (in `_process`, nach dem atomaren Ersetzen) ist entfernt;
`prune_versions` selbst ist aus `versioning.py` entfernt (kein
Aufrufer mehr). Ausgedünnt wird ausschließlich in
`run_maintenance()` – dort **nach** dem Zeitleisten-Abgleich
(`_timeline_index_neu_aufbauen`), damit die Datenbank die verlässliche
Grundlage ist, und vor der Baustein-Stichtage-Regel.
*Vorgaben-Hinweis: Nachtrag 1 nennt in 9b einmal „(stündlich)";
Abschnitt 3b des Hauptauftrags definiert den Pflegelauf als
**täglich**, und „alle übrigen Vorgaben gelten unverändert" – der
tägliche Rhythmus bleibt daher bestehen (Abweichung Nr. 6).*

**9c – Austrag im selben Schritt.** `_thin_normale_staende` trägt
entfernte Dateien unmittelbar per `_staende_austragen` aus der
`staende`-Tabelle aus – die Zeitleiste bietet nie einen Stand an,
den es nicht mehr gibt.

**9d – Dokumentation.** Neues README-Kapitel „Ältere Stände und
gelöschte Dateien" und `docs/KONFIGURATION.md` beschreiben die Regel
in einem Satz mit dem geforderten Beispiel („Heute geändert: jede
Fassung bleibt. Vorgestern: die letzte Fassung des Tages. Älter als
14 Tage: entfällt."). Zusätzlich angepasst: README-Feature-Tabelle
und Einstellungs-Überblick, `docs/ARCHITEKTUR.md`
(Pflegelauf-Reihenfolge, Ausdünnung nur dort), CHANGELOG (9e).

**9e – CHANGELOG-Hinweis** steht unter „Kritisch behoben": „Behoben:
Bis 2.1.3 wurden bei Dateien mit mehr als drei Änderungen die neueren
älteren Stände gelöscht." – Der Halbsatz „Bis 2.1.3" ist zutreffend
(der Fehler war in 2.1.3 vorhanden, s. o.).

**Abnahme (beide neuen Tests grün):**
- `test_neuere_staende_werden_nicht_geloescht`: fünf Änderungen bei
  laufender Engine – alle vier älteren Stände (Fassung 0–4) bleiben
  vorhanden, insbesondere der jüngste.
- `test_aeltere_staende_werden_zeitgestaffelt_ausgeduennt`: 5 Stände
  der letzten 24 h, 3 vor 2 Tagen, 2 vor 5 Tagen, 1 vor 20 Tagen –
  nach `run_maintenance()` bleiben die 5 + der jüngste von Tag 2 +
  der jüngste von Tag 5; der Stand von Tag 20 entfällt.

**Eigene Suite ergänzt/umgestellt:**
- `test_ausduennen_zeitstaffelung` (neu, test_engine.py): 24-h-Regel,
  jüngster Stand je Kalendertag, Fristende, Baustein-Ausnahme,
  unleserliche Stempel bleiben unangetastet, Austrag aus der
  Datenbank (9c) – direkt gegen `_thin_normale_staende` mit
  injiziertem Zeitpunkt.
- `test_versionierung_behaelt_neuere_staende` (aus
  `test_versioning_keeps_max_n`): alle fünf älteren Stände überleben
  die Übertragungen **und** den Pflegelauf; geprüft wird der Inhalt,
  nicht nur die Anzahl. Jede Übertragung wird einzeln abgewartet
  (Ereignisbündelung unter Last darf das Ergebnis nicht verfälschen).
- `test_ausduennen_traegt_die_staende_aus` (Zeitleisten-Suite):
  umgestellt auf die Pflegelauf-Logik – beim Übertragen bleiben alle
  Stände liegen; ein künstlich gealterter Stand (jenseits der Frist)
  verschwindet im Pflegelauf aus Ordner und Datenbank.
- `test_normale_dateien_bleiben_unberuehrt` (Stichtage-Suite):
  Docstring an 9a angepasst (Tages- statt Anzahl-Regel).
- Alle Test-Fixtures: `keep_versions` → `version_days`.

**Ergebnis: erfüllt.**

---

## Abweichungen und ihre Begründung

1. **Pflegelauf (3b) läuft nicht beim allerersten Programmstart.**
   Der Auftrag verlangt einen täglichen Pflegelauf. Ein Lauf direkt
   beim Start würde bei großem Bestand den Arbeitsfaden blockieren
   und die kritische Vorrangregel aus Abschnitt 1a verletzen (nach
   Neustart wartende Übertragungen gingen nicht mehr sofort raus).
   Daher: Beim ersten Start wird nur der Zeitpunkt gesetzt; der Lauf
   erfolgt nach 24 Stunden oder jederzeit manuell. Der tägliche
   Rhythmus bleibt gewahrt, die Abnahmetests (u. a. „Neue Datei kommt
   auch während des Abgleichs schnell an", Zeitleiste ohne
   Netzlaufwerk nach Neustart) bleiben grün.
2. **Beim Bestands-Neuaufbau wird die Übertragungsliste nicht als
   Ergänzung vereinigt.** Eine solche Vereinigung würde den
   beidseitigen Abgleich aushebeln (von außen entfernte Dateien
   blieben ewig eingetragen). Stattdessen sichert der
   alt/jetzt-Vergleich laufende Übertragungen ab. Das ist die
   technisch sauberere Erfüllung derselben Anforderung (3b).
3. **7d ohne Textänderung.** Die geforderte Ehrlichkeit der
   Beschreibungen war nach Umsetzung von 7a bereits gegeben; die
   Texte wurden geprüft und für zutreffend befunden.
4. **Eigener Oberflächen-Test angepasst, nicht die Abnahme.** Ein
   eigener Smoke-Test pflanzte Dateien direkt in den
   Sicherungsordner und erwartete sie sofort im
   Wiederherstellungs-Assistenten. Unter der neuen Datenbank-
   Architektur (3a) ist dafür der Pflegelauf (3b) der vorgesehene
   Weg; der Test ruft ihn jetzt auf. In `acceptance/` wurde nichts
   verändert (sha256-Nachweis oben).
5. **Konfigurationsschlüssel `start_minimized`** steht in
   `DEFAULTS`, wird aber derzeit nicht ausgewertet (Autostart startet
   grundsätzlich minimiert). In `docs/KONFIGURATION.md` ehrlich als
   reserviert dokumentiert statt still entfernt.
6. **Nachtrag 1, 9b: „(stündlich)" nicht übernommen.** Der Nachtrag
   nennt für das Ausdünnen einmal den „Pflegelauf
   (`run_maintenance()`, stündlich)"; Abschnitt 3b des Hauptauftrags
   definiert denselben Pflegelauf als **täglich**, und der Nachtrag
   selbst stellt klar: „Alle übrigen Vorgaben des Auftrags gelten
   unverändert." Der tägliche Rhythmus bleibt daher bestehen – die
   Forderung von 9b („nichts mehr beim Übertragen löschen") ist
   davon unberührt und vollständig umgesetzt. Soll das Ausdünnen
   tatsächlich stündlich laufen, wäre das ein Eingriff in den
   Pflege-Rhythmus aus 3b und damit eine neue Entscheidung.

## Lieferumfang

- Quellcode 0.2.2 inkl. aller Dokumente aus Abschnitt 8
  (CHANGELOG.md, README.md, docs/KONFIGURATION.md,
  docs/ARCHITEKTUR.md, docs/historie/, dieses Protokoll inkl.
  Abschnitt 9 mit der Angabe, dass der Fehler in 2.1.3 vorhanden
  war).
- `acceptance/` unverändert übernommen (alle vier Dateien,
  sha256-Nachweis oben).
- Testausgabe: `pytest -v tests/ acceptance/` – 217 grün
  (eigene 192 + Abnahme 25), dazu Oberfläche 17 grün
  (GTK4/libadwaita, unter xvfb).
- Keine Cache-Ordner (`__pycache__`, `.pytest_cache`) im Paket.
