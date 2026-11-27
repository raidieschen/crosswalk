# Abnahmeprotokoll Crosswalk 0.2.4

**Auftraggeber:** Stefan · **Prüfer:** Claude · **Entwickler:** Kimi
**Basis:** `Crosswalk-Quellcode-0.2.3.zip`
**Arbeitsauftrag:** `Arbeitsauftrag-0.2.4.md` vom 21.11.2026

**Teststand gesamt: 273 Tests grün – eigene Suite 215, Oberfläche 17,
Abnahme 41 (Basis 9, Echtzeit 11, Wiederherstellung 7, Stände 8,
Robustheit 6).**

---

## Abnahme-Paket

`acceptance/` wurde vollständig durch das Archiv `acceptance-0.2.4.zip`
ersetzt (unverändert übernommen, nichts ergänzt, nichts geändert, keine
Cache-Dateien). Nachweis aus dem Ordner `acceptance/` heraus:

```
$ cd acceptance && sha256sum -c SHA256SUMS
test_abnahme_basis.py: OK
test_abnahme_echtzeit.py: OK
test_abnahme_robustheit.py: OK
test_abnahme_staende.py: OK
test_abnahme_wiederherstellung.py: OK
```

Diff zur Vorgänger-Fassung: `test_abnahme_robustheit.py` ist neu (6
Tests zu den Befunden A und B); in `test_abnahme_basis.py` ändern sich
nur Kopfzeile sowie `VERSION = "0.2.4"` und `VORGAENGER = "0.2.3"`;
die drei übrigen Dateien sind byte-identisch.

## Basislauf gegen 0.2.3 (vor Arbeitsbeginn)

Befehl: `pytest acceptance/ -q` gegen die ausgelieferte 0.2.3 mit dem
neuen Abnahme-Paket. Ergebnis: **9 rot, 32 grün – exakt die im
Arbeitsauftrag erwarteten 9** (6 in `test_abnahme_basis.py`, 3 in
`test_abnahme_robustheit.py`). Keine Abweichung vom erwarteten
Basisbild, daher keine Vorab-Meldung.

Rote Tests im Basislauf (erwartet):

- `test_abnahme_basis.py`: `test_versionsnummer_ist_die_neue`,
  `test_version_aus_der_kommandozeile`, `test_changelog_ist_fortlaufend`,
  `test_abnahmeprotokoll_zur_version`,
  `test_changelog_beginnt_mit_der_basisversion`,
  `test_anwender_dokumentation_ist_aktuell`
- `test_abnahme_robustheit.py`:
  `test_unlesbarer_ordner_am_ziel_loescht_keinen_mindestbestand`,
  `test_loeschauftrag_fuer_vorhandene_quelle_wird_verworfen`,
  `test_verworfene_loeschauftraege_loesen_keine_notbremse`

Die drei bereits in 0.2.3 grünen Robustheit-Tests decken sich mit der
Ankündigung im Arbeitsauftrag: `test_lesefehler_einer_datei_…` war nur
deshalb grün, weil der Pflegelauf bei einem EIO in
`purge_orphan_versions` mit einer Ausnahme abbrach – Schutz durch
Abbruch, nicht durch den Grundsatz (und genau das durfte nach A4 nicht
so bleiben); dazu die beiden Gegenproben. Das Protokoll des Basislaufs
zeigte Befund B zudem live: Der Tiefenabgleich reihte für 60
vorhandene Quelldateien Löschaufträge ein, 50 Dateien wanderten in
den Papierkorb, die Notbremse zog („Notbremse: 50 Löschungen innerhalb
von 10 Minuten – Schwelle (50) erreicht. Pausiert …").

---

## Gemeinsamer Grundsatz

„Gelöscht wird nur, was nachweislich fehlt. ‚Konnte nicht gelesen
werden' ist kein Nachweis." Umgesetzt über EINE gemeinsame Helferin,
`datei_nachweislich_weg()` in `crosswalk/versioning.py` – keine
Einzellösungen pro Stelle:

- Rückgabe `True` nur bei „existiert nicht" (ENOENT/ENOTDIR via
  `os.lstat`),
- `False`, wenn die Datei vorhanden ist – ein Symlink zählt als
  vorhanden, auch wenn sein Ziel fehlt (`os.lstat` folgt ihm nicht,
  B1),
- `None` bei jedem anderen Fehler (z. B. EIO auf einem aussetzenden
  Netzlaufwerk): nicht prüfbar – der Aufrufer behandelt die Datei
  dann, als sei sie noch da.

Geänderte Stellen (kein Refactoring außerhalb davon):
`crosswalk/versioning.py` (Helferin + `purge_orphan_versions`),
`crosswalk/engine.py` (`_timeline_index_neu_aufbauen`,
`run_maintenance`, `_thin_normale_staende`, `_process` Zweig
`OP_DELETE` Typ 2), dazu Versionierung/Dokumentation und
`tests/test_0_2_4.py` (neu).

## Abschnitt A – Lesefehler ist kein Löschnachweis (HOCH)

**War in 0.2.3 schon:** nichts davon. `os.walk` lief ohne
`onerror`-Rückruf und verschluckte nicht lesbare Ordner still; ein
`OSError` bei der Dateiabfrage wurde still übersprungen – beides ließ
die Datei als „gelöscht" erscheinen, und ihr letzter Stand entfiel
nach der Papierkorb-Frist. Der einzige Schutz war indirekt:
`Path.exists()` in `purge_orphan_versions` ließ ein EIO durchschlagen
und brach damit den ganzen Pflegelauf ab (Verstoß gegen A4).

**Neu umgesetzt:**

- **A1 – Durchlauf meldet Vollständigkeit.** `_timeline_index_neu_aufbauen`
  sammelt Lesefehler in beiden Durchläufen (Sicherungsordner UND
  Versions-/Papierkorb-Ordner): `os.walk(…, onerror=lesefehler)` für
  nicht lesbare Ordner, und die Dateiabfragen unterscheiden per
  `errno` – nur ENOENT/ENOTDIR gilt als „nachweislich weg"
  (überspringen, kein Fehler), jeder andere Fehler macht den Durchlauf
  unvollständig. Jeder Fehler steht mit Pfad und Fehlertext als
  Warnung im Protokoll. War der Durchlauf unvollständig, wird NICHTS
  ersetzt: Übertragungsliste und Zeitleisten-Bestand bleiben beim
  alten Stand, die Funktion meldet `False`, und eine Sammel-Warnung
  (Anzahl + erster Fehler) steht im Protokoll.
- **A2 – Direktprüfung vor dem Fallen des letzten Stands.** In
  `_thin_normale_staende`: Bevor der jüngste ältere Stand einer als
  gelöscht geltenden Datei (nicht in der Übertragungsliste, Frist
  abgelaufen) entfernt wird, prüft `datei_nachweislich_weg` die Datei
  direkt am Sicherungsordner nach. Nur „existiert nicht" lässt den
  Stand fallen; „vorhanden" und „nicht prüfbar" behalten ihn.
- **A3 – beide Schichten.** Derselbe Grundsatz gilt im Aufräumen
  verwaister Stände: `purge_orphan_versions` entfernt eine Version nur
  noch, wenn das Original am Ziel nachweislich fehlt (`is not True` →
  behalten) – statt bisher „`exists()` sagt nein oder wirft".
- **A4 – kein Abbruch.** `run_maintenance` wertet die Vollständigkeit
  aus: Bei einem unvollständigen Durchlauf entfällt nur das Ausdünnen
  in diesem Lauf (beide Ausdünn-Schritte), der Pflegelauf endet
  normal – er wirft nicht. Papierkorb-Frist und verwaiste Stände
  laufen vorher wie bisher; sie löschen nur noch nach dem Grundsatz
  (A3), können also durch einen Lesefehler nichts mehr beschädigen.
- **A5 – Vorschlag (nur Protokoll, nicht umgesetzt):** Bleibt der
  Durchlauf über Tage hinweg unvollständig (z. B. dauerhaft nicht
  lesbarer Ordner), sollte das für den Nutzer sichtbar werden –
  denkbar wäre ein Hinweis in den Einstellungen etwa „Der Sicherungs-
  ordner konnte seit … nicht vollständig gelesen werden (letzter
  Fehler: …). Aus Vorsicht werden ältere Stände vorläufig nicht
  aufgeräumt.", gespeist aus einem Zähler in der Zustandsdatenbank,
  den der unvollständige Lauf hochzählt und der vollständige
  zurücksetzt. Bewusst nicht Teil dieser Lieferung.

**Eigene Tests (neu, `tests/test_0_2_4.py`):**
`test_datei_nachweislich_weg_drei_antworten`,
`test_unvollstaendiger_durchlauf_ersetzt_uebertragungsliste_nicht`
(Übertragungsliste UND Zeitleisten-Bestand unverändert, Warnung mit
Pfad), `test_lesefehler_im_versionen_durchlauf_ersetzt_nichts`,
`test_nachweislich_verschwundene_datei_gilt_weiterhin_als_weg`
(ENOENT-Gegenprobe), `test_direktpruefung_rettet_stand_wenn_datei_doch_noch_da`,
`test_direktpruefung_nicht_pruefbar_rettet_stand`,
`test_direktpruefung_wirklich_geloescht_stand_faellt` (Gegenprobe),
`test_pflegelauf_laeuft_trotz_lesefehler_normal_zu_ende` (A4: wirft
nicht, danach normal).

**Abnahme:** `test_unlesbarer_ordner_am_ziel_loescht_keinen_mindestbestand`,
`test_lesefehler_einer_datei_loescht_keinen_mindestbestand`,
`test_nach_der_stoerung_laeuft_die_pflege_normal` – grün.

## Abschnitt B – Löschauftrag prüft die Quelle vor dem Verschieben (HOCH)

**War in 0.2.3 schon:** nichts – `_scan_target_deletes` reihte den
Löschauftrag nach dem Tiefenabgleich ein, und `_process` führte ihn
ohne erneute Quellprüfung aus. Das Zeitfenster zwischen Erkennung und
Ausführung war ungedeckt (Befund B, seit 0.2.2 vorhanden).

**Neu umgesetzt (B1):** In `_process`, Zweig `OP_DELETE`, Typ 2,
prüft `datei_nachweislich_weg` die Quelldatei unmittelbar vor dem
Verschieben:

- Quelle vorhanden (auch als Symlink) → Auftrag verworfen: nichts
  wandert in den Papierkorb, die Übertragungsliste bleibt unverändert,
  und es zählt NICHT als Löschung (Rückgabe `False` – die Notbremse
  zählt nur echte Papierkorb-Verschiebungen, siehe `_flush_queue`).
  Info im Protokoll: „Löschauftrag verworfen, Quelle vorhanden: …".
- Quelle nicht prüfbar (jeder andere Fehler als „existiert nicht") →
  ebenfalls verworfen, Warnung im Protokoll („… Quelle nicht
  prüfbar: …") – derselbe Grundsatz wie in Abschnitt A.
- Quelle nachweislich weg → unverändertes Verhalten (Papierkorb,
  Austrag aus der Übertragungsliste, Zeitleisten-Vermerk).

**Ausdrücklich nicht geändert:** die Erkennung im Tiefenabgleich
(B2 – keine doppelte Sicherung gegen Rennen an dieser Stelle) und Typ
1 bei `delete_mode = keep` (B3 – unverändert).

**B4 – Stabilitätsnachweise (je 20 Wiederholungen):**
`tests/test_engine.py::test_events_do_not_spawn_thread_per_file`
**20/20 grün**,
`tests/test_engine_selection.py::test_neuer_ordner_hinweis_ueber_schwelle`
**20/20 grün** (Befehle und Ergebnis unten bei den Testausgaben). Eine
Einordnung als „lastbedingt" ist nicht nötig und wird nicht behauptet:
Die im Prüfbericht nachgewiesene Ursache des früheren Aussetzers
(Befund B: Scheinlöschungen → Notbremse) entfällt mit B1 ursächlich –
verworfene Aufträge zählen nicht mehr für die Notbremse. Meine
frühere Einordnung des Flakes in 0.2.3 („lastbedingt, kein Defekt")
war damit falsch und ist hiermit korrigiert.

**Eigene Tests (neu, `tests/test_0_2_4.py`):**
`test_loeschauftrag_verworfen_wenn_quelle_vorhanden` (Datei bleibt,
Übertragungsliste unverändert, Rückgabe False, Info-Text im
Protokoll), `test_loeschauftrag_verworfen_wenn_quelle_symlink`,
`test_loeschauftrag_verworfen_wenn_quelle_nicht_pruefbar`,
`test_echte_loeschung_wandert_weiter_in_den_papierkorb` (Gegenprobe:
Rückgabe True, Austrag aus der Übertragungsliste).

**Abnahme:** `test_loeschauftrag_fuer_vorhandene_quelle_wird_verworfen`,
`test_verworfene_loeschauftraege_loesen_keine_notbremse_aus`,
`test_echte_loeschung_geht_weiter_in_den_papierkorb` – grün.

## Abschnitt C – Basislauf und Endstand

Basislauf: siehe oben – exakt die erwarteten 9 roten Tests, keine
Abweichung, daher keine Vorab-Meldung. Endstand: `tests/` und
`acceptance/` vollständig grün (in Teilkommandos, siehe Beobachtung
unten), Oberflächen-Tests grün, eigene Tests zu A1, A2, A4 und B1
vorhanden und grün (siehe die Abschnitte oben).

## Abschnitt D – ausdrücklich nicht Bestandteil

Keine Begrenzung der Stände innerhalb der letzten 24 Stunden
umgesetzt (Entscheidung steht aus); `ORDER BY stempel` bei Suffix-
Stempeln bleibt Stoff für 0.3.0 (unverändert, siehe Beobachtung im
0.2.3-Protokoll); keine weiteren Verhaltensänderungen außerhalb der
Abschnitte A und B.

**Abweichungen vom Arbeitsauftrag:** keine.

**Beobachtungen am Rand (ins Protokoll, nicht in den Code):**

1. Testinfrastruktur: Wie in 0.2.3 überschreitet der kombinierte Lauf
   `pytest -v tests/ acceptance/` das 600-s-Zeitfenster des Ausführers
   (CPU-geteilt). Die Nachweise unten laufen deshalb in Teilkommandos
   (`tests/`, dann `acceptance/`, dann Oberfläche) – vom
   Arbeitsauftrag 0.2.4 ausdrücklich erlaubt; dieselbe Gesamtmenge,
   vollständig grün.
2. Der Basislauf hat Befund B reproduzierbar gezeigt (50 Dateien im
   Papierkorb, Notbremse, Pausiert). Nach B1 sind dieselben
   Abnahmetests grün und das Papierkorb-Verzeichnis bleibt leer –
   der Befund ist damit nicht nur entschärft, sondern an der
   einzigen Stelle behoben, an der der Schaden entstand
   (Ausführung ohne Quellprüfung).

---

## Testausgaben (vollständig)

### Eigene Suite (headless)

Befehl: `PYTHONPATH=. python3 -m pytest -v tests/` (headless;
`test_gui_smoke.py` läuft separat, siehe Oberflächen-Tests unten)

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
tests/test_0_2_4.py::test_datei_nachweislich_weg_drei_antworten PASSED   [  5%]
tests/test_0_2_4.py::test_unvollstaendiger_durchlauf_ersetzt_uebertragungsliste_nicht PASSED [  6%]
tests/test_0_2_4.py::test_lesefehler_im_versionen_durchlauf_ersetzt_nichts PASSED [  6%]
tests/test_0_2_4.py::test_nachweislich_verschwundene_datei_gilt_weiterhin_als_weg PASSED [  6%]
tests/test_0_2_4.py::test_direktpruefung_rettet_stand_wenn_datei_doch_noch_da PASSED [  7%]
tests/test_0_2_4.py::test_direktpruefung_nicht_pruefbar_rettet_stand PASSED [  7%]
tests/test_0_2_4.py::test_direktpruefung_wirklich_geloescht_stand_faellt PASSED [  8%]
tests/test_0_2_4.py::test_pflegelauf_laeuft_trotz_lesefehler_normal_zu_ende PASSED [  8%]
tests/test_0_2_4.py::test_loeschauftrag_verworfen_wenn_quelle_vorhanden PASSED [  9%]
tests/test_0_2_4.py::test_loeschauftrag_verworfen_wenn_quelle_symlink PASSED [  9%]
tests/test_0_2_4.py::test_loeschauftrag_verworfen_wenn_quelle_nicht_pruefbar PASSED [ 10%]
tests/test_0_2_4.py::test_echte_loeschung_wandert_weiter_in_den_papierkorb PASSED [ 10%]
tests/test_activity.py::test_snapshot_enthaelt_gerade_eben_felder PASSED [ 11%]
tests/test_activity.py::test_gesichert_aktion_mit_groesse PASSED         [ 11%]
tests/test_activity.py::test_neueste_aktion_oben PASSED                  [ 12%]
tests/test_activity.py::test_aelterer_stand_aktion PASSED                [ 12%]
tests/test_activity.py::test_papierkorb_aktion PASSED                    [ 13%]
tests/test_activity.py::test_ringpuffer_maximal_50 PASSED                [ 13%]
tests/test_activity.py::test_uebersprungen_nur_einmal_je_datei PASSED    [ 13%]
tests/test_activity.py::test_durchsatz_fenster_gleitet PASSED            [ 14%]
tests/test_activity.py::test_vorgang_zeile_setzen_und_loeschen PASSED    [ 14%]
tests/test_bausteine_0_2_2.py::test_journal_muster_stehen_in_allen_bausteinen PASSED [ 15%]
tests/test_bausteine_0_2_2.py::test_journaldateien_werden_nicht_uebertragen PASSED [ 15%]
tests/test_bausteine_0_2_2.py::test_flatpak_programme_schliessen_log_dateien_aus PASSED [ 16%]
tests/test_bausteine_0_2_2.py::test_eigene_ausschluesse_gelten_innerhalb_der_bausteine PASSED [ 16%]
tests/test_bausteine_0_2_2.py::test_standard_ausschluesse_gelten_nicht_innerhalb_der_bausteine PASSED [ 17%]
tests/test_bausteine_0_2_2.py::test_erste_uebertragung_geht_sofort PASSED [ 17%]
tests/test_bausteine_0_2_2.py::test_zweite_aenderung_kommt_nachlaufend_aber_sicher PASSED [ 18%]
tests/test_bausteine_0_2_2.py::test_dokumente_werden_nicht_gedrosselt PASSED [ 18%]
tests/test_bausteine_0_2_2.py::test_gruppe_wird_gemeinsam_gedrosselt_und_gesichert PASSED [ 19%]
tests/test_bausteine_0_2_2.py::test_intervall_null_schaltet_die_drossel_ab PASSED [ 19%]
tests/test_dconf.py::test_gruppe_user_und_abzug_von_beiden_seiten PASSED [ 20%]
tests/test_dconf.py::test_thunderbird_gruppen_bleiben_profilbezogen PASSED [ 20%]
tests/test_dconf.py::test_abzug_frisch_und_gleicher_stempel PASSED       [ 20%]
tests/test_dconf.py::test_wiederherstellung_nutzt_abzug_des_gewaehlten_stands PASSED [ 21%]
tests/test_dconf.py::test_wiederherstellung_ohne_abzug_meldet_ehrlich PASSED [ 21%]
tests/test_dconf.py::test_wiederherstellung_dconf_fehlschlag_ist_klarer_fehler PASSED [ 22%]
tests/test_engine.py::test_new_and_modified_files_sync PASSED            [ 22%]
tests/test_engine.py::test_versionierung_behaelt_neuere_staende PASSED   [ 23%]
tests/test_engine.py::test_ausduennen_zeitstaffelung PASSED              [ 23%]
tests/test_engine.py::test_delete_type1_keeps_target PASSED              [ 24%]
tests/test_engine.py::test_delete_type2_moves_to_trash PASSED            [ 24%]
tests/test_engine.py::test_exclusions PASSED                             [ 25%]
tests/test_engine.py::test_offline_replay_priority PASSED                [ 25%]
tests/test_engine.py::test_trash_purge PASSED                            [ 26%]
tests/test_engine.py::test_restore_from_version PASSED                   [ 26%]
tests/test_engine.py::test_synology_drive_in_default_excludes PASSED     [ 26%]
tests/test_engine.py::test_internal_data_dir_never_synced PASSED         [ 27%]
tests/test_engine.py::test_watchdog_reports_hung_worker PASSED           [ 27%]
tests/test_engine.py::test_startup_logs_target PASSED                    [ 28%]
tests/test_engine.py::test_reveal_in_file_manager_reports_result PASSED  [ 28%]
tests/test_engine.py::test_reveal_in_file_manager_fallback PASSED        [ 29%]
tests/test_engine.py::test_reveal_in_file_manager_timeout PASSED         [ 29%]
tests/test_engine.py::test_atomic_copy_leaves_no_temp_or_half_file PASSED [ 30%]
tests/test_engine.py::test_atomic_copy_failure_keeps_old_file PASSED     [ 30%]
tests/test_engine.py::test_mount_guard_blocks_writes PASSED              [ 31%]
tests/test_engine.py::test_unfinished_file_is_not_copied PASSED          [ 31%]
tests/test_engine.py::test_delete_guard_trips_and_allow PASSED           [ 32%]
tests/test_engine.py::test_delete_guard_cancel_drops_pending PASSED      [ 32%]
tests/test_engine.py::test_per_file_log_is_debug_only PASSED             [ 33%]
tests/test_engine.py::test_queued_excluded_items_are_skipped PASSED      [ 33%]
tests/test_engine.py::test_scan_orders_visible_files_first PASSED        [ 33%]
tests/test_engine.py::test_stale_temp_files_are_cleaned_up PASSED        [ 34%]
tests/test_engine.py::test_purge_trash_uses_stamp_not_mtime PASSED       [ 34%]
tests/test_engine.py::test_purge_trash_keeps_entries_without_stamp PASSED [ 35%]
tests/test_engine.py::test_deleted_folder_is_removed_at_target PASSED    [ 35%]
tests/test_engine.py::test_full_scan_detects_delete_while_stopped PASSED [ 36%]
tests/test_engine.py::test_full_scan_never_deletes_engine_temp_files PASSED [ 36%]
tests/test_engine.py::test_delete_guard_ignores_temp_file_saves PASSED   [ 37%]
tests/test_engine.py::test_delete_guard_limit_uses_target_file_count PASSED [ 37%]
tests/test_engine.py::test_delete_guard_window_slides PASSED             [ 38%]
tests/test_engine.py::test_delete_guard_trips_on_real_deletes_in_window PASSED [ 38%]
tests/test_engine.py::test_events_do_not_spawn_thread_per_file PASSED    [ 39%]
tests/test_engine.py::test_observer_restart_when_dead PASSED             [ 39%]
tests/test_engine.py::test_orphan_versions_are_purged PASSED             [ 40%]
tests/test_engine.py::test_default_excludes_are_precise PASSED           [ 40%]
tests/test_engine.py::test_default_excludes_extended_home_scenario PASSED [ 40%]
tests/test_engine_2_1_3.py::test_regulaerer_abgleich_braucht_das_ziel_nicht PASSED [ 41%]
tests/test_engine_2_1_3.py::test_geaenderte_datei_wird_lokal_erkannt PASSED [ 41%]
tests/test_engine_2_1_3.py::test_nur_geaenderte_zeit_wird_erkannt PASSED [ 42%]
tests/test_engine_2_1_3.py::test_alt_eintrag_ohne_groesse_zeit_wird_beim_tiefenabgleich_ergaenzt PASSED [ 42%]
tests/test_engine_2_1_3.py::test_datei_ohne_eintrag_wird_eingereiht_aber_nicht_still_adoptiert PASSED [ 43%]
tests/test_engine_2_1_3.py::test_loescherkennung_gegen_uebertragungsliste PASSED [ 43%]
tests/test_engine_2_1_3.py::test_ausgeschlossenes_bleibt_auch_bei_loescherkennung_verschont PASSED [ 44%]
tests/test_engine_2_1_3.py::test_warteschlange_wird_mitten_im_abgleich_abgearbeitet PASSED [ 44%]
tests/test_engine_2_1_3.py::test_start_zeigt_sofort_pruefen_statt_gestoppt PASSED [ 45%]
tests/test_engine_2_1_3.py::test_erster_start_zeigt_indizierung PASSED   [ 45%]
tests/test_engine_2_1_3.py::test_letzte_uebertragung_uebersteht_neustart PASSED [ 46%]
tests/test_engine_2_1_3.py::test_ohne_uebertragung_bleibt_anzeige_ehrlich_leer PASSED [ 46%]
tests/test_engine_2_1_3.py::test_sync_now_meldet_laufenden_abgleich PASSED [ 46%]
tests/test_engine_2_1_3.py::test_markierung_und_absturzprotokoll PASSED  [ 47%]
tests/test_engine_2_1_3.py::test_liegengebliebene_markierung_wird_gemeldet PASSED [ 47%]
tests/test_engine_2_1_3.py::test_versionen_index_liest_nur_baustein_unterordner PASSED [ 48%]
tests/test_engine_2_1_3.py::test_list_versions_liest_nur_den_unterordner PASSED [ 48%]
tests/test_engine_selection.py::test_cache_erzeugt_keine_ereignisse PASSED [ 49%]
tests/test_engine_selection.py::test_beobachtungspunkte_nur_auswahl PASSED [ 49%]
tests/test_engine_selection.py::test_verstecktes_in_sichtbarem_ordner_kommt_mit PASSED [ 50%]
tests/test_engine_selection.py::test_gruppe_bekommt_identischen_stempel PASSED [ 50%]
tests/test_engine_selection.py::test_gruppe_ueber_ereignis_pfad PASSED   [ 51%]
tests/test_engine_selection.py::test_gruppe_vereinigung_alle_fuenf_dateien PASSED [ 51%]
tests/test_engine_selection.py::test_gruppenstempel_in_baustein_staenden PASSED [ 52%]
tests/test_engine_selection.py::test_baustein_wiederherstellen PASSED    [ 52%]
tests/test_engine_selection.py::test_neuer_ordner_hinweis_ueber_schwelle PASSED [ 53%]
tests/test_engine_selection.py::test_neuer_ordner_nicht_sichern PASSED   [ 53%]
tests/test_engine_selection.py::test_abgewaehlte_zieldaten_sind_keine_loeschungen PASSED [ 53%]
tests/test_engine_selection.py::test_abwahl_eines_ordners_loescht_nichts PASSED [ 54%]
tests/test_engine_selection.py::test_loeschung_IN_der_auswahl_funktioniert_weiter PASSED [ 54%]
tests/test_engine_selection.py::test_cleanup_raeumt_genau_die_altlasten_weg PASSED [ 55%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_ok_im_normallauf PASSED [ 55%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_ausgefallen_ohne_observer PASSED [ 56%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_eingeschraenkt_mit_fehlstellen PASSED [ 56%]
tests/test_engine_ueberwachung_2_1_3.py::test_watch_status_ok_ohne_quelle PASSED [ 57%]
tests/test_engine_ueberwachung_2_1_3.py::test_fuenf_minuten_takt_bei_einschraenkung PASSED [ 57%]
tests/test_engine_ueberwachung_2_1_3.py::test_normaler_takt_ohne_einschraenkung PASSED [ 58%]
tests/test_engine_ueberwachung_2_1_3.py::test_neuversuch_nach_gescheitertem_aufbau PASSED [ 58%]
tests/test_engine_ueberwachung_2_1_3.py::test_resync_ohne_neustart_schleife PASSED [ 59%]
tests/test_engine_ueberwachung_2_1_3.py::test_settler_ueberlebt_fehler PASSED [ 59%]
tests/test_engine_ueberwachung_2_1_3.py::test_overflow_stoesst_abgleich_an PASSED [ 60%]
tests/test_engine_ueberwachung_2_1_3.py::test_befund_6_electron_caches_ausgeschlossen PASSED [ 60%]
tests/test_engine_ueberwachung_2_1_3.py::test_befund_6_auswahl_frage_live PASSED [ 60%]
tests/test_m3_migration.py::test_alte_standardliste_wird_automatisch_ersetzt PASSED [ 61%]
tests/test_m3_migration.py::test_nutzerliste_mit_relikten_bleibt_und_merkt_hinweis PASSED [ 61%]
tests/test_m3_migration.py::test_nutzerliste_ohne_relikte_bekommt_keinen_hinweis PASSED [ 62%]
tests/test_m3_migration.py::test_aktuelle_liste_loest_nichts_aus PASSED  [ 62%]
tests/test_m3_migration.py::test_hinweis_flag_bleibt_nach_speichern_erhalten PASSED [ 63%]
tests/test_m3_migration.py::test_engine_protokolliert_die_ersetzung PASSED [ 63%]
tests/test_restore.py::test_letzte_sicherung_ohne_eigene_staende PASSED  [ 64%]
tests/test_restore.py::test_baustein_erscheint_sobald_datei_im_sicherungsordner PASSED [ 64%]
tests/test_restore.py::test_letzte_sicherung_laest_geloeschte_dateien_weg PASSED [ 65%]
tests/test_restore.py::test_stand_vom_t_komposition PASSED               [ 65%]
tests/test_restore.py::test_stand_vom_t_nicht_rekonstruierbar_meldet_hinweis PASSED [ 66%]
tests/test_restore.py::test_restore_full_konfliktregel PASSED            [ 66%]
tests/test_restore.py::test_restore_full_konflikt_nummeriert_weiter PASSED [ 66%]
tests/test_restore.py::test_restore_full_baustein_legt_profilstruktur_an PASSED [ 67%]
tests/test_restore.py::test_restore_full_fortschritt_wird_gemeldet PASSED [ 67%]
tests/test_restore.py::test_backup_ordner_ignoriert_verstecktes_und_meta PASSED [ 68%]
tests/test_selection.py::test_interne_pfade_niemals PASSED               [ 68%]
tests/test_selection.py::test_sichtbarer_ordner_wird_gesichert PASSED    [ 69%]
tests/test_selection.py::test_lose_datei_im_home_wird_gesichert PASSED   [ 69%]
tests/test_selection.py::test_abgewaehlter_ordner_nicht PASSED           [ 70%]
tests/test_selection.py::test_marker_nobackup_sperrt_ordner PASSED       [ 70%]
tests/test_selection.py::test_marker_cachedirtag_sperrt_ordner PASSED    [ 71%]
tests/test_selection.py::test_marker_im_unterordner_sperrt_nur_darunter PASSED [ 71%]
tests/test_selection.py::test_marker_kann_abgeschaltet_werden PASSED     [ 72%]
tests/test_selection.py::test_markerdatei_selbst_wird_nie_gesichert PASSED [ 72%]
tests/test_selection.py::test_versteckter_ordner_nicht_ohne_baustein PASSED [ 73%]
tests/test_selection.py::test_versteckte_datei_oberster_ebene_nicht PASSED [ 73%]
tests/test_selection.py::test_baustein_waehlt_verstecktes_aus PASSED     [ 73%]
tests/test_selection.py::test_baustein_ausgeschaltet_waehlt_nichts_aus PASSED [ 74%]
tests/test_selection.py::test_verstecktes_in_sichtbarem_ordner_wird_gesichert PASSED [ 74%]
tests/test_selection.py::test_ausgewaehlte_ordner_und_zusammenfassung PASSED [ 75%]
tests/test_selection.py::test_scan_wurzeln_deckt_nur_auswahl_ab PASSED   [ 75%]
tests/test_selection.py::test_modulfunktion_is_selected PASSED           [ 76%]
tests/test_selection.py::test_marker_cache_wird_ungueltig PASSED         [ 76%]
tests/test_selection.py::test_baustein_gewinnt_vor_abgewaehltem_ordner PASSED [ 77%]
tests/test_selection.py::test_baustein_gewinnt_vor_markierungsdatei PASSED [ 77%]
tests/test_selection.py::test_muster_segmentweise PASSED                 [ 78%]
tests/test_selection.py::test_thunderbird_gruppenmitglieder PASSED       [ 78%]
tests/test_selection.py::test_gruppen_vereinigung_transitiv_von_jedem_mitglied PASSED [ 79%]
tests/test_selection.py::test_thunderbird_erkennung_und_groesse PASSED   [ 79%]
tests/test_selection.py::test_thunderbird_ausschluss_gewinnt PASSED      [ 80%]
tests/test_selection.py::test_flatpak_schließt_browserdaten_aus PASSED   [ 80%]
tests/test_selection.py::test_alle_bausteine_haben_pflichtfelder PASSED  [ 80%]
tests/test_syslimits.py::test_lese_grenzen_auf_linux PASSED              [ 81%]
tests/test_syslimits.py::test_bedarf_pruefen_ok_wenn_genug PASSED        [ 81%]
tests/test_syslimits.py::test_bedarf_pruefen_watch_limit_zu_klein PASSED [ 82%]
tests/test_syslimits.py::test_bedarf_pruefen_instanz_limit_zu_klein PASSED [ 82%]
tests/test_syslimits.py::test_bedarf_pruefen_unbekannte_grenzen_kein_alarm PASSED [ 83%]
tests/test_syslimits.py::test_vorschlag_mindestens_zielwerte PASSED      [ 83%]
tests/test_syslimits.py::test_ordner_zaehlen_realistisch PASSED          [ 84%]
tests/test_thinning.py::test_ausduennung_ueber_20_tage PASSED            [ 84%]
tests/test_thinning.py::test_gruppen_bleiben_bei_unterschiedlichen_stempeln_konsistent PASSED [ 85%]
tests/test_thinning.py::test_normale_dateien_bleiben_unberuehrt PASSED   [ 85%]
tests/test_thinning.py::test_ausduennung_abschaltbar PASSED              [ 86%]
tests/test_thinning.py::test_gruppenstempel_geht_nur_geschlossen PASSED  [ 86%]
tests/test_transferred.py::test_neuinstallation_loescht_bestandssicherung_nicht PASSED [ 86%]
tests/test_transferred.py::test_eigene_uebertragene_datei_loeschen_erzeugt_auftrag PASSED [ 87%]
tests/test_transferred.py::test_uebernommene_datei_darf_danach_geloescht_werden PASSED [ 87%]
tests/test_transferred.py::test_migration_befuellt_uebertragungsliste_einmalig PASSED [ 88%]
tests/test_transferred.py::test_papierkorb_traegt_aus_der_liste_aus PASSED [ 88%]
tests/test_watch_linux.py::test_eine_instanz_fuer_viele_punkte PASSED    [ 89%]
tests/test_watch_linux.py::test_datei_ereignisse PASSED                  [ 89%]
tests/test_watch_linux.py::test_umbenennung_wird_gepaart PASSED          [ 90%]
tests/test_watch_linux.py::test_ungepaarte_verschiebungen PASSED         [ 90%]
tests/test_watch_linux.py::test_neue_unterordner_werden_sofort_beobachtet PASSED [ 91%]
tests/test_watch_linux.py::test_hineinverschobener_baum_wird_rekursiv_angemeldet PASSED [ 91%]
tests/test_watch_linux.py::test_geloeschter_ordner_traegt_watches_aus PASSED [ 92%]
tests/test_watch_linux.py::test_ordner_umbenennen_behhaelt_watches PASSED [ 92%]
tests/test_watch_linux.py::test_overflow_rueckruf PASSED                 [ 93%]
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
======================= 215 passed in 190.68s (0:03:10) ========================
```

### Abnahme

Befehl: `PYTHONPATH=. python3 -m pytest -v acceptance/`

```
acceptance/test_abnahme_basis.py::test_versionsnummer_ist_die_neue PASSED [  2%]
acceptance/test_abnahme_basis.py::test_versionsnummer_hat_genau_drei_stellen PASSED [  4%]
acceptance/test_abnahme_basis.py::test_version_aus_der_kommandozeile PASSED [  7%]
acceptance/test_abnahme_basis.py::test_changelog_ist_fortlaufend PASSED  [  9%]
acceptance/test_abnahme_basis.py::test_abnahmeprotokoll_zur_version PASSED [ 12%]
acceptance/test_abnahme_basis.py::test_changelog_beginnt_mit_der_basisversion PASSED [ 14%]
acceptance/test_abnahme_basis.py::test_historie_ist_aufbewahrt_nicht_geloescht PASSED [ 17%]
acceptance/test_abnahme_basis.py::test_anwender_dokumentation_ist_aktuell PASSED [ 19%]
acceptance/test_abnahme_basis.py::test_konfigurationsreferenz_ist_vollstaendig PASSED [ 21%]
acceptance/test_abnahme_echtzeit.py::test_neue_datei_kommt_auch_waehrend_des_abgleichs_schnell_an PASSED [ 24%]
acceptance/test_abnahme_echtzeit.py::test_stuendlicher_abgleich_ist_auch_ueber_netzlaufwerk_schnell PASSED [ 26%]
acceptance/test_abnahme_echtzeit.py::test_anzeige_zeigt_nie_gestoppt_solange_crosswalk_arbeitet PASSED [ 29%]
acceptance/test_abnahme_echtzeit.py::test_letzte_uebertragung_bleibt_nach_neustart_sichtbar PASSED [ 31%]
acceptance/test_abnahme_echtzeit.py::test_zeitleiste_daten_in_wenigen_sekunden PASSED [ 34%]
acceptance/test_abnahme_echtzeit.py::test_zeitleiste_ohne_netzlaufwerk_auch_nach_neustart PASSED [ 36%]
acceptance/test_abnahme_echtzeit.py::test_neuer_stand_erscheint_ohne_durchsuchen_des_netzlaufwerks PASSED [ 39%]
acceptance/test_abnahme_echtzeit.py::test_echtzeit_ueberwachung_braucht_nur_wenige_inotify_instanzen PASSED [ 41%]
acceptance/test_abnahme_echtzeit.py::test_journale_und_protokolle_werden_in_bausteinen_nicht_gesichert PASSED [ 43%]
acceptance/test_abnahme_echtzeit.py::test_eigene_ausschluesse_gelten_auch_in_bausteinen PASSED [ 46%]
acceptance/test_abnahme_echtzeit.py::test_baustein_dateien_werden_gedrosselt_aber_nie_verloren PASSED [ 48%]
acceptance/test_abnahme_robustheit.py::test_unlesbarer_ordner_am_ziel_loescht_keinen_mindestbestand PASSED [ 51%]
acceptance/test_abnahme_robustheit.py::test_lesefehler_einer_datei_loescht_keinen_mindestbestand PASSED [ 53%]
acceptance/test_abnahme_robustheit.py::test_nach_der_stoerung_laeuft_die_pflege_normal PASSED [ 56%]
acceptance/test_abnahme_robustheit.py::test_loeschauftrag_fuer_vorhandene_quelle_wird_verworfen PASSED [ 58%]
acceptance/test_abnahme_robustheit.py::test_verworfene_loeschauftraege_loesen_keine_notbremse_aus PASSED [ 60%]
acceptance/test_abnahme_robustheit.py::test_echte_loeschung_geht_weiter_in_den_papierkorb PASSED [ 63%]
acceptance/test_abnahme_staende.py::test_neuere_staende_werden_nicht_geloescht PASSED [ 65%]
acceptance/test_abnahme_staende.py::test_aeltere_staende_werden_zeitgestaffelt_ausgeduennt PASSED [ 68%]
acceptance/test_abnahme_staende.py::test_juengster_aelterer_stand_bleibt_immer PASSED [ 70%]
acceptance/test_abnahme_staende.py::test_mindestbestand_haelt_keine_zusaetzlichen_staende_fest PASSED [ 73%]
acceptance/test_abnahme_staende.py::test_staende_geloeschter_dateien_folgen_der_papierkorbfrist PASSED [ 75%]
acceptance/test_abnahme_staende.py::test_kollisions_stempel_werden_erkannt PASSED [ 78%]
acceptance/test_abnahme_staende.py::test_kollisions_stempel_im_papierkorb_laufen_ab PASSED [ 80%]
acceptance/test_abnahme_staende.py::test_fehlgeschlagener_pflegelauf_laeuft_nicht_im_dauerlauf PASSED [ 82%]
acceptance/test_abnahme_wiederherstellung.py::test_assistent_stellt_thunderbird_her_obwohl_es_schon_einmal_lief PASSED [ 85%]
acceptance/test_abnahme_wiederherstellung.py::test_vorheriger_programmordner_wird_aufbewahrt_nicht_geloescht PASSED [ 87%]
acceptance/test_abnahme_wiederherstellung.py::test_zeitleiste_und_assistent_verhalten_sich_gleich PASSED [ 90%]
acceptance/test_abnahme_wiederherstellung.py::test_dokumente_behalten_die_konfliktregel PASSED [ 92%]
acceptance/test_abnahme_wiederherstellung.py::test_jeder_angebotene_stand_ist_nach_dem_ausduennen_exakt PASSED [ 95%]
acceptance/test_abnahme_wiederherstellung.py::test_geloeschte_wiederhergestellte_datei_wird_spaeter_mitgeloescht PASSED [ 97%]
acceptance/test_abnahme_wiederherstellung.py::test_neuer_rechner_loescht_keine_vorhandene_sicherung PASSED [100%]
======================== 41 passed in 142.45s (0:02:22) ========================
```

### Oberflächen-Tests (GTK4/libadwaita unter xvfb)

Befehl: `xvfb-run -a dbus-run-session -- python3 -m pytest -v tests/test_gui_smoke.py`

```
tests/test_gui_smoke.py::test_window_builds_and_pages_exist dbus-daemon[14838]: [session uid=999 pid=14838] Activating service name='org.a11y.Bus' requested by ':1.1' (uid=999 pid=14839 comm="/usr/bin/python3 -m pytest tests/test_gui_smoke.py" label="kernel")
tests/test_gui_smoke.py::test_status_updates_from_snapshot dbus-daemon[14862]: Successfully activated service 'org.a11y.atspi.Registry'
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
============================== 17 passed in 8.73s ==============================
```

### B4 – 20×-Läufe

Befehle (je 20 Wiederholungen, einzeln):

```
for i in $(seq 1 20); do
  PYTHONPATH=. python3 -m pytest tests/test_engine.py::test_events_do_not_spawn_thread_per_file -q
done
# Ergebnis: 20 grün, 0 rot

for i in $(seq 1 20); do
  PYTHONPATH=. python3 -m pytest tests/test_engine_selection.py::test_neuer_ordner_hinweis_ueber_schwelle -q
done
# Ergebnis: 20 grün, 0 rot
```
