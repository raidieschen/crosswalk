# Abnahmeprotokoll Crosswalk 0.2.5

**Auftraggeber:** Stefan · **Prüfer:** Claude · **Entwickler:** Kimi
**Basis:** `Crosswalk-Quellcode-0.2.4.zip` (0.2.4 war abgenommen)
**Arbeitsauftrag:** `Arbeitsauftrag-0.2.5.md` – „Wiederherstellung"

**Teststand gesamt: 301 Tests grün – eigene Suite 228 (+1 übersprungen),
Oberfläche 21, Abnahme 52 (Basis 10, Echtzeit 11, Wiederherstellung 7,
Wiederherstellung-Baum 11, Stände 8, Robustheit 6).**

---

## Abnahme-Paket

`acceptance/` wurde vollständig durch das Archiv `acceptance-0.2.5.zip`
ersetzt (unverändert übernommen, nichts ergänzt, nichts geändert, keine
Cache-Dateien, kein `acceptance/README.md`). Nachweis aus dem Ordner
`acceptance/` heraus:

```
$ cd acceptance && sha256sum -c SHA256SUMS
test_abnahme_basis.py: OK
test_abnahme_echtzeit.py: OK
test_abnahme_robustheit.py: OK
test_abnahme_staende.py: OK
test_abnahme_wiederherstellung.py: OK
test_abnahme_wiederherstellung_baum.py: OK
```

Diff zur Vorgänger-Fassung: `test_abnahme_wiederherstellung_baum.py` ist
neu (11 Tests zu Abschnitt 1b/2); in `test_abnahme_basis.py` ändern sich
nur Kopfzeile sowie `VERSION = "0.2.5"` und `VORGAENGER = "0.2.4"`; die
vier übrigen Dateien sind byte-identisch. Einwände gegen die gestellten
Tests: keine – alle Abnahmetests sind unverändert und grün.

## Basislauf gegen 0.2.4 (vor Arbeitsbeginn)

Befehl: `pytest acceptance/ -q` gegen die ausgelieferte 0.2.4 mit dem
neuen Abnahme-Paket. Ergebnis: **17 rot, 24 grün – exakt die im
Arbeitsauftrag erwarteten 17** (6 in `test_abnahme_basis.py`, alle 11
neuen in `test_abnahme_wiederherstellung_baum.py`). Keine Abweichung vom
erwarteten Basisbild, daher keine Vorab-Meldung.

Rote Tests im Basislauf (erwartet):

- `test_abnahme_basis.py`: `test_versionsnummer_ist_die_neue`,
  `test_version_aus_der_kommandozeile`, `test_changelog_ist_fortlaufend`,
  `test_abnahmeprotokoll_zur_version`,
  `test_changelog_beginnt_mit_der_basisversion`,
  `test_anwender_dokumentation_ist_aktuell`
- `test_abnahme_wiederherstellung_baum.py`: alle 11 Tests (die
  Schnittstellen `wiederherstellung_inhalt`, `wiederherstellung_programmdaten`,
  `wiederherstellung_staende`, `wiederherstellen` und `BaumEintrag`
  existierten in 0.2.4 noch nicht)

---

## Abschnitt 1 – Der Reiter „Wiederherstellung"

**War in 0.2.4 schon:** Der Reiter existierte als „Zeitleiste" mit
Flachliste; `restore_version` als Schreibweg mit dconf-Sperre;
Wiederherstellen einzelner Stände in die Quelle (die Überwachung
versioniert dabei den bisherigen Stand – Umkehrbarkeit war damit
grundsätzlich gegeben).

**Neu umgesetzt:**

- **1a – Name.** Der Reiter heißt in der Leiste „Wiederherstellung"
  (`crosswalk/gui/window.py`), das Tray-Menü sagt „Wiederherstellung
  öffnen" (`crosswalk/gui/tray.py`), README und die Erläuterungszeile
  auf der Seite selbst sind angepasst. Interne Bezeichner bleiben
  unverändert (Seitenschlüssel `zeitleiste`, Klasse `TimelinePage`,
  DB-Funktionen) – ausdrücklich erlaubt, kein Refactoring.
- **1b – Ordnerbaum.** Manuell aufgebauter, faul geladener Baum
  (`Gtk.ListBox` mit Einrückung und Aufklapp-Pfeilen; Kind laden =
  genau ein Hintergrund-Aufruf `wiederherstellung_inhalt(rel)`).
  Wurzel = normale Ordner und Dateien, Ordner zuerst, beide
  alphabetisch. Genau EIN Knoten „Programmdaten" ganz am Ende,
  zugeklappt; er enthält die Bausteine als Aggregat-Einträge und die
  versteckten Wurzel-Einträge. Baustein-Dateien erscheinen nur im
  Baustein, nicht zusätzlich als versteckte Dateien. Jede Datei trägt
  eine Zustands-Zusatzzeile („gesichert", „gesichert · 3 ältere
  Stände", „gelöscht – im Papierkorb"). Gelöschte Dateien stehen
  abgesetzt (gedimmt, Papierkorb-Symbol) an ihrem ursprünglichen Ort;
  Ordner, die nur noch Gelöschtes enthalten, bleiben sichtbar.
- **1c – Rechte Seite.** Bei gesicherten Dateien zuerst „Aktueller
  Stand auf dem NAS", darunter ältere Stände und Papierkorb-Einträge,
  neueste zuerst; Papierkorb-Zeilen sind mit „Im Papierkorb ·"
  gekennzeichnet. Datumsformat überall `18.11.2026 23:38`.
- **1d – Suche.** Findet jede Datei (gesicherte, gelöschte,
  versteckte, Baustein-Dateien) im Speicher der Zustandsdatenbank –
  ohne das Netzlaufwerk zu berühren. Form gemäß Vorgabe des
  Auftraggebers: **Trefferliste mit dem Ort der Datei** (Pfadangabe
  in der zweiten Zeile); ein Klick wählt die Datei und zeigt ihre
  Stände rechts. Begründung gegenüber den Alternativen (Baum
  aufklappen / Filter im Baum): Die Trefferliste beantwortet die
  eigentliche Frage „wo liegt die Datei und welche Stände gibt es"
  mit einem Klick und bleibt bei 100.000 Dateien so schnell wie die
  übrigen Aufrufe (Messwerte unter Abschnitt 2); ein
  vollständig aufgeklappter Baum widerspräche dem faulen Laden (2a).
- **1e – Wiederherstellen.** Knopf „Wiederherstellen", Ziel immer der
  ursprüngliche Ort, kein Zielort-Feld und kein Zielort-Dialog.
  Bestätigung in zwei Varianten – lokal vorhanden: „Die Datei wird
  durch den Stand vom … ersetzt. Der jetzige Stand bleibt als älterer
  Stand erhalten." / lokal fehlend: „Die Datei wird an ihrem
  ursprünglichen Ort wiederhergestellt." Danach Erfolgsmeldung
  (Toast) und die Ansicht lädt sich neu.

**Abweichungen:** keine inhaltlichen. Technischer Hinweis: In der
Entwicklungs-Sandbox (libadwaita 1.2.2) erscheinen die
Bestätigungsdialoge über den Kompatibilitäts-Fallback
`Adw.MessageDialog` (GTK-Warnung „mapped without a transient parent",
rein kosmetisch); auf dem Zielsystem (libadwaita ≥ 1.5) läuft derselbe
Code als `Adw.AlertDialog` mit Elternfenster. Betrifft die ganze App,
nicht nur diesen Auftrag.

## Abschnitt 2 – Schnittstellen

**Neu umgesetzt** (die Oberfläche nutzt ausschließlich diese):

```python
wiederherstellung_inhalt(ordner: str = "") -> list[BaumEintrag]
wiederherstellung_programmdaten() -> list[BaumEintrag]
wiederherstellung_staende(rel: str) -> list[VersionInfo]  # kind="aktuell" zuerst
wiederherstellen(rel: str, stand: VersionInfo) -> list[str]
```

`BaumEintrag` trägt die geforderten Felder: `name`, `rel`, `typ`
(`"ordner"` / `"datei"` / `"programmdaten"`), `gesichert`, `staende`,
`papierkorb`, `satz`.

**Notwendige Ergänzung (Abweichung mit Begründung):** eine fünfte
Schnittstelle `wiederherstellung_suche(begriff: str) -> list[BaumEintrag]`.
Abschnitt 1d verlangt „Die Suche findet jede Datei" – mit nur den vier
genannten Schnittstellen müsste die Oberfläche dafür den gesamten Baum
Ordner für Ordner laden, was dem faulen Laden (1b) und dem Verbot von
Netzlaufwerk-Zugriffen beim Blättern (2a) widerspricht. Die Suche liest
wie alle anderen Schnittstellen nur die Zustandsdatenbank und liefert
Treffer in derselben `BaumEintrag`-Form (mit Satz-Faltung, siehe
Abschnitt 3a).

- **2a – kein NAS-Zugriff beim Blättern.** Alle vier (fünf)
  Schnittstellen lesen ausschließlich die Zustandsdatenbank;
  `.crosswalk` wird nie als Eintrag geliefert. Ein Zugriff auf den
  Sicherungsordner passiert erst beim eigentlichen Wiederherstellen
  (`restore_version`) sowie bei der Erreichbarkeitsprüfung für die
  Zustandsanzeige. Die Abnahmetests `…_baum.py` prüfen 2a mit
  nicht erreichbarem Ziel.
- **2b – Messung.** 100.002 Dateien (98 Wurzel-Ordner plus ein Ordner
  mit 5.000 Einträgen) und 2.000 Stände, direkt in der
  Zustandsdatenbank; gemessen wird das Lesen für die Oberfläche.
  Ziel: jeder Aufruf unter einer Sekunde – **erreicht, langsamster
  Aufruf 427,6 ms**:

  ```
  wiederherstellung_inhalt('')  [Wurzel]            427.6 ms  (100 Eintraege)
  wiederherstellung_inhalt('grossordner')  [5.000]  220.6 ms  (5000 Eintraege)
  wiederherstellung_programmdaten()                 247.1 ms  (2 Eintraege)
  wiederherstellung_staende('…/datei-000004.txt')    97.5 ms  (2 Eintraege)
  wiederherstellung_suche('datei-004')              242.3 ms  (1000 Eintraege)
  wiederherstellung_suche('grossordner')            247.1 ms  (5000 Eintraege)
  Zweitaufruf inhalt('grossordner')                 215.0 ms  (5000 Eintraege)

  Dateien insgesamt: 100002, Staende: 2000
  Langsamster Aufruf: 427.6 ms – Ziel < 1000 ms: ERREICHT
  ```

  Ohne Optimierung lag die Wurzel-Abfrage bei 2.704 ms: Die
  Baustein-Zuordnung (`wurzeln_des_bausteins`) wurde pro Datei und
  Baustein neu berechnet – bei vier Standard-Bausteinen und 100.000
  Dateien über 1,2 Millionen Aufrufe. Jetzt wird die Zuordnung einmal
  als Matcher aufbereitet (inkl. Vorfilter über das erste Pfadstück)
  und für alle Auswertungen desselben Aufrufs weitergereicht.
  Gemessen auf der Entwicklungs-Sandbox; auf dem Zielsystem mit
  SSD und weniger Hintergrundlast liegen die Werte erfahrungsgemäß
  darunter – die Größenordnung (deutlich unter einer Sekunde) ist
  die Aussage.
- **2c – Bestandsschutz.** `timeline_files()` und `datei_staende()`
  bleiben erhalten und unverändert; `restore_version` bleibt der
  einzige Schreibweg – auch `wiederherstellen()` schreibt
  ausschließlich darüber, die dconf-Sperre (`.config/dconf/user` nur
  über den Baustein mit dconf-Abzug) gilt unverändert und ist durch
  einen eigenen Test abgedeckt.

## Abschnitt 3 – Datenbanken nur als Satz

**Neu umgesetzt:**

- **3a – Anzeige.** `-wal`-/`-shm`-/`-journal`-Dateien erscheinen
  nicht als eigene Einträge, wenn die Hauptdatei im selben Ordner
  existiert (Faltung in allen Schnittstellen inkl. Suche und
  Papierkorb). Die Hauptdatei trägt die Begleiter im Feld `satz`;
  ihre Zusatzzeile sagt „Programm-Datenbank".
- **3b – Wiederherstellung des Satzes** in `wiederherstellen()`:
  Hauptdatei = gewählter Stand; `-wal`/`-journal` = ältester Stand
  mit Stempel ≥ Stempel der Hauptdatei, sonst aktueller Stand auf dem
  Netzlaufwerk, sonst lokale Entfernung; `-shm` wird nie zurückgeholt,
  sondern lokal entfernt (SQLite baut sie neu auf); beim aktuellen
  Stand kommen alle Satzdateien aus dem aktuellen Stand. Rückgabe =
  Liste aller betroffenen Pfade. Alle Teilregeln sind durch eigene
  Tests abgedeckt (Stand-Wahl, Fallback, Fehlfall, `-shm` auch beim
  aktuellen Stand).
- **3c – Programm schließen (Vorschlag, wie gewählt umgesetzt).**
  Kein Prozess-Scanning. Der Hinweis nennt das Programm, soweit es
  sich zuverlässig aus dem Ort der Datei ableiten lässt: bei Flatpak
  aus `.var/app/<id>/…` die Kennung (z. B. „org.beispiel.App"), sonst
  der erste versteckte Ordner im Weg (z. B. „.thunderbird" →
  „thunderbird"); lässt sich nichts ableiten, steht der allgemeine
  Satz. Der Hinweis steht dauerhaft unter der Stände-Liste jeder
  Programm-Datenbank und zusätzlich im Bestätigungsdialog:
  „Das ist eine Programm-Datenbank. Crosswalk holt alle dazugehörigen
  Dateien gemeinsam zurück – das Programm muss dabei geschlossen
  sein, sonst überschreibt es den wiederhergestellten Stand sofort
  wieder." Begründung gegen Prozess-Scanning: Es wäre ohnehin nur
  eine Momentaufnahme (das Programm kann eine Sekunde später
  starten), es bräuchte Rechte zum Lesen fremder Prozesse, und es
  erzeugt falsche Sicherheit („war zu" ≠ „bleibt zu"). Der Hinweis
  zur richtigen Zeit am richtigen Ort ist die ehrliche Lösung.
- **3d – Grenze und Vorschlag (nicht umgesetzt, wie gefordert).**
  Grenze: Außerhalb von Bausteinen werden Hauptdatei und `-wal` nicht
  im selben Moment gesichert – jede Datei wandert einzeln durch die
  Überwachung; ein Satz-Stand ist deshalb nur näherungsweise
  zeitgleich. Beim Zurückholen eines älteren Hauptstands kann der
  dazugehörige `-wal`-Stand um Sekunden versetzt sein; SQLite wertet
  das Journal beim nächsten Start aus, ein künstlich „gleicher"
  Stempel würde daran nichts ändern. Vorschlag für 0.3.0: **Signal
  als Baustein** (gemeinsamer Stempel über alle Dateien des
  Programms, gedrosselte Sicherung nach der bestehenden
  Baustein-Regel). Bausteine sichern ihren Bestand als zusammenhängenden
  Stand mit einem Stempel – genau die Eigenschaft, die der Satz-Regel
  fehlt; damit wären Signal-Datenbanken (und ebenso andere Programme
  mit WAL-Datenbanken) punktgenau statt näherungsweise zeitgleich
  gesichert und wiederherstellbar. Nicht Bestandteil dieser Version.

## Abschnitt 4 – Ladeanzeige, die man nicht übersieht

**Neu umgesetzt** (die Seite hat vier Zustände, nie eine leere Liste):

- **4a – Laden.** Mittig groß: Laufkreis (48 px) mit „Sicherung wird
  gelesen …". Kein modales Fenster, die Reiterleiste bleibt
  erreichbar. Ein eigener Oberflächen-Test weist nach, dass die
  Anzeige unmittelbar nach dem Aufruf sichtbar ist, während der
  Hintergrundfaden noch läuft.
- **4b – Beruhigung.** Nach etwa drei Sekunden erscheint ergänzend:
  „Das kann bei einer großen Sicherung einen Moment dauern. Du kannst
  inzwischen zu einem anderen Reiter wechseln."
- **4c – Leere und Fehler in derselben großen Darstellung.**
  „Noch nichts gesichert" (mit dem Hinweis, dass neue Dateien von
  selbst hier auftauchen, sobald sie gesichert sind) und
  „Sicherungsordner nicht erreichbar" („Prüfe, ob das Netzlaufwerk
  verbunden ist. Sobald es wieder da ist, liest Crosswalk die
  Sicherung von selbst neu ein.") mit Knopf „Erneut versuchen".

## Abschnitt 5 – README und Bildschirmfotos

- README: Kapitel „Wiederherstellung" (acht Sätze, keine
  Fachbegriffe), dazu alle Erwähnungen des alten Reiternamens
  angepasst (Überblickstabelle, Baustein-Hinweis, Reiter-Überblick,
  Paketname in der Installationsanleitung). Die ARCHITEKTUR
  beschreibt die vier (fünf) Schnittstellen, die Zustände der Seite
  und den Satz-Umgang.
- Bildschirmfotos unter `docs/abnahme-0.2.5/`:

  | Datei | zeigt |
  |---|---|
  | `01-ladeanzeige.png` | 4a: „Sicherung wird gelesen …" während des Ladens |
  | `02-baum-wurzel.png` | 1b: Wurzel – Ordner zuerst, „Programmdaten" am Ende, zugeklappt |
  | `03-programmdaten-aufgeklappt.png` | 1b: Bausteine/versteckte Dateien im Knoten |
  | `04-unveraenderte-datei.png` | 1c: „Aktueller Stand auf dem NAS", Zustandszeilen |
  | `05-geloeschte-datei.png` | 1b/1c: abgesetzt am Originalort, Papierkorb gekennzeichnet |
  | `06-datenbank-hinweis.png` | 3a/3c: Satz als ein Eintrag, Hinweis unten |
  | `07a-dialog-ersetzen.png` | 1e: Variante „lokal vorhanden" |
  | `07b-dialog-ursprungsort.png` | 1e: Variante „lokal fehlend" |
  | `08-sicherungsordner-nicht-erreichbar.png` | 4c: große Fehlerdarstellung mit Hinweis |

## Abschnitt 6 – Abnahme

1. `acceptance/` ersetzt und per sha256 nachgewiesen – siehe oben
   („Abnahme-Paket"). Geändert gegenüber 0.2.4 wie im Auftrag
   angekündigt: `test_abnahme_basis.py` (Version/Vorgänger), neu
   `test_abnahme_wiederherstellung_baum.py` (11 Tests), Rest
   byte-identisch.
2. Basislauf gegen 0.2.4: 17 rot wie erwartet – siehe oben.
3. Endstand: **`tests/` 228 grün (+1 übersprungen), `acceptance/`
   52 grün, Oberflächen-Tests 21 grün** – vollständige Ausgaben im
   Anhang. Die vier geforderten eigenen Oberflächen-Tests:
   `test_reiter_heisst_wiederherstellung`,
   `test_ladeanzeige_sichtbar_waehrend_ladens`,
   `test_programmdaten_knoten_zugeklappt`,
   `test_wiederherstellen_ohne_zielort_dialog` (beide
   Dialog-Varianten; der Test rüstet jeden Datei-Auswahldialog mit
   einer Falle aus – fiele einer auf, schlüge der Test fehl).

Eigene Tests insgesamt: 13 neue Engine-Tests (`tests/test_0_2_5.py` –
Sortierung, Programmdaten-Knoten, Gelöschte am Ort, Stände-Reihenfolge,
Satz-Faltung, `-wal`-Stand-Wahl, Fallbacks, `-shm`-Regel, dconf-Sperre,
Umkehrbarkeit, Suche) plus 4 neue Oberflächen-Tests.

## Abschnitt 7 – Ausdrücklich nicht Bestandteil

Nicht angefasst: ganze Ordner auf einmal wiederherstellen,
Zeitpunkt-Ansicht, Begrenzung der Stände innerhalb von 24 Stunden,
Signal als Baustein (Vorschlag unter 3d), Sicherung/Löschen/
Aufbewahrung. Der Gesamt-Wiederherstellungs-Assistent (frisches
Gerät) bleibt unverändert.

---

## Testausgaben (vollständig)

### Eigene Suite (headless)

```
$ PYTHONPATH=. python3 -m pytest tests/ -v
============================= test session starts ==============================
platform linux -- Python 3.12.12, pytest-9.2.0, pluggy-1.7.0 -- /usr/local/bin/python3
cachedir: .pytest_cache
rootdir: /mnt/agents/output/Crosswalk
plugins: anyio-4.9.0
collecting ... collected 228 items / 1 skipped

tests/test_0_2_3.py::test_mindestbestand_juengster_stand_bleibt_immer PASSED [  0%]
tests/test_0_2_3.py::test_mindestbestand_haelt_keine_zusaetzlichen_staende_fest PASSED [  0%]
tests/test_0_2_3.py::test_mindestbestand_geloeschter_dateien_endet_mit_papierkorb PASSED [  1%]
tests/test_0_2_3.py::test_mindestbestand_bei_abgeschalteter_ausduennung PASSED [  1%]
tests/test_0_2_3.py::test_parse_stempel_akzeptiert_kollisions_suffix PASSED [  2%]
tests/test_0_2_3.py::test_kollisions_staende_in_der_zeitleiste PASSED    [  2%]
tests/test_0_2_3.py::test_ausduennen_kollisions_suffix_jüngster_des_tages PASSED [  3%]
tests/test_0_2_3.py::test_papierkorb_kollisions_suffix_laeuft_ab PASSED  [  3%]
tests/test_0_2_3.py::test_baustein_stichtage_mit_kollisions_suffix PASSED [  3%]
tests/test_0_2_3.py::test_fehlgeschlagener_pflegelauf_wird_gesperrt PASSED [  4%]
tests/test_0_2_3.py::test_pflegelauf_sperre_uebersteht_neustart PASSED   [  4%]
tests/test_0_2_4.py::test_datei_nachweislich_weg_drei_antworten PASSED   [  5%]
tests/test_0_2_4.py::test_unvollstaendiger_durchlauf_ersetzt_uebertragungsliste_nicht PASSED [  5%]
tests/test_0_2_4.py::test_lesefehler_im_versionen_durchlauf_ersetzt_nichts PASSED [  6%]
tests/test_0_2_4.py::test_nachweislich_verschwundene_datei_gilt_weiterhin_als_weg PASSED [  6%]
tests/test_0_2_4.py::test_direktpruefung_rettet_stand_wenn_datei_doch_noch_da PASSED [  7%]
tests/test_0_2_4.py::test_direktpruefung_nicht_pruefbar_rettet_stand PASSED [  7%]
tests/test_0_2_4.py::test_direktpruefung_wirklich_geloescht_stand_faellt PASSED [  7%]
tests/test_0_2_4.py::test_pflegelauf_laeuft_trotz_lesefehler_normal_zu_ende PASSED [  8%]
tests/test_0_2_4.py::test_loeschauftrag_verworfen_wenn_quelle_vorhanden PASSED [  8%]
tests/test_0_2_4.py::test_loeschauftrag_verworfen_wenn_quelle_symlink PASSED [  9%]
tests/test_0_2_4.py::test_loeschauftrag_verworfen_wenn_quelle_nicht_pruefbar PASSED [  9%]
tests/test_0_2_4.py::test_echte_loeschung_wandert_weiter_in_den_papierkorb PASSED [ 10%]
tests/test_0_2_5.py::test_baum_sortierung_ordner_zuerst_alphabetisch PASSED [ 10%]
tests/test_0_2_5.py::test_baum_wurzel_ohne_versteckte_programmdaten_mit_versteckten PASSED [ 10%]
tests/test_0_2_5.py::test_geloeschte_datei_und_leerer_ordner_bleiben_sichtbar PASSED [ 11%]
tests/test_0_2_5.py::test_staende_aktuell_zuerst_dann_neueste_zuerst PASSED [ 11%]
tests/test_0_2_5.py::test_satz_faltung_nur_mit_hauptdatei PASSED         [ 12%]
tests/test_0_2_5.py::test_satz_wiederherstellung_waehlt_passenden_wal_stand PASSED [ 12%]
tests/test_0_2_5.py::test_satz_wal_ohne_stand_faellt_auf_aktuell_zurueck PASSED [ 13%]
tests/test_0_2_5.py::test_satz_wal_ganz_ohne_bestand_wird_lokal_entfernt PASSED [ 13%]
tests/test_0_2_5.py::test_satz_shm_wird_nie_zurueckgeholt PASSED         [ 14%]
tests/test_0_2_5.py::test_wiederherstellen_dconf_sperre_gilt_weiter PASSED [ 14%]
tests/test_0_2_5.py::test_wiederherstellen_gewoehnliche_datei_umkehrbar PASSED [ 14%]
tests/test_0_2_5.py::test_suche_findet_jede_datei_mit_pfad PASSED        [ 15%]
tests/test_0_2_5.py::test_suche_faltet_datenbank_satze PASSED            [ 15%]
tests/test_activity.py::test_snapshot_enthaelt_gerade_eben_felder PASSED [ 16%]
tests/test_activity.py::test_gesichert_aktion_mit_groesse PASSED         [ 16%]
tests/test_activity.py::test_neueste_aktion_oben PASSED                  [ 17%]
tests/test_activity.py::test_aelterer_stand_aktion PASSED                [ 17%]
tests/test_activity.py::test_papierkorb_aktion PASSED                    [ 17%]
tests/test_activity.py::test_ringpuffer_maximal_50 PASSED                [ 18%]
tests/test_activity.py::test_uebersprungen_nur_einmal_je_datei PASSED    [ 18%]
tests/test_activity.py::test_durchsatz_fenster_gleitet PASSED            [ 19%]
tests/test_activity.py::test_vorgang_zeile_setzen_und_loeschen PASSED    [ 19%]
tests/test_bausteine_0_2_2.py::test_journal_muster_stehen_in_allen_bausteinen PASSED [ 20%]
tests/test_bausteine_0_2_2.py::test_journaldateien_werden_nicht_uebertragen PASSED [ 20%]
tests/test_bausteine_0_2_2.py::test_flatpak_programme_schliessen_log_dateien_aus PASSED [ 21%]
tests/test_bausteine_0_2_2.py::test_eigene_ausschluesse_gelten_innerhalb_der_bausteine PASSED [ 21%]
tests/test_bausteine_0_2_2.py::test_standard_ausschluesse_gelten_nicht_innerhalb_der_bausteine PASSED [ 21%]
tests/test_bausteine_0_2_2.py::test_erste_uebertragung_geht_sofort PASSED [ 22%]
tests/test_bausteine_0_2_2.py::test_zweite_aenderung_kommt_nachlaufend_aber_sicher PASSED [ 22%]
tests/test_bausteine_0_2_2.py::test_dokumente_werden_nicht_gedrosselt PASSED [ 23%]
tests/test_bausteine_0_2_2.py::test_gruppe_wird_gemeinsam_gedrosselt_und_gesichert PASSED [ 23%]
tests/test_bausteine_0_2_2.py::test_intervall_null_schaltet_die_drossel_ab PASSED [ 24%]
tests/test_dconf.py::test_gruppe_user_und_abzug_von_beiden_seiten PASSED [ 24%]
tests/test_dconf.py::test_thunderbird_gruppen_bleiben_profilbezogen PASSED [ 25%]
tests/test_dconf.py::test_abzug_frisch_und_gleicher_stempel PASSED       [ 25%]
tests/test_dconf.py::test_wiederherstellung_nutzt_abzug_des_gewaehlten_stands PASSED [ 25%]
tests/test_dconf.py::test_wiederherstellung_ohne_abzug_meldet_ehrlich PASSED [ 26%]
tests/test_dconf.py::test_wiederherstellung_dconf_fehlschlag_ist_klarer_fehler PASSED [ 26%]
tests/test_engine.py::test_new_and_modified_files_sync PASSED            [ 27%]
tests/test_engine.py::test_versionierung_behaelt_neuere_staende PASSED   [ 27%]
tests/test_engine.py::test_ausduennen_zeitstaffelung PASSED              [ 28%]
tests/test_engine.py::test_delete_type1_keeps_target PASSED              [ 28%]
tests/test_engine.py::test_delete_type2_moves_to_trash PASSED            [ 28%]
tests/test_engine.py::test_exclusions PASSED                             [ 29%]
tests/test_engine.py::test_offline_replay_priority PASSED                [ 29%]
tests/test_engine.py::test_trash_purge PASSED                            [ 30%]
tests/test_engine.py::test_restore_from_version PASSED                   [ 30%]
tests/test_engine.py::test_synology_drive_in_default_excludes PASSED     [ 31%]
tests/test_engine.py::test_internal_data_dir_never_synced PASSED         [ 31%]
tests/test_engine.py::test_watchdog_reports_hung_worker PASSED           [ 32%]
tests/test_engine.py::test_startup_logs_target PASSED                    [ 32%]
tests/test_engine.py::test_reveal_in_file_manager_reports_result PASSED  [ 32%]
tests/test_engine.py::test_reveal_in_file_manager_fallback PASSED        [ 33%]
tests/test_engine.py::test_reveal_in_file_manager_timeout PASSED         [ 33%]
tests/test_engine.py::test_atomic_copy_leaves_no_temp_or_half_file PASSED [ 34%]
tests/test_engine.py::test_atomic_copy_failure_keeps_old_file PASSED     [ 34%]
tests/test_engine.py::test_mount_guard_blocks_writes PASSED              [ 35%]
tests/test_engine.py::test_unfinished_file_is_not_copied PASSED          [ 35%]
tests/test_engine.py::test_delete_guard_trips_and_allow PASSED           [ 35%]
tests/test_engine.py::test_delete_guard_cancel_drops_pending PASSED      [ 36%]
tests/test_engine.py::test_per_file_log_is_debug_only PASSED             [ 36%]
tests/test_engine.py::test_queued_excluded_items_are_skipped PASSED      [ 37%]
tests/test_engine.py::test_scan_orders_visible_files_first PASSED        [ 37%]
tests/test_engine.py::test_stale_temp_files_are_cleaned_up PASSED        [ 38%]
tests/test_engine.py::test_purge_trash_uses_stamp_not_mtime PASSED       [ 38%]
tests/test_engine.py::test_purge_trash_keeps_entries_without_stamp PASSED [ 39%]
tests/test_engine.py::test_deleted_folder_is_removed_at_target PASSED    [ 39%]
tests/test_engine.py::test_full_scan_detects_delete_while_stopped PASSED [ 39%]
tests/test_engine.py::test_full_scan_never_deletes_engine_temp_files PASSED [ 40%]
tests/test_engine.py::test_delete_guard_ignores_temp_file_saves PASSED   [ 40%]
tests/test_engine.py::test_delete_guard_limit_uses_target_file_count PASSED [ 41%]
tests/test_engine.py::test_delete_guard_window_slides PASSED             [ 41%]
tests/test_engine.py::test_delete_guard_trips_on_real_deletes_in_window PASSED [ 42%]
tests/test_engine.py::test_events_do_not_spawn_thread_per_file PASSED    [ 42%]
tests/test_engine.py::test_observer_restart_when_dead PASSED             [ 42%]
tests/test_engine.py::test_orphan_versions_are_purged PASSED             [ 43%]
tests/test_engine.py::test_default_excludes_are_precise PASSED           [ 43%]
tests/test_engine.py::test_default_excludes_extended_home_scenario PASSED [ 44%]
tests/test_engine_2_1_3.py::test_regulaerer_abgleich_braucht_das_ziel_nicht PASSED [ 44%]
tests/test_engine_2_1_3.py::test_geaenderte_datei_wird_lokal_erkannt PASSED [ 45%]
tests/test_engine_2_1_3.py::test_nur_geaenderte_zeit_wird_erkannt PASSED [ 45%]
tests/test_engine_2_1_3.py::test_alt_eintrag_ohne_groesse_zeit_wird_beim_tiefenabgleich_ergaenzt PASSED [ 46%]
tests/test_engine_2_1_3.py::test_datei_ohne_eintrag_wird_eingereiht_aber_nicht_still_adoptiert PASSED [ 46%]
tests/test_engine_2_1_3.py::test_loescherkennung_gegen_uebertragungsliste PASSED [ 46%]
tests/test_engine_2_1_3.py::test_ausgeschlossenes_bleibt_auch_bei_loescherkennung_verschont PASSED [ 47%]
tests/test_engine_2_1_3.py::test_warteschlange_wird_mitten_im_abgleich_abgearbeitet PASSED [ 47%]
tests/test_engine_2_1_3.py::test_start_zeigt_sofort_pruefen_statt_gestoppt PASSED [ 48%]
tests/test_engine_2_1_3.py::test_erster_start_zeigt_indizierung PASSED   [ 48%]
tests/test_engine_2_1_3.py::test_letzte_uebertragung_uebersteht_neustart PASSED [ 49%]
tests/test_engine_2_1_3.py::test_ohne_uebertragung_bleibt_anzeige_ehrlich_leer PASSED [ 49%]
tests/test_engine_2_1_3.py::test_sync_now_meldet_laufenden_abgleich PASSED [ 50%]
tests/test_engine_2_1_3.py::test_markierung_und_absturzprotokoll PASSED  [ 50%]
tests/test_engine_2_1_3.py::test_liegengebliebene_markierung_wird_gemeldet PASSED [ 50%]
tests/test_engine_2_1_3.py::test_versionen_index_liest_nur_baustein_unterordner PASSED [ 51%]
tests/test_engine_2_1_3.py::test_list_versions_liest_nur_den_unterordner PASSED [ 51%]
tests/test_engine_selection.py::test_cache_erzeugt_keine_ereignisse PASSED [ 52%]
tests/test_engine_selection.py::test_beobachtungspunkte_nur_auswahl PASSED [ 52%]
tests/test_engine_selection.py::test_verstecktes_in_sichtbarem_ordner_kommt_mit PASSED [ 53%]
tests/test_engine_selection.py::test_gruppe_bekommt_identischen_stempel PASSED [ 53%]
tests/test_engine_selection.py::test_gruppe_ueber_ereignis_pfad PASSED   [ 53%]
tests/test_engine_selection.py::test_gruppe_vereinigung_alle_fuenf_dateien PASSED [ 54%]
tests/test_engine_selection.py::test_gruppenstempel_in_baustein_staenden PASSED [ 54%]
tests/test_engine_selection.py::test_baustein_wiederherstellen PASSED    [ 55%]
tests/test_engine_selection.py::test_neuer_ordner_hinweis_ueber_schwelle PASSED [ 55%]
tests/test_engine_selection.py::test_neuer_ordner_nicht_sichern PASSED   [ 56%]
tests/test_engine_selection.py::test_abgewaehlte_zieldaten_sind_keine_loeschungen PASSED [ 56%]
tests/test_engine_selection.py::test_abwahl_eines_ordners_loescht_nichts PASSED [ 57%]
tests/test_engine_selection.py::test_loeschung_IN_der_auswahl_funktioniert_weiter PASSED [ 57%]
tests/test_engine_selection.py::test_cleanup_raeumt_genau_die_altlasten_weg PASSED [ 57%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_ok_im_normallauf PASSED [ 58%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_ausgefallen_ohne_observer PASSED [ 58%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_eingeschraenkt_mit_fehlstellen PASSED [ 59%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_ok_ohne_quelle PASSED [ 59%]
tests/test_engine_ueberwachung_2_1_3.py::test_fuenf_minuten_takt_bei_einschraenkung PASSED [ 60%]
tests/test_engine_ueberwachung_2_1_3.py::test_normaler_takt_ohne_einschraenkung PASSED [ 60%]
tests/test_engine_ueberwachung_2_1_3.py::test_neuversuch_nach_gescheitertem_aufbau PASSED [ 60%]
tests/test_engine_ueberwachung_2_1_3.py::test_resync_ohne_neustart_schleife PASSED [ 61%]
tests/test_engine_ueberwachung_2_1_3.py::test_settler_ueberlebt_fehler PASSED [ 61%]
tests/test_engine_ueberwachung_2_1_3.py::test_overflow_stoesst_abgleich_an PASSED [ 62%]
tests/test_engine_ueberwachung_2_1_3.py::test_befund_6_electron_caches_ausgeschlossen PASSED [ 62%]
tests/test_engine_ueberwachung_2_1_3.py::test_befund_6_auswahl_frage_live PASSED [ 63%]
tests/test_m3_migration.py::test_alte_standardliste_wird_automatisch_ersetzt PASSED [ 63%]
tests/test_m3_migration.py::test_nutzerliste_mit_relikten_bleibt_und_merkt_hinweis PASSED [ 64%]
tests/test_m3_migration.py::test_nutzerliste_ohne_relikte_bekommt_keinen_hinweis PASSED [ 64%]
tests/test_m3_migration.py::test_aktuelle_liste_loest_nichts_aus PASSED  [ 64%]
tests/test_m3_migration.py::test_hinweis_flag_bleibt_nach_speichern_erhalten PASSED [ 65%]
tests/test_m3_migration.py::test_engine_protokolliert_die_ersetzung PASSED [ 65%]
tests/test_restore.py::test_letzte_sicherung_ohne_eigene_staende PASSED  [ 66%]
tests/test_restore.py::test_baustein_erscheint_sobald_datei_im_sicherungsordner PASSED [ 66%]
tests/test_restore.py::test_letzte_sicherung_laest_geloeschte_dateien_weg PASSED [ 67%]
tests/test_restore.py::test_stand_vom_t_komposition PASSED               [ 67%]
tests/test_restore.py::test_stand_vom_t_nicht_rekonstruierbar_meldet_hinweis PASSED [ 67%]
tests/test_restore.py::test_restore_full_konfliktregel PASSED            [ 68%]
tests/test_restore.py::test_restore_full_konflikt_nummeriert_weiter PASSED [ 68%]
tests/test_restore.py::test_restore_full_baustein_legt_profilstruktur_an PASSED [ 69%]
tests/test_restore.py::test_restore_full_fortschritt_wird_gemeldet PASSED [ 69%]
tests/test_restore.py::test_backup_ordner_ignoriert_verstecktes_und_meta PASSED [ 70%]
tests/test_selection.py::test_interne_pfade_niemals PASSED               [ 70%]
tests/test_selection.py::test_sichtbarer_ordner_wird_gesichert PASSED    [ 71%]
tests/test_selection.py::test_lose_datei_im_home_wird_gesichert PASSED   [ 71%]
tests/test_selection.py::test_abgewaehlter_ordner_nicht PASSED           [ 71%]
tests/test_selection.py::test_marker_nobackup_sperrt_ordner PASSED       [ 72%]
tests/test_selection.py::test_marker_cachedirtag_sperrt_ordner PASSED    [ 72%]
tests/test_selection.py::test_marker_im_unterordner_sperrt_nur_darunter PASSED [ 73%]
tests/test_selection.py::test_marker_kann_abgeschaltet_werden PASSED     [ 73%]
tests/test_selection.py::test_markerdatei_selbst_wird_nie_gesichert PASSED [ 74%]
tests/test_selection.py::test_versteckter_ordner_nicht_ohne_baustein PASSED [ 74%]
tests/test_selection.py::test_versteckte_datei_oberster_ebene_nicht PASSED [ 75%]
tests/test_selection.py::test_baustein_waehlt_verstecktes_aus PASSED     [ 75%]
tests/test_selection.py::test_baustein_ausgeschaltet_waehlt_nichts_aus PASSED [ 75%]
tests/test_selection.py::test_verstecktes_in_sichtbarem_ordner_wird_gesichert PASSED [ 76%]
tests/test_selection.py::test_ausgewaehlte_ordner_und_zusammenfassung PASSED [ 76%]
tests/test_selection.py::test_scan_wurzeln_deckt_nur_auswahl_ab PASSED   [ 77%]
tests/test_selection.py::test_modulfunktion_is_selected PASSED           [ 77%]
tests/test_selection.py::test_marker_cache_wird_ungueltig PASSED         [ 78%]
tests/test_selection.py::test_baustein_gewinnt_vor_abgewaehltem_ordner PASSED [ 78%]
tests/test_selection.py::test_baustein_gewinnt_vor_markierungsdatei PASSED [ 78%]
tests/test_selection.py::test_muster_segmentweise PASSED                 [ 79%]
tests/test_selection.py::test_thunderbird_gruppenmitglieder PASSED       [ 79%]
tests/test_selection.py::test_gruppen_vereinigung_transitiv_von_jedem_mitglied PASSED [ 80%]
tests/test_selection.py::test_thunderbird_erkennung_und_groesse PASSED   [ 80%]
tests/test_selection.py::test_thunderbird_ausschluss_gewinnt PASSED      [ 81%]
tests/test_selection.py::test_flatpak_schließt_browserdaten_aus PASSED   [ 81%]
tests/test_selection.py::test_alle_bausteine_haben_pflichtfelder PASSED  [ 82%]
tests/test_syslimits.py::test_lese_grenzen_auf_linux PASSED              [ 82%]
tests/test_syslimits.py::test_bedarf_pruefen_ok_wenn_genug PASSED        [ 82%]
tests/test_syslimits.py::test_bedarf_pruefen_watch_limit_zu_klein PASSED [ 83%]
tests/test_syslimits.py::test_bedarf_pruefen_instanz_limit_zu_klein PASSED [ 83%]
tests/test_syslimits.py::test_bedarf_pruefen_unbekannte_grenzen_kein_alarm PASSED [ 84%]
tests/test_syslimits.py::test_vorschlag_mindestens_zielwerte PASSED      [ 84%]
tests/test_syslimits.py::test_ordner_zaehlen_realistisch PASSED          [ 85%]
tests/test_thinning.py::test_ausduennung_ueber_20_tage PASSED            [ 85%]
tests/test_thinning.py::test_gruppen_bleiben_bei_unterschiedlichen_stempeln_konsistent PASSED [ 85%]
tests/test_thinning.py::test_normale_dateien_bleiben_unberuehrt PASSED   [ 86%]
tests/test_thinning.py::test_ausduennung_abschaltbar PASSED              [ 86%]
tests/test_thinning.py::test_gruppenstempel_geht_nur_geschlossen PASSED  [ 87%]
tests/test_transferred.py::test_neuinstallation_loescht_bestandssicherung_nicht PASSED [ 87%]
tests/test_transferred.py::test_eigene_uebertragene_datei_loeschen_erzeugt_auftrag PASSED [ 88%]
tests/test_transferred.py::test_uebernommene_datei_darf_danach_geloescht_werden PASSED [ 88%]
tests/test_transferred.py::test_migration_befuellt_uebertragungsliste_einmalig PASSED [ 89%]
tests/test_transferred.py::test_papierkorb_traegt_aus_der_liste_aus PASSED [ 89%]
tests/test_watch_linux.py::test_eine_instanz_fuer_viele_punkte PASSED    [ 89%]
tests/test_watch_linux.py::test_datei_ereignisse PASSED                  [ 90%]
tests/test_watch_linux.py::test_umbenennung_wird_gepaart PASSED          [ 90%]
tests/test_watch_linux.py::test_ungepaarte_verschiebungen PASSED         [ 91%]
tests/test_watch_linux.py::test_neue_unterordner_werden_sofort_beobachtet PASSED [ 91%]
tests/test_watch_linux.py::test_hineinverschobener_baum_wird_rekursiv_angemeldet PASSED [ 92%]
tests/test_watch_linux.py::test_geloeschter_ordner_traegt_watches_aus PASSED [ 92%]
tests/test_watch_linux.py::test_ordner_umbenennen_behhaelt_watches PASSED [ 92%]
tests/test_watch_linux.py::test_overflow_rueckruf PASSED                 [ 93%]
tests/test_watch_linux.py::test_teilausfall_statt_totalausfall PASSED    [ 93%]
tests/test_watch_linux.py::test_instanz_limit_fehler_ist_oserror PASSED  [ 94%]
tests/test_watches.py::test_relevante_unterordner_aus_positivliste PASSED [ 94%]
tests/test_watches.py::test_ausgespart_trifft_profilebene PASSED         [ 95%]
tests/test_watches.py::test_beobachtungspunkte_verengt PASSED            [ 95%]
tests/test_watches.py::test_neue_flatpak_app_taucht_in_wunschliste_auf PASSED [ 96%]
tests/test_watches.py::test_1000_cache_dateien_kein_notify PASSED        [ 96%]
tests/test_zeitleiste_0_2_2.py::test_versionen_und_papierkorb_werden_mitgefuehrt PASSED [ 96%]
tests/test_zeitleiste_0_2_2.py::test_ausduennen_traegt_die_staende_aus PASSED [ 97%]
tests/test_zeitleiste_0_2_2.py::test_timeline_files_trennt_bausteine_und_normale_dateien PASSED [ 97%]
tests/test_zeitleiste_0_2_2.py::test_preset_backup_state_und_dateiliste_lesen_nur_die_datenbank PASSED [ 98%]
tests/test_zeitleiste_0_2_2.py::test_neuinstallation_braucht_keinen_durchlauf PASSED [ 98%]
tests/test_zeitleiste_0_2_2.py::test_erster_zugriff_nach_update_baut_den_bestand_einmal_auf PASSED [ 99%]
tests/test_zeitleiste_0_2_2.py::test_pflegelauf_gleicht_datenbank_mit_dem_ordner_ab PASSED [ 99%]
tests/test_zeitleiste_0_2_2.py::test_wiederherstellung_ruehrt_nichts_an_wenn_eine_datei_fehlt PASSED [100%]

================== 228 passed, 1 skipped in 191.44s (0:03:11) ==================
```

### Abnahme

```
$ PYTHONPATH=. python3 -m pytest acceptance/ -v
platform linux -- Python 3.12.12, pytest-9.2.0, pluggy-1.7.0 -- /usr/local/bin/python3
cachedir: .pytest_cache
rootdir: /mnt/agents/output/Crosswalk
plugins: anyio-4.9.0
collecting ... collected 52 items

acceptance/test_abnahme_basis.py::test_versionsnummer_ist_die_neue PASSED [  1%]
acceptance/test_abnahme_basis.py::test_versionsnummer_hat_genau_drei_stellen PASSED [  3%]
acceptance/test_abnahme_basis.py::test_version_aus_der_kommandozeile PASSED [  5%]
acceptance/test_abnahme_basis.py::test_changelog_ist_fortlaufend PASSED  [  7%]
acceptance/test_abnahme_basis.py::test_abnahmeprotokoll_zur_version PASSED [  9%]
acceptance/test_abnahme_basis.py::test_changelog_beginnt_mit_der_basisversion PASSED [ 11%]
acceptance/test_abnahme_basis.py::test_historie_ist_aufbewahrt_nicht_geloescht PASSED [ 13%]
acceptance/test_abnahme_basis.py::test_anwender_dokumentation_ist_aktuell PASSED [ 15%]
acceptance/test_abnahme_basis.py::test_konfigurationsreferenz_ist_vollstaendig PASSED [ 17%]
acceptance/test_abnahme_echtzeit.py::test_neue_datei_kommt_auch_waehrend_des_abgleichs_schnell_an PASSED [ 19%]
acceptance/test_abnahme_echtzeit.py::test_stuendlicher_abgleich_ist_auch_ueber_netzlaufwerk_schnell PASSED [ 21%]
acceptance/test_abnahme_echtzeit.py::test_anzeige_zeigt_nie_gestoppt_solange_crosswalk_arbeitet PASSED [ 23%]
acceptance/test_abnahme_echtzeit.py::test_letzte_uebertragung_bleibt_nach_neustart_sichtbar PASSED [ 25%]
acceptance/test_abnahme_echtzeit.py::test_zeitleiste_daten_in_wenigen_sekunden PASSED [ 26%]
acceptance/test_abnahme_echtzeit.py::test_zeitleiste_ohne_netzlaufwerk_auch_nach_neustart PASSED [ 28%]
acceptance/test_abnahme_echtzeit.py::test_neuer_stand_erscheint_ohne_durchsuchen_des_netzlaufwerks PASSED [ 30%]
acceptance/test_abnahme_echtzeit.py::test_echtzeit_ueberwachung_braucht_nur_wenige_inotify_instanzen PASSED [ 32%]
acceptance/test_abnahme_echtzeit.py::test_journale_und_protokolle_werden_in_bausteinen_nicht_gesichert PASSED [ 34%]
acceptance/test_abnahme_echtzeit.py::test_eigene_ausschluesse_gelten_auch_in_bausteinen PASSED [ 36%]
acceptance/test_abnahme_echtzeit.py::test_baustein_dateien_werden_gedrosselt_aber_nie_verloren PASSED [ 38%]
acceptance/test_abnahme_robustheit.py::test_unlesbarer_ordner_am_ziel_loescht_keinen_mindestbestand PASSED [ 40%]
acceptance/test_abnahme_robustheit.py::test_lesefehler_einer_datei_loescht_keinen_mindestbestand PASSED [ 42%]
acceptance/test_abnahme_robustheit.py::test_nach_der_stoerung_laeuft_die_pflege_normal PASSED [ 44%]
acceptance/test_abnahme_robustheit.py::test_loeschauftrag_fuer_vorhandene_quelle_wird_verworfen PASSED [ 46%]
acceptance/test_abnahme_robustheit.py::test_verworfene_loeschauftraege_loesen_keine_notbremse_aus PASSED [ 48%]
acceptance/test_abnahme_robustheit.py::test_echte_loeschung_geht_weiter_in_den_papierkorb PASSED [ 50%]
acceptance/test_abnahme_staende.py::test_neuere_staende_werden_nicht_geloescht PASSED [ 51%]
acceptance/test_abnahme_staende.py::test_aeltere_staende_werden_zeitgestaffelt_ausgeduennt PASSED [ 53%]
acceptance/test_abnahme_staende.py::test_juengster_aelterer_stand_bleibt_immer PASSED [ 55%]
acceptance/test_abnahme_staende.py::test_mindestbestand_haelt_keine_zusaetzlichen_staende_fest PASSED [ 57%]
acceptance/test_abnahme_staende.py::test_staende_geloeschter_dateien_folgen_der_papierkorbfrist PASSED [ 59%]
acceptance/test_abnahme_staende.py::test_kollisions_stempel_werden_erkannt PASSED [ 61%]
acceptance/test_abnahme_staende.py::test_kollisions_stempel_im_papierkorb_laufen_ab PASSED [ 63%]
acceptance/test_abnahme_staende.py::test_fehlgeschlagener_pflegelauf_laeuft_nicht_im_dauerlauf PASSED [ 65%]
acceptance/test_abnahme_wiederherstellung.py::test_assistent_stellt_thunderbird_her_obwohl_es_schon_einmal_lief PASSED [ 67%]
acceptance/test_abnahme_wiederherstellung.py::test_vorheriger_programmordner_wird_aufbewahrt_nicht_geloescht PASSED [ 69%]
acceptance/test_abnahme_wiederherstellung.py::test_zeitleiste_und_assistent_verhalten_sich_gleich PASSED [ 71%]
acceptance/test_abnahme_wiederherstellung.py::test_dokumente_behalten_die_konfliktregel PASSED [ 73%]
acceptance/test_abnahme_wiederherstellung.py::test_jeder_angebotene_stand_ist_nach_dem_ausduennen_exakt PASSED [ 75%]
acceptance/test_abnahme_wiederherstellung.py::test_geloeschte_wiederhergestellte_datei_wird_spaeter_mitgeloescht PASSED [ 76%]
acceptance/test_abnahme_wiederherstellung.py::test_neuer_rechner_loescht_keine_vorhandene_sicherung PASSED [ 78%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_unveraenderte_datei_ist_auffindbar PASSED [ 80%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_datei_mit_staenden_und_geloeschte_datei PASSED [ 82%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_wurzel_zeigt_ordner_und_einen_knoten_programmdaten PASSED [ 84%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_programmdaten_knoten_enthaelt_die_versteckten_eintraege PASSED [ 86%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_staende_beginnen_mit_dem_aktuellen_stand PASSED [ 88%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_datenbank_steht_als_ein_eintrag_mit_satz PASSED [ 90%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_datenbank_kommt_nur_als_satz_zurueck PASSED [ 92%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_aktueller_stand_einer_datenbank_als_satz PASSED [ 94%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_wiederherstellung_nur_an_den_originalort PASSED [ 96%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_wiederherstellung_ist_umkehrbar PASSED [ 98%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_blaettern_ohne_zugriff_auf_den_sicherungsordner PASSED [100%]

======================== 52 passed in 151.74s (0:02:31) ========================
```

### Oberflächen-Tests (GTK4/libadwaita unter xvfb)

```
$ xvfb-run -a dbus-run-session -- python3 -m pytest tests/test_gui_smoke.py -v
tests/test_gui_smoke.py::test_window_builds_and_pages_exist PASSED       [  4%]
tests/test_gui_smoke.py::test_status_updates_from_snapshot PASSED        [  9%]
tests/test_gui_smoke.py::test_status_gerade_eben_bereich PASSED          [ 14%]
tests/test_gui_smoke.py::test_tab_switching PASSED                       [ 19%]
tests/test_gui_smoke.py::test_theme_switching PASSED                     [ 23%]
tests/test_gui_smoke.py::test_delete_guard_dialog_flow PASSED            [ 28%]
tests/test_gui_smoke.py::test_selection_page_lists_home_folders PASSED   [ 33%]
tests/test_gui_smoke.py::test_wizard_builds_three_steps PASSED           [ 38%]
tests/test_gui_smoke.py::test_wizard_shows_existing_backup_options PASSED [ 42%]
tests/test_gui_smoke.py::test_restore_wizard_flow PASSED                 [ 47%]
tests/test_gui_smoke.py::test_excludes_hint_accept_flow PASSED           [ 52%]
tests/test_gui_smoke.py::test_human_size_deutsch_dezimal PASSED          [ 57%]
tests/test_gui_smoke.py::test_einstellungen_refresh_laedt_neues_ziel PASSED [ 61%]
tests/test_gui_smoke.py::test_einstellungen_zeigt_aufbewahrte_daten PASSED [ 66%]
tests/test_gui_smoke.py::test_kein_sichtbarer_synology_hinweis_mehr PASSED [ 71%]
tests/test_gui_smoke.py::test_no_qt_anywhere PASSED                      [ 76%]
tests/test_gui_smoke.py::test_status_eingeschraenkte_ueberwachung_ehrlich PASSED [ 80%]
tests/test_gui_smoke.py::test_reiter_heisst_wiederherstellung PASSED     [ 85%]
tests/test_gui_smoke.py::test_ladeanzeige_sichtbar_waehrend_ladens PASSED [ 90%]
tests/test_gui_smoke.py::test_programmdaten_knoten_zugeklappt PASSED     [ 95%]
tests/test_gui_smoke.py::test_wiederherstellen_ohne_zielort_dialog PASSED [100%]
============================== 21 passed in 9.92s ==============================
```
