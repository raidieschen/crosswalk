# Abnahmeprotokoll 0.3.6 – Kein falscher Alarm „Übertragung hängt"

Version: **0.3.6** · Vorgänger: 0.3.5 · Auftrag: F5 (kein falscher
Alarm „Übertragung hängt") · Schema: 0.MINOR.PATCH (Beta)

Abnahmepaket `acceptance-0.3.6.zip`, Archiv-SHA-256 verifiziert:
`a6f35d41a32b905c17550b04c9686a63bd76c28c50aaf663545452c961169b1d`

## 1. Auftrag in einem Satz

Der Wächter soll nur noch dann „Übertragung hängt" melden, wenn
wirklich Arbeit anliegt und nichts mehr vorangeht – nicht nach einer
Ruhephase, nicht während der Wartezeit vor einem neuen Versuch und
nicht bei einer Datei, die noch geschrieben wird; der echte Hänger
bleibt mit unverändertem Hinweistext erkannt.

## 2. Basislauf gegen 0.3.5 (vor der Umsetzung)

Ausgeführt gegen das frisch entpackte Archiv
`Crosswalk-Quellcode-0.3.5.zip` mit der Abnahme 0.3.6
(`docs/abnahme-0.3.6/basislauf.txt`):

- **10 failed, 285 passed in 442.46s** – exakt das Soll.
- Verteilung der 10 roten Tests:
  - `test_abnahme_basis.py`: 6 (Version, Kommandozeile, Changelog ×2,
    Protokoll, Anwenderdokumentation – alle erwarten „0.3.6")
  - `test_abnahme_waechter.py`: 4 – genau die Fehlalarm-Fälle
    (`test_neue_datei_nach_ruhephase_kein_fehlalarm`,
    `test_mehrere_neue_dateien_nach_ruhephase_kein_fehlalarm`,
    `test_datei_in_wartezeit_kein_fehlalarm`,
    `test_datei_die_laenger_geschrieben_wird_kein_fehlalarm`)
- Die beiden Gegenproben
  (`test_echter_haenger_nach_ruhephase_wird_erkannt`,
  `test_haenger_bei_faelligem_neuversuch_wird_erkannt`) sind gegen
  0.3.5 **grün** – 0.3.5 meldet eher zu viel als zu wenig, wie im
  Auftrag angenommen.

## 3. Umsetzung

Drei Änderungen, alle lokal am Wächter bzw. an zwei
Lebenszeichen-Stellen. `SyncEngine._set_state(state, error="")`
bleibt der einzige Weg, den Zustand zu ändern; der Meldungstext des
Wächters ist wortgleich geblieben, nur die genannte Zahl nennt jetzt
die fälligen Dateien.

### 3.1 Nur fällige Arbeit zählt (Befund F5b, Wartezeit)

Neu `StateDB.faellig_count()` (state.py, direkt hinter
`pending_count_aktiv()`): zählt Aufträge, die jetzt bearbeitet werden
können – nicht geparkt UND (`naechster_versuch` ist leer ODER liegt
nicht in der Zukunft). Das Prädikat ist exakt dasselbe wie in
`peek_batch()` (0.2.9), sodass Wächter und Arbeiter denselben
Arbeitsbegriff teilen. Der Wächter (engine.py, `_watchdog`) fragt
jetzt `faellig_count()` statt `pending_count_aktiv()`.
`pending_count_aktiv()` und sämtliche Anzeigen sind unverändert;
INDEXING/CHECKING gelten wie bisher als Arbeit.

### 3.2 Uhr läuft erst ab Arbeitsbeginn (Befund F5a, Ruhephase)

Neuer Merker `SyncEngine._arbeit_seit` (nur der Wächter-Thread
schreibt ihn): Er wird gesetzt, sobald der Wächter erstmals fällige
Arbeit sieht, und gelöscht, sobald keine fällige Arbeit mehr anliegt,
der Zustand die Arbeitszustände verlässt, pausiert wird oder eine
Hänge-Meldung aktiv ist. Der Stillstand wird als

    still = jetzt − max(letztes_Lebenszeichen, arbeit_seit)

gemessen – eine Ruhephase vor Arbeitsbeginn zählt nicht mit, weil
`arbeit_seit` nie VOR dem Anliegen der Arbeit liegen kann.

### 3.3 Lebenszeichen beim Zurückstellen (Befund F5c)

Zwei zusätzliche `_progress_ping()`-Stellen:

1. Im `FileNotReadyError`-Zweig von `_flush_queue` direkt nach
   `state_db.requeue(item.id)` – eine Datei, die noch geschrieben
   wird, erzeugt so bei jedem erneuten Versuch ein Lebenszeichen.
2. Am Anfang von `_datei_fehlgeschlagen()` – ein abgeschlossener,
   gescheiterter Versuch ist ebenfalls ein Lebenszeichen. Der Aufruf
   steht bewusst VOR dem Sicherheitsnetz: Schlägt das Netz zu
   (10 verschiedene Dateien ohne Erfolg), bleibt dessen
   „Fehler"-Zustand bestehen – `_progress_ping()` deutet nur einen
   Wächter-Hänge-Alarm um (`_hang_reported`), niemals den
   Netz-Befund. Globale Zielfehler bleiben damit wie gefordert
   Sache des Sicherheitsnetzes, nicht des Wächters.

## 4. Gegenproben (Nachweis 5.1 des Auftrags)

Jede der drei Änderungen wurde einzeln auf einer Wegwerfkopie
rückgängig gemacht und die betreffenden Abnahmetests liefen dagegen
(`docs/abnahme-0.3.6/gegenproben.txt`):

| Rückgenommene Änderung | Ergebnis (erwartet: rot) | Laufzeit |
|---|---|---|
| 3.1 fällige Arbeit (`faellig_count` → `pending_count_aktiv` im Wächter) | `test_datei_in_wartezeit_kein_fehlalarm` **rot** | 22.85s |
| 3.2 Uhr ab Arbeitsbeginn (`max(_last_progress, _arbeit_seit)` → `_last_progress`) | `test_neue_datei_nach_ruhephase_kein_fehlalarm` **rot** und `test_mehrere_neue_dateien_nach_ruhephase_kein_fehlalarm` **rot** | 21.79s |
| 3.3 Lebenszeichen beim Zurückstellen (beide neuen `_progress_ping()` entfernt) | `test_datei_die_laenger_geschrieben_wird_kein_fehlalarm` **rot** | 15.40s |

Jede Änderung wird also von mindestens einem Abnahmetest einzeln
bewacht.

## 5. Weitere Nachweise

### 5.2 Die 0.2.8-Wächter-Tests bleiben grün

`acceptance/test_abnahme_kopierpfad.py` komplett: **7 passed in
28.29s** – darunter `test_grosse_datei_loest_keinen_haenger_alarm_aus`
(kein Fehlalarm bei großer Datei) und
`test_echter_haenger_wird_weiter_erkannt` (echter Hänger wird gemeldet
und heilt).

### 5.3 Projekttests, die altes Verhalten festigen

Geprüft: `tests/test_engine.py::test_watchdog_reports_hung_worker`
blockiert `_process` künstlich (10s) und verlangt Meldung („hängt")
plus Erholung. Er fixiert das Soll-Verhalten „echter Hänger wird
erkannt", nicht das alte Fehlverhalten, und bleibt ohne Anpassung
grün (Nachweis über den Projekttest-Lauf, Abschnitt 8). Kein
Projekttest musste für 0.3.6 angepasst werden; kein Test wurde
verändert.

### 5.4 Neue Wächter-Abnahme 3× nacheinander grün

`acceptance/test_abnahme_waechter.py` in drei aufeinanderfolgenden
Läufen: **6 passed in 93.67s / 6 passed in 92.99s / 6 passed in
92.32s** (Läufe 2–3: `docs/abnahme-0.3.6/waechter-lauf2-3.txt`).

## 6. Beobachtungen (kein Teil des Auftrags, keine Aktion)

- **Wiederholschleife beim Zurückstellen:** Eine Datei, die noch
  geschrieben wird, wird ans Ende der Liste gestellt und – ist sie
  die einzige offene Arbeit – sofort wieder versucht. Die Schleife
  ist durch das doppelte Ablesemuster der Größenprüfung auf etwa
  0,5 Sekunden pro Umlauf gebremst, greift nur lokal auf die Quelldatei
  zu (kein Netzlaufwerk-Zugriff, kein wiederholter Protokolleintrag
  dank Einmal-Meldung) und endet, sobald die Datei stabil ist.
  Eingestuft als zulässig, nicht als Dauerschleife ohne Bremse;
  unverändert zu 0.3.5.
- Der Wächter-Gehorsam gegenüber Pausieren ist unverändert: In der
  Pause läuft keine Uhr; nach „Fortsetzen" beginnt sie erst mit der
  nächsten anliegenden Arbeit neu (Merker wird in der Pause
  gelöscht).

## 7. Einwände

Keine. Die Abnahmetests wurden nicht verändert
(`sha256sum -c acceptance/SHA256SUMS` aus dem Ordner heraus: alle
Zeilen OK).

## 8. Testergebnisse

| Lauf | Ergebnis | Dauer |
|---|---|---|
| Basislauf 0.3.5 + Abnahme 0.3.6 | 10 failed (Soll: 6 Basis + 4 Wächter), 285 passed | 442.5s |
| Wächter-Abnahme, 3× nacheinander | je 6/6 grün | 93.7s / 93.0s / 92.3s |
| Gegenproben (3 Varianten) | je erwarteter Test rot | 22.9s / 21.8s / 15.4s |
| `test_abnahme_kopierpfad.py` | 7/7 grün | 28.3s |
| Vollabnahme 0.3.6 im Quellbaum | **295/295 grün** | 450.8s |
| Projekttests ohne Bildschirm | **268 grün, 2 übersprungen** (die beiden Bildschirm-Suiten überspringen sich selbst) | 224.1s |
| Bildschirm-Rauchtest | **34/34 grün** | 40.8s |
| Bildschirm-Belastungstest | **3/3 grün** | 100.3s |
| Vollabnahme aus dem entpackten Archiv | wird nach dem Packen geprüft; Ergebnis in der Übergabenachricht | – |

Die Ablage der Protokoll-Dateien: `docs/abnahme-0.3.6/`
(`basislauf.txt`, `waechter-lauf2-3.txt`, `gegenproben.txt`,
`vollabnahme-baum.txt`, `projekttests.txt`, `bildschirm.txt`).

## 9. Prüfsummen und Archiv

- Abnahmepaket: Archiv-SHA-256 verifiziert (Kopf dieses Protokolls);
  `sha256sum -c acceptance/SHA256SUMS` aus dem Ordner heraus: alle
  Dateien OK.
- Das Auslieferungs-Archiv `Crosswalk-Quellcode-0.3.6.zip` wird ohne
  Oberordner und ohne Cache-Dateien gebaut; der Beleg
  (`unzip -l … | grep -cE 'pytest-cache|__pycache__|\.pyc'` = 0), die
  Archiv-Prüfsumme und das Ergebnis der Vollabnahme aus der
  entpackten Fassung stehen in der Übergabenachricht.
