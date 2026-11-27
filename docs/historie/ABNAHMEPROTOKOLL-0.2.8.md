# Abnahmeprotokoll 0.2.8 – „Kopierpfad und Fortschritt"

Basis: Lieferung 0.2.7 vom 22.11.2026. Das Abnahmepaket
(`acceptance-0.2.8.zip`) ersetzt `acceptance/` vollständig und wurde
unverändert übernommen. Das Protokoll zu 0.2.7 samt Bildern liegt unter
`docs/historie/`.

## 0. Abnahmepaket unverändert

Nachweis aus dem Ordner `acceptance/` heraus:

```
$ sha256sum -c SHA256SUMS
test_abnahme_basis.py: OK
test_abnahme_echtzeit.py: OK
test_abnahme_installation.py: OK
test_abnahme_kopierpfad.py: OK
test_abnahme_robustheit.py: OK
test_abnahme_staende.py: OK
test_abnahme_suche.py: OK
test_abnahme_wiederherstellung.py: OK
test_abnahme_wiederherstellung_baum.py: OK
```

Keine Datei des Pakets wurde verändert; `acceptance/README.md` wurde
nicht angelegt.

## 1. Basislauf gegen 0.2.7

Vor jeder Änderung lief die neue Abnahme gegen den Stand 0.2.7:
**exakt 11 rot, wie erwartet** (6 aus `test_abnahme_basis.py` wegen
VERSION 0.2.8 / VORGAENGER 0.2.7, 5 aus `test_abnahme_kopierpfad.py`).
Die beiden Gegenproben `…bytegleich_mit_zeitstempel` und
`…echter_haenger_wird_weiter_erkannt` waren bereits grün.

## 2. Teil 1: Kopierpfad

### 1a – Eine zentrale Kopierfunktion für den Sicherungsordner

Neu: `crosswalk/blockcopy.py` mit `copy_in_blocks(quelle, ziel_fd,
ziel_pfad, *, flush_bytes, chunk_bytes, on_flush, should_abort,
is_paused)`. Alle Schreibwege in den Sicherungsordner laufen darüber.

Umgestellt:

| Schreibweg | über |
|---|---|
| `engine.py` `_atomic_copy` (neue/geänderte Dateien) | `copy_in_blocks` |
| `versioning.py` `store_version` (Altstand) | `copy_in_blocks` (1i-Umstellung) |
| Bausteine/Gruppen-Übertragung | läuft über `_process` → `_atomic_copy` → automatisch zentral |

Alle übrigen Schreibwege wurden ermittelt; begründet **nicht**
umgestellt (kein Bytestrom in den Sicherungsordner bzw. Ziel lokal):

| Stelle | Begründung |
|---|---|
| `versioning.py` `move_to_trash` (`shutil.move`) | `os.rename` im selben Dateisystem – kein Datenstrom, kein Schreibpuffer, sofort |
| `versioning.py` `restore` (`shutil.copy2`) | Ziel ist der lokale Wiederherstellungsort, nicht der Sicherungsordner |
| `engine.py` `_restore_baustein` (`shutil.move`, `shutil.copy2`) | lokale Aufbewahrung bei Wiederherstellung – Quelle und Ziel lokal |
| `engine.py` `restore_full` (`shutil.copy2`) | Ziel lokal (Wiederherstellung) |
| `engine.py` `_write_dconf_dump` | schreibt in die *Quelle* (`~/.config/dconf/…`), Temp + `os.replace`, atomar |
| `engine.py` `_write_probe` | 2 Bytes Erreichbarkeitsprobe, Temp + `os.replace` |
| `config.py` | lokale Konfigurationsdatei |

Eigenständiger Test: `tests/test_0_2_8.py::
test_1a_alle_schreibwege_ueber_zentrale_kopierfunktion` schaltet
`shutil.copy`/`copy2`/`copyfile` scharf (jeder Aufruf mit Ziel im
Sicherungsordner lässt den Test platzen) und zählt zugleich die Aufrufe
der Zentrale in `crosswalk.engine` und `crosswalk.versioning` (neue
Datei, Änderung, Altstand).

### 1b – Blockweise mit regelmäßigem Leeren

Neu umgesetzt: `chunk_bytes = 4 MiB` Blöcke; spätestens nach
`flush_bytes` ungeleerten Bytes `os.fdatasync` auf den offenen
Schreib-Deskriptor (Standard 32 MiB, einstellbar über `flush_mib`,
begrenzt auf 1…1024); am Ende `shutil.copystat` (1c) und ein letztes
`os.fsync`. Die Aufrufe gehen über das `os`-Modul am offenen fd –
die Abnahme (LangsamesNAS) beobachtet genau sie. Abnahme-Test 1
bestätigt: Schritte ≤ 36 MiB, mindestens 3 Leerungen bei 100 MiB.

In 0.2.7 schrieb `shutil.copy2` am Stück; die ganze Datei staute sich
im Schreibzwischenspeicher, bis der Kernel alle Schreiber drosselte
(Rechner kaum bedienbar, Fehlalarm „hängt").

### 1c – Metadaten

War in 0.2.7 schon richtig (kam über `shutil.copy2` mit); jetzt
explizit: `shutil.copystat(quelle, ziel)` nach dem Kopieren, vor dem
atomaren `os.replace` – exakte mtime, sonst Sync-Sturm. Abnahme-Test 2
(„bytegleich mit Zeitstempel") grün.

### 1d – Rückmeldung nur aus gelandeten Bytes

Neu umgesetzt: `on_flush` wird ausschließlich beim Leeren gerufen und
speist Wächter (`_progress_ping`), Rate (`_durchsatz_bytes_melden`)
und Lauf-Fortschritt (`_lauf_bytes`). Keine Timer-Meldungen, keine
ungeleerten Bytes.

### 1e – Wächter

War in 0.2.7 schon vorhanden (Fehlalarm erst nach `hang_minutes` ohne
Bytes, Selbstheilung bei wieder fließenden Bytes) und ist unverändert.
Neu ist nur die Fütterung: Durch 1b/1d und 1h fließen Bytes bzw. Pings
während großer Dateien laufend – der Fehlalarm kommt nur noch bei
echtem Stillstand. Abnahme-Test 3 (gebremstes NAS, `hang_minutes`
0,05): kein einziger ERROR. Gegenprobe Test 4 (echter Hänger):
ERROR kommt weiterhin, danach Selbstheilung – grün.

### 1f – Stopp und Pause zwischen den Blöcken

Neu umgesetzt: `should_abort` wird vor jedem Block geprüft,
`is_paused` hält die Schleife an (0,1-s-Raster, Stopp-Prüfung bleibt
scharf). Bei Abbruch wirft `copy_in_blocks` `CopyAborted`; der Aufrufer
(`_atomic_copy`, `store_version`) entfernt die Temp-Datei; die
Warteschlange lässt den Auftrag unquittiert für den nächsten Lauf
stehen. Beenden wartet nicht mehr auf das Ende einer großen Datei.

Eigenständiger Test: `test_1f_abbruch_mitten_in_datei_temp_weg_und_
stop_wartet_nicht` – 120-MiB-Datei mit gebremstem `os.fdatasync`
(4-MiB-Leerschwelle): `stop()` kehrt in unter 4 s zurück (der Lauf
bräuchte sonst ~6 s), keine `.crosswalk-tmp-*`-Leiche, keine halbe
Datei am Ziel.

### 1g – „MB/s" aus gelandeten Bytes

Neu umgesetzt: zwei getrennte gleitende 30-s-Fenster –
`_durchsatz_bytes` (nur gelandete Bytes, aus `on_flush`) für „MB/s",
`_durchsatz_dateien` (fertige Dateien) für „Dateien/Minute".
Bestehender Test `test_durchsatz_fenster_gleitet` auf die Aufteilung
angepasst (gleitendes Fenster beider Kanäle getrennt geprüft).

### 1h – Tiefenabgleich meldet je Block

Neu umgesetzt: `_hash` (jetzt Instanzmethode) ruft je gelesenem
1-MiB-Block `self._progress_ping()`; `_files_equal` nutzt diese
Methode. Eigenständiger Test `test_1h_hash_meldet_jeden_block_an_den_
waechter`: 3 MiB + 100 B → genau 4 Meldungen; über `_files_equal` mit
abweichender mtime fließen die Meldungen für beide Seiten.

### 1i – Altstand über die Zentrale; Vorschlag (nicht umgesetzt)

Umgesetzt: `store_version` schreibt über `copy_in_blocks`
(Temp-Datei im Versionsordner, `os.replace` am Ende).

**Nur Vorschlag, nicht umgesetzt:** Den Altstand serverseitig
umbenennen – `os.replace(zieldatei, versionspfad)` – statt ihn als
NAS→NAS-Kopie durch den Client zu schleifen (Lesen übers Netz,
Schreiben übers Netz). Umbenennen im selben Dateisystem kostet keine
Datenübertragung und ist nahezu sofort.

Absturzfenster-Analyse (was liegt wo bei Verbindungsabbruch):

*Heute (Kopie):* 1. neue Fassung in Temp schreiben, 2. Altstand in den
Versionsordner kopieren (Temp + `os.replace`, atomar), 3. Temp über
die Zieldatei legen (`os.replace`, atomar). Absturz zwischen 2 und 3:
Altstand liegt im Versionsordner, die Zieldatei ist noch der alte
Stand – der nächste Lauf überträgt erneut und legt denselben Altstand
noch einmal an (eine Kopie zu viel). **Die aktuelle Datei fehlt am
Sicherungsort in keinem Fenster.**

*Mit Umbenennen:* 1. neue Fassung in Temp, 2. `os.replace(zieldatei
→ versionspfad)` – **ab hier fehlt die aktuelle Datei am
Sicherungsort**, 3. `os.replace(temp → zieldatei)`. Absturz zwischen
2 und 3: kein Datenverlust (der Stand liegt im Versionsordner), und
der nächste Lauf heilt von selbst (Ziel fehlt → Neuübertragung; der
Altstand wird nicht doppelt angelegt, weil die Zieldatei fehlt). Aber
in diesem Fenster findet jeder andere Blick auf die Sicherung (zweites
Gerät, direkter Zugriff am NAS) die Datei nicht am Platz. Ohne eine
zusätzliche Reparatur beim Start („Ziel fehlt, frischer Altstand da →
zurückbenennen") bleibt die Kopie die robustere Wahl – sie kostet
Netzverkehr nur beim Überschreiben, nicht bei neuen Dateien.

### 1j – kein `ionice`

Nicht umgesetzt, Begründung des Prüfers übernommen: E/A-Klassen wertet
nur der BFQ-Scheduler aus; NVMe läuft mit „none"; Schreiben auf das
Netzlaufwerk läuft über den Kernel-Writeback, nicht über den
Block-Scheduler; gepuffertes Schreiben erledigt der Kernel. Die
wirksame Stellschraube ist das regelmäßige Leeren (1b). Keine
Drosselung der Übertragungsrate eingebaut.

## 3. Teil 2: Fortschritt nach Bytes (ToDo E1)

### 2a – Phase „zaehlen"

Neu umgesetzt: `_full_scan` beginnt mit `_lauf_zaehlen` – derselbe
Durchlauf wie der Abgleich (`_scan_selection` bzw. der dafür
herausgezogene `_walk_folder_mode`, mit identischer Filterfolge und
Dedupe), aber ohne jeden Zugriff auf den Sicherungsordner. Die Größen
werden gemerkt (`_lauf_groessen`); die Anzeige zeigt groß/mittig wie
die Wiederherstellung „Sicherung wird vorbereitet …" mit laufendem
Zählstand („23.456 Dateien gezählt") und pulsierendem Balken. Der
Zähldurchlauf meldet dem Wächter Fortschritt und arbeitet wie der
Abgleich alle 2 s die Echtzeit-Warteschlange ab.

**Messwert (Entwicklungscontainer, lokale Platte):** 100.000 Dateien
in **12,0 s** (Modus „folder") bzw. **12,2 s** (Modus „home_smart")
gezählt – rund 8.300 Dateien/s.

### 2b – Phase „abgleich"

Neu umgesetzt: Beim Umschalten stehen `bytes_gesamt`/
`dateien_gesamt` aus den Zähl-Endwerten fest (= 100 %), erledigt
startet bei 0. Verrechnung: identisch am Ziel → volle Größe
(`_lauf_ohne_uebertragung`); übertragen → blockweise je Leeren
(`_lauf_bytes`, auf die gezählte Größe gedeckelt – eine zwischen
Zählen und Übertragen gewachsene Datei treibt den Balken nie über
100 %), am Dateiende der Rest (`_lauf_datei_fertig`);
verschwunden/nicht lesbar → als erledigt verrechnet (Vermerk hier:
betrifft den nicht-deep-Zweig mit `st is None` und `_process` bei
zwischenzeitlich gelöschter Quelle; beides protokolliert die Engine
im eigenen Log als Debug-Zeile). Neu entstehende Dateien gehören
nicht in den Lauf (Echtzeit-Sicherung; `_lauf_bytes`/
`_lauf_datei_fertig` kennen nur gezählte Pfade). Der Wechsel
Prüfen/Übertragen bleibt.

### 2c – Phase „fertig"

Neu umgesetzt: „fertig" entsteht automatisch aus der Verrechnung
(`_lauf_datei_fertig` → `_lauf_abschliessen_gesperrt`), sobald
`dateien_erledigt` die Gesamtzahl erreicht – nicht starr am Ende des
Durchlaufs, weil die letzte Verrechnung einer eingereihten Datei erst
im nachgelagerten Abarbeiten der Warteschlange passieren kann.
`bytes_erledigt` wird exakt auf `bytes_gesamt` gezogen (keine
Deckelungsreste), die Werte bleiben bis zum nächsten Lauf stehen.
Bei Abbruch (Beenden/Pause) wird der Lauf verworfen
(`_lauf_verwerfen`) – kein falsches „fertig", auch nicht beim
Abbruch mitten im Zählen.

### 2d – Eine Formel, Balken nach Bytes

Neu umgesetzt in `StatusPage.update_status`: Der Balken folgt
`bytes_erledigt / bytes_gesamt`; der Text lautet
„12,4 von 80 GB · 3.210 von 45.000 Dateien · 4,2 MB/s" (beide
Größen in der Einheit des Gesamtwerts, erledigt mit einer
Nachkommastelle, gesamt ohne „,0", deutsches Komma; Rate aus dem
gleitenden Fenster, 1g). Keine Restzeit-Schätzung.

### 2e – Erstabgleich, Vollabgleich, Echtzeit

Gilt für Erstabgleich und jeden Vollabgleich (beide laufen über
`_full_scan`). Einzelne Echtzeit-Übertragungen außerhalb eines Laufs
bekommen keinen Balken – die Zeile „Gerade eben" zeigt „Übertrage:
<datei> · n Dateien/Minute · x,y MB/s" mit der echten Rate.

### 2f – Schnittstelle

`snapshot()["fortschritt"]` ist `None` oder ein dict mit `phase`
(„zaehlen" | „abgleich" | „fertig"), `bytes_gesamt`, `bytes_erledigt`,
`dateien_gesamt`, `dateien_erledigt`. Die Oberfläche nutzt
ausschließlich diese Angabe; ohne laufenden Lauf (oder bei „fertig")
bleibt der Balken verborgen.

Eigenständige Tests: `test_2a_zaehlen_folder_modus_ohne_zielzugriff`
(os.walk-Zweig, bei bewusst gelöschtem Sicherungsordner),
`test_2b_verrechnung_ohne_uebertragung_und_deckelung`,
`test_2c_fortschritt_live_fertig_und_keine_rueckschritte`
(Beobachter-Faden, Phasen nie rückwärts, erster abgleich-Snapshot mit
festen Gesamtwerten, Monotonie, Endstand exakt),
`test_2e_echtzeit_uebertragung_ohne_lauf_zeigt_keinen_balkenlauf`.

## 4. Testergebnisse

Eigene Suite (Headless), davon 7 neue Tests in `tests/test_0_2_8.py`:

```
240 passed in 202.39s (0:03:22)
```

Oberfläche (Xvfb):

```
27 passed in 21.59s
```

Abnahme (Vorgabepaket, unverändert):

```
76 passed
```

(Zwischenstand vor diesem Protokoll: 75 passed, 1 failed –
`test_abnahmeprotokoll_zur_version`, der dieses Dokument verlangt.
Der verbindliche Endlauf aus dem entpackten Paket: 76 passed.)

## 5. Bildschirmfotos

In `docs/abnahme-0.2.8/`, alle im echten Fenster der Anwendung
(Erzeugerskript `bilder_erzeugen.py` liegt dabei; es baut zwei
Spielwelten, bremst große Dateien über einen `os.fsync`-/
`os.fdatasync`-Zwischenruf auf etwa 64 MB/s und zieht die Bilder aus
dem X-Server):

1. `01-phase-zaehlen.png` – „Sicherung wird vorbereitet …",
   „52.000 Dateien gezählt", pulsierender Balken
2. `02-phase-abgleich-balken.png` – „100,7 von 786,7 MB · 0 von 12.003
   Dateien · 3,4 MB/s", Balken nach Bytes
3. `03-grosse-datei-echte-rate.png` – „658,5 von 786,7 MB · 2 von
   12.003 Dateien · 22,0 MB/s", „Übertrage: Bilder/2026/iso_image_3.img"
   mit echter Rate
4. `04-phase-fertig.png` – „Alles aktuell", kein Balken; die
   fertig-Werte bleiben im Snapshot stehen

Hinweis zur Darstellung: Die Bilder entstehen unter Xvfb ohne
Fensterverwaltung – Platzierung und Rahmen weichen daher vom
Schreibtisch ab; Inhalt und Aufbau entsprechen dem echten Fenster.

## 6. Praxisnachweis

Erstsicherung mit ISO-Abbild über WLAN auf dem Praxisnotebook (Dirty-
Größenordnung beobachten, Bedienbarkeit, kein Fehlalarm, Balken nur
vorwärts) – durch den Auftraggeber, Ergebnis ausstehend.

## 7. Abweichungen und Einwände

Keine. Alle Punkte des Arbeitsauftrags umgesetzt wie gefordert;
1i nur als Vorschlag dokumentiert (ausdrücklich nicht umgesetzt);
1j nicht umgesetzt (Begründung oben); keine Drosselung eingebaut;
keine Restzeit-Schätzung.
