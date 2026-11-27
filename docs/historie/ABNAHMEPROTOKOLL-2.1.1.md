# Abnahmeprotokoll Crosswalk 2.1.1

**Datum:** 18.11.2026
**Auftrag:** Crosswalk-Arbeitsauftrag 2.1.1 (Korrekturen) / 2.2.0
(Struktur) – **Stufe A (2.1.1)**, Peer-Review-Befunde K1, K2, H1–H3,
M1–M4, N
**Ergebnis:** **Alle Abnahmepunkte bestanden** · 137 automatische Tests
grün (125 Engine/Auswahl + 12 Oberfläche) · Skript-Abnahme 13/13

Nachweise:

- `docs/abnahme_2.1.1.py` – Skript-Teil der Abnahme (reale Engine,
  keine Stelvertreter), Ausgabe in `docs/abnahme_2.1.1_ausgabe.txt`.
- `docs/pytest-2.1.1.txt` – vollständige `pytest -v`-Ausgabe beider
  Suiten (alle grün).
- `docs/abnahme-m4-gerade-eben.png` – Screenshot für M4.

Je Befund existiert mindestens ein pytest-Test, der den Fehler vor dem
Fix reproduziert hat; alle 75 Engine-Tests von 2.1.0 laufen unverändert
grün (Gesamtzahl gewachsen auf 125 + 12).

---

## K1 – KRITISCH: Neuinstallation mit bestehender Sicherung

**Gefordert:** Szenario (200 Dateien am Ziel, 1 neue lokale Datei) → 0
Löschaufträge · eigene Datei löschen → genau 1 Löschauftrag · Assistent
mit drei Optionen · Migration füllt `transferred` einmalig.

**Durchgeführt wie beschrieben** (Skript-Teil 1, reale Engine):

| Prüfpunkt | Ergebnis |
|---|---|
| 200-Dateien-Szenario, Löschaufträge während des gesamten Erstabgleichs beobachtet | **0** (vor dem Fix: 200) |
| Sicherung danach unversehrt | 201 Dateien am Ziel (200 Bestand + `neu.txt`), Papierkorb leer |
| Einziger Upsert | `neu.txt` liegt im Sicherungsordner |
| Eigene Datei (`neu.txt`) lokal gelöscht | **genau 1** Löschauftrag, Datei im Papierkorb |
| Migration (einmalig, Protokollzeile) | „Einmalige Übernahme der bestehenden Sicherung: 3 identische Dateien in die Übertragungsliste aufgenommen.“ |

**Zusätzlich abgesichert durch pytest:**

- `test_transferred.py::test_neuinstallation_loescht_bestandssicherung_nicht`
- `test_transferred.py::test_eigene_uebertragene_datei_loeschen_erzeugt_auftrag`
- `test_transferred.py::test_uebernommene_datei_darf_danach_geloescht_werden`
- `test_transferred.py::test_migration_befuellt_uebertragungsliste_einmalig`
- `test_transferred.py::test_papierkorb_traegt_aus_der_liste_aus`
- `test_engine.py::test_full_scan_detects_delete_while_stopped`
  (echter Neustart mit derselben Zustandsdatenbank)

**Assistent (drei Optionen):**
`test_gui_smoke.py::test_wizard_shows_existing_backup_options` – Karte
„… liegt bereits eine Sicherung …“ mit genau drei Schaltflächen
(„Daten auf diesen Rechner zurückholen“, „Sicherung auf diesem Rechner
fortführen“, „Anderen Ordner wählen“); Klick auf „Fortführen“ setzt
`adopt_existing_on_start` und führt weiter. Dass „Fortführen“ nur
**identische** Dateien in die Übertragungsliste aufnimmt, prüfen
`test_migration_befuellt_uebertragungsliste_einmalig` (strikter
Inhaltsvergleich) und der Skript-Lauf (3 von 200 übernommen, Rest
unangetastet).

**Notbremse in den ersten 24 h:** „Löschaufträge verwerfen“ ist dann
die hervorgehobene Standard-Schaltfläche mit erklärendem Text
(`test_gui_smoke.py::test_delete_guard_dialog_flow`).

## K2 – KRITISCH: Bausteine aus der aktuellen Sicherung wiederherstellen

**Gefordert:** Echter Wiederherstellungstest Thunderbird (Konto,
Filterregel, Add-on, Adressbuch) und Brave (Lesezeichen, Erweiterungen):
Profilordner komplett umbenennen → „Letzte Sicherung“ wiederherstellen
→ Vergleich. T1/T2/T3-Komposition der „Stände“.

**Durchgeführt wie beschrieben** (Skript-Teil 2, reale Engine):
Thunderbird-Profil mit Konto (`prefs.js` mit Identität/Server),
Filterregel (`ImapMail/…/msgFilterRules.dat`), Add-on
(`extensions/…/manifest.json` + `extensions.json`) und Adressbuch
(`abook.sqlite`) sowie Brave (Lesezeichen, Erweiterung, „Local State“)
gesichert; danach `~/.thunderbird` und der Brave-Ordner **komplett
umbenannt**; Wiederherstellung über `restore_preset(…, None)` – genau
der Aufruf, den die Zeitleisten-Schaltfläche „Letzte Sicherung“
auslöst.

| Prüfpunkt | Ergebnis |
|---|---|
| Thunderbird wiederhergestellt | 9 Dateien, **0 Abweichungen** im Dateivergleich, keine Fehlerhinweise |
| Brave wiederhergestellt | 4 Dateien, **0 Abweichungen** im Dateivergleich |
| Ordnerstruktur auf leerem System | Profil- und Browser-Verzeichnisse neu angelegt (K2.3) |
| Zwischenspeicher | weder `cache2` noch Browser-`Cache` wurden gesichert |

**Abweichung (vom Auftrag ausdrücklich so vorgesehen):** In der
Prüfumgebung ist Thunderbird nicht installiert; der Auftrag lässt
diesen Fall ausdrücklich zu („… sonst mit Dateivergleich: alle
Positivlisten-Dateien vorhanden und inhaltsgleich“). Der Dateivergleich
lief wie oben: alle Positivlisten-Dateien vorhanden und bytweise
inhaltsgleich. Der Start des Programms selbst liegt außerhalb der
App – mit `profiles.ini`, Konto, Filter, Add-on und Adressbuch an
Ort und Stelle startet Thunderbird in diesen Stand.

**T1/T2/T3-Komposition:** `test_restore.py::test_stand_vom_t_komposition`
– Datei A zu T1 und T3 geändert, Datei B nur zu T2, Datei C nie
überschrieben → „Stand vom T2“ liefert A in der Fassung zwischen T1
und T3, B in der Fassung vor T2, C im aktuellen Stand.

**Weitere pytest-Absicherung:** `test_restore.py` (10 Tests:
Sichtbarkeit des Bausteins, gelöschte Dateien nicht in „Letzte
Sicherung“, nicht rekonstruierbare Datei → ehrlicher Hinweis,
Konfliktregel „(wiederhergestellt)“ inkl. Nummerierung,
Fortschritts-Rückruf, Ordnerfilter) und
`test_gui_smoke.py::test_restore_wizard_flow` (drei Schritte,
Ankreuzen, Ergebnis-Übersicht, „Programm vorher installieren, aber
nicht starten“).

## H1 – HOCH: Snap-Bausteine werden gesichert

**Gefordert:** Baustein-Datei unter `snap/` wird trotz
`excluded_toplevel = ["snap"]` gesichert; andere Dateien unter `snap/`
bleiben ausgeschlossen.

**Durchgeführt (pytest):** `test_selection.py` Abschnitt H1 –
angeplegter Snap-Baustein mit `excluded_toplevel=["snap"]`:
Baustein-Datei → ausgewählt (`True`), beliebige andere Datei unter
`snap/` → nicht ausgewählt (`False`). Die Baustein-Zuordnung greift
vor der Ausblendung der obersten Ebene.

## H2 – HOCH: Wiederherstellen der Desktop-Einstellungen wirkt

**Gefordert:** Einstellung ändern → sichern → erneut ändern → Stand
wiederherstellen → `dconf read` liefert den alten Wert (dconf im Test
über `DCONF_PROFILE`/temporäre Datenbank oder Mock).

**Durchgeführt (pytest, Mock-Variante – vom Auftrag ausdrücklich
zugelassen):** `test_dconf.py`:

- `test_abzug_frisch_und_gleicher_stempel` – der Abzug wird einmal pro
  Übertragungslauf frisch geschrieben, BEVOR das erste Gruppenmitglied
  übertragen wird; `user` und `dconf-sicherung.txt` tragen im
  Sicherungsordner identische Stand-Stempel.
- `test_wiederherstellung_nutzt_abzug_des_gewaehlten_stands` –
  `dconf load` erhält per Standardeingabe exakt den Abzug des
  **gewählten** Stands (`dconf read`-Äquivalent: Inhalt geprüft), die
  lokale Binärdatei bleibt unangetastet.
- `test_wiederherstellung_ohne_abzug_meldet_ehrlich` und
  `test_wiederherstellung_dconf_fehlschlag_ist_klarer_fehler` – kein
  Abzug bzw. Fehlschlag → klare Fehlermeldung statt Erfolgstoast.
- `test_gruppe_user_und_abzug_von_beiden_seiten` – die Gruppe gilt von
  beiden Seiten (Binärdatei und Abzug).

## H3 – HOCH: Gruppen vollständig bei Mehrfach-Mitgliedschaft

**Gefordert:** Änderung an `key4.db` → alle fünf Dateien (Zugänge +
OpenPGP) mit identischem Stempel versioniert.

**Durchgeführt (pytest):**
`test_engine_selection.py::test_gruppe_vereinigung_alle_fuenf_dateien`
– reale Engine: `key4.db` geändert → je genau eine Version von
`logins.json`, `key4.db`, `secring.gpg`, `pubring.gpg`,
`encrypted-openpgp-passphrase.txt`, alle fünf mit **identischem**
Stempel. Dazu die Einheitstests
`test_selection.py::test_gruppen_vereinigung_transitiv_von_jedem_mitglied`
(Vereinigung, transitiv geschlossen, von jedem Mitglied aus).

## M1 – MITTEL: Zeitbasierte Aufbewahrung der Baustein-Stände

**Gefordert:** Künstliche Stempel über 20 Tage → danach 1 Stand/Tag für
14 Tage + alle der letzten 24 h; Gruppen vollständig.

**Durchgeführt (pytest):** `test_thinning.py::test_ausduennung_ueber_20_tage`
– 20 Tage × 3 Gruppen-Stempel/Tag + frische Stempel: alle Stände der
letzten 24 h bleiben, für die Tage −2 bis −14 bleibt je genau der
jüngste, älteres ist weg; die Gruppen (`logins.json`/`key4.db`)
behalten exakt dieselben Stempel-Mengen (geschlossen).
Zusatz: `test_normale_dateien_bleiben_unberuehrt` (Anzahl-Regel
unverändert), `test_ausduennung_abschaltbar` (`baustein_tage = 0`),
`test_gruppenstempel_geht_nur_geschlossen`. Der Schwellwert ist in
Einstellungen → Erweitert einstellbar (1–90, Standard 14).

## M2 – MITTEL: Engere Überwachung der Baustein-Wurzeln

**Gefordert:** Protokoll der Beobachtungspunkte vorher/nachher auf
einem System mit Brave, Thunderbird und mindestens drei
Flatpak-Programmen · Test: 1.000 Dateien in Brave `Cache/` → kein
Aufruf von `notify_changed`.

**Durchgeführt wie beschrieben** (Skript-Teil 3, Landschaft: Brave mit
Cache/Code Cache/GPUCache/Service Worker, Thunderbird-Profil mit
cache2/ImapMail/Mail, drei Flatpak-Programme mit je config+cache):

| | Beobachtungspunkte |
|---|---|
| **Vorher** (Verhalten 2.1.0: jede Baustein-Wurzel rekursiv) | **27**, darunter sämtliche Cache-, Mail- und Flatpak-Ablagen |
| **Nachher** (2.1.1) | **16**: Quellwurzel flach, Baustein-Wurzeln und Profilordner flach, nur `Extensions`, „Local Extension Settings“, `calendar-data` und je Flatpak-`config` rekursiv – **kein** Punkt auf Cache/GPUCache/Service Worker/cache2/ImapMail/Mail |

Die vollständige Punkteliste steht in `docs/abnahme_2.1.1_ausgabe.txt`.
Die Demo-Landschaft nutzt leere Cache-Ordner; auf einem echten System
mit gefüllten Caches ist die Ersparnis um Größenordnungen größer, weil
jeder Cache-Unterordner vorher einen eigenen Kernel-Watch kostete.

**1.000-Dateien-Test:**
`test_watches.py::test_1000_cache_dateien_kein_notify` – 1.000 Dateien
in Brave `Cache/` erzeugt → **kein einziger** Aufruf von
`notify_changed` (Gegenprobe: Änderung an `Bookmarks` kommt sofort an).
Strukturell zusätzlich: `test_beobachtungspunkte_verengt` und
`test_neue_flatpak_app_taucht_in_wunschliste_auf` (neue Flatpak-Apps
werden über den flachen `.var/app`-Punkt erkannt).

## M3 – MITTEL: Alte Ausschlusslisten bei bestehenden Installationen

**Durchgeführt (pytest):** `test_m3_migration.py` (6 Tests) – exakte
1.5.x-Standardliste → einmalig automatisch ersetzt (Protokollzeile);
selbst geänderte Liste mit alten Relikten → bleibt unverändert, ein
einmaliger Hinweis erscheint unter Einstellungen → Erweitert mit
„Übernehmen“/„Meine Liste behalten“
(`test_gui_smoke.py::test_excludes_hint_accept_flow`); Liste ohne
Relikte oder aktuelle Liste → keine Aktion.

**Hinweis zur Vorgehensweise (keine Abweichung vom Abnahmepfad):** Die
1.5.x-Standardliste wurde aus den Änderungseinträgen von 1.6.1 und
2.0.0 rekonstruiert (im Quelltext dokumentiert). Trüge die
Rekonstruktion an einer Stelle fehl, landet die Konfiguration
automatisch im sicheren Zweig: Liste bleibt, Hinweis wird angeboten –
es gibt keinen Datenverlust-Pfad.

## M4 – MITTEL: Live-Anzeige „Gerade eben“

**Gefordert:** GUI-Test **oder** Screenshot im Abnahmeprotokoll während
eines Erstabgleichs mit ≥ 5.000 Dateien: Liste läuft sichtbar, Fenster
bleibt bedienbar. (Beides erbracht.)

**Screenshot:** `docs/abnahme-m4-gerade-eben.png` – Erstabgleich mit
**5.200 Dateien**; aufgenommen mitten im Lauf (Zustand
„Synchronisiere“, 29 %, 1.500 übertragen, 3.700 ausstehend). Sichtbar:
Zeile „Übertrage: Bilder/Urlaub 2025/datei_1499.jpg · 3000
Dateien/Minute · 2,6 MB/s“ und darunter die letzten acht Aktionen im
Format `13:03:46 · gesichert · Bilder/Urlaub 2025/datei_1499.jpg ·
50,0 KB` (neueste oben). Fortschrittsbalken und Zähler liefen während
der Aufnahme weiter (Aktualisierung gedämpft auf 2×/Sekunde), das
Fenster blieb bedienbar.

**GUI-Test:** `test_gui_smoke.py::test_status_gerade_eben_bereich` –
acht Zeilen, Format mit deutschem Dezimalkomma, Ruhezeile „Alles
aktuell. Zuletzt gesichert: … um 12:31“, Vorrang der Vorgangszeile mit
Durchsatz.

**Engine-Absicherung:** `tests/test_activity.py` (9 Tests) –
Snapshot-Felder, Ringpuffer-Größe 50, Größenangaben, „älterer Stand
angelegt“/„in den Papierkorb“/„wiederhergestellt“,
„übersprungen (wird noch geschrieben)“ genau einmal je Datei
(kein Puffer-Fluten), gleitendes 30-Sekunden-Durchsatzfenster.

## N – NIEDRIG: Kleinkorrekturen

Alle sieben Punkte umgesetzt (Details im CHANGELOG 2.1.1): toter Code
`_enqueue_settled()` entfernt; `Config.validate()` ohne Fachbegriffe;
Kommentar-Korrektur in `config.py`; segmentweiser Mustervergleich
(`*` = ein Segment, `**` = beliebig viele, mit Tests für beide Fälle);
`requirements.txt` auf `watchdog>=3.0` (die getestete
Systempaket-Version von Ubuntu 24.04); pip-Fallback in `install.sh`
entfernt (PEP 668) mit direktem Verweis auf
`sudo apt install python3-watchdog`; GUI-Tests überspringen sauber bei
kaputter PyGObject-Installation.

**Anmerkung zum watchdog-Punkt:** Die gesamte Testsuite dieser Abnahme
lief gegen watchdog **3.0.0** (die Ubuntu-24.04-Systemversion).

---

## Test-Ausgangslage (für die Nachvollziehbarkeit)

- Engine/Auswahl/Wiederherstellung: `cd Crosswalk && python3 -m pytest
  tests/ -q --ignore=tests/test_gui_smoke.py` → **125 passed**
- Oberfläche (GTK4/libadwaita unter xvfb + dbus-run-session):
  `python3 -m pytest tests/test_gui_smoke.py -q` → **12 passed**
- Skript-Abnahme: `python3 docs/abnahme_2.1.1.py` → **13/13**

Alle Ausgaben liegen diesem Protokoll bei. Stufe B (2.2.0, Struktur)
wird erst nach Abnahme von 2.1.1 begonnen.
