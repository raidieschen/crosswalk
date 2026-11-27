# Abnahmeprotokoll 0.3.5 – Tempo im Wiederherstellungs-Baum (F4)

Auftrag: `Crosswalk-Auftrag-0.3.5.md` (Stand 25.11.2026) · Basis:
**0.3.4** · Prüfer: Claude · Entwickler: Kimi
Abnahmepaket `acceptance-0.3.5.zip`, Archiv-SHA-256
`2572b376fcab6d3f464a8ead57997eb27176543479c1c0a04b8c20d4d3f33a72`
(gegen die hochgeladene Datei geprüft). `acceptance/` vollständig
durch den Inhalt des Pakets ersetzt; `sha256sum -c SHA256SUMS` im
Ordner: alle Dateien OK, keine Abweichung. Keine Datei unter
`acceptance/` verändert.

## 1. Basislauf gegen 0.3.4

Gemessen gegen die echte 0.3.4 (frisch entpacktes Archiv
`Crosswalk-Quellcode-0.3.4.zip` in `/tmp`, Abnahmepaket 0.3.5
eingesetzt), Befund: `9 failed, 280 passed in 411.15s`.

Verteilung der 9 roten Tests – exakt die Soll-Menge:

- `test_abnahme_basis.py`: 6 rot (Versionsnummer, Kommandozeile,
  CHANGELOG fortlaufend, Protokoll zur Version, CHANGELOG beginnt mit
  Basisversion, Anwender-Dokumentation) – erwarten die 0.3.5-Dokumente.
- `test_abnahme_tempo.py`: 3 rot
  (`test_bestand_version_steigt_bei_jeder_bestandsaenderung`,
  `test_aufklappen_aus_dem_zwischenstand_ist_schnell`,
  `test_suche_aus_dem_zwischenstand_ist_schneller`).

Die vier Richtigkeits-Tests des Tempo-Moduls sind gegen 0.3.4 grün
(sie schreiben nur das bisherige Verhalten fest).

## 2. Umsetzung

Zwei Stellen, wie im Auftrag §3 vorgegeben; sonst nichts.

### 2.1 `StateDB.bestand_version()` (`crosswalk/state.py`)

Neuer Speicherzähler `self._bestand_version` (Start 0), Lesemethode
`bestand_version()` unter `self._lock`, interne Erhöhung
`_bestand_geaendert()` am Ende jeder Schreibtransaktion auf
`backup_files`/`staende`. Der Auftrag nennt acht Schreibwege;
daneben führen `mark_transferred`, `mark_transferred_many` und
`unmark_transferred` den Bestand im selben Moment mit (jede echte
Übertragung und jeder Papierkorb-Austrag schreibt `backup_files`).
Der Auftrag verlangt „steigt bei **jeder** Änderung an
`backup_files` oder `staende`" – darum steigt der Zähler auch auf
diesen drei Wegen; ohne sie bliebe der Zwischenstand nach echten
Sicherungen stehen und der Praxisnachweis §7.3 (geänderte Datei nach
kurzer Wartezeit sichtbar) wäre nicht zu erfüllen. Elf Schreibwege
insgesamt, reine Lesezugriffe ändern den Zähler nicht. Leere
Sammelaufrufe (`set_many([])`, `austragen_many([])`) kehren wie
bisher ohne Änderung zurück und erhöhen folglich nichts.

### 2.2 Zwischenstand in der Engine (`crosswalk/engine.py`)

Neu: `_wh_bestand()` liefert `(uni_roh, uni, matcher, vorhanden)` –
Rohbestand, Bestand ohne Baustein-Dateien, Matcher der aktiven
Bausteine, Bausteine mit Bestand. Aufbau und Prüfung stehen unter
einem Lock (`self._wh_schloss`): Liegt ein Zwischenstand mit
aktueller `bestand_version()` und aktueller Baustein-Auswahl
(`presets_enabled`) vor, wird er unverändert zurückgegeben; sonst
wird neu aufgebaut. `_ensure_timeline_index()` bleibt unverändert
und steht wie bisher vor jedem Einlesen des Rohbestands (es steckt
weiterhin in `_wiederherstellung_universum()`).

Die Zugehörigkeit einer Datei zu den Bausteinen hängt nur von Pfad
und Auswahl ab; sie wird je Auswahl gemerkt
(`self._wh_zugehoerigkeit`: Auswahl-Tupel → Pfad → Frozenset der
Baustein-Kennungen). Ein Neuaufbau nach einer Bestandsänderung prüft
daher nur die neu hinzugekommenen Pfade erneut gegen die Wurzeln –
der teure Musterabgleich entfällt für alle bekannten Pfade. Wächst
die Merkliste durch Entfernungen um mehr als 1.000 Einträge über den
Bestand hinaus, wird sie beim nächsten Aufbau auf die vorhandenen
Pfade gestutzt.

Fadensicherheit: Der Zwischenstand wird unter der **vor** dem
Einlesen gelesenen Versionsnummer abgelegt. Ändert sich der Bestand
während des Aufbaus, passt die abgelegte Nummer nicht mehr zur dann
aktuellen – der nächste Aufruf baut erneut auf und liefert den
frischen Stand. Ein veralteter Zwischenstand kann so nie dauerhaft
stehen bleiben. Sperrreihenfolge ist einseitig (`_wh_schloss` →
StateDB-Lock); die StateDB ruft nie in die Engine zurück, damit ist
ein Verklemmen ausgeschlossen.

Alle drei Aufrufe (`wiederherstellung_inhalt`,
`wiederherstellung_programmdaten`, `wiederherstellung_suche`) gehen
über `_wh_bestand()`. `_programmdaten_eintraege` erhält die
vorbereiteten Größen als Parameter (neue Signatur
`(uni, matcher, vorhanden)`); die Wurzel-Prüfung ruft die Funktion
weiterhin, weil sie neben den Bausteinen auch die versteckten
Einträge der obersten Ebene trägt. Die bisherigen Helfer
(`_ohne_bausteine`, `_bausteine_mit_bestand`, `_rel_in_bausteinen`)
bleiben unverändert im Bestand; die Engine ruft sie nicht mehr –
Aufbau und Filterung laufen im neuen Aufbau in einem einzigen
Durchlauf.

Ergebnisse bleiben exakt wie bisher: `uni` entsteht in derselben
Reihenfolge und mit denselben Einträgen wie das bisherige
`_ohne_bausteine(...)`, `vorhanden` ist dieselbe Menge wie das
bisherige `_bausteine_mit_bestand(...)`; danach arbeiten dieselben
Erzeuger (`_wh.kinder`, `datei_eintrag`, Sortierungen) wie zuvor.
Der Abnahmetest `test_ergebnis_gleich_wie_ohne_zwischenstand`
vergleicht warm gegen frisch Eintrag für Eintrag – grün.

## 3. Nachweise

### 3.1 Messung Engine (Auftrag §5.1)

Messinstrument `docs/abnahme-0.3.5/engine_messung.py` – gleicher
Bestandsaufbau, gleiche Ordner- und Begriffsliste wie der
Abnahmetest, damit die Zahlen zur Prüfer-Referenz passen. Rohdaten:
`engine-vorher-0.3.4-9k.txt`, `engine-vorher-0.3.4-100k.txt`,
`engine-nachher-0.3.5-9k.txt`, `engine-nachher-0.3.5-100k.txt`.

| Messung | 0.3.4 (vorher) | 0.3.5 (nachher) |
|---|---|---|
| 9.000 Dateien, erster Aufruf (Wurzel) | 0,179 s | 0,145 s |
| 9.000, Median der folgenden Aufrufe (27×) | 29,1 ms | 0,4 ms |
| 9.000, Suche, Median (5 Begriffe) | 37,7 ms | 1,4 ms |
| 100.000 Dateien, erster Aufruf (Wurzel) | 3,656 s | 1,710 s |
| 100.000, Median der folgenden Aufrufe (27×) | 1.501,3 ms | 4,5 ms |
| 100.000, Suche, Median (5 Begriffe) | 2.155,9 ms | 19,6 ms |

Der erste Aufruf bleibt in derselben Größenordnung wie bisher
(er liest den Bestand weiterhin vollständig ein – Praxisnachweis
§7.1), liegt aber unter dem alten Wert, weil Aufbau und Zuordnung
jetzt in einem Durchlauf geschehen. Die Folgeaufrufe fallen auf
Tausendstelsekunden. Prüfer-Referenz (≈ 2,0 s → ≈ 3 ms bei 100.000)
wird erreicht (1,5 s → 4,5 ms auf dieser Maschine).

### 3.2 Messung Oberfläche (Auftrag §5.2)

Messinstrument `docs/abnahme-0.3.5/gui_messung.py` – echtes Fenster
(unter xvfb), echte Engine, 9.000 Dateien wie bei Stefan, alle
Bausteine aktiv; Zeit vom Klick auf den Pfeil bis die Kinder in der
Liste stehen. Runde 1 = erstes Aufklappen (mit Lesen des Bestands),
Runde 2/3 = erneutes Aufklappen nach Zuklappen (reiner Zeilenaufbau
aus dem Modell). Rohdaten: `gui-vorher-0.3.4.txt`,
`gui-nachher-0.3.5.txt`.

| Messung | 0.3.4 (vorher) | 0.3.5 (nachher) |
|---|---|---|
| Erstes Einlesen der Wurzel | 150 ms | 121 ms |
| ~50 Einträge, Runde 1 | 65 ms | 30 ms |
| ~50 Einträge, Runde 2 / 3 | 24 / 24 ms | 24 / 23 ms |
| ~2.000 Einträge, Runde 1 | 359 ms | 325 ms |
| ~2.000 Einträge, Runde 2 / 3 | 92 / 90 ms | 92 / 88 ms |

Bei 9.000 Dateien war das Einlesen je Aufruf schon vorher klein
(≈ 29 ms); der spürbare Gewinn liegt bei großen Beständen (3.1) –
genau Stefans Befund. Beide Läufe enden mit „Liste == sichtbar():
2.058 Zeilen, keine doppelt" und ohne Gtk-CRITICAL/WARNING.

### 3.3 Stresstest aus 0.3.4 (Auftrag §5.3)

`tests/test_baum_stress.py` (echtes Fenster, verzögertes Laden,
Absturzfolge + 500 Zufallsaktionen + Abgleich-Tempo): **3 grün**
(98,7 s). `tests/test_gui_smoke.py`: **34 grün** (36,9 s).

## 4. Beobachtungen

- **Zeilenaufbau bei ~2.000 Einträgen** (Auftrag §3, letzter Punkt):
  Nach dem Wegfall der Engine-Wartezeit ist der Aufbau der Zeilen
  selbst der verbleibende Anteil – erstes Aufklappen eines Ordners
  mit 2.000 Einträgen ≈ 325–360 ms, erneutes Aufklappen ≈ 90 ms,
  vorher wie nachher gleich (die Oberfläche ist unverändert). Bei
  üblichen Ordnergrößen (~50) liegt alles bei ~30 ms. Nur gemeldet,
  nicht geändert.
- Die Engine liest den Rohbestand je Neuaufbau weiterhin vollständig
  ein (`backup_files_all` + `staende_alle`); bei 100.000 Dateien sind
  das ≈ 0,6–1,0 s des ersten Aufbaus. Für den Praxisablauf (erster
  Aufruf nach dem Öffnen bzw. nach einer Änderung) unverändert
  ausreichend – nur als Einordnung.
- `wiederherstellung_staende` (rechte Seite) lädt je Datei die
  komplette Bestandskarte (`backup_files_map`); nicht Gegenstand
  dieses Auftrags. Gemessen bei 100.000 Einträgen: ≈ 90 ms je Aufruf
  (96 / 99 / 87 ms). Nur gemeldet.
- Bestandsversion als Speicherzähler: Nach einem Neustart beginnt er
  bei 0 – der Zwischenstand wird dann ohnehin neu aufgebaut
  (Engine-Neustart). Kein Persistenz-Bedarf, wie im Auftrag.

## 5. Einwände gegen die Abnahmetests

Keine. Die Tests blieben unverändert; `sha256sum -c` oben.

## 6. Testergebnisse

- **Abnahme gesamt: 289/289 grün** in 351 s
  (`pytest acceptance/ -q`, Arbeitsbaum mit fertigem Protokoll).
  Ein vorgängiger Lauf desselben Stands zeigte 288/289 – rot war
  nur `test_abnahmeprotokoll_zur_version`, weil dieses Protokoll zu
  seinem Start noch nicht geschrieben war.
- **Tempo-Modul einzeln: 7/7 grün** in 8,5 s. Darin die Grenzen des
  Auftrags bei 100.000 Dateien: Median der Folgeaufrufe 4,5 ms
  (Soll ≤ 0,10 s und ≤ ein Zehntel des ersten Aufrufs von 1,71 s);
  Suche im Median 19,6 ms (Soll ≤ ein Viertel des ersten Aufrufs).
- **Projekttests ohne GUI: 268 grün, 2 übersprungen** in 223 s
  (`pytest tests/ -q`; die beiden GTK-Module überspringen ohne
  Bildschirm – Zeile unverändert zu 0.3.4).
- **GUI (echtes Fenster, xvfb): `test_gui_smoke.py` 34/34** in
  36,9 s; **`test_baum_stress.py` 3/3** in 98,7 s.
- Die entpackte Fassung des Auslieferungs-Archivs wird nach dem
  Packen erneut durch die volle Abnahme geprüft; das Ergebnis steht
  in der Übergabenachricht.

## 7. Prüfsummen und Archiv

- Abnahmepaket: Archiv-SHA-256 verifiziert (Kopf dieses
  Protokolls); `sha256sum -c acceptance/SHA256SUMS` aus dem Ordner
  heraus: alle Dateien OK.
- Das Auslieferungs-Archiv `Crosswalk-Quellcode-0.3.5.zip` wird ohne
  Oberordner und ohne Cache-Dateien gebaut; der Beleg
  (`unzip -l … | grep -cE 'pytest-cache|__pycache__|\.pyc'` = 0) und
  die Archiv-Prüfsumme stehen in der Übergabenachricht.
