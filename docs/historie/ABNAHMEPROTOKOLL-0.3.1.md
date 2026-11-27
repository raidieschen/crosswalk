# Abnahmeprotokoll Crosswalk 0.3.1 – Leistenmenü und restliche Texte in der aktiven Sprache

Datum: 26.11.2026 · Entwickler: Kimi (Moonshot AI) · Prüfer: Claude
Anwender: Stefan Fehr (Praxisnotebook)

Auftrag: `Crosswalk-Auftrag-0.3.1.md` vom 26.11.2026 mit
`acceptance-0.3.1.zip` (Archiv-SHA256
`71504338610dead200109a391b14a6a51e95d35709dcaca3d0d38aba5f680ede`,
16 Dateien, `sha256sum -c acceptance/SHA256SUMS` aus dem Ordner: alle
OK, darunter die neue `test_abnahme_uebersetzung_rest.py`).
Umfang strikt nach Auftrag: nur Mehrsprachigkeit. Befunde außerhalb
des Themas stehen unter „Beobachtungen", nicht im Diff.

## Ergebnisübersicht

| Prüfung | Ergebnis |
|---|---|
| Basislauf 0.3.0 + neue Tests | **genau 25 rot** (6 basis + 19 übersetzung_rest) – wie erwartet |
| Abnahme `acceptance/` gegen 0.3.1 | **184/184 grün** |
| Headless `tests/` | **268 bestanden, 1 übersprungen** (Skip wie in 0.3.0) |
| GUI-Smoke `tests/test_gui_smoke.py` | **33/33 grün** |
| Leisten-Nachweis (GTK3-Prozess, 4 Sprachen) | alle Einträge und Statuszeilen OK |
| Caches im Archiv | 0 (Beleg unten) |

## Basislauf (Nachweis der Testwirksamkeit)

Ausgeliefertes `Crosswalk-Quellcode-0.3.0.zip` in einen leeren Ordner
entpackt, dessen `acceptance/` durch die neue 0.3.1-Fassung ersetzt
(Prüfsummen alle OK) und `python3 -m pytest acceptance/ -q` gefahren:

```
25 failed, 159 passed in 344.09s
```

Verteilung exakt wie im Auftrag gefordert: `test_abnahme_basis.py`
6 rot, `test_abnahme_uebersetzung_rest.py` 19 rot – keine Abweichung.

## Umsetzung der Befunde

### P1 – Leistenmenü blieb deutsch

Der Leisten-Prozess (`python -m crosswalk.gui.tray`, GTK3) rief
`i18n.aktivieren()` nie auf; Menü und Statuszeile blieben in jeder
Sprache deutsch. In der 0.3.0-Abnahme war das nicht aufgefallen, weil
die Sprachnachweise das Hauptfenster betrafen.

- `crosswalk/gui/tray.py`, `main()`: aktiviert die Sprache jetzt vor
  dem Menüaufbau –
  `aktivieren(sprache_waehlen(Config().get("sprache"), os.environ))`
  steht vor `CrosswalkTray()` (vom Abnahmetest per Syntaxbaum
  geprüft: Reihenfolge eingehalten).
- `_on_status_changed()`: Statuszeile kommt aus
  `anzeige.leisten_statuszeile(state_text, pending)`; der Tooltip
  nutzt `_(state_text)`. Der Vergleich auf die deutschen
  Engine-Schlüssel (`EngineState(state_text)`) bleibt unverändert –
  die Engine liefert ihre Schlüssel weiter deutsch, übersetzt wird
  erst im Prozess der Leiste.
- `crosswalk/gui/app.py`: die Problemdateien-Meldung an die Leiste
  baut `anzeige.problemdateien_text(len(probleme))` – im App-Prozess
  bereits übersetzt; im Leisten-Prozess ist `_(...)` darauf die
  Identität (unbekannter Text geht unverändert durch, vom Test
  verlangt und geprüft).

### P2 – Texte über Variablen ohne Markierung

Neues Modul **`crosswalk/anzeige.py`**: reine Funktionen, kein
GTK-Import (per Unterprozess geprüft: `gi` nicht geladen),
Übersetzung zur Laufzeit über `crosswalk.i18n`. Deutsche Texte
wortgleich mit 0.3.0; Ausnahmen nur bei P3-Einzahl und den neuen
Einzahlformen. Neun Funktionen, alle im Abnahmetest vereinbart:

| Funktion | Stelle (0.3.0) | Einbau |
|---|---|---|
| `leisten_statuszeile` | tray.py f-Strings | tray.py |
| `problemdateien_text` | app.py Zeile 211 | app.py |
| `fortschritt_groessen` | pages.py `_fortschritt_groessen` | pages.py Statuszeile |
| `ordner_oeffnen_fehler` | pages.py `open_path_async`-Vorgabe | Vorgabe jetzt `None`, Auswertung beim Anzeigen |
| `datenbank_hinweis` | pages.py `_satz_hinweis_text` | pages.py (2 Aufrufe) |
| `ueberwachung_erklaerung` | pages.py `_on_watch_more` | pages.py (je Fassung ein ganzer Katalogeintrag) |
| `systemgrenze_angebot` | wizard.py `_limit_anbieten` | wizard.py |
| `wiederherstellung_ergebnis` | restore_wizard.py `_fertig_anzeigen` | restore_wizard.py (je Teil ein ngettext) |
| `gesichert_werden_text` | pages.py Statuszeile | pages.py (P3, s. u.) |

### P3 – „Gesichert werden" ohne Einzahl

`gesichert_werden_text(ordner, bausteine)`: beide Zahlen bekommen ein
eigenes ngettext (`{anzahl} Ordner`, `{anzahl} Programmdaten-Baustein`
/ `-Bausteine`), eingesetzt in den Satzrahmen
`Gesichert werden: {ordner} und {bausteine}.` – die einzige zulässige
Ausnahme von „ganze Sätze markieren" (so im Auftrag festgelegt).
Deutsch jetzt „1 Ordner und 1 Programmdaten-Baustein.", französisch
„1 dossier et 1 bloc de données de programmes" statt „1 dossiers".
Der alte Katalogeintrag `Gesichert werden: {ordner} Ordner und
{bausteine} Programmdaten-Bausteine.` ist entfernt (Waise).

Der Dateinamenszusatz „(wiederhergestellt)" in
`wiederherstellung_ergebnis` bleibt in allen Sprachen deutsch: So
heißt die Datei im Dateimanager wirklich.

## Katalog-Statistik (babel, nach Neuaufbau der .mo)

| Sprache | vorher | nachher | leer | fuzzy |
|---|---|---|---|---|
| en | 371 (360 einfach + 11 Plural) | **384 (368 + 16)** | 0 | 0 |
| fr | 371 (360 + 11) | **384 (368 + 16)** | 0 | 0 |
| es | 371 (360 + 11) | **384 (368 + 16)** | 0 | 0 |

Rechnung je Sprache: −1 Waise (alter „Gesichert werden"-Satz),
+14 neue Einträge (9 einfach: „Crosswalk: {text}", Fortschrittsrahmen,
Ordner-öffnen-Fehler, 2× Datenbank-Hinweis, 2× Überwachungs-Erklärung,
Systemgrenzen-Angebot, neuer „Gesichert werden"-Rahmen; 5 Plural:
ausstehend, danebengelegt, Hinweis/Hinweise, Ordner, Baustein).
Wiederverwendet wurden die bestehenden Einträge „Erster Abgleich
läuft …", „{anzahl} Datei konnte nicht gesichert werden" und
„{anzahl} Datei wiederhergestellt." – Terminologie und Glossar der
0.3.0 bleiben durchgehend erhalten (Ordner = folder/dossier/carpeta,
Baustein = program data building block / bloc de données de programmes
/ bloque de datos de programas). Französisch schreibt „Crosswalk : …"
mit Leerzeichen vor dem Doppelpunkt (vom Test zugelassen).

## Bewusst deutsch geblieben (mit Orten)

- **Engine-Fehlertexte und Vorgangsschlüssel** (`crosswalk/engine.py`,
  Anzeige über `pages.py _vorgang_anzeige` mit übersetzten Vorspann) –
  stehen so auch im Protokoll.
- **syslimits-Hinweise** (`crosswalk/syslimits.py`, Rückmeldungen der
  Systemgrenzen-Anhebung) – laut Auftrag außerhalb des Umfangs.
- **Protokoll/Log** (`crosswalk/logger.py`, Logdatei) – bleibt
  bewusst deutsch (Festlegung 0.3.0).
- **README, CHANGELOG, docs/** – Dokumentation bleibt deutsch.
- **Dateinamenszusatz „(wiederhergestellt)"** – echter Dateiname,
  in allen Sprachen deutsch (s. o.).
- **Engine-Zustandsschlüssel** (`EngineState`-Werte, z. B. „Alles
  aktuell", „Erster Abgleich (Indizierung)") – interne Schlüssel;
  die Übersetzung erfolgt an der Anzeige.

## Nachweise

### Leistenmenü (GTK3-Prozess, echtes `tray.main()`)

`docs/abnahme-0.3.1/nachweis-leiste.txt`: je Sprache (de/en/fr/es)
das echte `tray.main()` unter Xvfb/D-Bus gefahren (die
Sprachaktivierung steht im echten Codepfad), alle Menüeinträge gegen
den Projektkatalog abgeglichen, dazu vier Statusfälle („Alles
aktuell", Indizierung mit 7 ausstehend, 3 ausstehend, 1 ausstehend +
pausiert → „Fortsetzen"). Ergebnis: 4× 12 Einträge OK + 4×
Pause-Umschaltung OK, Gesamturteil „ALLE SPRACHEN OK".
Hinweis zur Umgebung: AyatanaAppIndicator3 ist in der Prüfumgebung
nicht installiert; der Anzeige-Host ist im Fahrer eine Attrappe, die
Icon-Pfad und Tooltip mitschreibt. Menü, Beschriftungen, Statuszeile
und Sprachaktivierung sind der echte Code.

### Bildschirmfotos (echtes Fenster, Skript im selben Ordner)

Erzeugt mit `docs/abnahme-0.3.1/mache_bildschirmfotos.py` (Aufruf je
Sprache wie im Skriptkopf beschrieben):

```
ea11012eda4f6c3a07f049d5b5b1bab8b34e70d9f260c5039d8becd61fede437  datenbank-hinweis-fr.png
b5123a1158e6cb93ed45ee023bdbbd06be96d0f37072e9c2c524301177e20de4  gesichert-werden-fr.png
bc2c64a863d1b784a68ed22815a2bdbc0d0db52481f8100909dfaa55765263a5  ueber-de.png
ad92ca0512a9738e979e857c1ec5d342cdbd3f1c600f357edb7c160ae226b423  ueberwachung-en.png
```

- **ueberwachung-en.png** (P2): der Dialog „Why is monitoring
  limited?" vollständig englisch, beide Knöpfe übersetzt.
- **datenbank-hinweis-fr.png** (P2): Wiederherstellung, Hinweisleiste
  „Ceci est une base de données du programme « Thunderbird ». …" –
  Programmname zweimal, Rest französisch.
- **gesichert-werden-fr.png** (P3): Statuszeile „Sont sauvegardés :
  1 dossier et 1 bloc de données de programmes." – Einzahl korrekt.
- **ueber-de.png**: Über-Fenster, **Hauptseite** deutsch (fehlte in
  der 0.3.0-Ablage) mit Versionsnummer 0.3.1.

## Beobachtungen (nicht im Umfang, nicht geändert)

1. **Über-Fenster, eingebaute Zeile „Legal":** Das Wort stammt aus
   dem eigenen Katalog der Bibliothek libadwaita (Zeile zur
   Unterseite „Rechtliches"). In der Prüfumgebung liegt der
   libadwaita-Katalog nur im Werkzeugbestand, nicht im von der
   Bibliothek erwarteten Systempfad (`/usr/share/locale`), darum
   erscheint die Zeile hier englisch. Auf dem Zielsystem (ZorinOS
   mit installiertem libadwaita-Sprachpaket) folgt sie der
   Systemsprache; die Anwendung hat darauf keinen Einfluss.
2. **Erster Basislauf verworfen:** Der erste Versuch des Basislaufs
   lief, während bereits Einbau-Änderungen im Arbeitsbaum landeten –
   verworfen und sauber gegen das entpackte 0.3.0-Archiv wiederholt
   (Ergebnis oben). Der Abnahme-Lauf gegen 0.3.1 zeigte zunächst
   4 rote Basis-Tests, weil CHANGELOG/README/docs während des Laufs
   aktualisiert wurden; danach unverändert erneut gefahren: alle
   grün (Endlauf unten).
3. **`N_`-Import in tray.py** ist seit 0.3.0 ungenutzt (kein
   Rohtext, keine Wirkung) – nicht angefasst (kein Refactoring
   außerhalb des Auftrags).

## Einwände

Keine. Alle 19 neuen und alle Bestandstests sind gegen die Referenz-
umsetzung grün; kein Test musste angezweifelt werden.

## Testläufe im Einzelnen

```
Basislauf (0.3.0 + neue Tests):   25 failed, 159 passed  (6 + 19, Soll)
Abnahme acceptance/ (0.3.1):      184 passed
Headless tests/:                  268 passed, 1 skipped
GUI tests/test_gui_smoke.py:      33 passed
```

Abnahme-Bedingungen: `PATH=/tmp/pywrap:$PATH PYTHONPATH=. python3 -m
pytest acceptance/ -q` aus dem Paketordner; GUI unter Xvfb mit
Sitzungsbus wie in den Skriptköpfen. Keine Caches im Archiv
(`unzip -l … | grep -cE 'pytest-cache|__pycache__|\.pyc'` = 0).

## Praxisnachweis (für Stefan auf dem Praxisnotebook)

1. Einstellungen → Verhalten → Sprache: **English** wählen, Crosswalk
   über das Leistenmenü neu starten. Erwartet: Menü englisch („Open
   Crosswalk", „Pause", „Help", „Quit"), Statuszeile „Crosswalk: All
   up to date".
2. „Pause" wählen – der Eintrag wird zu „Resume".
3. Zurück auf **Systemsprache** – nach dem Neustart ist das Menü
   wieder deutsch.
4. Statusseite: bei genau einem Ordner und einem Baustein steht die
   Einzahl „Gesichert werden: 1 Ordner und 1 Programmdaten-Baustein."
