# Abnahmeprotokoll 0.2.9 – Problemdateien blockieren nichts mehr

Datum: 2026-11-24
Basis: 0.2.8 (abgenommen, siehe `docs/historie/ABNAHMEPROTOKOLL-0.2.8.md`)
Auftrag: `Crosswalk-Auftrag-0.2.9.md` (Fehler F1: Ein scheiternder
Auftrag beendet den ganzen Durchgang und blockiert die Queue)

## Wichtiger Hinweis vorab: Abnahmepaket

Das Abnahmepaket `acceptance-0.2.9.zip` lag zum Zeitpunkt der Umsetzung
noch NICHT vor (laut Auftrag: „Das Paket folgt"). Gebaut wurden daher
die Funktion und eine eigene Testsuite (`tests/test_0_2_9.py`), die die
14 im Auftrag genannten Prüfungen eins zu eins abbildet (siehe Mapping
unten). Sobald das Prüfer-Paket eintrifft, werden Basislauf und Abnahme
mit dem unveränderten Paket nachgeholt und hier ergänzt. Die
Schnittstellen-Namen (Engine-Methoden, Snapshot-Felder, DB-Spalten)
sind wortlautnah am Auftrag gewählt; weicht die Referenzlösung davon
ab, wird nachjustiert.

## 1. Befund (verifiziert)

Bestätigt exakt wie im Auftrag beschrieben:

- `engine.py` `_flush_queue`: Der generische `except`-Zweig rief
  `state_db.fail(item.id)` (Zähler ohne Auswertung), protokollierte,
  setzte Zustand „Fehler" und beendete den Durchgang mit `return`.
- `state.py` `peek_batch`: `ORDER BY id` holte denselben Auftrag im
  nächsten Durchgang sofort wieder ganz nach vorn → alle dahinter
  liegenden Aufträge kamen nie an die Reihe; die Schleife lief ohne
  Wartezeit (Sonde des Auftrags: 117 Versuche in 60 s).

## 2. Umsetzung je Auftragspunkt

### 2.1 Dateifehler stellen zurück statt abzubrechen

Der generische `except`-Zweig von `_flush_queue` klassifiziert jetzt
(`_fehler_einstufen`) und macht bei einem Dateifehler mit dem nächsten
Auftrag weiter (`continue` statt `return`). `peek_batch` liefert nur
noch fällige Aufträge:

```sql
WHERE geparkt = 0
  AND (naechster_versuch IS NULL OR naechster_versuch <= :jetzt)
ORDER BY id
```

### 2.2 Zielgesundheit vor jeder Einstufung als Dateifehler

`_fehler_einstufen(exc, quelle)`:

- **Immer global:** `ENOSPC`, `EDQUOT`, `ESTALE`, `ENOTCONN`,
  `EHOSTDOWN`, `ETIMEDOUT`, `EROFS` sowie `MountLostError` (fehlender
  Mount/Zielwurzel – eigener `except`-Zweig, wie bisher).
- **Kein Fehler:** `ENOENT` bei inzwischen verschwundener Quelle →
  „quelle_weg" (Löschung/Umbenennung übernimmt; kein Fehlversuch,
  keine Problemdatei). Dafür musste der 0.2.8-Catch in `_process`
  präzisiert werden, der JEDES `FileNotFoundError` aus `_atomic_copy`
  als `MountLostError` meldete: Jetzt nur noch, wenn die Quelle noch
  existiert (siehe Abschnitt „Abweichungen/Ergänzungen").
- **Global ohne Anrechnung:** Alle übrigen Fehler, wenn
  `target_available()` (Mount-Prüfung, `stat` der Zielwurzel,
  Testschreiben im Ziel-Stammordner – alles mit den vorhandenen
  Kurzzeit-Caches, daher keine Prüfungs-Flut gegen ein krankes
  Netzlaufwerk) das Ziel als ungesund meldet. Ebenfalls global:
  Fehler, die keine Dateisystemfehler sind (z. B. Programmfehler) –
  dort ist Stoppen sicherer als falsches Parken.
- **Dateifehler:** alles Übrige bei gesundem Ziel, insbesondere
  `EACCES`/`EPERM` (Lesen Quelle), `EIO`, `EINVAL`/`EILSEQ`/
  `ENAMETOOLONG` (Namensablehnung).

Sicherheitsnetz: Scheitern 10 **verschiedene** Dateien hintereinander,
ohne dass dazwischen eine Übertragung gelingt, gilt das als globaler
Zielfehler: Der Durchgang endet mit „Fehler", und die in der Serie
angerechneten Fehlversuche werden zurückgenommen (Zähler je
Serien-Beitrag gesenkt, Wartezeit entfernt, ein in der Serie
erfolgtes Parken aufgehoben).

### 2.3 Wartezeitstaffel und Parken

Staffel nach Versuch 1–4: 1 min, 5 min, 30 min, 2 h (Spalte
`naechster_versuch`). Nach dem 5. Fehlversuch: `geparkt = 1`, kein
automatischer Versuch mehr. Zurück kommt eine Problemdatei über:

1. **Änderung der Datei:** Ereignisse (Settler, `notify_deleted`,
   `notify_dir_deleted`) reihen mit `reset_fehler=True` ein (Zähler 0,
   sofort fällig). Der Abgleich vergleicht die beim Fehlversuch
   gespeicherte Größe/Änderungszeit (`src_size`/`src_mtime` in der
   Queue) mit der aktuellen Quelle – nur bei echter Änderung wird
   zurückgesetzt; unveränderte Problemdateien behalten Wartezeit bzw.
   Parken und werden gar nicht neu eingereiht. (Das war nötig, weil
   `enqueue` bisher per DELETE+INSERT ersetzte und der Abgleich eine
   nie übertragene Datei jedes Mal neu einreihen würde – die
   Wartezeit wäre sonst wirkungslos.)
2. **„Erneut versuchen":** `engine.retry_problemdatei(rel)` /
   `engine.retry_alle_problemdateien()` → Zähler 0, sofort fällig.
3. **Täglicher Pflegelauf:** `_problemdateien_pflegeversuch()` am Ende
   von `run_maintenance` versucht jede Problemdatei genau einmal –
   Erfolg: raus; Misserfolg: bleibt geparkt, Grund/Zeitpunkt
   aktualisiert, KEINE neue Staffel.

Zähler, Wartezeit, Parkstatus, letzter Grund (`errno: Klartext`) und
letzter Versuch liegen in der Zustandsdatenbank (Spalten
`naechster_versuch`, `geparkt`, `letzter_fehler`, `letzter_versuch`,
`src_size`, `src_mtime` in `queue`) – Neustart-fest; nach einem
Neustart gilt die gespeicherte Wartezeit, es gibt keinen Sofortversuch
aller Aufträge. Alles läuft über `time.time()` (patchbar für die
Uhr-Attrappe der Abnahme). Erfolg löscht Zähler und Parkstatus (der
Auftrag wird quittiert). Alles gilt gleichermaßen für Kopier- UND
Löschaufträge (die Klassifizierung umschließt beide).

Zeit bis zum Parken ab erstem Fehlversuch: 1 + 5 + 30 + 120 min ≈
2,6 h (plus Übertragungszeit) – deckt sich mit der Erwartung aus dem
Praxisnachweis des Auftrags („etwa 2,5 Stunden").

### 2.4 Protokoll

Je Fehlversuch genau eine Zeile: Pfad, Fehlernummer, Klartext,
`Versuch n/5`, Zeitpunkt des nächsten Versuchs. Beim Parken eine
eigene Zeile „als Problemdatei geparkt". Pro Datei und Staffel also
höchstens 6 Zeilen, plus eine Zeile je Pflegelauf-Versuch.

### 2.5 Anzeige

- Der Zustand „Fehler" ist globalen Fehlern vorbehalten.
- `snapshot()["problemdateien"]`: Liste mit `rel_path`, `op`, `grund`
  (Klartext: „Keine Leseberechtigung", „Lesefehler auf dem
  Datenträger", „Name vom Netzlaufwerk abgelehnt", sonst der
  Fehlertext), `errno`, `versuche`, `letzter_versuch`.
- Fenster (Statusseite): Neue Hinweis-Karte „N Dateien konnten nicht
  gesichert werden" mit Untertitel „Alles andere ist gesichert.",
  Liste (Pfad, Grund, letzter Versuch) mit „Erneut versuchen" je Zeile
  und „Alle erneut versuchen". Statuskopf zeigt im Hinweis-Zustand
  dieselbe Meldung mit gelber Markierung. Die Karte bleibt auch bei
  einem globalen Fehler sichtbar (dort führt „Fehler") und ist so
  gebaut, dass B1 (0.3.0) sie später mitnutzen kann.
- Leistensymbol: Hinweis-Zustand = gelb + Meldungstext über das
  bestehende D-Bus-Signal – sichtbar unterschieden von „Fehler" (rot)
  und „Alles gesichert" (grün), wie vom Auftrag gefordert.
- Dateien in der Wartezeit (noch nicht geparkt) lösen keinen Hinweis
  aus und zählen als ausstehend (`pending`); geparkte Dateien zählen
  nicht mehr als ausstehend (`pending_count_aktiv`, siehe
  Abschnitt „Abweichungen/Ergänzungen").

### 2.6 Fortschritt

`_lauf_datei_parken(rel)`: Beim Parken fallen die gezählten Bytes der
Datei aus Zähler UND Nenner; bereits gelandete Bytes der Datei werden
aus dem Zähler entfernt. Der Anteil kann dadurch nur steigen, nie
zurück (nachgewiesen über den Beobachter-Test). Dateien in der
Wartezeit (Versuch 1–4) bleiben im Lauf offen – der Balken steht dann
ehrlich unter 100 %, bis der Versuch gelingt oder die Datei geparkt
wird.

### 2.7 Unverändertes

0.2.4-Löschregeln unberührt: Eine Problemdatei hat keinen Eintrag in
der Übertragungsliste bzw. wurde nie erfolgreich übertragen – die
Löscherkennung betrifft sie nicht, ein Durchlauf mit geparkten
Dateien gilt weiterhin als vollständig (kein Löschstopp).
Bestehende Kopie und ältere Stände einer Problemdatei bleiben
unangetastet (Test 11). Kopierpfad (blockcopy), Wächter, Zählphase
und Wiederherstellung unverändert.

## 3. Abweichungen/Ergänzungen (dokumentiert, kein Widerspruch zum Auftrag)

1. **`_process` FileNotFoundError-Catch präzisiert (zwingend für 2.2):**
   0.2.8 wertete JEDES `FileNotFoundError` aus `_atomic_copy` als
   `MountLostError`. Damit wäre „Quelle verschwindet während der
   Übertragung" als Mount-Verlust (OFFLINE) gelaufen statt als
   auftragsgemäßes „kein Fehler". Jetzt: Quelle weg → Exception läuft
   weiter und wird als „quelle_weg" erledigt; nur bei noch
   existierender Quelle gilt Mount-Verlust.
2. **`pending`-Semantik:** Geparkte Dateien zählen nicht mehr als
   „ausstehend" (`pending_count_aktiv` für Snapshot, Wächter,
   Tiefenabgleich-Fälligkeit und die Protokoll-Zusammenfassung).
   Sonst stünde dauerhaft „1 ausstehende Übertragung" neben dem
   Hinweis, der Tiefenabgleich würde nie mehr fällig, und der
   Wächter vermutete Aktivität, wo keine ist. `pending_count()`
   (alle Zeilen) bleibt für die Testsuite und interne Prüfungen
   erhalten.
3. **Baustein-Drossel:** Gedrosselte Programmdaten-Dateien, deren
   Auftrag die Drossel quittiert, verlieren dabei auch einen
   Fehlerstatus (wie bisher: das Intervall ist ihr Zeitplan; eine
   Änderung reiht ohnehin mit Zurücksetzen ein). Bewusst so
   belassen – kein Umbau über das Nötige hinaus.
4. **Leistensymbol-Farbe Gelb:** Der Auftrag verlangt nur die
   Unterscheidung von „Fehler" und „Alles gesichert". Gelb deckt sich
   mit der Farbe für „arbeitet"/„eingeschränkt"; ein eigenes Icon war
   nicht gefordert.
5. **Schnittstellen-Namen (Annahme, siehe Hinweis oben):**
   `retry_problemdatei(rel_path)`, `retry_alle_problemdateien()`,
   `snapshot()["problemdateien"]`, DB-Spalten `naechster_versuch`,
   `geparkt`, `letzter_fehler`, `letzter_versuch`, `src_size`,
   `src_mtime`.

## 4. Tests – Mapping der 14 Abnahmepunkte

Eigene Suite: `tests/test_0_2_9.py` (17 Tests), dazu 2 GUI-Tests in
`tests/test_gui_smoke.py`.

| # | Abnahmepunkt (Auftrag) | Eigener Test |
|---|---|---|
| 1 | 20 Dateien, 1 abgelehnt → 19 gelandet, 1 geparkt, Hinweis | `test_eine_abgelehnte_datei_blockiert_den_rest_nicht` |
| 2 | Staffel 0/+1/+5/+30/+120 min, Parken, ≤6 Protokollzeilen | `test_wartezeitstaffel_und_protokollbegrenzung` (Uhr-Attrappe) |
| 3 | Geparkte Datei geändert → sofort Versuch, Zähler 0 | `test_geparkte_datei_aenderung_setzt_zurueck_ereignis`, `test_geparkte_datei_aenderung_ueber_abgleich` (Ereignis UND Abgleich; inkl. Negativfall unverändert) |
| 4 | „Erneut versuchen" einzeln + alle | `test_erneut_versuchen_einzeln_und_alle` (Engine-Schnittstelle) |
| 5 | Pflegelauf genau 1×, keine neue Staffel | `test_pflegelauf_versucht_genau_einmal_ohne_neue_staffel` (Erfolg UND Misserfolg) |
| 6 | Ziel ungesund → nichts angerechnet, „Fehler", Queue vollständig, Erholung | `test_ziel_ungesund_globaler_fehler_ohne_fehlversuche`, `test_fehler_einstufen_prueft_zielgesundheit` |
| 7 | Sicherheitsnetz 10-in-Folge → global, Fehlversuche zurückgenommen (inkl. Aufhebung eines Serien-Parkens) | `test_sicherheitsnetz_zehn_verschiedene_ohne_erfolg`, `test_sicherheitsnetz_erfolg_unterbricht_serie`, `test_sicherheitsnetz_nimmt_serien_parken_zurueck` |
| 8 | Quelle verschwindet → keine Problemdatei | `test_quelle_verschwindet_waehrend_uebertragung` |
| 9 | Fortschritt 100 % bei Problemdatei, nie zurück | `test_fortschritt_hundert_prozent_bei_problemdatei` (Beobachter, Monotonie) |
| 10 | Neustart: Zähler/Wartezeit/Problemstatus erhalten, kein Sofortversuch | `test_neustart_erhaelt_zaehler_wartezeit_parkstatus` |
| 11 | NAS-Kopie + ältere Stände unberührt | `test_nas_kopie_und_aeltere_staende_bleiben_unberuehrt` (inkl. Pflegelauf mit Ausdünnung) |
| 12 | Migration DB aus 0.2.8 ohne Verlust | `test_migration_einer_0_2_8_datenbank` (0.2.8-Schema von Hand angelegt, Alt-Auftrag mit `attempts=3` bleibt erhalten und sofort fällig) |
| 13 | Last: 10.000 Dateien, 50 Problemdateien → alle anderen gelandet, Protokoll begrenzt, keine Dauerschleife | `test_last_erstsicherung_mit_50_problemdateien` (`@pytest.mark.slow`, 11,5 s) |
| 14 | Vollständige bestehende Suite grün | siehe unten |

Hinweis-Zustand Fenster und Leistensymbol (2.5):
`test_hinweiszustand_problemdateien`,
`test_leistensymbol_zeigt_hinweiszustand` (GTK4-Suite).

### Testergebnisse (2026-11-24)

- Eigene Suite `tests/`: **257 bestanden**, 1 übersprungen
  (240 aus 0.2.8 unverändert + 17 neu für 0.2.9; zuvor 2 bestehende
  Tests an das neue Verhalten angepasst, siehe unten).
- GUI-Suite `tests/test_gui_smoke.py`: **29 bestanden** (27 + 2 neu).
- Abnahmepaket 0.2.8 (unverändert mitgeliefert, `sha256sum -c
  acceptance/SHA256SUMS` aus dem `acceptance/`-Ordner bestanden):
  **70 von 76 bestanden, 6 erwartbare Fehlschläge** – alle sechs in
  `acceptance/test_abnahme_basis.py` und alle ausschließlich der dort
  fest verdrahteten Konstanten `VERSION = "0.2.8"` geschuldet
  (`test_versionsnummer_ist_die_neue`,
  `test_version_aus_der_kommandozeile`, `test_changelog_ist_fortlaufend`,
  `test_abnahmeprotokoll_zur_version`,
  `test_changelog_beginnt_mit_der_basisversion`,
  `test_anwender_dokumentation_ist_aktuell`). Das Paket prüft damit
  die Versionsstände der Lieferung 0.2.8; nach seinem eigenen
  Kopfkommentar setzt der Prüfer bei jeder künftigen Lieferung genau
  `VERSION` und `VORGAENGER` neu. Nachweis ohne Paketänderung: In
  einer Wegwerf-Kopie außerhalb des Lieferumfangs mit
  `VERSION = "0.2.9"`, `VORGAENGER = "0.2.8"` laufen alle
  **76 Tests grün** – Versionsnummer, CHANGELOG-Fortlauf, Protokoll-
  Ablage und Doku-Begriffe der Lieferung 0.2.9 erfüllen die Prüfung
  also vollständig. Die 70 übrigen Tests (Funktion, Kopierpfad,
  Stände, Suche, Wiederherstellung, Echtzeit, Installation,
  Robustheit) laufen unter dem 0.2.9-Code unverändert grün.
- Kein Refactoring außerhalb der genannten Stellen.

An das neue Verhalten angepasste Bestandstests (Verhaltensänderung
durch den Auftrag, kein Funktionsverlust):

- `tests/test_engine.py::test_atomic_copy_failure_keeps_old_file`:
  Nach einem Dateifehler gilt jetzt die Wartezeitstaffel statt eines
  Sofortversuchs; der Test kürzt sie über `state_db.retry()` ab
  (entspricht „Erneut versuchen") und prüft unverändert Atomicität
  und Nachholen.
- `tests/test_engine_ueberwachung_2_1_3.py::test_settler_ueberlebt_fehler`:
  Die `enqueue_many`-Signatur bekam den Parameter `reset_fehler`; die
  Attrappe reicht Schlüsselwortargumente jetzt durch.

## 5. Offene Punkte

- **Basislauf und Abnahme mit `acceptance-0.2.9.zip`:** nachzuholen,
  sobald das Prüfer-Paket vorliegt (unverändert, mit
  `sha256sum -c acceptance/SHA256SUMS` aus dem `acceptance/`-Ordner).
- **Praxisnachweis (Anwender):** Datei ohne Leserecht ins Home legen
  (`sudo sh -c "echo test > $HOME/f1-test.txt && chmod 600 $HOME/f1-test.txt"`),
  übrige Änderungen laufen normal; nach ~2,5–2,6 h erscheint die
  Datei im Hinweis (Fenster + Leistensymbol); danach
  `sudo chown $USER ~/f1-test.txt` und „Erneut versuchen" → Datei
  wird gesichert, Hinweis verschwindet.
- Nicht Teil dieses Auftrags (unverändert eingeplant): F2 (Temp-Dateien
  im Versionsordner) als eigener Auftrag; B1 (Hinweis bei
  unvollständigem Durchlauf) für 0.3.0 – die Hinweis-Karte ist dafür
  vorbereitet.
