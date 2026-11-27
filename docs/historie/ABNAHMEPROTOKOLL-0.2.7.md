# Abnahmeprotokoll Crosswalk 0.2.7

**Auftraggeber:** Stefan · **Prüfer:** Claude · **Entwickler:** Kimi
**Basis:** `Crosswalk-Quellcode-0.2.6.zip` (abgenommen 22.11.2026)
**Arbeitsauftrag:** `Arbeitsauftrag-0.2.7.md` – „Icon-Thema und
Kleinigkeiten" (Teil 1: Installation verändert das Icon-Thema des
Systems – HOCH; Teil 2: C1–C4 aus der Prüfung von 0.2.6)

**Teststand gesamt: 329 Tests grün – eigene Suite 233 (+1
übersprungen), Oberfläche 27, Abnahme 69 (Basis 9, Installation 12,
Echtzeit 11, Robustheit 6, Stände 8, Suche 5, Wiederherstellung 7,
Wiederherstellung-Baum 11).**

---

## Abnahme-Paket

`acceptance/` wurde vollständig durch das Archiv `acceptance-0.2.7.zip`
ersetzt (unverändert übernommen, nichts ergänzt, nichts geändert, keine
Cache-Dateien, kein `acceptance/README.md`). Nachweis aus dem Ordner
`acceptance/` heraus:

```
$ cd acceptance && sha256sum -c SHA256SUMS
test_abnahme_basis.py: OK
test_abnahme_echtzeit.py: OK
test_abnahme_installation.py: OK
test_abnahme_robustheit.py: OK
test_abnahme_staende.py: OK
test_abnahme_suche.py: OK
test_abnahme_wiederherstellung.py: OK
test_abnahme_wiederherstellung_baum.py: OK
```

Diff zur 0.2.6-Fassung: `test_abnahme_installation.py` ist neu (12
Tests zu Teil 1); in `test_abnahme_basis.py` ändern sich nur Kopfzeile
sowie `VERSION = "0.2.7"` und `VORGAENGER = "0.2.6"`; die sechs übrigen
Dateien sind byte-identisch (per sha256-Nachweis oben und Vergleich mit
dem 0.2.6-Archiv). Einwände gegen die gestellten Tests: keine – alle
Abnahmetests sind unverändert und grün.

## Basislauf gegen 0.2.6 (vor Arbeitsbeginn)

Befehl: `pytest acceptance/ -q` gegen die ausgelieferte 0.2.6 mit dem
neuen Abnahme-Paket. Ergebnis: **18 rot, 51 grün – exakt die im
Arbeitsauftrag erwarteten 18** (6 in `test_abnahme_basis.py`, alle 12
neuen in `test_abnahme_installation.py`). Keine Abweichung vom
erwarteten Basisbild; die 12 neuen Tests scheiterten gegen 0.2.6
bereits am Paket-Inhalt (`index.theme` vorhanden) bzw. am Lauf, weil
`install.sh` 0.2.6 die Datei kopierte.

---

## Teil 1 – Installation verändert das Icon-Thema des Systems (HOCH)

**War in 0.2.6 schon:** Nichts davon – das Paket trug seit 0.2.2 eine
unvollständige `icons/hicolor/index.theme` (nur feste PNG-Größen, kein
`scalable/apps`) bei, `install.sh` kopierte sie per `cp -r` in das
Nutzerverzeichnis und überschrieb dabei auch eine vorhandene Datei des
Nutzers; `uninstall.sh` entfernte sie nicht. GTK nimmt die erste
gefundene `index.theme` eines Themas für alle Basisverzeichnisse –
dadurch fielen alle nur als SVG vorliegenden App-Symbole des Systems
auf Ersatzsymbole zurück (Befund des Auftraggebers, vom Prüfer
bestätigt).

**Neu umgesetzt (1a–1g):**

- **1a – Paket:** `icons/hicolor/index.theme` gelöscht; das Paket
  enthält keine `index.theme` mehr (Abnahme:
  `test_paket_enthaelt_keine_index_theme`).
- **1b – Installation:** Für jede Größe (16, 24, 32, 48, 64, 128, 256,
  512) ruft `install.sh`
  `xdg-icon-resource install --mode user --novendor --noupdate
  --size <n> <png> crosswalk` auf (beide Pflicht-Schalter gesetzt).
  Fehlt das Werkzeug oder scheitert der Aufruf, greift der Ausweichweg:
  Kopie nach `~/.local/share/icons/hicolor/<n>x<n>/apps/crosswalk.png`.
- **1c – Zwischenspeicher:** `gtk-update-icon-cache` läuft nur noch,
  wenn `~/.local/share/icons/hicolor/index.theme` bereits existiert –
  sonst würde der Aufruf selbst eine anlegen.
- **1d – Altlast:** `install.sh` UND `uninstall.sh` entfernen
  `index.theme` nur bei exakt passender sha256-Prüfsumme
  (`380e464acd07db275df8bbbdb21754ebb76e89ad3c024e4e0b2bbaf8b24e55b6`),
  dann auch die nur durch sie entstandene `icon-theme.cache` im selben
  Ordner; mit Protokoll-Hinweis „Entferne fehlerhafte index.theme aus
  Crosswalk 0.2.2–0.2.6". Eine `index.theme` anderen Inhalts (eigene
  Anpassungen, andere Programme) bleibt unangetastet.
- **1e – loses Icon:** `~/.local/share/icons/crosswalk.png` wird nicht
  mehr angelegt; Installation und Deinstallation entfernen ein
  vorhandenes.
- **1f – Deinstallation:** entfernt nur die eigenen `crosswalk.png` je
  Größe; danach höchstens die eigenen Größenordner per `rmdir`, wenn
  leer. Das bisherige `find … -type d -empty -delete` entfällt.
- **1g – Abbruch bei leerem Home:** `grenzen_pruefen` brach bei einem
  Home ohne Unterordner wortlos ab (Glob traf nichts, `find` scheiterte,
  `pipefail`); jetzt mit `nullglob` abgefangen.

**Sofortmaßnahme:** in der Liesmich-Datei unter „Bekannte Probleme"
dokumentiert (Prüfung auf die Crosswalk-Datei, Löschung samt
Zwischenspeicher, danach ab- und anmelden).

### Praxisnachweis Teil 1 – Ersatzdarstellung aus der Sandbox

Der Auftrag verlangt drei Bildschirmfotos von einem echten
Zorin-Desktop (SVG-only-App kaputt nach 0.2.6 / heil nach 0.2.7 /
Crosswalk-Symbol in Menü und Tray). Die Sandbox hat keinen
Zorin-Desktop und keine Sitzung mit Anwendungsmenü – diese Fotos
**kann die Sandbox nicht liefern; den Nachweis auf dem Praxisnotebook macht
der Auftraggeber** (so im Arbeitsauftrag vorgesehen).

Stattdessen ist hier der **Mechanismus selbst** mit echtem GTK4
(4.8.3, wie auf dem Zielsystem) nachgewiesen – drei Proben mit
`Gtk.IconTheme` in einer echten Sitzung unter Xvfb, mit zwei
Icon-Basisverzeichnissen (Nutzer + System) und einem SVG-only-Icon
`nurdemo` im System-Thema:

1. **Gesunde Ausgangslage** (keine `index.theme` im Nutzer-Thema):
   `theme.has_icon("nurdemo")` → **True**.
2. **Stand nach 0.2.6** (die Altlast – byte-genau, sha256
   `380e464a…` geprüft – liegt im Nutzer-Thema):
   `theme.has_icon("nurdemo")` → **False** – der Schaden reproduziert
   sich exakt wie auf dem Zorin-Desktop.
3. **`install.sh` von 0.2.7** gegen dasselbe Home laufen lassen
   (Ausgabe u. a.: „==> Entferne fehlerhafte index.theme aus
   Crosswalk 0.2.2–0.2.6"; Aufrufprotokoll: nur `dpkg -s`-Abfragen und
   `update-desktop-database`, kein `sudo`, kein `apt-get`, kein
   `pkexec`, kein `gtk-update-icon-cache` ohne `index.theme`). Danach:
   `theme.has_icon("nurdemo")` → **True** (SVG-only-Symbole heil) und
   `theme.has_icon("crosswalk")` → **True** (eigenes Symbol auffindbar,
   Grundlage für Menü und Tray; `Icon=crosswalk` steht in der
   installierten `crosswalk.desktop`).

Dazu kommen die 12 gestellten Abnahmetests, die das echte
`install.sh`/`uninstall.sh` in beiden Werkzeug-Varianten ausführen
(mit sich wie das echte verhaltendem `xdg-icon-resource` und ohne
funktionierendes Werkzeug).

---

## Teil 2 – Kleinigkeiten aus der Prüfung von 0.2.6

### C1 – Rechte Seite zurücksetzen

**War in 0.2.6 schon:** Ohne Auswahl zeigte die rechte Seite die
Aufforderung „Wähle links eine Datei, um ihre Stände zu sehen."
(Abschnitt 4b) – aber nur nach einem vollständigen Neueinlesen. Beim
Wechsel zwischen Suche und Baum blieb die zuletzt gewählte Datei samt
aktivem Knopf stehen (auf Bild 05 von 0.2.6 sichtbar: db.sqlite).

**Neu umgesetzt:** Neue Methode `_rechts_zuruecksetzen()` in
`crosswalk/gui/pages.py` – verwirft die Auswahl samt noch laufendem
Ladevorgang, setzt Titel, Hinweis und Stände-Liste zurück und zeigt
wieder die Aufforderung. Aufgerufen in beiden Wechselrichtungen
(Suchfeld geleert → Baum; Suche startet → Trefferliste) und beim
Neueinlesen (`refresh()` nutzt dieselbe Methode – das verwirft dort
jetzt auch laufende Stände-Ladevorgänge der alten Auswahl).
Eigener Oberflächen-Test:
`test_rechte_seite_reset_bei_wechsel_suche_baum`.

### C2 – Lesbarer Programmname

**War in 0.2.6 schon:** Hinweis und Dialog warnten vor der
Programm-Datenbank – nannten das Programm aber mit der
Flatpak-Kennung („org.signal.Signal") bzw. gar nicht.

**Neu umgesetzt:** `_programmname_aus_pfad()` liest bei
Flatpak-Programmen (`.var/app/<kennung>`) den `Name=` aus der
.desktop-Datei des Flatpaks – bevorzugt die deutsche Übersetzung
(`Name[de]=`), gesucht in den Export-Ordnern der Nutzer- und der
System-Installation; ohne Treffer bleibt der letzte Teil der Kennung
(„Signal" statt „org.signal.Signal"). Der Hinweis unter der
Stände-Liste ist dafür dynamisch geworden (Text je Auswahl, neues
Hilfsmodul `_satz_hinweis_text`); der Wiederherstellungs-Dialog nutzt
dieselbe Quelle. Eigene Oberflächen-Tests:
`test_satz_hinweis_bei_suchtreffer` (angepasst: erwartet jetzt den
lesbaren Namen aus einer angelegten .desktop-Datei und verbietet die
Kennung) und `test_programmname_ausweichweg_ohne_desktop_datei` (neu:
Ausweichweg auf den letzten Kennungsteil).

### C3 – Tipp-Pause des Suchfelds nutzen

**War in 0.2.6 schon:** Die Suche startete erst nach einer Tipp-Pause
(1b) – als eigener GLib-Zeitgeber mit 300 ms. Der lief aber erst, nachdem
das Suchfeld selbst sein Signal geschickt hatte (eingebaute
Verzögerung 150 ms) – effektiv also etwa 450 ms nach dem letzten
Tastendruck.

**Neu umgesetzt:** Das Suchfeld bekommt `search-delay = 300 ms`; der
eigene Zeitgeber (`_such_timer`, `TIPP_PAUSE_MS`) ist vollständig
entfernt. Die Suche startet jetzt 300 ms nach dem letzten
Tastendruck. Der eigene 0.2.6-Test
`test_tipp_pause_kein_suchlauf_je_tastendruck` blieb **unverändert
grün** – das eingebaute Verhalten ist mit der Forderung aus 1b
deckungsgleich (kein Suchlauf je Tastendruck, ein Zeichen → Hinweis,
angefragt wird mit `grenze=201`).

### C4 – Bildordner früherer Versionen

**Neu umgesetzt:** `docs/abnahme-0.2.5/` und `docs/abnahme-0.2.6/`
liegen unter `docs/historie/`; in `docs/` steht nur noch
`abnahme-0.2.7/`. Ebenso ist das Abnahmeprotokoll 0.2.6 nach
`docs/historie/` umgezogen. Abnahme:
`test_nur_aktuelle_abnahmebilder_in_docs` (grün).

---

## Auffälligkeiten und Hinweise

- **Testinfrastruktur Sandbox (kein Produktbefund):** Die Sandbox hat
  keine schreibbaren System-Python-Verzeichnisse; `watchdog` liegt
  dort in der Benutzer-Site und wäre im Test-Home unsichtbar. Für die
  Testläufe wurde `python3` über einen vorgeschalteten Aufruf
  um die Benutzer-Site ergänzt (PATH-Wrapper). Auf dem Zielsystem
  kommt `watchdog` aus dem Debian-Paket `python3-watchdog`
  (systemweit) – der Wrapper ist reine Sandbox-Infrastruktur und
  ändert nichts am Geprüften: `install.sh` muss das Modul in einem
  fremden Home finden können, und genau das wird geprüft.
- **Bildschirmfoto 02 (Dialog):** Unter Xvfb läuft kein
  Fenstermanager; der Dialog erscheint deshalb oben links statt
  zentriert über dem Fenster (GTK-Meldung „mapped without a transient
  parent" ist eine Folge davon). Inhalt und Text sind davon
  unberührt; auf dem echten Desktop sitzt der Dialog mittig.
- **Produktionsbeobachtung des Auftraggebers (kein Bestandteil von
  0.2.7):** Der gemeldete Wächter-Alarm bei einer großen Einzeldatei
  (Zorin-ISO) ist aus 0.2.7-Sicht ein Fehlalarm: Der Übertragungs-
  Wächter misst den Fortschritt pro abgeschlossener Datei; während
  einer einzigen langen Kopie schweigt er, obwohl Daten fließen. Die
  Meldung heilt sich nach Abschluss der Datei von selbst. Fix-Ansatz
  für eine spätere Version (Entscheidung beim Auftraggeber):
  blockweises Kopieren (z. B. 4 MB) mit Fortschritts-Meldung je
  Block – macht zugleich die Durchsatzanzeige live.

## Bildschirmfotos (docs/abnahme-0.2.7/)

Alle Bilder zeigen das echte Hauptfenster der Anwendung (erzeugt mit
`docs/abnahme-0.2.7/bilder_erzeugen.py` unter Xvfb, 1400×900):

- **01-c2-hinweis-lesbarer-name.png** – Suche „db.sqlite", Treffer
  gewählt: Der Hinweis unter den Ständen nennt „Signal" statt
  „org.signal.Signal" (C2); zugleich der Ausgangszustand für C1
  (rechte Seite gefüllt, Knopf aktiv).
- **02-c2-dialog-programmname.png** – Der Wiederherstellungs-Dialog
  nennt ebenfalls „Signal" (C2).
- **03-c1-wechsel-zum-baum.png** – Nach dem Leeren des Suchfelds ist
  der Baum wieder da und die rechte Seite zeigt wieder die
  Aufforderung „Wähle links eine Datei, um ihre Stände zu sehen.";
  beide Knöpfe sind abgeblendet (C1 – in 0.2.6 blieb hier db.sqlite
  samt aktivem Knopf stehen).

## Lieferumfang

`Crosswalk-Quellcode-0.2.7.zip` – ohne Oberordner (4d), ohne
Cache-Dateien (`__pycache__`, `.pytest_cache`), einschließlich
`docs/abnahme-0.2.7/bilder_erzeugen.py` und der drei Bilder. Das
Archiv wurde nach dem Packen entpackt und aus der entpackten Kopie
heraus vollständig verifiziert (eigene Suite, Abnahme, Oberfläche);
Ergebnis in der Begleitnachricht zusammen mit der sha256-Prüfsumme.

---

## Testausgaben (vollständig)

### Eigene Suite (headless)

```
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

================== 233 passed, 1 skipped in 193.59s (0:03:13) ==================
```

### Oberflächen-Tests (GTK4/libadwaita unter xvfb)

```
============================= test session starts ==============================
platform linux -- Python 3.11.2, pytest-7.2.1, pluggy-1.0.0+repack -- /usr/bin/python3
cachedir: .pytest_cache
rootdir: /mnt/agents/output/Crosswalk
collecting ... collected 27 items

PASSED       [  3%]
PASSED        [  7%]
tests/test_gui_smoke.py::test_status_gerade_eben_bereich PASSED          [ 11%]
tests/test_gui_smoke.py::test_tab_switching PASSED                       [ 14%]
tests/test_gui_smoke.py::test_theme_switching PASSED                     [ 18%]
tests/test_gui_smoke.py::test_delete_guard_dialog_flow PASSED            [ 22%]
tests/test_gui_smoke.py::test_selection_page_lists_home_folders PASSED   [ 25%]
tests/test_gui_smoke.py::test_wizard_builds_three_steps PASSED           [ 29%]
tests/test_gui_smoke.py::test_wizard_shows_existing_backup_options PASSED [ 33%]
tests/test_gui_smoke.py::test_restore_wizard_flow PASSED                 [ 37%]
tests/test_gui_smoke.py::test_excludes_hint_accept_flow PASSED           [ 40%]
tests/test_gui_smoke.py::test_human_size_deutsch_dezimal PASSED          [ 44%]
tests/test_gui_smoke.py::test_einstellungen_refresh_laedt_neues_ziel PASSED [ 48%]
tests/test_gui_smoke.py::test_einstellungen_zeigt_aufbewahrte_daten PASSED [ 51%]
tests/test_gui_smoke.py::test_kein_sichtbarer_synology_hinweis_mehr PASSED [ 55%]
tests/test_gui_smoke.py::test_no_qt_anywhere PASSED                      [ 59%]
tests/test_gui_smoke.py::test_status_eingeschraenkte_ueberwachung_ehrlich PASSED [ 62%]
tests/test_gui_smoke.py::test_reiter_heisst_wiederherstellung PASSED     [ 66%]
tests/test_gui_smoke.py::test_ladeanzeige_sichtbar_waehrend_ladens PASSED [ 70%]
tests/test_gui_smoke.py::test_programmdaten_knoten_zugeklappt PASSED     [ 74%]
tests/test_gui_smoke.py::test_wiederherstellen_ohne_zielort_dialog PASSED [ 77%]
tests/test_gui_smoke.py::test_tipp_pause_kein_suchlauf_je_tastendruck PASSED [ 81%]
tests/test_gui_smoke.py::test_hinweis_mehr_als_200_treffer PASSED        [ 85%]
tests/test_gui_smoke.py::test_satz_hinweis_bei_suchtreffer PASSED        [ 88%]
tests/test_gui_smoke.py::test_programmname_ausweichweg_ohne_desktop_datei PASSED [ 92%]
tests/test_gui_smoke.py::test_rechte_seite_reset_bei_wechsel_suche_baum PASSED [ 96%]
tests/test_gui_smoke.py::test_vorauswahl_neuester_stand PASSED           [100%]

============================= 27 passed in 21.73s ==============================
```

### Abnahme-Suite (gestellte Tests, unverändert)

```
============================= test session starts ==============================
platform linux -- Python 3.12.12, pytest-9.2.0, pluggy-1.7.0 -- /usr/local/bin/python3
cachedir: .pytest_cache
rootdir: /mnt/agents/output/Crosswalk
plugins: anyio-4.9.0
collecting ... collected 69 items

acceptance/test_abnahme_basis.py::test_versionsnummer_ist_die_neue PASSED [  1%]
acceptance/test_abnahme_basis.py::test_versionsnummer_hat_genau_drei_stellen PASSED [  2%]
acceptance/test_abnahme_basis.py::test_version_aus_der_kommandozeile PASSED [  4%]
acceptance/test_abnahme_basis.py::test_changelog_ist_fortlaufend PASSED  [  5%]
acceptance/test_abnahme_basis.py::test_abnahmeprotokoll_zur_version PASSED [  7%]
acceptance/test_abnahme_basis.py::test_changelog_beginnt_mit_der_basisversion PASSED [  8%]
acceptance/test_abnahme_basis.py::test_historie_ist_aufbewahrt_nicht_geloescht PASSED [ 10%]
acceptance/test_abnahme_basis.py::test_anwender_dokumentation_ist_aktuell PASSED [ 11%]
acceptance/test_abnahme_basis.py::test_konfigurationsreferenz_ist_vollstaendig PASSED [ 13%]
acceptance/test_abnahme_echtzeit.py::test_neue_datei_kommt_auch_waehrend_des_abgleichs_schnell_an PASSED [ 14%]
acceptance/test_abnahme_echtzeit.py::test_stuendlicher_abgleich_ist_auch_ueber_netzlaufwerk_schnell PASSED [ 15%]
acceptance/test_abnahme_echtzeit.py::test_anzeige_zeigt_nie_gestoppt_solange_crosswalk_arbeitet PASSED [ 17%]
acceptance/test_abnahme_echtzeit.py::test_letzte_uebertragung_bleibt_nach_neustart_sichtbar PASSED [ 18%]
acceptance/test_abnahme_echtzeit.py::test_zeitleiste_daten_in_wenigen_sekunden PASSED [ 20%]
acceptance/test_abnahme_echtzeit.py::test_zeitleiste_ohne_netzlaufwerk_auch_nach_neustart PASSED [ 21%]
acceptance/test_abnahme_echtzeit.py::test_neuer_stand_erscheint_ohne_durchsuchen_des_netzlaufwerks PASSED [ 23%]
acceptance/test_abnahme_echtzeit.py::test_echtzeit_ueberwachung_braucht_nur_wenige_inotify_instanzen PASSED [ 24%]
acceptance/test_abnahme_echtzeit.py::test_journale_und_protokolle_werden_in_bausteinen_nicht_gesichert PASSED [ 26%]
acceptance/test_abnahme_echtzeit.py::test_eigene_ausschluesse_gelten_auch_in_bausteinen PASSED [ 27%]
acceptance/test_abnahme_echtzeit.py::test_baustein_dateien_werden_gedrosselt_aber_nie_verloren PASSED [ 28%]
acceptance/test_abnahme_installation.py::test_paket_enthaelt_keine_index_theme PASSED [ 30%]
acceptance/test_abnahme_installation.py::test_installation_legt_keine_index_theme_an[xdg-icon-resource] PASSED [ 31%]
acceptance/test_abnahme_installation.py::test_installation_legt_keine_index_theme_an[ohne-xdg-utils] PASSED [ 33%]
acceptance/test_abnahme_installation.py::test_vorhandene_index_theme_bleibt_unveraendert[xdg-icon-resource] PASSED [ 34%]
acceptance/test_abnahme_installation.py::test_vorhandene_index_theme_bleibt_unveraendert[ohne-xdg-utils] PASSED [ 36%]
acceptance/test_abnahme_installation.py::test_altlast_aus_0_2_2_bis_0_2_6_wird_entfernt[xdg-icon-resource] PASSED [ 37%]
acceptance/test_abnahme_installation.py::test_altlast_aus_0_2_2_bis_0_2_6_wird_entfernt[ohne-xdg-utils] PASSED [ 39%]
acceptance/test_abnahme_installation.py::test_deinstallation_entfernt_nur_eigene_dateien[xdg-icon-resource] PASSED [ 40%]
acceptance/test_abnahme_installation.py::test_deinstallation_entfernt_nur_eigene_dateien[ohne-xdg-utils] PASSED [ 42%]
acceptance/test_abnahme_installation.py::test_deinstallation_entfernt_altlast[xdg-icon-resource] PASSED [ 43%]
acceptance/test_abnahme_installation.py::test_deinstallation_entfernt_altlast[ohne-xdg-utils] PASSED [ 44%]
acceptance/test_abnahme_installation.py::test_nur_aktuelle_abnahmebilder_in_docs PASSED [ 46%]
acceptance/test_abnahme_robustheit.py::test_unlesbarer_ordner_am_ziel_loescht_keinen_mindestbestand PASSED [ 47%]
acceptance/test_abnahme_robustheit.py::test_lesefehler_einer_datei_loescht_keinen_mindestbestand PASSED [ 49%]
acceptance/test_abnahme_robustheit.py::test_nach_der_stoerung_laeuft_die_pflege_normal PASSED [ 50%]
acceptance/test_abnahme_robustheit.py::test_loeschauftrag_fuer_vorhandene_quelle_wird_verworfen PASSED [ 52%]
acceptance/test_abnahme_robustheit.py::test_verworfene_loeschauftraege_loesen_keine_notbremse_aus PASSED [ 53%]
acceptance/test_abnahme_robustheit.py::test_echte_loeschung_geht_weiter_in_den_papierkorb PASSED [ 55%]
acceptance/test_abnahme_staende.py::test_neuere_staende_werden_nicht_geloescht PASSED [ 56%]
acceptance/test_abnahme_staende.py::test_aeltere_staende_werden_zeitgestaffelt_ausgeduennt PASSED [ 57%]
acceptance/test_abnahme_staende.py::test_juengster_aelterer_stand_bleibt_immer PASSED [ 59%]
acceptance/test_abnahme_staende.py::test_mindestbestand_haelt_keine_zusaetzlichen_staende_fest PASSED [ 60%]
acceptance/test_abnahme_staende.py::test_staende_geloeschter_dateien_folgen_der_papierkorbfrist PASSED [ 62%]
acceptance/test_abnahme_staende.py::test_kollisions_stempel_werden_erkannt PASSED [ 63%]
acceptance/test_abnahme_staende.py::test_kollisions_stempel_im_papierkorb_laufen_ab PASSED [ 65%]
acceptance/test_abnahme_staende.py::test_fehlgeschlagener_pflegelauf_laeuft_nicht_im_dauerlauf PASSED [ 66%]
acceptance/test_abnahme_suche.py::test_suche_erst_ab_zwei_zeichen PASSED [ 68%]
acceptance/test_abnahme_suche.py::test_suche_ist_begrenzt PASSED         [ 69%]
acceptance/test_abnahme_suche.py::test_treffer_im_dateinamen_vor_treffern_im_ordnerpfad PASSED [ 71%]
acceptance/test_abnahme_suche.py::test_suchtreffer_datenbank_traegt_satz PASSED [ 72%]
acceptance/test_abnahme_suche.py::test_suchtreffer_gleicht_dem_baumeintrag PASSED [ 73%]
acceptance/test_abnahme_wiederherstellung.py::test_assistent_stellt_thunderbird_her_obwohl_es_schon_einmal_lief PASSED [ 75%]
acceptance/test_abnahme_wiederherstellung.py::test_vorheriger_programmordner_wird_aufbewahrt_nicht_geloescht PASSED [ 76%]
acceptance/test_abnahme_wiederherstellung.py::test_zeitleiste_und_assistent_verhalten_sich_gleich PASSED [ 78%]
acceptance/test_abnahme_wiederherstellung.py::test_dokumente_behalten_die_konfliktregel PASSED [ 79%]
acceptance/test_abnahme_wiederherstellung.py::test_jeder_angebotene_stand_ist_nach_dem_ausduennen_exakt PASSED [ 81%]
acceptance/test_abnahme_wiederherstellung.py::test_geloeschte_wiederhergestellte_datei_wird_spaeter_mitgeloescht PASSED [ 82%]
acceptance/test_abnahme_wiederherstellung.py::test_neuer_rechner_loescht_keine_vorhandene_sicherung PASSED [ 84%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_unveraenderte_datei_ist_auffindbar PASSED [ 85%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_datei_mit_staenden_und_geloeschte_datei PASSED [ 86%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_wurzel_zeigt_ordner_und_einen_knoten_programmdaten PASSED [ 88%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_programmdaten_knoten_enthaelt_die_versteckten_eintraege PASSED [ 89%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_staende_beginnen_mit_dem_aktuellen_stand PASSED [ 91%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_datenbank_steht_als_ein_eintrag_mit_satz PASSED [ 92%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_datenbank_kommt_nur_als_satz_zurueck PASSED [ 94%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_aktueller_stand_einer_datenbank_als_satz PASSED [ 95%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_wiederherstellung_nur_an_den_originalort PASSED [ 97%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_wiederherstellung_ist_umkehrbar PASSED [ 98%]
acceptance/test_abnahme_wiederherstellung_baum.py::test_blaettern_ohne_zugriff_auf_den_sicherungsordner PASSED [100%]

======================== 69 passed in 151.68s (0:02:31) ========================
```
