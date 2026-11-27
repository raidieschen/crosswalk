# Abnahmeprotokoll 2.1.3

Datum: 2026-11-19 · Basis: Stand 2.1.2 · Arbeitsauftrag 2.1.3
(„Echtzeit-Sicherung zuverlässig“ – Vorrang vor 2.2.0; kein
Refactoring außerhalb der genannten Stellen). **Der Auftrag wurde im
Verlauf an Ort und Stelle erweitert** (Praxisbefund 7 → neuer
Abschnitt 0 „KRITISCH – Echtzeit-Überwachung fällt komplett aus
(inotify-Instanzen)“ mit 0a–0d und neuer Abschnitt 6 „NIEDRIG –
Electron-Zwischenspeicher“); die erweiterte Abnahme enthält jetzt
6 Tests, die unverändert übernommen wurden (sha256-Nachweis unten).

**Gesamtergebnis: alle 6 neuen Abnahmetests grün, alle 7 Abnahmetests
aus 2.1.2 weiter grün, alle 203 eigenen Tests grün (173 Engine +
13 Abnahme + 17 Oberfläche).**

## Nachweise

- Abnahmedateien unverändert übernommen, Prüfung bestanden:

  ```
  $ cd acceptance && sha256sum -c SHA256SUMS
  test_abnahme_2_1_2.py: OK
  test_abnahme_2_1_3.py: OK
  ```

- Gegenproben (`docs/pytest-baseline-2.1.3.txt`):
  - **Stand 2.1.2 + watchdog 3.0.0** (Zielsystem-Version): alle 6
    neuen Abnahmetests **fehlgeschlagen** (6 failed, 7 passed) –
    wie im Auftrag angegeben.
  - **Stand 2.1.3 (mit Befunden 1–5, vor Befund 0) + watchdog
    3.0.0:** Nur Test 6 schlägt fehl – mit **126 inotify-Instanzen**
    und exakt der Praxis-Warnung `[Errno 24] inotify instance limit
    reached`, wie sie das Praxisgerät ins Protokoll
    schrieb. Damit ist die Ursachenkette des Praxisbefunds 7
    reproduziert und die Umsetzung von Abschnitt 0 dagegen belegt.
- Vollständige Testausgabe nach der Umsetzung:
  `docs/pytest-2.1.3.txt` (`pytest -v tests/ acceptance/` →
  **186 passed**: 173 Engine-Tests (davon 47 neue zu 2.1.3) sowie
  alle 13 Abnahmetests) und `docs/pytest-gui-2.1.3.txt`
  (17 Oberflächen-Tests unter GTK4/libadwaita im virtuellen
  Bildschirm → **17 passed**).
- Messwerte der Abnahmetests (`pytest --durations=0`,
  Netzlaufwerk-Simulation 8 ms je `stat`/`lstat`/`scandir` auf den
  Sicherungsordner, 6.000 Dateien):

  | Abnahmetest | Grenze | Gemessen (call) |
  |---|---|---|
  | Echtzeit-Überwachung: Instanzen (10 Ordner × 15 Unterordner, 60 Flatpak-Programme) | ≤ 4 | **1** |
  | Echtzeit-Überwachung: neue Datei gesichert | ≤ 10 s | **2–3 s** |
  | Neue Datei kommt auch während des Abgleichs schnell an | ≤ 15 s | 5,0 s gesamt (inkl. 3 s Wartezeit des Tests) |
  | Stündlicher Abgleich über Netzlaufwerk | ≤ 10 s | **0,89 s** (2.1.2: über 90 s) |
  | Anzeige zeigt nie „Gestoppt“ | – | 8 s Stichproben: kein einziges „Gestoppt“ |
  | „Letzte Übertragung“ nach Neustart | – | sofort gefüllt |
  | Zeitleisten-Daten (20.000 fremde Stände) | ≤ 3 s | **0,73 s** (2.1.2: 26,7 s) |

## Ergebnis je Abschnitt des Auftrags

### 0 (kritisch) – Echtzeit-Überwachung fällt komplett aus (inotify-Instanzen) ✅

Abnahmetest grün:

- `test_echtzeit_ueberwachung_braucht_nur_wenige_inotify_instanzen`
  (10 Ordner mit je 15 Unterordnern + 60 Flatpak-Programme, Bausteine
  „Programm-Einstellungen“ + „Arbeitsplatz“: **1 inotify-Instanz**
  statt bisher eine je Beobachtungspunkt; neue Datei in
  `Dokumente/unter3` in 2–3 s gesichert, Grenze 10 s).

Umsetzung 0a (eine inotify-Instanz für alle Beobachtungspunkte):

- Neue eigene Linux-Überwachungsschicht `crosswalk/watch_linux.py`
  (Klasse `LinuxObserver`): genau EINE inotify-Instanz per
  `inotify_init1` für beliebig viele Beobachtungspunkte, direkt per
  ctypes auf den Kernel – keine Bibliotheksabhängigkeit mehr im
  Linux-Ereignispfad. Die Schnittstelle bildet das von der Engine
  genutzte Teilstück von watchdogs `Observer` nach (`schedule`,
  `start`, `stop`, `join`, `is_alive`); die übrige Engine ist
  unverändert. Außerhalb von Linux bleibt watchdog der Fallback
  (Auftragswortlaut: „darf nur noch außerhalb von Linux genutzt
  werden“).
- Rekursion selbst verwaltet: neue Unterordner werden bei
  `IN_CREATE|IN_ISDIR` und `IN_MOVED_TO|IN_ISDIR` sofort
  nachgemeldet – inklusive aller bereits vorhandenen Unterordner
  (hineinverschobener Baum) und Dateien, die in der Lücke zwischen
  Anlegen und Watch-Anmeldung entstanden (eigener Test:
  `test_neue_unterordner_werden_sofort_beobachtet`). Entfernte
  Watches trägt `IN_IGNORED` aus.
- Umbenennungen: `IN_MOVED_FROM`/`IN_MOVED_TO` werden per Cookie zu
  „verschoben“ gepaart; ungepaart heraus = gelöscht, ungepaart
  herein = neu (Auftragswortlaut). Pfadpräfixe umbenannter
  Teilbäume werden in der Watch-Tabelle aktualisiert, der Kernel
  hält die Watches selbst weiter.
- `IN_Q_OVERFLOW` stößt sofort einen lokalen Abgleich an
  (`_on_watch_overflow` → `request_full_scan()`) – kein stiller
  Verlust.
- Ereignisse landen in denselben Engine-Methoden wie bisher
  (`notify_changed`, `notify_deleted`, `notify_dir_deleted`,
  `notify_dir_moved`, `notify_dir_created`); Handler-Fehler sterben
  nie bis in den Lesefaden durch.

Umsetzung 0b (Teilausfall statt Totalausfall):

- Scheitert ein einzelner Beobachtungspunkt (`OSError`, z. B.
  ENOSPC), bleiben alle anderen aktiv; der Punkt landet in
  `_watch_fehlstellen` und wird protokolliert. Einzelne
  Unterordner, die bei der rekursiven Anmeldung scheitern, meldet
  die Schicht in `fehlstellen` – ebenfalls gezählt.
- Nicht beobachtete Ordner werden über den lokalen Abgleich
  (Abschnitt 1b) **alle 5 Minuten** geprüft statt stündlich:
  In der Hauptschleife wird das konfigurierte Intervall auf
  5 Minuten verkürzt, solange `watch_status() != "ok"`. Der lokale
  Vergleich kostet kein Netzlaufwerk-Tempo (Messwert oben: 0,89 s
  für 6.000 Dateien).
- Ein gescheiterter Aufbau (früher: einmalig, danach für immer
  aus) wird mit 5-Minuten-Abklingzeit erneut versucht
  (`_ensure_observer_alive`) – das Limit kann sich ändern, ohne
  dass Crosswalk neu gestartet wird. `_resync_watches` vergleicht
  gegen den letzten WUNSCH statt gegen die gelungenen Anmeldungen:
  Dauerhafte Fehlstellen lösen keine Neustart-Schleife aus
  (eigener Test `test_resync_ohne_neustart_schleife`).

Umsetzung 0c (ehrliche Anzeige):

- Die Engine meldet `watch_status` („ok“/„eingeschraenkt“/
  „ausgefallen“) und `watch_unbeobachtet` (Anzahl) im Snapshot.
  Semantik von „ausgefallen“ nur bei laufender Engine mit
  konfigurierter Quelle – ein gestoppter oder nicht gestarteter
  Lauf meldet nichts (kein Falsch-Alarm).
- Zustand „Alles aktuell“ mit eingeschränkter/ausgefallener
  Überwachung wird zu „Alles gesichert – Echtzeit-Überwachung
  eingeschränkt“ bzw. „… ausgefallen“, Unterzeile in Klartext
  („Einige Ordner werden nur alle 5 Minuten geprüft.“ / „Neue
  Änderungen werden nur alle 5 Minuten geprüft.“), Statuspunkt und
  Tray-Farbe gelb (wie „arbeitet“), dazu der Knopf „Mehr
  erfahren …“. Auch die Zeile „Gerade eben“ sagt dann nicht mehr
  „Alles aktuell“. Der Dialog erklärt das Linux-Limit in Klartext
  (ohne Fachbegriffe) und bietet die Anhebung aus 0d an. Eigener
  Oberflächen-Test
  `test_status_eingeschraenkte_ueberwachung_ehrlich`.

Umsetzung 0d (Limits beim Einrichten prüfen):

- Neues Modul `crosswalk/syslimits.py`: liest
  `fs.inotify.max_user_watches` und `…_instances` aus `/proc/sys`,
  prüft gegen die Ordnerzahl der Auswahl (mit Reserve ×2) bzw.
  mindestens 512 Instanzen und schreibt auf Wunsch
  `/etc/sysctl.d/60-crosswalk-inotify.conf` per `pkexec` +
  `sysctl --system`. Die Ordnerzahl spiegelt die
  Beobachtungsplanung der Engine (sichtbare Ordner rekursiv,
  Baustein-Wurzeln verengt) – eigener Test mit exakter Zahl.
- Der Assistent prüft beim „Fertig“-Klick im Hintergrund und
  bietet bei Bedarf den Klartext-Dialog an („Damit Crosswalk alle
  Ordner sofort bemerkt, muss eine Systemeinstellung erhöht werden
  (einmalig, Passwort nötig).“). Ablehnen ist möglich – dann
  greifen 0b/0c. Der „Mehr erfahren“-Dialog des Statusreiters
  bietet dieselbe Anhebung später erneut an; nach Erfolg wird die
  Überwachung sofort neu aufgebaut (`restart_ueberwachung()`).
- `install.sh` prüft dieselben Grenzen (Ordnerzahl geschätzt:
  sichtbare Ordner + Flatpak-Einstellungsordner) und bietet die
  Anhebung im Terminal an (pkexec, sudo als Fallback); ohne
  Terminal nur Hinweis plus manuelle Anleitung.

### 1 (kritisch) – Echtzeit-Änderungen warten auf das Ende des Abgleichs ✅

Abnahmetests, beide grün:

- `test_neue_datei_kommt_auch_waehrend_des_abgleichs_schnell_an`
- `test_stuendlicher_abgleich_ist_auch_ueber_netzlaufwerk_schnell`

Umsetzung 1a (Warteschlange hat immer Vorrang):

- Der Abgleich ruft `_flush_queue()` jetzt laufend auf: spätestens
  alle 2 Sekunden (geprüft alle 250 Dateien) sowie nach jedem
  Verzeichnis und nach jeder Auswahl-Wurzel (`_scan_selection`).
  Eine während des Abgleichs neu angelegte Datei wird dadurch
  innerhalb weniger Sekunden übertragen (Abnahme: 5 s).
- Gleichzeitig-Bearbeitung derselben Datei ist ausgeschlossen:
  Abgleich und Übertragung laufen im selben Arbeitsfaden
  nacheinander; die Queue dedupliziert Aufträge, und `_process()`
  prüft jede Datei vor dem Schreiben strikt gegen das Ziel
  (bestehende Sperr-/Dedup-Logik, unverändert).

Umsetzung 1b (regelmäßiger Abgleich vergleicht lokal):

- Die Übertragungsliste (`transferred`) wurde um `src_size` und
  `src_mtime` erweitert (Größe und Änderungszeit der Quelle zum
  Übertragungszeitpunkt; Schema-Migration per `PRAGMA`/`ALTER
  TABLE`, idempotent). Geschrieben werden die Werte bei jeder
  Übertragung, bei der K1-Übernahme identischer Zieldateien, bei
  Wiederherstellungen und beim Überspringen bereits gleicher
  Dateien, sofern der Pfad dieser Installation gehört (siehe
  Entwurfsentscheidungen unten).
- Der regelmäßige Abgleich (stündlich, nach dem Programmstart und
  bei „Jetzt synchronisieren“) vergleicht jede Quelldatei nur noch
  mit diesem Eintrag: Größe gleich und Änderungszeit innerhalb der
  2-s-Toleranz → fertig, **kein Netzlaufwerk-Zugriff**. Nur Dateien
  ohne Eintrag oder mit Abweichung werden eingereiht; Alt-Einträge
  ohne Größe/Zeit werden „wie heute“ gegen das Ziel geprüft, bis
  der nächste Tiefenabgleich sie ergänzt (Migration laut Auftrag).
- Die Löscherkennung des regelmäßigen Abgleichs läuft gegen die
  Übertragungsliste statt per Durchlauf des Sicherungsordners
  (`_transferred_deletes()`) – mit denselben Schutzregeln wie
  bisher: nur ausgewählte, nicht ausgeschlossene Pfade, die diese
  Installation übertragen hat (Abschnitt 7 und K1 bleiben gewahrt;
  eigene Tests `test_loescherkennung_gegen_uebertragungsliste`,
  `test_ausgeschlossenes_bleibt_auch_bei_loescherkennung_verschont`
  und die K1-Abnahmetests aus 2.1.1/2.1.2).
- Der Tiefenabgleich (bisheriger Abgleich mit Ziel-Durchlauf)
  bleibt erhalten und läuft: beim Erstabgleich, nach „Sicherung auf
  diesem Rechner fortführen“ (K1), zur einmaligen Migration der
  Übertragungsliste und einmal täglich im Leerlauf
  (`_deep_scan_faellig()`; Zeitpunkt in `last_deep_scan`). Er
  ergänzt fehlende Größen/Zeiten in der Übertragungsliste und
  aktualisiert dabei wie bisher `target_file_count` per
  Durchlauf; der regelmäßige Abgleich setzt die Bezugsgröße der
  Notbremse auf die Größe der Übertragungsliste (der eigene,
  löschbare Bestand – siehe Entwurfsentscheidungen).

### 2 (hoch) – Anzeige „Gestoppt“, obwohl Crosswalk arbeitet ✅

Abnahmetests, beide grün:

- `test_anzeige_zeigt_nie_gestoppt_solange_crosswalk_arbeitet`
- `test_letzte_uebertragung_bleibt_nach_neustart_sichtbar`

Umsetzung:

- Neuer Zustand `EngineState.CHECKING` = „Prüfe Dateien“ mit der
  Unterzeile „Crosswalk vergleicht deine Dateien mit der Sicherung.
  Neue Änderungen werden trotzdem sofort gesichert.“ – gesetzt für
  jeden Abgleich nach dem Erstabgleich (der behält „Erster Abgleich
  (Indizierung)“).
- `start()` setzt den Zustand sofort auf „Prüfe Dateien“ bzw.
  „Erster Abgleich (Indizierung)“; „Gestoppt“ erscheint nur noch
  nach `stop()`.
- Tray-Farbe zu „Prüfe Dateien“: wie „Synchronisiere“ (gelb,
  `COLOR_BUSY` in `STATE_COLORS`, gilt für Fenster und Tray).
- „Letzte Übertragung“ wird bei jeder erfolgreichen Übertragung in
  der Zustandsdatenbank abgelegt (`stat_set("last_sync", …)`) und
  beim Programmstart geladen – die Anzeige springt nach einem
  Neustart nicht mehr auf „–“.

### 3 (hoch) – Zeitleiste friert das Programm ein ✅

Abnahmetest grün:

- `test_zeitleiste_daten_in_wenigen_sekunden` (0,73 s bei 20.000
  fremden Ständen + 36 Baustein-Stempeln → genau 12 Stichtage).

Umsetzung:

- EIN Durchlauf pro Aktualisierung: `_versionen_index()` liest den
  Versionsordner einmal ein (Index `rel → [(stempel, datei)]`);
  Stichtage (`preset_versions`), Rekonstruktionspläne und
  Dateianzahlen (`preset_backup_state`) und die Ausdünnung
  (`_thin_preset_versions`) arbeiten auf diesem Index. Beide
  öffentlichen Methoden akzeptieren einen vorberechneten Index –
  ohne Index bauen sie ihn genau einmal. Ergebnisgleichheit mit
  und ohne Index ist per eigenem Test belegt.
- Für Bausteine werden nur die Unterordner der Baustein-Wurzeln
  unter `.crosswalk/versionen/` gelesen (Datei-Wurzeln über ihren
  Elternordner; Dopplungen/enthaltene Wurzeln werden bereinigt).
  Die 20.000 fremden Stände des Abnahmetests werden nicht angefasst.
- `VersionStore.list_versions()` und `list_trash()` lesen bei einer
  angegebenen Datei nur noch deren Unterordner statt des ganzen
  Baums (Pfade werden intern auf die Wurzel zurückgerechnet).
- Die Zeitleiste lädt im Hintergrund: `refresh()` startet einen
  Hintergrund-Faden, zeigt „Stände werden geladen …“ und füllt per
  `GLib.idle_add`; ein zweiter Ladevorgang läuft nie parallel (er
  wird sich für danach gemerkt). Auch das Einblenden der Stände
  einer Auswahl läuft im Hintergrund. Grundsatz eingehalten: kein
  Netzlaufwerk-Zugriff im GUI-Faden (galt bereits für
  „Sicherungsordner öffnen“ und die Pfad-Prüfung, jetzt auch für
  die Zeitleiste).

### 4 (mittel) – „Jetzt synchronisieren“ ohne Rückmeldung ✅

- `sync_now()` liefert jetzt zurück, ob ein neuer Abgleich
  gestartet wurde (`True`) oder bereits einer läuft (`False`,
  Merker `_scan_laeuft` für die Dauer jedes Abgleichs).
- Läuft ein Abgleich, zeigt der Knopf: „Crosswalk prüft gerade
  deine Dateien – neue Änderungen werden trotzdem sofort
  gesichert.“ statt „Starte jetzt …“. Eigener Test
  `test_sync_now_meldet_laufenden_abgleich`.

### 5 (mittel) – Unsaubere Beendigung erkennbar machen ✅

- Beim Start wird `~/.local/share/crosswalk/running` angelegt, bei
  ordnungsgemäßem `stop()` entfernt. Liegt die Markierung beim
  Start noch vor, steht im Protokoll: „Crosswalk wurde beim letzten
  Mal nicht ordnungsgemäß beendet (<Zeitpunkt der Markierung>).“
- `faulthandler` schreibt harte Abstürze nach
  `~/.local/share/crosswalk/absturz.log` (anhängend).
- Eigene Tests `test_markierung_und_absturzprotokoll` und
  `test_liegengebliebene_markierung_wird_gemeldet`.

### 6 (niedrig) – Programm-Einstellungen sichern Zwischenspeicher von Electron-Programmen ✅

- Ausschlüsse des Bausteins `flatpak_config` ergänzt – jeweils in
  beliebiger Tiefe unter `.var/app/*/config/`: `GPUCache`,
  `Code Cache`, `DawnCache`, `DawnGraphiteCache`, `GrShaderCache`,
  `ShaderCache`, `Crashpad`, `blob_storage`,
  `Service Worker/CacheStorage`, `Service Worker/ScriptCache`,
  `IndexedDB`, `Session Storage`, die Dateien `LOCK`, `LOG`,
  `LOG.old`, `*.lock`, `SingletonLock`, `SingletonSocket`,
  `SingletonCookie` sowie `pulse/cookie`.
- Die Ausschlüsse greifen in beiden Pfaden: beim Durchlauf
  (`dateien_des_bausteins`, inkl. Ordner-Beschneidung über
  `_ordner_muster`) und bei der Ereignis-Auswahlfrage
  (`is_selected` → `wurzel_matcht`).
- Eigene Tests mit nachgebauter Signal-Struktur (Praxisbefund):
  `test_befund_6_electron_caches_ausgeschlossen` (Durchlauf) und
  `test_befund_6_auswahl_frage_live` (Ereignispfad) – beide
  belegen zusätzlich, dass echte Einstellungen (`config.json`,
  `Preferences`, `sql/db.sqlite`) weiter gesichert werden.

## Einwände gegen Abnahmetests

Keine. Alle sechs neuen Tests wurden unverändert übernommen und sind
grün.

Anmerkung zu Test 6 (ohne Einwand, nur Umgebungs-Klarstellung): In
der Entwicklungs-Sandbox ist per pip watchdog 7.1.0 installiert, das
intern EINE geteilte inotify-Instanz je Observer nutzt – dort hätte
der alte Stand Test 6 zufällig bestanden. Der Praxisfehler tritt
mit dem Systempaket python3-watchdog 3.0.x des Zielsystems auf
(ZorinOS 18 / Ubuntu 24.04). Baseline und Beleg liefen daher gegen
watchdog 3.0.0 (siehe Nachweise). Die Umsetzung (0a) ist davon
unabhängig: Die eigene Schicht nutzt immer genau eine Instanz,
gleich welche watchdog-Version installiert ist.

## Abweichungen und Entwurfsentscheidungen

1. **Keine Bildschirmfotos.** Der Lieferumfang von 2.1.3 verlangt
   anders als 2.1.2 keine Bildschirmfotos; die Oberflächen-Aspekte
   (neuer Zustand mit Farbe/Unterzeile, Rückmeldung des Knopfs,
   Hintergrund-Laden der Zeitleiste, eingeschränkte Überwachung mit
   „Mehr erfahren“-Knopf) sind durch die 17 Oberflächen-Tests mit
   abgedeckt. Die Bildschirmfotos aus 2.1.2 dokumentieren die
   unveränderte Grund-Oberfläche.
2. **Testumgebung neu aufgebaut (containerbedingt).** Die
   GTK4/libadwaita-Testumgebung musste nach einem Reset der
   Arbeitsumgebung aus denselben Debian-bookworm-Paketen neu
   aufgebaut werden (GTK 4.8.3, libadwaita 1.2.2 – identische
   Versionen wie im Lauf zu 2.1.2; der damals dokumentierte
   NavigationView-Ersatz aus `compat.py` bleibt daher weiter
   wirksam und ist durch die Oberflächen-Tests gedeckt). Als
   Testläufer dient pytest 9.2.0 (2.1.2: 7.2.1) – ohne Einfluss
   auf die Ergebnisse; die Abnahmedateien sind unverändert
   (sha256-Nachweis oben).
3. **Dateien ohne Eintrag werden eingereiht, nicht still
   übernommen** (Auftragswortlaut: „Nur Dateien ohne Eintrag oder
   mit Abweichung werden eingereiht.“). Stellt die Übertragung
   dabei fest, dass die Zieldatei bereits strikt gleich ist, wird
   sie übersprungen – und bekommt bewusst **keinen** Eintrag in
   der Übertragungsliste: Eine Datei, die diese Installation nie
   übertragen hat, wird nicht allein durch Gleichheit zu „eigener
   Sicherung“ (K1-Gedanke). Solche Einzelfälle entstehen nur,
   wenn fremde Daten im Sicherungsordner liegen; sie kosten je
   Abgleich einen kurzen Warteschlangen-Durchlauf. Die
   Übernahme-Wege (Erstabgleich-Migration, „Sicherung
   fortführen“) schreiben Größe/Zeit dagegen sofort mit.
4. **Bezugsgröße der Lösch-Notbremse** beim regelmäßigen Abgleich
   ist die Anzahl der Einträge der Übertragungsliste (der eigene,
   tatsächlich löschbare Bestand) statt der früheren Zählung aller
   Zieldateien im Tiefenabgleich. Beim Tiefenabgleich bleibt die
   Zählung des Ziel-Durchlaufs erhalten. Auswirkung: Die Schwelle
   wird durch fremde Dateien im Sicherungsordner nicht mehr
   aufgeweicht – sie wird damit eher strenger als laxer.
5. **Markierungsdatei und Absturz-Protokoll** liegen wie vom
   Auftrag vorgegeben unter `~/.local/share/crosswalk/`. In den
   automatisierten Tests wird der Ort auf einen temporären Ordner
   umgebogen; die Absturz-Protokoll-Datei bleibt nach dem Beenden
   bewusst bestehen (sie ist die Unfallakte, keine
   Laufzeit-Marke).
6. **Settler-Faden abgesichert (Befund 0, Robustheit).** Der
   Hintergrund-Faden, der „beruhigte“ Dateien gebündelt einreiht,
   hatte keinen Fehlerfang – ein einzelner Fehler (z. B. Datenbank
   kurz gesperrt) hätte die Echtzeit-Sicherung lautlos gestoppt,
   während die Anzeige „Alles aktuell“ blieb. Er trägt jetzt
   denselben Schutz wie Hauptschleife und Handler (eigener Test
   `test_settler_ueberlebt_fehler`). Das ist eine Absicherung der
   vom Auftrag in Abschnitt 0 genannten Stelle, kein Refactoring.
7. **Neuversuch nach Totalausfall (0b, ergänzend).** Der Auftrag
   verlangt den Teilausfall; ergänzend wird ein GESCHEITER
   Gesamtaufbau mit 5-Minuten-Abklingzeit erneut versucht (früher:
   einmalig, dann für immer aus bis zum Neustart). Begründung: Das
   Instanz-Limit wird mit anderen Programmen geteilt und kann sich
   freiräumen; ohne Neuversuch bliebe die Überwachung bis zum
   Neustart aus, obwohl das Limit längst reicht.
8. **Ordnerzahl für 0d ist im Assistenten eine Planungs-Zahl, in
   `install.sh` eine Schätzung.** Der Assistent zählt exakt entlang
   der Beobachtungsplanung der Engine (sichtbare Ordner rekursiv,
   Baustein-Ebenen verengt). `install.sh` läuft vor jeder Auswahl
   und schätzt: sichtbare Top-Level-Ordner rekursiv plus
   `.var/app/*/config`-Bäume. In beide Richtungen sicher gelesen:
   Die Zahl steuert nur, ob das Anheben ANGEBOTEN wird (Reserve
   ×2 kommt obendrauf); im Zweifel fängt der Laufzeit-Teilausfall
   (0b) alles ab und die Anzeige (0c) bietet die Anhebung nach.

## Lieferumfang (geprüft)

- Quellcode 2.1.3: `Crosswalk-Quellcode-2.1.3.zip` (ohne
  Cache-Ordner, `__version__ = "2.1.3"`).
- `CHANGELOG.md` mit Abschnitt 2.1.3 (Befunde 0–6).
- `acceptance/` unverändert (sha256-Nachweis oben, beide Dateien).
- Testausgaben `docs/pytest-2.1.3.txt` (186 passed: 173 Engine +
  13 Abnahme) und `docs/pytest-gui-2.1.3.txt` (17 passed),
  Gegenprobe `docs/pytest-baseline-2.1.3.txt` (Teil 1: 6 failed
  gegen 2.1.2; Teil 2: 1 failed gegen 2.1.3 ohne Befund 0 –
  jeweils mit watchdog 3.0.0, der Zielsystem-Version).
- Dieses Protokoll.
