# Abnahmeprotokoll Crosswalk 0.2.3

**Auftraggeber:** Stefan · **Prüfer:** Claude · **Entwickler:** Kimi
**Basis:** `Crosswalk-Quellcode-0.2.2.zip` (0.2.2 inkl. Nachtrag 1)
**Arbeitsauftrag:** `Arbeitsauftrag-0.2.3.md` vom 21.11.2026

**Teststand gesamt: 255 Tests grün – eigene Suite 203, Oberfläche 17,
Abnahme 35 (Basis 9, Echtzeit 11, Wiederherstellung 7, Stände 8).**

---

## Abnahme-Paket

`acceptance/` wurde vollständig durch das Archiv `acceptance-0.2.3.zip`
ersetzt (unverändert übernommen, nichts ergänzt, nichts geändert).
Nachweis aus dem Ordner `acceptance/` heraus:

```
$ cd acceptance && sha256sum -c SHA256SUMS
test_abnahme_basis.py: OK
test_abnahme_echtzeit.py: OK
test_abnahme_staende.py: OK
test_abnahme_wiederherstellung.py: OK
```

## Basislauf gegen 0.2.2 (vor Arbeitsbeginn)

Befehl: `pytest acceptance/ -q` gegen die ausgelieferte 0.2.2 mit dem
neuen Abnahme-Paket. Ergebnis: **11 rot, 24 grün – exakt die im
Arbeitsauftrag erwarteten 11** (6 in `test_abnahme_basis.py`, 5 in
`test_abnahme_staende.py`); `test_abnahme_echtzeit.py` komplett grün
(11/11). Die als Einziger der sechs neuen Stände-Tests bereits grüne
`test_mindestbestand_haelt_keine_zusaetzlichen_staende_fest` deckt
sich mit der Erwartung (die Regel war in 0.2.2 schon korrekt).
Keine Abweichung vom erwarteten Basisbild, daher keine Vorab-Meldung.

Rote Tests im Basislauf (erwartet):

- `test_abnahme_basis.py`: `test_versionsnummer_ist_die_neue`,
  `test_version_aus_der_kommandozeile`, `test_changelog_ist_fortlaufend`,
  `test_abnahmeprotokoll_zur_version`,
  `test_changelog_beginnt_mit_der_basisversion`,
  `test_anwender_dokumentation_ist_aktuell`
- `test_abnahme_staende.py`: `test_juengster_aelterer_stand_bleibt_immer`,
  `test_staende_geloeschter_dateien_folgen_der_papierkorbfrist`,
  `test_kollisions_stempel_werden_erkannt`,
  `test_kollisions_stempel_im_papierkorb_laufen_ab`,
  `test_fehlgeschlagener_pflegelauf_laeuft_nicht_im_dauerlauf`

---

## Abschnitt V – Versionierung

**War in 0.2.2 schon:** eine einzige Quelle der Versionsnummer
(`__version__` in `crosswalk/__init__.py`), gelesen von Fenstertitel,
Info-Dialog, Fußzeile, Protokoll-Startzeile, `--version` und
`install.sh` (V3) – unverändert, keine zweite Quelle eingeführt.

**Neu umgesetzt (Prozess, kein Verhalten):**

- Versionsnummer `0.2.3` (V2: PATCH + 1, drei Stellen, keine Zusätze).
- Neuer Eintrag ganz oben in `CHANGELOG.md` (V4); der Eintrag benennt
  in einem Satz, dass 0.2.2 mehrfach unter derselben Nummer
  ausgeliefert wurde und 0.2.3 der erste Stand nach der neuen Regel
  ist (V5). Der Eintrag 0.2.2 selbst ist unverändert.
- `docs/ABNAHMEPROTOKOLL-0.2.2.md` liegt jetzt in `docs/historie/`;
  in `docs/` liegt genau dieses Protokoll (V4). Der Verweis im
  0.2.3-CHANGELOG-Eintrag nennt den neuen Ort, damit die Stelle im
  unveränderten 0.2.2-Eintrag nicht ins Leere zeigt.
- Archivname: `Crosswalk-Quellcode-0.2.3.zip` (V4).
- README nennt die laufende Version (Abnahme Basis:
  `test_anwender_dokumentation_ist_aktuell`).

## Abschnitt 1 – Mindestbestand älterer Stände (HOCH)

**War in 0.2.2 schon:** nichts davon – die zeitgestaffelte Regel aus
Nachtrag 1 entfernte Stände jenseits von `version_days` ausnahmslos.

**Neu umgesetzt** in `_thin_normale_staende` (einzige Änderungsstelle
für 1a/1b/1d):

- **1a:** Pro Datei bleibt der jüngste ältere Stand immer erhalten,
  unabhängig vom Alter – sofern die Datei im Sicherungsordner
  existiert. „Existiert" liest die Ausdünnung aus der
  Übertragungsliste (`backup_files`), die der Pflegelauf unmittelbar
  vorher mit dem Sicherungsordner abgleicht (9b aus Nachtrag 1) –
  kein zusätzlicher Zugriff aufs Netzlaufwerk. Der Mindestbestand
  hält keine zusätzlichen Stände fest: Gibt es einen jüngeren Stand
  innerhalb der Frist, entfallen ältere wie bisher.
- **1b:** Fehlt die Datei im Sicherungsordner, gilt der Mindestbestand
  nur bis zum Ende der Papierkorb-Frist (`trash_days`, gemessen am
  Stempel des Stands); danach entfällt auch der jüngste Stand –
  im selben Pflegelauf über `purge_orphan_versions`, das vor dem
  Ausdünnen läuft. Weitere Stände gelöschter Dateien folgen der
  Tages-Regel. `trash_days = 0` (Frist abgeschaltet) heißt wie bisher:
  keine Frist.
- **1c:** Bausteine bleiben unverändert bei der Stichtage-Regel.
- **1d:** `version_days = 0` schaltet das Ausdünnen weiterhin ganz ab
  (dann wird nichts angefasst, der Mindestbestand ist gegenstandslos).

**Eigene Tests (neu, `tests/test_0_2_3.py`):**
`test_mindestbestand_juengster_stand_bleibt_immer`,
`test_mindestbestand_haelt_keine_zusaetzlichen_staende_fest`,
`test_mindestbestand_geloeschter_dateien_endet_mit_papierkorb`,
`test_mindestbestand_bei_abgeschalteter_ausduennung`.

**Abnahme:** `test_juengster_aelterer_stand_bleibt_immer`,
`test_mindestbestand_haelt_keine_zusaetzlichen_staende_fest`,
`test_staende_geloeschter_dateien_folgen_der_papierkorbfrist` – grün.

## Abschnitt 2 – Stände mit Kollisions-Suffix (MITTEL)

**War in 0.2.2 schon:** `_unique_dest` hat das Suffix angehängt, aber
keine Lesestelle kannte es – der Befund (unsichtbar, kein Ausdünnen,
kein Ablauf) war vollständig vorhanden.

**Neu umgesetzt (2a/2b):**

- Eine gemeinsame Zerlegefunktion, keine Einzellösungen:
  `parse_stempel()` und `stempel_schluessel()` in
  `crosswalk/versioning.py`; `_parse_stamp()` baut darauf auf und
  liefert jetzt (Basisname, Zeitpunkt, Kollisionsnummer). Erkannt
  wird exakt `JJJJMMTT-hhmmss` oder `JJJJMMTT-hhmmss-N`.
- Alle Stellen umgestellt: Bestands-Aufbau
  (`_timeline_index_neu_aufbauen`), Zeitleiste (`datei_staende`,
  `VersionInfo.kollision`, Sortierung neueste zuerst mit Suffix als
  Tiebreak), Tages-Regel (`_thin_normale_staende`), Stichtage-Regel
  (`_stichtage`, `_thin_preset_versions`, `_versionen_index`,
  `_zeitleiste_daten`, `preset_versions`, `preset_backup_state`),
  Papierkorb-Frist (`purge_trash`), verwaiste Stände
  (`purge_orphan_versions`), Wiederherstellung (Baustein-Dialog in
  `gui/pages.py` liest den Stempel über `parse_stempel`).
- **2b:** Der Vergleich läuft überall über den Schlüssel
  (Zeitpunkt, Kollisionsnummer); fehlendes Suffix zählt als 0. Das
  ersetzt die bisherige Lexikografie, die „…-10" fälschlich vor
  „…-2" einsortiert hätte.

**2c – Prüfung Baustein-Gruppenstände (Ergebnis):** Ein Suffix kann
auch bei Gruppen-Ständen auftreten – dann, wenn zwei Sicherungen
derselben Gruppe in derselben Sekunde laufen (gleicher
Gruppenstempel, `_unique_dest` hängt `-1` an). Mitglieder eines
Gruppenstands können dadurch gemischte Namen tragen (`logins.json.vT`
und `key4.db.vT-1`). Bei der Wiederherstellung ist das unschädlich:
`preset_backup_state` wählt je Datei die älteste Version mit
Schlüssel ≥ Stichtag – ein Mitglied, das nur `vT-1` hat, wird mit
(T,1) ≥ (T,0) korrekt einbezogen; die Rekonstruktion bleibt der
Zustand vor der Änderung zum Zeitpunkt T. Dasselbe gilt für die
Stichtage-Ausdünnung (Auswahl je Datei unabhängig, schlüsselbasiert).
Eigener Test: `test_baustein_stichtage_mit_kollisions_suffix`.

**Eigene Tests (neu):** `test_parse_stempel_akzeptiert_kollisions_suffix`,
`test_kollisions_staende_in_der_zeitleiste`,
`test_ausduennen_kollisions_suffix_jüngster_des_tages`,
`test_papierkorb_kollisions_suffix_laeuft_ab`,
`test_baustein_stichtage_mit_kollisions_suffix`.

**Abnahme:** `test_kollisions_stempel_werden_erkannt`,
`test_kollisions_stempel_im_papierkorb_laufen_ab` – grün.

## Abschnitt 3 – Pflegelauf nach Fehler (NIEDRIG)

**War in 0.2.2 schon:** nichts – die Ausnahme lief bis zum äußeren
Schleifenfang, der den Fehlerzustand setzte; `last_maintenance` blieb
alt, der nächste Durchlauf startete sofort wieder (≈ alle 2 s bei
`poll_seconds = 1`).

**Neu umgesetzt (3a/3b):**

- Der Pflegelauf-Aufruf in der Hauptschleife fängt seine Ausnahme
  selbst: Der Fehler steht mit Ursache (Traceback) im Protokoll, und
  eine Retry-Marke (`maintenance_retry_after` in der
  Zustandsdatenbank, übersteht den Neustart) sperrt weitere Versuche
  für eine Stunde. Die Anzeige bleibt im Normalzustand – der
  Fehlerzustand wird durch einen Pflegelauf-Fehler nicht gesetzt;
  die Echtzeit-Sicherung läuft unberührt weiter (3b). Nach einem
  erfolgreichen Lauf wird die Marke aufgehoben.

- **Vorschlag (3b, nicht umgesetzt):** Damit wiederholt scheiternde
  Pflegeläufe nicht unbemerkt bleiben, könnte die Oberfläche künftig
  nach drei Fehlversuchen in Folge (lesbar an
  `maintenance_retry_after` plus Fehlerzähler in der
  Zustandsdatenbank) einen Hinweis in den Einstellungen zeigen –
  etwa „Der tägliche Pflegelauf scheitert seit … – letzte Ursache:
  …". Eine einmalige Desktop-Benachrichtigung pro Tag wäre die
  stärkere Variante. Beides ist bewusst nicht Teil dieser Lieferung.

**Eigene Tests (neu):**
`test_fehlgeschlagener_pflegelauf_wird_gesperrt` (genau 1 Versuch in
5 s, neue Datei kommt an, Anzeige nicht im Fehlerzustand, Marke
persistiert) und `test_pflegelauf_sperre_uebersteht_neustart`.

**Abnahme:**
`test_fehlgeschlagener_pflegelauf_laeuft_nicht_im_dauerlauf` – grün.

## Abschnitt 4 – Dokumentation an den Code anpassen (NIEDRIG)

**Falschaussage aus 0.2.2, hiermit in einem Satz benannt:**
Abnahmeprotokoll 0.2.2 (9a), `docs/KONFIGURATION.md` (`trash_days`)
und der Docstring von `purge_orphan_versions` behaupteten, Stände
gelöschter Dateien blieben bis zur Papierkorb-Frist erhalten –
tatsächlich entfernte `_thin_normale_staende` sie bereits nach
`version_days`; mit Abschnitt 1b stimmt die Aussage jetzt für den
jüngsten Stand.

**Angeglichen:** README (Kapitel „Ältere Stände und gelöschte
Dateien": Satz mit Beispiel um den Mindestbestand ergänzt – „Der
letzte ältere Stand einer Datei bleibt immer."),
`docs/KONFIGURATION.md` (Zeilen `version_days` und `trash_days`),
Einstellungen → Beschreibungstext „Ältere Stände aufbewahren (Tage)",
Docstrings `_thin_normale_staende` und `purge_orphan_versions`,
sowie ergänzend der Pflegelauf-Absatz in `docs/ARCHITEKTUR.md`
(Mindestbestand, Retry-Sperre). Das Protokoll 0.2.2 bleibt
unverändert in `docs/historie/`.

## Abschnitt 6 – ausdrücklich nicht Bestandteil

Keine Begrenzung der Stände innerhalb der letzten 24 Stunden
umgesetzt (Entscheidung steht aus); keine weiteren
Verhaltensänderungen außerhalb der Abschnitte V und 1–4.

**Abweichungen vom Arbeitsauftrag:** keine.

**Beobachtungen am Rand (ins Protokoll, nicht in den Code):**

1. `staende_alle()` sortiert in SQL `ORDER BY stempel DESC` – bei
   Stempeln mit Suffix ist das lexikografisch nicht immer zeitrichtig
   („…-10" < „…-2"). Unschädlich, weil jede fachliche Reihenfolge
   (Zeitleiste, Ausdünnung, Stichtage) über `stempel_schluessel`
   geht; betroffen ist nur die Roh-Reihenfolge der Datenbankausgabe.
   Auflösung wäre Stoff für 0.3.0 (z. B. eigene Spalte), nicht für
   diese Stufe.
2. Der Mindestbestand für vorhandene Dateien liest „existiert im
   Sicherungsordner" aus der Übertragungsliste; im Pflegelauf ist die
   zuvor abgeglichen (Reihenfolge in `run_maintenance`). Wer
   `_thin_normale_staende` künftig außerhalb des Pflegelaufs aufruft,
   muss den Abgleich vorher sicherstellen – steht so im Docstring.
3. Testinfrastruktur: Der kombinierte Lauf `pytest -v tests/
   acceptance/` überschritt in dieser Sandbox zweimal das
   600-s-Zeitfenster des Ausführers (CPU-geteilt, alle bis dahin
   gelaufenen 222 Tests grün). Die unten dokumentierten Nachweise
   laufen deshalb in zwei Teilkommandos (`tests/`, dann
   `acceptance/`) plus Oberflächenlauf; dieselbe Gesamtmenge,
   vollständig grün.

---

## Testausgaben (vollständig)

### Eigene Suite (headless)

Befehl: `PYTHONPATH=. python3 -m pytest -v tests/`
(`test_gui_smoke.py` überspringt ohne GTK sauber und läuft separat,
siehe Oberflächen-Tests unten)

```
tests/test_0_2_3.py::test_mindestbestand_juengster_stand_bleibt_immer PASSED [  0%]
tests/test_0_2_3.py::test_mindestbestand_haelt_keine_zusaetzlichen_staende_fest PASSED [  0%]
tests/test_0_2_3.py::test_mindestbestand_geloeschter_dateien_endet_mit_papierkorb PASSED [  1%]
tests/test_0_2_3.py::test_mindestbestand_bei_abgeschalteter_ausduennung PASSED [  1%]
tests/test_0_2_3.py::test_parse_stempel_akzeptiert_kollisions_suffix PASSED [  2%]
tests/test_0_2_3.py::test_kollisions_staende_in_der_zeitleiste PASSED    [  2%]
tests/test_0_2_3.py::test_ausduennen_kollisions_suffix_jüngster_des_tages PASSED [  3%]
tests/test_0_2_3.py::test_papierkorb_kollisions_suffix_laeuft_ab PASSED  [  3%]
tests/test_0_2_3.py::test_baustein_stichtage_mit_kollisions_suffix PASSED [  4%]
tests/test_0_2_3.py::test_fehlgeschlagener_pflegelauf_wird_gesperrt PASSED [  4%]
tests/test_0_2_3.py::test_pflegelauf_sperre_uebersteht_neustart PASSED   [  5%]
tests/test_activity.py::test_snapshot_enthaelt_gerade_eben_felder PASSED [  5%]
tests/test_activity.py::test_gesichert_aktion_mit_groesse PASSED         [  6%]
tests/test_activity.py::test_neueste_aktion_oben PASSED                  [  6%]
tests/test_activity.py::test_aelterer_stand_aktion PASSED                [  7%]
tests/test_activity.py::test_papierkorb_aktion PASSED                    [  7%]
tests/test_activity.py::test_ringpuffer_maximal_50 PASSED                [  8%]
tests/test_activity.py::test_uebersprungen_nur_einmal_je_datei PASSED    [  8%]
tests/test_activity.py::test_durchsatz_fenster_gleitet PASSED            [  9%]
tests/test_activity.py::test_vorgang_zeile_setzen_und_loeschen PASSED    [  9%]
tests/test_bausteine_0_2_2.py::test_journal_muster_stehen_in_allen_bausteinen PASSED [ 10%]
tests/test_bausteine_0_2_2.py::test_journaldateien_werden_nicht_uebertragen PASSED [ 10%]
tests/test_bausteine_0_2_2.py::test_flatpak_programme_schliessen_log_dateien_aus PASSED [ 11%]
tests/test_bausteine_0_2_2.py::test_eigene_ausschluesse_gelten_innerhalb_der_bausteine PASSED [ 11%]
tests/test_bausteine_0_2_2.py::test_standard_ausschluesse_gelten_nicht_innerhalb_der_bausteine PASSED [ 12%]
tests/test_bausteine_0_2_2.py::test_erste_uebertragung_geht_sofort PASSED [ 12%]
tests/test_bausteine_0_2_2.py::test_zweite_aenderung_kommt_nachlaufend_aber_sicher PASSED [ 13%]
tests/test_bausteine_0_2_2.py::test_dokumente_werden_nicht_gedrosselt PASSED [ 13%]
tests/test_bausteine_0_2_2.py::test_gruppe_wird_gemeinsam_gedrosselt_und_gesichert PASSED [ 14%]
tests/test_bausteine_0_2_2.py::test_intervall_null_schaltet_die_drossel_ab PASSED [ 14%]
tests/test_dconf.py::test_gruppe_user_und_abzug_von_beiden_seiten PASSED [ 15%]
tests/test_dconf.py::test_thunderbird_gruppen_bleiben_profilbezogen PASSED [ 15%]
tests/test_dconf.py::test_abzug_frisch_und_gleicher_stempel PASSED       [ 16%]
tests/test_dconf.py::test_wiederherstellung_nutzt_abzug_des_gewaehlten_stands PASSED [ 16%]
tests/test_dconf.py::test_wiederherstellung_ohne_abzug_meldet_ehrlich PASSED [ 17%]
tests/test_dconf.py::test_wiederherstellung_dconf_fehlschlag_ist_klarer_fehler PASSED [ 17%]
tests/test_engine.py::test_new_and_modified_files_sync PASSED            [ 18%]
tests/test_engine.py::test_versionierung_behaelt_neuere_staende PASSED   [ 18%]
tests/test_engine.py::test_ausduennen_zeitstaffelung PASSED              [ 19%]
tests/test_engine.py::test_delete_type1_keeps_target PASSED              [ 19%]
tests/test_engine.py::test_delete_type2_moves_to_trash PASSED            [ 20%]
tests/test_engine.py::test_exclusions PASSED                             [ 20%]
tests/test_engine.py::test_offline_replay_priority PASSED                [ 21%]
tests/test_engine.py::test_trash_purge PASSED                            [ 21%]
tests/test_engine.py::test_restore_from_version PASSED                   [ 22%]
tests/test_engine.py::test_synology_drive_in_default_excludes PASSED     [ 22%]
tests/test_engine.py::test_internal_data_dir_never_synced PASSED         [ 23%]
tests/test_engine.py::test_watchdog_reports_hung_worker PASSED           [ 23%]
tests/test_engine.py::test_startup_logs_target PASSED                    [ 24%]
tests/test_engine.py::test_reveal_in_file_manager_reports_result PASSED  [ 24%]
tests/test_engine.py::test_reveal_in_file_manager_fallback PASSED        [ 25%]
tests/test_engine.py::test_reveal_in_file_manager_timeout PASSED         [ 25%]
tests/test_engine.py::test_atomic_copy_leaves_no_temp_or_half_file PASSED [ 26%]
tests/test_engine.py::test_atomic_copy_failure_keeps_old_file PASSED     [ 26%]
tests/test_engine.py::test_mount_guard_blocks_writes PASSED              [ 27%]
tests/test_engine.py::test_unfinished_file_is_not_copied PASSED          [ 27%]
tests/test_engine.py::test_delete_guard_trips_and_allow PASSED           [ 28%]
tests/test_engine.py::test_delete_guard_cancel_drops_pending PASSED      [ 28%]
tests/test_engine.py::test_per_file_log_is_debug_only PASSED             [ 29%]
tests/test_engine.py::test_queued_excluded_items_are_skipped PASSED      [ 29%]
tests/test_engine.py::test_scan_orders_visible_files_first PASSED        [ 30%]
tests/test_engine.py::test_stale_temp_files_are_cleaned_up PASSED        [ 30%]
tests/test_engine.py::test_purge_trash_uses_stamp_not_mtime PASSED       [ 31%]
tests/test_engine.py::test_purge_trash_keeps_entries_without_stamp PASSED [ 31%]
tests/test_engine.py::test_deleted_folder_is_removed_at_target PASSED    [ 32%]
tests/test_engine.py::test_full_scan_detects_delete_while_stopped PASSED [ 32%]
tests/test_engine.py::test_full_scan_never_deletes_engine_temp_files PASSED [ 33%]
tests/test_engine.py::test_delete_guard_ignores_temp_file_saves PASSED   [ 33%]
tests/test_engine.py::test_delete_guard_limit_uses_target_file_count PASSED [ 33%]
tests/test_engine.py::test_delete_guard_window_slides PASSED             [ 34%]
tests/test_engine.py::test_delete_guard_trips_on_real_deletes_in_window PASSED [ 34%]
tests/test_engine.py::test_events_do_not_spawn_thread_per_file PASSED    [ 35%]
tests/test_engine.py::test_observer_restart_when_dead PASSED             [ 35%]
tests/test_engine.py::test_orphan_versions_are_purged PASSED             [ 36%]
tests/test_engine.py::test_default_excludes_are_precise PASSED           [ 36%]
tests/test_engine.py::test_default_excludes_extended_home_scenario PASSED [ 37%]
tests/test_engine_2_1_3.py::test_regulaerer_abgleich_braucht_das_ziel_nicht PASSED [ 37%]
tests/test_engine_2_1_3.py::test_geaenderte_datei_wird_lokal_erkannt PASSED [ 38%]
tests/test_engine_2_1_3.py::test_nur_geaenderte_zeit_wird_erkannt PASSED [ 38%]
tests/test_engine_2_1_3.py::test_alt_eintrag_ohne_groesse_zeit_wird_beim_tiefenabgleich_ergaenzt PASSED [ 39%]
tests/test_engine_2_1_3.py::test_datei_ohne_eintrag_wird_eingereiht_aber_nicht_still_adoptiert PASSED [ 39%]
tests/test_engine_2_1_3.py::test_loescherkennung_gegen_uebertragungsliste PASSED [ 40%]
tests/test_engine_2_1_3.py::test_ausgeschlossenes_bleibt_auch_bei_loescherkennung_verschont PASSED [ 40%]
tests/test_engine_2_1_3.py::test_warteschlange_wird_mitten_im_abgleich_abgearbeitet PASSED [ 41%]
tests/test_engine_2_1_3.py::test_start_zeigt_sofort_pruefen_statt_gestoppt PASSED [ 41%]
tests/test_engine_2_1_3.py::test_erster_start_zeigt_indizierung PASSED   [ 42%]
tests/test_engine_2_1_3.py::test_letzte_uebertragung_uebersteht_neustart PASSED [ 42%]
tests/test_engine_2_1_3.py::test_ohne_uebertragung_bleibt_anzeige_ehrlich_leer PASSED [ 43%]
tests/test_engine_2_1_3.py::test_sync_now_meldet_laufenden_abgleich PASSED [ 43%]
tests/test_engine_2_1_3.py::test_markierung_und_absturzprotokoll PASSED  [ 44%]
tests/test_engine_2_1_3.py::test_liegengebliebene_markierung_wird_gemeldet PASSED [ 44%]
tests/test_engine_2_1_3.py::test_versionen_index_liest_nur_baustein_unterordner PASSED [ 45%]
tests/test_engine_2_1_3.py::test_list_versions_liest_nur_den_unterordner PASSED [ 45%]
tests/test_engine_selection.py::test_cache_erzeugt_keine_ereignisse PASSED [ 46%]
tests/test_engine_selection.py::test_beobachtungspunkte_nur_auswahl PASSED [ 46%]
tests/test_engine_selection.py::test_verstecktes_in_sichtbarem_ordner_kommt_mit PASSED [ 47%]
tests/test_engine_selection.py::test_gruppe_bekommt_identischen_stempel PASSED [ 47%]
tests/test_engine_selection.py::test_gruppe_ueber_ereignis_pfad PASSED   [ 48%]
tests/test_engine_selection.py::test_gruppe_vereinigung_alle_fuenf_dateien PASSED [ 48%]
tests/test_engine_selection.py::test_gruppenstempel_in_baustein_staenden PASSED [ 49%]
tests/test_engine_selection.py::test_baustein_wiederherstellen PASSED    [ 49%]
tests/test_engine_selection.py::test_neuer_ordner_hinweis_ueber_schwelle PASSED [ 50%]
tests/test_engine_selection.py::test_neuer_ordner_nicht_sichern PASSED   [ 50%]
tests/test_engine_selection.py::test_abgewaehlte_zieldaten_sind_keine_loeschungen PASSED [ 51%]
tests/test_engine_selection.py::test_abwahl_eines_ordners_loescht_nichts PASSED [ 51%]
tests/test_engine_selection.py::test_loeschung_IN_der_auswahl_funktioniert_weiter PASSED [ 52%]
tests/test_engine_selection.py::test_cleanup_raeumt_genau_die_altlasten_weg PASSED [ 52%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_ok_im_normallauf PASSED [ 53%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_ausgefallen_ohne_observer PASSED [ 53%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_eingeschraenkt_mit_fehlstellen PASSED [ 54%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_ok_ohne_quelle PASSED [ 54%]
tests/test_engine_ueberwachung_2_1_3.py::test_fuenf_minuten_takt_bei_einschraenkung PASSED [ 55%]
tests/test_engine_ueberwachung_2_1_3.py::test_normaler_takt_ohne_einschraenkung PASSED [ 55%]
tests/test_engine_ueberwachung_2_1_3.py::test_neuversuch_nach_gescheitertem_aufbau PASSED [ 56%]
tests/test_engine_ueberwachung_2_1_3.py::test_resync_ohne_neustart_schleife PASSED [ 56%]
tests/test_engine_ueberwachung_2_1_3.py::test_settler_ueberlebt_fehler PASSED [ 57%]
tests/test_engine_ueberwachung_2_1_3.py::test_overflow_stoesst_abgleich_an PASSED [ 57%]
tests/test_engine_ueberwachung_2_1_3.py::test_befund_6_electron_caches_ausgeschlossen PASSED [ 58%]
tests/test_engine_ueberwachung_2_1_3.py::test_befund_6_auswahl_frage_live PASSED [ 58%]
tests/test_m3_migration.py::test_alte_standardliste_wird_automatisch_ersetzt PASSED [ 59%]
tests/test_m3_migration.py::test_nutzerliste_mit_relikten_bleibt_und_merkt_hinweis PASSED [ 59%]
tests/test_m3_migration.py::test_nutzerliste_ohne_relikte_bekommt_keinen_hinweis PASSED [ 60%]
tests/test_m3_migration.py::test_aktuelle_liste_loest_nichts_aus PASSED  [ 60%]
tests/test_m3_migration.py::test_hinweis_flag_bleibt_nach_speichern_erhalten PASSED [ 61%]
tests/test_m3_migration.py::test_engine_protokolliert_die_ersetzung PASSED [ 61%]
tests/test_restore.py::test_letzte_sicherung_ohne_eigene_staende PASSED  [ 62%]
tests/test_restore.py::test_baustein_erscheint_sobald_datei_im_sicherungsordner PASSED [ 62%]
tests/test_restore.py::test_letzte_sicherung_laest_geloeschte_dateien_weg PASSED [ 63%]
tests/test_restore.py::test_stand_vom_t_komposition PASSED               [ 63%]
tests/test_restore.py::test_stand_vom_t_nicht_rekonstruierbar_meldet_hinweis PASSED [ 64%]
tests/test_restore.py::test_restore_full_konfliktregel PASSED            [ 64%]
tests/test_restore.py::test_restore_full_konflikt_nummeriert_weiter PASSED [ 65%]
tests/test_restore.py::test_restore_full_baustein_legt_profilstruktur_an PASSED [ 65%]
tests/test_restore.py::test_restore_full_fortschritt_wird_gemeldet PASSED [ 66%]
tests/test_restore.py::test_backup_ordner_ignoriert_verstecktes_und_meta PASSED [ 66%]
tests/test_selection.py::test_interne_pfade_niemals PASSED               [ 66%]
tests/test_selection.py::test_sichtbarer_ordner_wird_gesichert PASSED    [ 67%]
tests/test_selection.py::test_lose_datei_im_home_wird_gesichert PASSED   [ 67%]
tests/test_selection.py::test_abgewaehlter_ordner_nicht PASSED           [ 68%]
tests/test_selection.py::test_marker_nobackup_sperrt_ordner PASSED       [ 68%]
tests/test_selection.py::test_marker_cachedirtag_sperrt_ordner PASSED    [ 69%]
tests/test_selection.py::test_marker_im_unterordner_sperrt_nur_darunter PASSED [ 69%]
tests/test_selection.py::test_marker_kann_abgeschaltet_werden PASSED     [ 70%]
tests/test_selection.py::test_markerdatei_selbst_wird_nie_gesichert PASSED [ 70%]
tests/test_selection.py::test_versteckter_ordner_nicht_ohne_baustein PASSED [ 71%]
tests/test_selection.py::test_versteckte_datei_oberster_ebene_nicht PASSED [ 71%]
tests/test_selection.py::test_baustein_waehlt_verstecktes_aus PASSED     [ 72%]
tests/test_selection.py::test_baustein_ausgeschaltet_waehlt_nichts_aus PASSED [ 72%]
tests/test_selection.py::test_verstecktes_in_sichtbarem_ordner_wird_gesichert PASSED [ 73%]
tests/test_selection.py::test_ausgewaehlte_ordner_und_zusammenfassung PASSED [ 73%]
tests/test_selection.py::test_scan_wurzeln_deckt_nur_auswahl_ab PASSED   [ 74%]
tests/test_selection.py::test_modulfunktion_is_selected PASSED           [ 74%]
tests/test_selection.py::test_marker_cache_wird_ungueltig PASSED         [ 75%]
tests/test_selection.py::test_baustein_gewinnt_vor_abgewaehltem_ordner PASSED [ 75%]
tests/test_selection.py::test_baustein_gewinnt_vor_markierungsdatei PASSED [ 76%]
tests/test_selection.py::test_muster_segmentweise PASSED                 [ 76%]
tests/test_selection.py::test_thunderbird_gruppenmitglieder PASSED       [ 77%]
tests/test_selection.py::test_gruppen_vereinigung_transitiv_von_jedem_mitglied PASSED [ 77%]
tests/test_selection.py::test_thunderbird_erkennung_und_groesse PASSED   [ 78%]
tests/test_selection.py::test_thunderbird_ausschluss_gewinnt PASSED      [ 78%]
tests/test_selection.py::test_flatpak_schließt_browserdaten_aus PASSED   [ 79%]
tests/test_selection.py::test_alle_bausteine_haben_pflichtfelder PASSED  [ 79%]
tests/test_syslimits.py::test_lese_grenzen_auf_linux PASSED              [ 80%]
tests/test_syslimits.py::test_bedarf_pruefen_ok_wenn_genug PASSED        [ 80%]
tests/test_syslimits.py::test_bedarf_pruefen_watch_limit_zu_klein PASSED [ 81%]
tests/test_syslimits.py::test_bedarf_pruefen_instanz_limit_zu_klein PASSED [ 81%]
tests/test_syslimits.py::test_bedarf_pruefen_unbekannte_grenzen_kein_alarm PASSED [ 82%]
tests/test_syslimits.py::test_vorschlag_mindestens_zielwerte PASSED      [ 82%]
tests/test_syslimits.py::test_ordner_zaehlen_realistisch PASSED          [ 83%]
tests/test_thinning.py::test_ausduennung_ueber_20_tage PASSED            [ 83%]
tests/test_thinning.py::test_gruppen_bleiben_bei_unterschiedlichen_stempeln_konsistent PASSED [ 84%]
tests/test_thinning.py::test_normale_dateien_bleiben_unberuehrt PASSED   [ 84%]
tests/test_thinning.py::test_ausduennung_abschaltbar PASSED              [ 85%]
tests/test_thinning.py::test_gruppenstempel_geht_nur_geschlossen PASSED  [ 85%]
tests/test_transferred.py::test_neuinstallation_loescht_bestandssicherung_nicht PASSED [ 86%]
tests/test_transferred.py::test_eigene_uebertragene_datei_loeschen_erzeugt_auftrag PASSED [ 86%]
tests/test_transferred.py::test_uebernommene_datei_darf_danach_geloescht_werden PASSED [ 87%]
tests/test_transferred.py::test_migration_befuellt_uebertragungsliste_einmalig PASSED [ 87%]
tests/test_transferred.py::test_papierkorb_traegt_aus_der_liste_aus PASSED [ 88%]
tests/test_watch_linux.py::test_eine_instanz_fuer_viele_punkte PASSED    [ 88%]
tests/test_watch_linux.py::test_datei_ereignisse PASSED                  [ 89%]
tests/test_watch_linux.py::test_umbenennung_wird_gepaart PASSED          [ 89%]
tests/test_watch_linux.py::test_ungepaarte_verschiebungen PASSED         [ 90%]
tests/test_watch_linux.py::test_neue_unterordner_werden_sofort_beobachtet PASSED [ 90%]
tests/test_watch_linux.py::test_hineinverschobener_baum_wird_rekursiv_angemeldet PASSED [ 91%]
tests/test_watch_linux.py::test_geloeschter_ordner_traegt_watches_aus PASSED [ 91%]
tests/test_watch_linux.py::test_ordner_umbenennen_behhaelt_watches PASSED [ 92%]
tests/test_watch_linux.py::test_overflow_rueckruf PASSED                 [ 92%]
tests/test_watch_linux.py::test_teilausfall_statt_totalausfall PASSED    [ 93%]
tests/test_watch_linux.py::test_instanz_limit_fehler_ist_oserror PASSED  [ 93%]
tests/test_watches.py::test_relevante_unterordner_aus_positivliste PASSED [ 94%]
tests/test_watches.py::test_ausgespart_trifft_profilebene PASSED         [ 94%]
tests/test_watches.py::test_beobachtungspunkte_verengt PASSED            [ 95%]
tests/test_watches.py::test_neue_flatpak_app_taucht_in_wunschliste_auf PASSED [ 95%]
tests/test_watches.py::test_1000_cache_dateien_kein_notify PASSED        [ 96%]
tests/test_zeitleiste_0_2_2.py::test_versionen_und_papierkorb_werden_mitgefuehrt PASSED [ 96%]
tests/test_zeitleiste_0_2_2.py::test_ausduennen_traegt_die_staende_aus PASSED [ 97%]
tests/test_zeitleiste_0_2_2.py::test_timeline_files_trennt_bausteine_und_normale_dateien PASSED [ 97%]
tests/test_zeitleiste_0_2_2.py::test_preset_backup_state_und_dateiliste_lesen_nur_die_datenbank PASSED [ 98%]
tests/test_zeitleiste_0_2_2.py::test_neuinstallation_braucht_keinen_durchlauf PASSED [ 98%]
tests/test_zeitleiste_0_2_2.py::test_erster_zugriff_nach_update_baut_den_bestand_einmal_auf PASSED [ 99%]
tests/test_zeitleiste_0_2_2.py::test_pflegelauf_gleicht_datenbank_mit_dem_ordner_ab PASSED [ 99%]
tests/test_zeitleiste_0_2_2.py::test_wiederherstellung_ruehrt_nichts_an_wenn_eine_datei_fehlt PASSED [100%]
================== 203 passed, 1 skipped in 190.40s (0:03:10) ==================
```

### Abnahme (gestellt vom Prüfer, unverändert)

Befehl: `PYTHONPATH=. python3 -m pytest -v acceptance/`

```
acceptance/test_abnahme_basis.py::test_versionsnummer_ist_die_neue PASSED [  2%]
acceptance/test_abnahme_basis.py::test_versionsnummer_hat_genau_drei_stellen PASSED [  5%]
acceptance/test_abnahme_basis.py::test_version_aus_der_kommandozeile PASSED [  8%]
acceptance/test_abnahme_basis.py::test_changelog_ist_fortlaufend PASSED  [ 11%]
acceptance/test_abnahme_basis.py::test_abnahmeprotokoll_zur_version PASSED [ 14%]
acceptance/test_abnahme_basis.py::test_changelog_beginnt_mit_der_basisversion PASSED [ 17%]
acceptance/test_abnahme_basis.py::test_historie_ist_aufbewahrt_nicht_geloescht PASSED [ 20%]
acceptance/test_abnahme_basis.py::test_anwender_dokumentation_ist_aktuell PASSED [ 22%]
acceptance/test_abnahme_basis.py::test_konfigurationsreferenz_ist_vollstaendig PASSED [ 25%]
acceptance/test_abnahme_echtzeit.py::test_neue_datei_kommt_auch_waehrend_des_abgleichs_schnell_an PASSED [ 28%]
acceptance/test_abnahme_echtzeit.py::test_stuendlicher_abgleich_ist_auch_ueber_netzlaufwerk_schnell PASSED [ 31%]
acceptance/test_abnahme_echtzeit.py::test_anzeige_zeigt_nie_gestoppt_solange_crosswalk_arbeitet PASSED [ 34%]
acceptance/test_abnahme_echtzeit.py::test_letzte_uebertragung_bleibt_nach_neustart_sichtbar PASSED [ 37%]
acceptance/test_abnahme_echtzeit.py::test_zeitleiste_daten_in_wenigen_sekunden PASSED [ 40%]
acceptance/test_abnahme_echtzeit.py::test_zeitleiste_ohne_netzlaufwerk_auch_nach_neustart PASSED [ 42%]
acceptance/test_abnahme_echtzeit.py::test_neuer_stand_erscheint_ohne_durchsuchen_des_netzlaufwerks PASSED [ 45%]
acceptance/test_abnahme_echtzeit.py::test_echtzeit_ueberwachung_braucht_nur_wenige_inotify_instanzen PASSED [ 48%]
acceptance/test_abnahme_echtzeit.py::test_journale_und_protokolle_werden_in_bausteinen_nicht_gesichert PASSED [ 51%]
acceptance/test_abnahme_echtzeit.py::test_eigene_ausschluesse_gelten_auch_in_bausteinen PASSED [ 54%]
acceptance/test_abnahme_echtzeit.py::test_baustein_dateien_werden_gedrosselt_aber_nie_verloren PASSED [ 57%]
acceptance/test_abnahme_staende.py::test_neuere_staende_werden_nicht_geloescht PASSED [ 60%]
acceptance/test_abnahme_staende.py::test_aeltere_staende_werden_zeitgestaffelt_ausgeduennt PASSED [ 62%]
acceptance/test_abnahme_staende.py::test_juengster_aelterer_stand_bleibt_immer PASSED [ 65%]
acceptance/test_abnahme_staende.py::test_mindestbestand_haelt_keine_zusaetzlichen_staende_fest PASSED [ 68%]
acceptance/test_abnahme_staende.py::test_staende_geloeschter_dateien_folgen_der_papierkorbfrist PASSED [ 71%]
acceptance/test_abnahme_staende.py::test_kollisions_stempel_werden_erkannt PASSED [ 74%]
acceptance/test_abnahme_staende.py::test_kollisions_stempel_im_papierkorb_laufen_ab PASSED [ 77%]
acceptance/test_abnahme_staende.py::test_fehlgeschlagener_pflegelauf_laeuft_nicht_im_dauerlauf PASSED [ 80%]
acceptance/test_abnahme_wiederherstellung.py::test_assistent_stellt_thunderbird_her_obwohl_es_schon_einmal_lief PASSED [ 82%]
acceptance/test_abnahme_wiederherstellung.py::test_vorheriger_programmordner_wird_aufbewahrt_nicht_geloescht PASSED [ 85%]
acceptance/test_abnahme_wiederherstellung.py::test_zeitleiste_und_assistent_verhalten_sich_gleich PASSED [ 88%]
acceptance/test_abnahme_wiederherstellung.py::test_dokumente_behalten_die_konfliktregel PASSED [ 91%]
acceptance/test_abnahme_wiederherstellung.py::test_jeder_angebotene_stand_ist_nach_dem_ausduennen_exakt PASSED [ 94%]
acceptance/test_abnahme_wiederherstellung.py::test_geloeschte_wiederhergestellte_datei_wird_spaeter_mitgeloescht PASSED [ 97%]
acceptance/test_abnahme_wiederherstellung.py::test_neuer_rechner_loescht_keine_vorhandene_sicherung PASSED [100%]
======================== 35 passed in 138.57s (0:02:18) ========================
```

### Oberflächen-Tests (GTK4/libadwaita unter xvfb)

Befehl: `xvfb-run -a dbus-run-session -- python3 -m pytest -v tests/test_gui_smoke.py`

```
tests/test_gui_smoke.py::test_status_gerade_eben_bereich PASSED          [ 17%]
tests/test_gui_smoke.py::test_tab_switching PASSED                       [ 23%]
tests/test_gui_smoke.py::test_theme_switching PASSED                     [ 29%]
tests/test_gui_smoke.py::test_delete_guard_dialog_flow PASSED            [ 35%]
tests/test_gui_smoke.py::test_selection_page_lists_home_folders PASSED   [ 41%]
tests/test_gui_smoke.py::test_wizard_builds_three_steps PASSED           [ 47%]
tests/test_gui_smoke.py::test_wizard_shows_existing_backup_options PASSED [ 52%]
tests/test_gui_smoke.py::test_restore_wizard_flow PASSED                 [ 58%]
tests/test_gui_smoke.py::test_excludes_hint_accept_flow PASSED           [ 64%]
tests/test_gui_smoke.py::test_human_size_deutsch_dezimal PASSED          [ 70%]
tests/test_gui_smoke.py::test_einstellungen_refresh_laedt_neues_ziel PASSED [ 76%]
tests/test_gui_smoke.py::test_einstellungen_zeigt_aufbewahrte_daten PASSED [ 82%]
tests/test_gui_smoke.py::test_kein_sichtbarer_synology_hinweis_mehr PASSED [ 88%]
tests/test_gui_smoke.py::test_no_qt_anywhere PASSED                      [ 94%]
tests/test_gui_smoke.py::test_status_eingeschraenkte_ueberwachung_ehrlich PASSED [100%]
============================== 17 passed in 5.62s ==============================
```
