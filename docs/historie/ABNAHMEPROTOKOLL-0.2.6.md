# Abnahmeprotokoll Crosswalk 0.2.6

**Auftraggeber:** Stefan · **Prüfer:** Claude · **Entwickler:** Kimi
**Basis:** `Crosswalk-Quellcode-0.2.5.zip` (0.2.5 inhaltlich erfüllt,
nicht abgenommen wegen zweier Such-Mängel und eines Nachweismangels)
**Arbeitsauftrag:** `Arbeitsauftrag-0.2.6.md` – „Korrektur
Wiederherstellung"

**Teststand gesamt: 315 Tests grün – eigene Suite 233 (+1
übersprungen), Oberfläche 25, Abnahme 57 (Basis 10, Echtzeit 11,
Robustheit 6, Stände 8, Suche 5, Wiederherstellung 7,
Wiederherstellung-Baum 11).**

---

## Abnahme-Paket

`acceptance/` wurde vollständig durch das Archiv `acceptance-0.2.6.zip`
ersetzt (unverändert übernommen, nichts ergänzt, nichts geändert, keine
Cache-Dateien, kein `acceptance/README.md`). Nachweis aus dem Ordner
`acceptance/` heraus:

```
$ cd acceptance && sha256sum -c SHA256SUMS
test_abnahme_basis.py: OK
test_abnahme_echtzeit.py: OK
test_abnahme_robustheit.py: OK
test_abnahme_staende.py: OK
test_abnahme_suche.py: OK
test_abnahme_wiederherstellung.py: OK
test_abnahme_wiederherstellung_baum.py: OK
```

Diff zur 0.2.5-Fassung: `test_abnahme_suche.py` ist neu (5 Tests zu
Abschnitt 1/2); in `test_abnahme_basis.py` ändern sich nur Kopfzeile
sowie `VERSION = "0.2.6"` und `VORGAENGER = "0.2.5"`; die fünf übrigen
Dateien sind byte-identisch (per Vergleich mit dem 0.2.5-Archiv
nachgewiesen). Einwände gegen die gestellten Tests: keine – alle
Abnahmetests sind unverändert und grün.

## Basislauf gegen 0.2.5 (vor Arbeitsbeginn)

Befehl: `pytest acceptance/ -q` gegen die ausgelieferte 0.2.5 mit dem
neuen Abnahme-Paket. Ergebnis: **11 rot, 46 grün – exakt die im
Arbeitsauftrag erwarteten 11** (6 in `test_abnahme_basis.py`, alle 5
neuen in `test_abnahme_suche.py`). Keine Abweichung vom erwarteten
Basisbild.

Rote Tests im Basislauf (erwartet):

- `test_abnahme_basis.py`: `test_versionsnummer_ist_die_neue`,
  `test_version_aus_der_kommandozeile`, `test_changelog_ist_fortlaufend`,
  `test_abnahmeprotokoll_zur_version`,
  `test_changelog_beginnt_mit_der_basisversion`,
  `test_anwender_dokumentation_ist_aktuell`
- `test_abnahme_suche.py`: alle 5 Tests (`wiederherstellung_suche`
  existierte in 0.2.5 noch nicht)

---

## Abschnitt 1 – Suche ohne Obergrenze

**War in 0.2.5 schon:** Die Suche lief im Speicher über die
Zustandsdatenbank und fand jede Datei – aber ohne Mengenbegrenzung,
ohne Mindestlänge und sofort bei jedem Tastendruck.

**Neu umgesetzt:**

- **1a Engine (`crosswalk/engine.py`):** Neue Methode
  `wiederherstellung_suche(begriff, grenze=200)`. Begriffe unter zwei
  Zeichen (Leerzeichen zählen nicht) liefern eine leere Liste. Es
  kommen höchstens `grenze` Treffer zurück; die Grenze schneidet
  hinten ab. Reihenfolge: Treffer im Dateinamen vor Treffern, die nur
  im Ordner passen; innerhalb beider Gruppen alphabetisch nach dem
  Ort, Groß-/Kleinschreibung ohne Wirkung. Begleitdateien eines Satzes
  (`-wal`, `-shm`) erscheinen nicht als Einzeltreffer – dieselbe Regel
  wie im Baum. Programm-Bausteine (Aggregate) stehen vor den
  Datei-Treffern (siehe Auffälligkeiten, Abschnitt 6).
- **1b Oberfläche (`crosswalk/gui/pages.py`):** Die Suche startet erst
  nach einer Tipp-Pause von 300 ms (`TIPP_PAUSE_MS`), nicht mehr bei
  jedem Tastendruck; ein laufender Wartezeitgeber wird bei jedem
  weiteren Zeichen neu gestellt. Die Anfrage an die Engine fragt 201
  Treffer an (`TREFFER_ANZEIGE + 1`): Kommen 201 zurück, zeigt die
  Liste 200 Einträge und darunter den Hinweis „Mehr als 200 Treffer –
  bitte genauer suchen.". Bei einem Zeichen erscheint statt einer
  Suche der Hinweis „Mindestens zwei Zeichen eingeben.". Läuft im
  Hintergrundfaden; veraltete Läufe werden verworfen
  (`_such_nr`-Zähler), ein Wechsel auf leeren Suchtext holt den
  Ordnerbaum sofort zurück.

**Messwert zu 1b** („Anzeigen von 200 Treffern"), gemessen vom
Bilder-Skript `docs/abnahme-0.2.6/bilder_erzeugen.py` im echten Fenster
unter Xvfb, Welt mit 220 Treffer-Dateien:

```
MESSWERT engine=0.7 ms; zeilenaufbau_200=6.5 ms;
eingabe_bis_darstellung=535 ms (inkl. 300 ms Tipp-Pause,
220 Treffer-Dateien)
```

Der Aufbau der 200 Zeilen kostet einstellige Millisekunden; die
spürbare Wartezeit ist die bewusst gewählte Tipp-Pause. Die Engine
selbst beantwortet die Anfrage in unter einer Millisekunde.

**Eigene Tests dazu:** `tests/test_0_2_6.py` (5 Engine-Tests:
Ein-Zeichen-Sperre, Grenze schneidet hinten ab, Namen vor Pfad
alphabetisch, Satz-Angaben am Suchtreffer, Suchtreffer gleicht
Baumeintrag allgemein) und in `tests/test_gui_smoke.py`:
`test_tipp_pause_kein_suchlauf_je_tastendruck` (drei Tastendrücke
schnell hintereinander lösen genau einen Suchlauf aus, mit dem letzten
Text und `grenze=201`; ein Zeichen löst keinen aus),
`test_hinweis_mehr_als_200_treffer` (200 Einträge plus Hinweiszeile).

## Abschnitt 2 – Suchtreffer ohne Satz

**War in 0.2.5 schon:** Der Ordnerbaum trug die Satz-Angabe
(`-wal`/`-shm`-Begleiter) und zeigte den Hinweis „Programm schließen";
die Suchtrefferliste baute ihre Einträge separat und ohne diese
Angaben – deshalb fehlte der Hinweis bei Datenbanken, die man über die
Suche fand.

**Neu umgesetzt (2a):** Gemeinsame Erzeugerin
`datei_eintrag(universum, rel)` in `crosswalk/wiederherstellung.py`.
Baum (`kinder()`) und Suche (`wiederherstellung_suche`) bauen jeden
Datei-Eintrag nur noch über diese eine Funktion – `name`, `typ`,
`gesichert`, `staende`, `papierkorb` und `satz` sind damit
definitionsgemäß identisch und laufen nicht wieder auseinander. Die
bisherige Baum-interne Satz-Logik (`satz_von`) ist entfallen; die
Begleitdateien-Faltung in `kinder()` bleibt. Der Hinweis „Programm
schließen" erscheint jetzt auch bei einem Datenbank-Fund über die
Suche – in der Ansicht und im Bestätigungsdialog mit Programmname.

**Eigener Test dazu:**
`test_suchtreffer_gleicht_baumeintrag_allgemein` prüft den
Tupel-Vergleich allgemein (nicht nur für Datenbanken);
`test_satz_hinweis_bei_suchtreffer` (Oberfläche) prüft Hinweis und
Dialogtext mit Programmname.

## Abschnitt 3 – Screenshot 08

**3a – Wie `08-sicherungsordner-nicht-erreichbar.png` in 0.2.5
entstand (offene Erklärung):** Nicht im echten Fenster. Die
Fehleransicht setzt eine leere Zustandsdatenbank plus unerreichbares
Ziel voraus – mit der befüllten Datenbank der vorbereiteten Welt zeigt
die Seite bei einem fehlenden Ziel bewusst die bekannten Inhalte
weiter. Statt diesen echten Zustand herzustellen, habe ich in 0.2.5
eine zweite Seiten-Instanz mit eigener, leerer Datenbank gebaut und
sie an die Stelle des Reiterinhalts gesetzt; dabei rutschte der Reiter
„Wiederherstellung" im Fenster sichtbar an die letzte statt die dritte
Stelle. Der Prüfer hat daran erkannt, dass das Bild nicht im echten
Fenster entstand, und es zu Recht beanstandet. Das war mein Fehler;
das Bild hätte so nicht geliefert werden dürfen.

**3b – Diese Lieferung:** Alle acht Bilder entstehen im echten
`MainWindow` der laufenden Anwendung (unter anderem erkennbar an der
unveränderten Reiterreihenfolge Status · Auswahl · Wiederherstellung ·
Einstellungen · Protokoll). Für Bild 08 wird der echte
Erststart-Zustand hergestellt, statt ihn zu stellen: Die
Zustandsdatenbank wird geleert (keine Sicherung bekannt) und das Ziel
auf einen Ordner gesetzt, den es nicht gibt – exakt die Lage eines
neuen Nutzers, dessen Netzlaufwerk nicht verbunden ist. Genau dafür
ist die Fehleransicht gebaut. Das Erzeuger-Skript liegt im Archiv:
`docs/abnahme-0.2.6/bilder_erzeugen.py`. Aufruf:

```
xvfb-run -a -s "-screen 0 1400x900x24" dbus-run-session -- \
    python3 docs/abnahme-0.2.6/bilder_erzeugen.py [ZIELORDNER]
```

Das Skript baut seine Welt (Quelle, Sicherungsordner, ältere Stände,
Papierkorb, Datenbank-Satz, 220 gleichnamige Dateien) selbst in einem
temporären Verzeichnis, startet die Anwendung mit echtem Fenster und
zieht die Bilder mit `ffmpeg` aus dem X-Server, damit die
GTK-Hauptschleife ungestört bleibt.

## Abschnitt 4 – Kleinigkeiten

- **4a Ordnerzeilen bündig – neu umgesetzt:** Symbol und Textblock
  stehen mittig zueinander (`valign=center`); ohne Zusatztext gibt es
  keine Zusatzzeile und keinen Versatz. Bild 05 zeigt auf- und
  zugeklappte Ordner.
- **4b Rechte Seite ohne Auswahl – neu umgesetzt:** Solange links
  nichts gewählt ist, steht rechts der Satz „Wähle links eine Datei,
  um ihre Stände zu sehen." statt einer leeren Fläche (Bild 06).
- **4c Vorauswahl – neu umgesetzt (Festlegung des Auftraggebers, von
  mir bestätigt):** Bei einer Datei mit älteren Ständen ist der
  neueste ältere Stand vorgewählt; gibt es keinen, der aktuelle Stand;
  bei gelöschten Dateien der neueste Eintrag im Papierkorb.
  „Wiederherstellen" ist sofort bedienbar (Bild 07). Umsetzung:
  `_vorauswahl_stand()` wählt nach dem Befüllen der Stände-Liste den
  ersten passenden Eintrag in genau dieser Reihenfolge.
- **4d Archiv ohne Oberordner – umgesetzt (Festlegung des
  Auftraggebers, von mir bestätigt):** `crosswalk/`, `tests/`,
  `acceptance/`, `docs/` usw. liegen direkt in der obersten Ebene des
  Zips – so wie die Lieferungen bis 0.2.4. Hinweis zur Nutzung: Das
  Entpacken schreibt direkt in das aktuelle Verzeichnis, also vorher
  in einen eigenen Ordner wechseln.

## Abschnitt 5 – Abnahme

1. `acceptance/` ersetzt und per sha256 nachgewiesen – siehe oben
   („Abnahme-Paket"). Geändert gegenüber 0.2.5 wie im Auftrag
   angekündigt: `test_abnahme_basis.py` (Version/Vorgänger), neu
   `test_abnahme_suche.py` (5 Tests), Rest byte-identisch.
2. Basislauf gegen 0.2.5: 11 rot wie erwartet – siehe oben.
3. Endstand: **`tests/` 233 grün (+1 übersprungen), `acceptance/`
   57 grün, Oberflächen-Tests 25 grün** – vollständige Ausgaben im
   Anhang. Die vier geforderten neuen Oberflächen-Tests:
   `test_tipp_pause_kein_suchlauf_je_tastendruck` (Tipp-Pause),
   `test_hinweis_mehr_als_200_treffer` (>200-Hinweis),
   `test_satz_hinweis_bei_suchtreffer` (Satz-Hinweis bei Suchtreffer),
   `test_vorauswahl_neuester_stand` (Vorauswahl 4c, alle drei Fälle:
   älterer Stand / aktueller Stand / Papierkorb).
4. Eigene Tests insgesamt neu: 5 Engine-Tests (`tests/test_0_2_6.py`)
   plus 4 Oberflächen-Tests.
5. **Nachweisführung unter Last (aus dem Methoden-Feedback zu 0.2.4
   gelernt):** Die Oberflächen-Tests wurden nicht als Einzelläufe
   behandelt, sondern laufen im vollen Suite-Lauf mit (25/25 in
   `tests/test_gui_smoke.py`); Einzelläufe wären nur ein schwaches
   Regressions-Signal. Lastabhängige Aussagen werden nur aus
   Vollläufen gefolgert.
6. Die Prüfsumme des Lieferarchivs `Crosswalk-Quellcode-0.2.6.zip`
   steht in der Begleitnachricht zur Lieferung (im Archiv selbst kann
   sie nicht stehen, ohne sich selbst zu ändern).

## Abschnitt 6 – Auffälligkeiten

- **Bausteine stehen in der Suche vor den Datei-Treffern.**
  Programm-Bausteine sind Aggregate und keine Dateien; die Engine
  nennt sie zuerst, dann folgen die Datei-Treffer (Namen vor Pfad).
  Die Abnahme-Fixture und die Bilder-Welt setzen `presets_enabled=[]`,
  sodass dort keine Bausteine in der Suche erscheinen; mit
  eingeschalteten Bausteinen ist die Reihenfolge bewusst so gewählt
  (Aggregat-Charakter).
- **Gtk.SearchEntry meldet Änderungen doppelt und verzögert.** Bei
  `set_text` feuert das Signal `search-changed` einmal sofort mit dem
  alten Stand und erst nach dem eingebauten Verzug (rund 150 ms) mit
  dem neuen Text. Die eigene Tipp-Pause von 300 ms kommt also zu einem
  ohnehin vorhandenen Verzug hinzu; die Suche startet effektiv rund
  450 ms nach dem letzten Tastendruck. Funktional unschädlich (der
  Zwischenruf mit altem/leerem Text wird als „leer" behandelt und
  verwirft nur den laufenden Wartezeitgeber), beim Aufnehmen der
  Bilder musste es jedoch beachtet werden.
- **Xvfb-Befund (nur Bilderzeugung, nicht die Anwendung):** Unter
  Xvfb bricht `window.set_default_size()` die Auslieferung von
  `GLib.idle_add` aus Hintergrundfäden – nachweislich vor UND nach
  `present()` (die Seite bleibt im Zustand „laden" hängen). Das
  Bilder-Skript verzichtet deshalb darauf; das Fenster behält seine
  natürliche Größe.
- **Sandbox-Hinweis zu Bild 04:** Unter der Sandbox-Libadwaita (1.2.2)
  meldet der Bestätigungsdialog „mapped without a transient parent" –
  er erscheint deshalb leicht versetzt statt zentriert über dem
  Fenster. Inhalt und Tasten sind korrekt; auf dem Zielsystem (≥
  libadwaita 1.5 mit `Adw.AlertDialog`) tritt das nicht auf.

---

## Bildschirmfotos (docs/abnahme-0.2.6/)

| Datei | Nachweis |
|---|---|
| `01-suche-mehr-als-200.png` | 1b: 200 Einträge, Hinweis „Mehr als 200 Treffer – bitte genauer suchen." |
| `02-suche-ein-zeichen.png` | 1b: Hinweis „Mindestens zwei Zeichen eingeben." |
| `03-datenbank-ueber-suche.png` | 2a: Datenbank per Suche gewählt, Satz-Hinweis in der Ansicht |
| `04-dialog-programmname.png` | 2a: Bestätigungsdialog nennt das Programm („org.beispiel.App") |
| `05-ordnerzeilen.png` | 4a: Ordnerzeilen bündig, ohne Zusatztext keine Zusatzzeile |
| `06-rechts-ohne-auswahl.png` | 4b: Hinweis rechts ohne Auswahl |
| `07-vorauswahl.png` | 4c: neuester älterer Stand vorgewählt, „Wiederherstellen" bereit |
| `08-sicherungsordner-nicht-erreichbar.png` | 3b: Fehlerdarstellung im echten Fenster |

Alle Bilder stammen aus ein und demselben Lauf des Erzeuger-Skripts im
echten `MainWindow` (siehe Abschnitt 3b).

## Lieferumfang

`Crosswalk-Quellcode-0.2.6.zip` – ohne Oberordner (4d), ohne
Cache-Dateien (`__pycache__`, `.pytest_cache`), einschließlich
`docs/abnahme-0.2.6/bilder_erzeugen.py` und der acht Bilder. Das
Archiv wurde nach dem Packen entpackt und aus der entpackten Kopie
heraus vollständig verifiziert (eigene Suite, Abnahme, Oberfläche);
Ergebnis in der Begleitnachricht zusammen mit der sha256-Prüfsumme.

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
collecting ... collected 233 items / 1 skipped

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
tests/test_0_2_4.py::test_direktpruefung_rettet_stand_wenn_datei_doch_noch_da PASSED [  6%]
tests/test_0_2_4.py::test_direktpruefung_nicht_pruefbar_rettet_stand PASSED [  7%]
tests/test_0_2_4.py::test_direktpruefung_wirklich_geloescht_stand_faellt PASSED [  7%]
tests/test_0_2_4.py::test_pflegelauf_laeuft_trotz_lesefehler_normal_zu_ende PASSED [  8%]
tests/test_0_2_4.py::test_loeschauftrag_verworfen_wenn_quelle_vorhanden PASSED [  8%]
tests/test_0_2_4.py::test_loeschauftrag_verworfen_wenn_quelle_symlink PASSED [  9%]
tests/test_0_2_4.py::test_loeschauftrag_verworfen_wenn_quelle_nicht_pruefbar PASSED [  9%]
tests/test_0_2_4.py::test_echte_loeschung_wandert_weiter_in_den_papierkorb PASSED [  9%]
tests/test_0_2_5.py::test_baum_sortierung_ordner_zuerst_alphabetisch PASSED [ 10%]
tests/test_0_2_5.py::test_baum_wurzel_ohne_versteckte_programmdaten_mit_versteckten PASSED [ 10%]
tests/test_0_2_5.py::test_geloeschte_datei_und_leerer_ordner_bleiben_sichtbar PASSED [ 11%]
tests/test_0_2_5.py::test_staende_aktuell_zuerst_dann_neueste_zuerst PASSED [ 11%]
tests/test_0_2_5.py::test_satz_faltung_nur_mit_hauptdatei PASSED         [ 12%]
tests/test_0_2_5.py::test_satz_wiederherstellung_waehlt_passenden_wal_stand PASSED [ 12%]
tests/test_0_2_5.py::test_satz_wal_ohne_stand_faellt_auf_aktuell_zurueck PASSED [ 12%]
tests/test_0_2_5.py::test_satz_wal_ganz_ohne_bestand_wird_lokal_entfernt PASSED [ 13%]
tests/test_0_2_5.py::test_satz_shm_wird_nie_zurueckgeholt PASSED         [ 13%]
tests/test_0_2_5.py::test_wiederherstellen_dconf_sperre_gilt_weiter PASSED [ 14%]
tests/test_0_2_5.py::test_wiederherstellen_gewoehnliche_datei_umkehrbar PASSED [ 14%]
tests/test_0_2_5.py::test_suche_findet_jede_datei_mit_pfad PASSED        [ 15%]
tests/test_0_2_5.py::test_suche_faltet_datenbank_satze PASSED            [ 15%]
tests/test_0_2_6.py::test_ein_zeichen_sucht_nicht PASSED                 [ 15%]
tests/test_0_2_6.py::test_grenze_schneidet_hinten_ab PASSED              [ 16%]
tests/test_0_2_6.py::test_namen_vor_pfad_alpha PASSED                    [ 16%]
tests/test_0_2_6.py::test_suchtreffer_traegt_satz_wie_der_baum PASSED    [ 17%]
tests/test_0_2_6.py::test_suchtreffer_gleicht_baumeintrag_allgemein PASSED [ 17%]
tests/test_activity.py::test_snapshot_enthaelt_gerade_eben_felder PASSED [ 18%]
tests/test_activity.py::test_gesichert_aktion_mit_groesse PASSED         [ 18%]
tests/test_activity.py::test_neueste_aktion_oben PASSED                  [ 18%]
tests/test_activity.py::test_aelterer_stand_aktion PASSED                [ 19%]
tests/test_activity.py::test_papierkorb_aktion PASSED                    [ 19%]
tests/test_activity.py::test_ringpuffer_maximal_50 PASSED                [ 20%]
tests/test_activity.py::test_uebersprungen_nur_einmal_je_datei PASSED    [ 20%]
tests/test_activity.py::test_durchsatz_fenster_gleitet PASSED            [ 21%]
tests/test_activity.py::test_vorgang_zeile_setzen_und_loeschen PASSED    [ 21%]
tests/test_bausteine_0_2_2.py::test_journal_muster_stehen_in_allen_bausteinen PASSED [ 21%]
tests/test_bausteine_0_2_2.py::test_journaldateien_werden_nicht_uebertragen PASSED [ 22%]
tests/test_bausteine_0_2_2.py::test_flatpak_programme_schliessen_log_dateien_aus PASSED [ 22%]
tests/test_bausteine_0_2_2.py::test_eigene_ausschluesse_gelten_innerhalb_der_bausteine PASSED [ 23%]
tests/test_bausteine_0_2_2.py::test_standard_ausschluesse_gelten_nicht_innerhalb_der_bausteine PASSED [ 23%]
tests/test_bausteine_0_2_2.py::test_erste_uebertragung_geht_sofort PASSED [ 24%]
tests/test_bausteine_0_2_2.py::test_zweite_aenderung_kommt_nachlaufend_aber_sicher PASSED [ 24%]
tests/test_bausteine_0_2_2.py::test_dokumente_werden_nicht_gedrosselt PASSED [ 24%]
tests/test_bausteine_0_2_2.py::test_gruppe_wird_gemeinsam_gedrosselt_und_gesichert PASSED [ 25%]
tests/test_bausteine_0_2_2.py::test_intervall_null_schaltet_die_drossel_ab PASSED [ 25%]
tests/test_dconf.py::test_gruppe_user_und_abzug_von_beiden_seiten PASSED [ 26%]
tests/test_dconf.py::test_thunderbird_gruppen_bleiben_profilbezogen PASSED [ 26%]
tests/test_dconf.py::test_abzug_frisch_und_gleicher_stempel PASSED       [ 27%]
tests/test_dconf.py::test_wiederherstellung_nutzt_abzug_des_gewaehlten_stands PASSED [ 27%]
tests/test_dconf.py::test_wiederherstellung_ohne_abzug_meldet_ehrlich PASSED [ 27%]
tests/test_dconf.py::test_wiederherstellung_dconf_fehlschlag_ist_klarer_fehler PASSED [ 28%]
tests/test_engine.py::test_new_and_modified_files_sync PASSED            [ 28%]
tests/test_engine.py::test_versionierung_behaelt_neuere_staende PASSED   [ 29%]
tests/test_engine.py::test_ausduennen_zeitstaffelung PASSED              [ 29%]
tests/test_engine.py::test_delete_type1_keeps_target PASSED              [ 30%]
tests/test_engine.py::test_delete_type2_moves_to_trash PASSED            [ 30%]
tests/test_engine.py::test_exclusions PASSED                             [ 30%]
tests/test_engine.py::test_offline_replay_priority PASSED                [ 31%]
tests/test_engine.py::test_trash_purge PASSED                            [ 31%]
tests/test_engine.py::test_restore_from_version PASSED                   [ 32%]
tests/test_engine.py::test_synology_drive_in_default_excludes PASSED     [ 32%]
tests/test_engine.py::test_internal_data_dir_never_synced PASSED         [ 33%]
tests/test_engine.py::test_watchdog_reports_hung_worker PASSED           [ 33%]
tests/test_engine.py::test_startup_logs_target PASSED                    [ 33%]
tests/test_engine.py::test_reveal_in_file_manager_reports_result PASSED  [ 34%]
tests/test_engine.py::test_reveal_in_file_manager_fallback PASSED        [ 34%]
tests/test_engine.py::test_reveal_in_file_manager_timeout PASSED         [ 35%]
tests/test_engine.py::test_atomic_copy_leaves_no_temp_or_half_file PASSED [ 35%]
tests/test_engine.py::test_atomic_copy_failure_keeps_old_file PASSED     [ 36%]
tests/test_engine.py::test_mount_guard_blocks_writes PASSED              [ 36%]
tests/test_engine.py::test_unfinished_file_is_not_copied PASSED          [ 36%]
tests/test_engine.py::test_delete_guard_trips_and_allow PASSED           [ 37%]
tests/test_engine.py::test_delete_guard_cancel_drops_pending PASSED      [ 37%]
tests/test_engine.py::test_per_file_log_is_debug_only PASSED             [ 38%]
tests/test_engine.py::test_queued_excluded_items_are_skipped PASSED      [ 38%]
tests/test_engine.py::test_scan_orders_visible_files_first PASSED        [ 39%]
tests/test_engine.py::test_stale_temp_files_are_cleaned_up PASSED        [ 39%]
tests/test_engine.py::test_purge_trash_uses_stamp_not_mtime PASSED       [ 39%]
tests/test_engine.py::test_purge_trash_keeps_entries_without_stamp PASSED [ 40%]
tests/test_engine.py::test_deleted_folder_is_removed_at_target PASSED    [ 40%]
tests/test_engine.py::test_full_scan_detects_delete_while_stopped PASSED [ 41%]
tests/test_engine.py::test_full_scan_never_deletes_engine_temp_files PASSED [ 41%]
tests/test_engine.py::test_delete_guard_ignores_temp_file_saves PASSED   [ 42%]
tests/test_engine.py::test_delete_guard_limit_uses_target_file_count PASSED [ 42%]
tests/test_engine.py::test_delete_guard_window_slides PASSED             [ 42%]
tests/test_engine.py::test_delete_guard_trips_on_real_deletes_in_window PASSED [ 43%]
tests/test_engine.py::test_events_do_not_spawn_thread_per_file PASSED    [ 43%]
tests/test_engine.py::test_observer_restart_when_dead PASSED             [ 44%]
tests/test_engine.py::test_orphan_versions_are_purged PASSED             [ 44%]
tests/test_engine.py::test_default_excludes_are_precise PASSED           [ 45%]
tests/test_engine.py::test_default_excludes_extended_home_scenario PASSED [ 45%]
tests/test_engine_2_1_3.py::test_regulaerer_abgleich_braucht_das_ziel_nicht PASSED [ 45%]
tests/test_engine_2_1_3.py::test_geaenderte_datei_wird_lokal_erkannt PASSED [ 46%]
tests/test_engine_2_1_3.py::test_nur_geaenderte_zeit_wird_erkannt PASSED [ 46%]
tests/test_engine_2_1_3.py::test_alt_eintrag_ohne_groesse_zeit_wird_beim_tiefenabgleich_ergaenzt PASSED [ 47%]
tests/test_engine_2_1_3.py::test_datei_ohne_eintrag_wird_eingereiht_aber_nicht_still_adoptiert PASSED [ 47%]
tests/test_engine_2_1_3.py::test_loescherkennung_gegen_uebertragungsliste PASSED [ 48%]
tests/test_engine_2_1_3.py::test_ausgeschlossenes_bleibt_auch_bei_loescherkennung_verschont PASSED [ 48%]
tests/test_engine_2_1_3.py::test_warteschlange_wird_mitten_im_abgleich_abgearbeitet PASSED [ 48%]
tests/test_engine_2_1_3.py::test_start_zeigt_sofort_pruefen_statt_gestoppt PASSED [ 49%]
tests/test_engine_2_1_3.py::test_erster_start_zeigt_indizierung PASSED   [ 49%]
tests/test_engine_2_1_3.py::test_letzte_uebertragung_uebersteht_neustart PASSED [ 50%]
tests/test_engine_2_1_3.py::test_ohne_uebertragung_bleibt_anzeige_ehrlich_leer PASSED [ 50%]
tests/test_engine_2_1_3.py::test_sync_now_meldet_laufenden_abgleich PASSED [ 51%]
tests/test_engine_2_1_3.py::test_markierung_und_absturzprotokoll PASSED  [ 51%]
tests/test_engine_2_1_3.py::test_liegengebliebene_markierung_wird_gemeldet PASSED [ 51%]
tests/test_engine_2_1_3.py::test_versionen_index_liest_nur_baustein_unterordner PASSED [ 52%]
tests/test_engine_2_1_3.py::test_list_versions_liest_nur_den_unterordner PASSED [ 52%]
tests/test_engine_selection.py::test_cache_erzeugt_keine_ereignisse PASSED [ 53%]
tests/test_engine_selection.py::test_beobachtungspunkte_nur_auswahl PASSED [ 53%]
tests/test_engine_selection.py::test_verstecktes_in_sichtbarem_ordner_kommt_mit PASSED [ 54%]
tests/test_engine_selection.py::test_gruppe_bekommt_identischen_stempel PASSED [ 54%]
tests/test_engine_selection.py::test_gruppe_ueber_ereignis_pfad PASSED   [ 54%]
tests/test_engine_selection.py::test_gruppe_vereinigung_alle_fuenf_dateien PASSED [ 55%]
tests/test_engine_selection.py::test_gruppenstempel_in_baustein_staenden PASSED [ 55%]
tests/test_engine_selection.py::test_baustein_wiederherstellen PASSED    [ 56%]
tests/test_engine_selection.py::test_neuer_ordner_hinweis_ueber_schwelle PASSED [ 56%]
tests/test_engine_selection.py::test_neuer_ordner_nicht_sichern PASSED   [ 57%]
tests/test_engine_selection.py::test_abgewaehlte_zieldaten_sind_keine_loeschungen PASSED [ 57%]
tests/test_engine_selection.py::test_abwahl_eines_ordners_loescht_nichts PASSED [ 57%]
tests/test_engine_selection.py::test_loeschung_IN_der_auswahl_funktioniert_weiter PASSED [ 58%]
tests/test_engine_selection.py::test_cleanup_raeumt_genau_die_altlasten_weg PASSED [ 58%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_ok_im_normallauf PASSED [ 59%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_ausgefallen_ohne_observer PASSED [ 59%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_eingeschraenkt_mit_fehlstellen PASSED [ 60%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_ok_ohne_quelle PASSED [ 60%]
tests/test_engine_ueberwachung_2_1_3.py::test_fuenf_minuten_takt_bei_einschraenkung PASSED [ 60%]
tests/test_engine_ueberwachung_2_1_3.py::test_normaler_takt_ohne_einschraenkung PASSED [ 61%]
tests/test_engine_ueberwachung_2_1_3.py::test_neuversuch_nach_gescheitertem_aufbau PASSED [ 61%]
tests/test_engine_ueberwachung_2_1_3.py::test_resync_ohne_neustart_schleife PASSED [ 62%]
tests/test_engine_ueberwachung_2_1_3.py::test_settler_ueberlebt_fehler PASSED [ 62%]
tests/test_engine_ueberwachung_2_1_3.py::test_overflow_stoesst_abgleich_an PASSED [ 63%]
tests/test_engine_ueberwachung_2_1_3.py::test_befund_6_electron_caches_ausgeschlossen PASSED [ 63%]
tests/test_engine_ueberwachung_2_1_3.py::test_befund_6_auswahl_frage_live PASSED [ 63%]
tests/test_m3_migration.py::test_alte_standardliste_wird_automatisch_ersetzt PASSED [ 64%]
tests/test_m3_migration.py::test_nutzerliste_mit_relikten_bleibt_und_merkt_hinweis PASSED [ 64%]
tests/test_m3_migration.py::test_nutzerliste_ohne_relikte_bekommt_keinen_hinweis PASSED [ 65%]
tests/test_m3_migration.py::test_aktuelle_liste_loest_nichts_aus PASSED  [ 65%]
tests/test_m3_migration.py::test_hinweis_flag_bleibt_nach_speichern_erhalten PASSED [ 66%]
tests/test_m3_migration.py::test_engine_protokolliert_die_ersetzung PASSED [ 66%]
tests/test_restore.py::test_letzte_sicherung_ohne_eigene_staende PASSED  [ 66%]
tests/test_restore.py::test_baustein_erscheint_sobald_datei_im_sicherungsordner PASSED [ 67%]
tests/test_restore.py::test_letzte_sicherung_laest_geloeschte_dateien_weg PASSED [ 67%]
tests/test_restore.py::test_stand_vom_t_komposition PASSED               [ 68%]
tests/test_restore.py::test_stand_vom_t_nicht_rekonstruierbar_meldet_hinweis PASSED [ 68%]
tests/test_restore.py::test_restore_full_konfliktregel PASSED            [ 69%]
tests/test_restore.py::test_restore_full_konflikt_nummeriert_weiter PASSED [ 69%]
tests/test_restore.py::test_restore_full_baustein_legt_profilstruktur_an PASSED [ 69%]
tests/test_restore.py::test_restore_full_fortschritt_wird_gemeldet PASSED [ 70%]
tests/test_restore.py::test_backup_ordner_ignoriert_verstecktes_und_meta PASSED [ 70%]
tests/test_selection.py::test_interne_pfade_niemals PASSED               [ 71%]
tests/test_selection.py::test_sichtbarer_ordner_wird_gesichert PASSED    [ 71%]
tests/test_selection.py::test_lose_datei_im_home_wird_gesichert PASSED   [ 72%]
tests/test_selection.py::test_abgewaehlter_ordner_nicht PASSED           [ 72%]
tests/test_selection.py::test_marker_nobackup_sperrt_ordner PASSED       [ 72%]
tests/test_selection.py::test_marker_cachedirtag_sperrt_ordner PASSED    [ 73%]
tests/test_selection.py::test_marker_im_unterordner_sperrt_nur_darunter PASSED [ 73%]
tests/test_selection.py::test_marker_kann_abgeschaltet_werden PASSED     [ 74%]
tests/test_selection.py::test_markerdatei_selbst_wird_nie_gesichert PASSED [ 74%]
tests/test_selection.py::test_versteckter_ordner_nicht_ohne_baustein PASSED [ 75%]
tests/test_selection.py::test_versteckte_datei_oberster_ebene_nicht PASSED [ 75%]
tests/test_selection.py::test_baustein_waehlt_verstecktes_aus PASSED     [ 75%]
tests/test_selection.py::test_baustein_ausgeschaltet_waehlt_nichts_aus PASSED [ 76%]
tests/test_selection.py::test_verstecktes_in_sichtbarem_ordner_wird_gesichert PASSED [ 76%]
tests/test_selection.py::test_ausgewaehlte_ordner_und_zusammenfassung PASSED [ 77%]
tests/test_selection.py::test_scan_wurzeln_deckt_nur_auswahl_ab PASSED   [ 77%]
tests/test_selection.py::test_modulfunktion_is_selected PASSED           [ 78%]
tests/test_selection.py::test_marker_cache_wird_ungueltig PASSED         [ 78%]
tests/test_selection.py::test_baustein_gewinnt_vor_abgewaehltem_ordner PASSED [ 78%]
tests/test_selection.py::test_baustein_gewinnt_vor_markierungsdatei PASSED [ 79%]
tests/test_selection.py::test_muster_segmentweise PASSED                 [ 79%]
tests/test_selection.py::test_thunderbird_gruppenmitglieder PASSED       [ 80%]
tests/test_selection.py::test_gruppen_vereinigung_transitiv_von_jedem_mitglied PASSED [ 80%]
tests/test_selection.py::test_thunderbird_erkennung_und_groesse PASSED   [ 81%]
tests/test_selection.py::test_thunderbird_ausschluss_gewinnt PASSED      [ 81%]
tests/test_selection.py::test_flatpak_schließt_browserdaten_aus PASSED   [ 81%]
tests/test_selection.py::test_alle_bausteine_haben_pflichtfelder PASSED  [ 82%]
tests/test_syslimits.py::test_lese_grenzen_auf_linux PASSED              [ 82%]
tests/test_syslimits.py::test_bedarf_pruefen_ok_wenn_genug PASSED        [ 83%]
tests/test_syslimits.py::test_bedarf_pruefen_watch_limit_zu_klein PASSED [ 83%]
tests/test_syslimits.py::test_bedarf_pruefen_instanz_limit_zu_klein PASSED [ 84%]
tests/test_syslimits.py::test_bedarf_pruefen_unbekannte_grenzen_kein_alarm PASSED [ 84%]
tests/test_syslimits.py::test_vorschlag_mindestens_zielwerte PASSED      [ 84%]
tests/test_syslimits.py::test_ordner_zaehlen_realistisch PASSED          [ 85%]
tests/test_thinning.py::test_ausduennung_ueber_20_tage PASSED            [ 85%]
tests/test_thinning.py::test_gruppen_bleiben_bei_unterschiedlichen_stempeln_konsistent PASSED [ 86%]
tests/test_thinning.py::test_normale_dateien_bleiben_unberuehrt PASSED   [ 86%]
tests/test_thinning.py::test_ausduennung_abschaltbar PASSED              [ 87%]
tests/test_thinning.py::test_gruppenstempel_geht_nur_geschlossen PASSED  [ 87%]
tests/test_transferred.py::test_neuinstallation_loescht_bestandssicherung_nicht PASSED [ 87%]
tests/test_transferred.py::test_eigene_uebertragene_datei_loeschen_erzeugt_auftrag PASSED [ 88%]
tests/test_transferred.py::test_uebernommene_datei_darf_danach_geloescht_werden PASSED [ 88%]
tests/test_transferred.py::test_migration_befuellt_uebertragungsliste_einmalig PASSED [ 89%]
tests/test_transferred.py::test_papierkorb_traegt_aus_der_liste_aus PASSED [ 89%]
tests/test_watch_linux.py::test_eine_instanz_fuer_viele_punkte PASSED    [ 90%]
tests/test_watch_linux.py::test_datei_ereignisse PASSED                  [ 90%]
tests/test_watch_linux.py::test_umbenennung_wird_gepaart PASSED          [ 90%]
tests/test_watch_linux.py::test_ungepaarte_verschiebungen PASSED         [ 91%]
tests/test_watch_linux.py::test_neue_unterordner_werden_sofort_beobachtet PASSED [ 91%]
tests/test_watch_linux.py::test_hineinverschobener_baum_wird_rekursiv_angemeldet PASSED [ 92%]
tests/test_watch_linux.py::test_geloeschter_ordner_traegt_watches_aus PASSED [ 92%]
tests/test_watch_linux.py::test_ordner_umbenennen_behhaelt_watches PASSED [ 93%]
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

================== 233 passed, 1 skipped in 192.73s (0:03:12) ==================
```

### Oberflächen-Tests (GTK4/libadwaita unter xvfb)

```
$ xvfb-run -a dbus-run-session -- python3 -m pytest tests/test_gui_smoke.py -v
============================= test session starts ==============================
platform linux -- Python 3.11.2, pytest-7.2.1, pluggy-1.0.0+repack -- /usr/bin/python3
cachedir: .pytest_cache
rootdir: /mnt/agents/output/Crosswalk
collecting ... collected 25 items

tests/test_gui_smoke.py::test_window_builds_and_pages_exist dbus-daemon[20807]: [session uid=999 pid=20807] Activating service name='org.a11y.Bus' requested by ':1.1' (uid=999 pid=20808 comm="/usr/bin/python3 -m pytest tests/test_gui_smoke.py" label="kernel")
dbus-daemon[20807]: [session uid=999 pid=20807] Successfully activated service 'org.a11y.Bus'
dbus-daemon[20825]: Activating service name='org.a11y.atspi.Registry' requested by ':1.0' (uid=999 pid=20808 comm="/usr/bin/python3 -m pytest tests/test_gui_smoke.py" label="kernel")
dbus-daemon[20825]: Successfully activated service 'org.a11y.atspi.Registry'
PASSEDSpiRegistry daemon is running with well-known name - org.a11y.atspi.Registry
       [  4%]
tests/test_gui_smoke.py::test_status_updates_from_snapshot PASSED        [  8%]
tests/test_gui_smoke.py::test_status_gerade_eben_bereich PASSED          [ 12%]
tests/test_gui_smoke.py::test_tab_switching PASSED                       [ 16%]
tests/test_gui_smoke.py::test_theme_switching PASSED                     [ 20%]
tests/test_gui_smoke.py::test_delete_guard_dialog_flow PASSED            [ 24%]
tests/test_gui_smoke.py::test_selection_page_lists_home_folders PASSED   [ 28%]
tests/test_gui_smoke.py::test_wizard_builds_three_steps PASSED           [ 32%]
tests/test_gui_smoke.py::test_wizard_shows_existing_backup_options PASSED [ 36%]
tests/test_gui_smoke.py::test_restore_wizard_flow PASSED                 [ 40%]
tests/test_gui_smoke.py::test_excludes_hint_accept_flow PASSED           [ 44%]
tests/test_gui_smoke.py::test_human_size_deutsch_dezimal PASSED          [ 48%]
tests/test_gui_smoke.py::test_einstellungen_refresh_laedt_neues_ziel PASSED [ 52%]
tests/test_gui_smoke.py::test_einstellungen_zeigt_aufbewahrte_daten PASSED [ 56%]
tests/test_gui_smoke.py::test_kein_sichtbarer_synology_hinweis_mehr PASSED [ 60%]
tests/test_gui_smoke.py::test_no_qt_anywhere PASSED                      [ 64%]
tests/test_gui_smoke.py::test_status_eingeschraenkte_ueberwachung_ehrlich PASSED [ 68%]
tests/test_gui_smoke.py::test_reiter_heisst_wiederherstellung PASSED     [ 72%]
tests/test_gui_smoke.py::test_ladeanzeige_sichtbar_waehrend_ladens PASSED [ 76%]
tests/test_gui_smoke.py::test_programmdaten_knoten_zugeklappt PASSED     [ 80%]
tests/test_gui_smoke.py::test_wiederherstellen_ohne_zielort_dialog PASSED [ 84%]
tests/test_gui_smoke.py::test_tipp_pause_kein_suchlauf_je_tastendruck PASSED [ 88%]
tests/test_gui_smoke.py::test_hinweis_mehr_als_200_treffer PASSED        [ 92%]
tests/test_gui_smoke.py::test_satz_hinweis_bei_suchtreffer PASSED        [ 96%]
tests/test_gui_smoke.py::test_vorauswahl_neuester_stand PASSED           [100%]

============================= 25 passed in 16.30s ==============================
```

### Abnahme-Suite (gestellte Tests, unverändert)

```
$ PYTHONPATH=. python3 -m pytest acceptance/ -v
============================= test session starts ==============================
platform linux -- Python 3.12.12, pytest-9.2.0, pluggy-1.7.0 -- /usr/local/bin/python3
cachedir: .pytest_cache
rootdir: /mnt/agents/output/Crosswalk
plugins: anyio-4.9.0
collecting ... collected 57 items

acceptance/test_abnahme_basis.py::test_versionsnummer_ist_die_neue PASSED [  1%]
acceptance/test_abnahme_basis.py::test_versionsnummer_hat_genau_drei_stellen PASSED [  3%]
acceptance/test_abnahme_basis.py::test_version_aus_der_kommandozeile PASSED [  5%]
acceptance/test_abnahme_basis.py::test_changelog_ist_fortlaufend PASSED  [  7%]
acceptance/test_abnahme_basis.py::test_abnahmeprotokoll_zur_version PASSED [  8%]
acceptance/test_abnahme_basis.py::test_changelog_beginnt_mit_der_basisversion PASSED [ 10%]
acceptance/test_abnahme_basis.py::test_historie_ist_aufbewahrt_nicht_geloescht PASSED [ 12%]
acceptance/test_abnahme_basis.py::test_anwender_dokumentation_ist_aktuell PASSED [ 14%]
acceptance/test_abnahme_basis.py::test_konfigurationsreferenz_ist_vollstaendig PASSED [ 15%]
acceptance/test_abnahme_echtzeit.py::test_neue_datei_kommt_auch_waehrend_des_abgleichs_schnell_an PASSED [ 17%]
acceptance/test_abnahme_echtzeit.py::test_stuendlicher_abgleich_ist_auch_ueber_netzlaufwerk_schnell PASSED [ 19%]
acceptance/test_abnahme_echtzeit.py::test_anzeige_zeigt_nie_gestoppt_solange_crosswalk_arbeitet PASSED [ 21%]
acceptance/test_abnahme_echtzeit.py::test_letzte_uebertragung_bleibt_nach_neustart_sichtbar PASSED [ 22%]
acceptance/test_abnahme_echtzeit.py::test_zeitleiste_daten_in_wenigen_sekunden PASSED [ 24%]
acceptance/test_abnahme_echtzeit.py::test_zeitleiste_ohne_netzlaufwerk_auch_nach_neustart PASSED [ 26%]
acceptance/test_abnahme_echtzeit.py::test_neuer_stand_erscheint_ohne_durchsuchen_des_netzlaufwerks PASSED [ 28%]
acceptance/test_abnahme_echtzeit.py::test_echtzeit_ueberwachung_braucht_nur_wenige_inotify_instanzen PASSED [ 29%]
acceptance/test_abnahme_echtzeit.py::test_journale_und_protokolle_werden_in_bausteinen_nicht_gesichert PASSED [ 31%]
acceptance/test_abnahme_echtzeit.py::test_eigene_ausschluesse_gelten_auch_in_bausteinen PASSED [ 33%]
acceptance/test_abnahme_echtzeit.py::test_baustein_dateien_werden_gedrosselt_aber_nie_verloren PASSED [ 35%]
acceptance/test_abnahme_robustheit.py::test_unlesbarer_ordner_am_ziel_loescht_keinen_mindestbestand PASSED [ 36%]
acceptance/test_abnahme_robustheit.py::test_lesefehler_einer_datei_loescht_keinen_mindestbestand PASSED [ 38%]
acceptance/test_abnahme_robustheit.py::test_nach_der_stoerung_laeuft_die_pflege_normal PASSED [ 40%]
acceptance/test_abnahme_robustheit.py::test_loeschauftrag_fuer_vorhandene_quelle_wird_verworfen PASSED [ 42%]
acceptance/test_abnahme_robustheit.py::test_verworfene_loeschauftraege_loesen_keine_notbremse_aus PASSED [ 43%]
acceptance/test_abnahme_robustheit.py::test_echte_loeschung_geht_weiter_in_den_papierkorb PASSED [ 45%]
acceptance/test_abnahme_staende.py::test_neuere_staende_werden_nicht_geloescht PASSED [ 47%]
acceptance/test_abnahme_staende.py::test_aeltere_staende_werden_zeitgestaffelt_ausgeduennt PASSED [ 49%]
acceptance/test_abnahme_staende.py::test_juengster_aelterer_stand_bleibt_immer PASSED [ 50%]
acceptance/test_abnahme_staende.py::test_mindestbestand_haelt_keine_zusaetzlichen_staende_fest PASSED [ 52%]
acceptance/test_abnahme_staende.py::test_staende_geloeschter_dateien_folgen_der_papierkorbfrist PASSED [ 54%]
acceptance/test_abnahme_staende.py::test_kollisions_stempel_werden_erkannt PASSED [ 56%]
acceptance/test_abnahme_staende.py::test_kollisions_stempel_im_papierkorb_laufen_ab PASSED [ 57%]
acceptance/test_abnahme_staende.py::test_fehlgeschlagener_pflegelauf_laeuft_nicht_im_dauerlauf PASSED [ 59%]
acceptance/test_abnahme_suche.py::test_suche_erst_ab_zwei_zeichen PASSED [ 61%]
acceptance/test_abnahme_suche.py::test_suche_ist_begrenzt PASSED         [ 63%]
acceptance/test_abnahme_suche.py::test_treffer_im_dateinamen_vor_treffern_im_ordnerpfad PASSED [ 64%]
acceptance/test_abnahme_suche.py::test_suchtreffer_datenbank_traegt_satz PASSED [ 66%]
acceptance/test_abnahme_suche.py::test_suchtreffer_gleicht_dem_baumeintrag PASSED [ 68%]
acceptance/test_abnahme_wiederherstellung.py::test_assistent_stellt_thunderbird_her_obwohl_es_schon_einmal_lief PASSED [ 70%]
acceptance/test_abnahme_wiederherstellung.py::test_vorheriger_programmordner_wird_aufbewahrt_nicht_geloescht PASSED [ 71%]
acceptance/test_abnahme_wiederherstellung.py::test_zeitleiste_und_assistent_verhalten_sich_gleich PASSED [ 73%]
acceptance/test_abnahme_wiederherstellung.py::test_dokumente_behalten_die_konfliktregel PASSED [ 75%]
acceptance/test_abnahme_wiederherstellung.py::test_jeder_angebotene_stand_ist_nach_dem_ausduennen_exakt PASSED [ 77%]
acceptance/test_abnahme_wiederherstellung.py::test_geloeschte_wiederhergestellte_datei_wird_spaeter_mitgeloescht PASSED [ 78%]
acceptance/test_abnahme_wiederherstellung.py::test_neuer_rechner_loescht_keine_vorhandene_sicherung PASSED [ 80%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_unveraenderte_datei_ist_auffindbar PASSED [ 82%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_datei_mit_staenden_und_geloeschte_datei PASSED [ 84%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_wurzel_zeigt_ordner_und_einen_knoten_programmdaten PASSED [ 85%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_programmdaten_knoten_enthaelt_die_versteckten_eintraege PASSED [ 87%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_staende_beginnen_mit_dem_aktuellen_stand PASSED [ 89%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_datenbank_steht_als_ein_eintrag_mit_satz PASSED [ 91%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_datenbank_kommt_nur_als_satz_zurueck PASSED [ 92%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_aktueller_stand_einer_datenbank_als_satz PASSED [ 94%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_wiederherstellung_nur_an_den_originalort PASSED [ 96%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_wiederherstellung_ist_umkehrbar PASSED [ 98%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_blaettern_ohne_zugriff_auf_den_sicherungsordner PASSED [100%]

======================== 57 passed in 157.59s (0:02:37) ========================
```
