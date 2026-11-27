# Abnahmeprotokoll 0.3.2 – „Sichern" statt „synchronisieren", Zahlen im Sprachformat, KI-Hinweis

**Version:** 0.3.2 (Beta) · **Vorgänger:** 0.3.1 · **Datum:** 26.11.2026
**Auftrag:** Crosswalk-Auftrag-0.3.2.md (Wortlaut: Backup-Werkzeug,
kein Sync; Zahlen im Format der aktiven Sprache; KI-Hinweis ohne
Klammerzusatz; CHANGELOG-Kopf)

---

## 1. Basislauf gegen 0.3.1

Gegen den unveränderten 0.3.1-Stand (entpacktes Archiv, keine
Arbeitskopie) mit den 0.3.2-Abnahmetests: **genau 52 rot, 171 grün** –
wie gefordert. Verteilung:

| Datei | rot |
|---|---|
| test_abnahme_basis.py | 6 |
| test_abnahme_begriffe_zahlen.py | 38 |
| test_abnahme_sprache.py | 7 (Glossar 3, Laufzeit 3, Rückfall 1) |
| test_abnahme_uebersetzung_rest.py | 1 (Fortschritt) |

Keine Abweichung vom Soll.

## 2. Geänderte deutsche Texte (alt → neu)

**Oberfläche (übersetzt, im Katalog):**

| alt | neu |
|---|---|
| Jetzt synchronisieren | Jetzt sichern |
| Synchronisiere (Zustand `EngineState.SYNCING`) | Sicherung läuft |
| Die Synchronisierung ist pausiert. | Die Sicherung ist pausiert. |
| Die Synchronisierung läuft nicht. | Die Sicherung läuft nicht. |
| Löschungen freigegeben – die Synchronisierung läuft weiter. | Löschungen freigegeben – die Sicherung läuft weiter. |
| … Nichts wird gelöscht, Crosswalk synchronisiert weiter. (Löschdialog, beide Fassungen) | … Nichts wird gelöscht, Crosswalk sichert weiter. |
| Wiederhergestellt – die Datei wird gleich synchronisiert. | Wiederhergestellt – die Datei wird gleich wieder gesichert. |
| Entwickelt mit KI-Unterstützung (Vibe Coding) | Entwickelt mit KI-Unterstützung |

**Autostart-Eintrag (`crosswalk/autostart.py`):**

| alt | neu |
|---|---|
| Comment=Synchronisiert Dateien auf die Synology | Comment=Sichert deine Dateien auf dem Netzlaufwerk (neu dazu: Comment[en]/[fr]/[es] wie in install.sh) |

**Protokolltexte der Engine (bleiben deutsch, kein Katalog):**

| alt | neu |
|---|---|
| Unerwarteter Fehler in der Sync-Schleife. | Unerwarteter Fehler in der Sicherungsschleife. |
| … Bis dahin sichert der regelmäßige Abgleich die Synchronisation ab. (Log) | … Bis dahin sichert der regelmäßige Abgleich weiter. |
| … Neustart läuft; der regelmäßige Abgleich sichert die Synchronisation ab. (Zustandstext) | … Neustart läuft; der regelmäßige Abgleich sichert weiter. |
| … Synology-Drive-Clients werden grundsätzlich nicht synchronisiert. | … Synology-Drive-Clients werden grundsätzlich nicht gesichert. |

**README.md:** „Jetzt sichern", „Was Crosswalk niemals sichert",
Endlosschleife „… → gesichert → …", Zustand „Sicherung läuft" (zwei
Stellen), „obwohl gesichert wurde". Übersetzte msgstrs ohne das Wort
„sync"/„synchronisation"/„sincronización" in allen drei Katalogen –
„Abgleich" heißt durchgängig check / vérification / comprobación (auch
wo das Deutsch unverändert blieb: „Erster Abgleich (Indizierung)" →
„Initial check (indexing)" / „Vérification initiale (indexation)" /
„Comprobación inicial (indexación)" u. a.).

**Bewusst unverändert (intern, laut Auftrag):** Aktion `sync-now`,
`btn_sync`, Methodennamen, Kommentare, Docstrings,
`PRAGMA synchronous`, „Brave Sync" (Produktname).

## 3. Zahlen im Format der aktiven Sprache

Neu in `crosswalk/anzeige.py`: `zahl` (Tausendertrennzeichen:
de/es „9.253", en „9,253", fr „9 253" mit schmalem geschütztem
Leerzeichen U+202F), `dezimal` (eine Nachkommastelle: „12,4" in
de/fr/es, „12.4" in en), `groesse` (wie bisher dezimal /1000 mit einer
Nachkommastelle; Byte/Bytes über `ngettext` übersetzt – en Byte/Bytes,
fr octet/octets, es byte/bytes; KB/MB/GB in allen Sprachen gleich).
`fmt_count` und `human_size` in `pages.py` rufen nur noch diese
Funktionen auf; Tempo „MB/s", die Rate in „Gerade eben" und
`fortschritt_groessen` nutzen `dezimal`. In `gui/*.py` gibt es kein
`replace(".", ",")`/`replace(",", ".")` und kein `:,`-Format mehr –
die vom Prüfer in der Referenz gefundene vergessene Stelle in
„Gerade eben" (`human_size(…).replace('.', ',')`) ist mit behoben.

## 4. Katalogzahlen

| | vorher (0.3.1) | nachher (0.3.2) |
|---|---|---|
| Einträge je Sprache | 384 | 385 |
| davon mit Mehrzahl | 16 | 17 |
| leer | 0 | 0 |
| fuzzy | 0 | 0 |

Eine neue Einzahl/Mehrzahl („{n} Byte" / „{n} Bytes"); zwölf Einträge
je Sprache mit neuem msgid und/oder msgstr (siehe Tabelle oben), dazu
die beiden Löschdialoge (Teilzeile in msgid und msgstr). Die .mo-Dateien
sind aus den .po-Dateien neu gebaut.

## 5. Nachweise

- **Basislauf:** genau 52 rot (Verteilung siehe Abschnitt 1) –
  `basis-032.txt` (nicht im Paket, Auszug oben).
- **Abnahmetests (Arbeitsstand):** siehe Abschnitt 7.
- **Leiste:** `docs/abnahme-0.3.2/nachweis-leiste.txt` – „Jetzt
  sichern" in allen vier Sprachen (Erzeugerskript liegt bei).
- **Bildschirmfotos** unter `docs/abnahme-0.3.2/` mit Erzeuger
  `mache_bildschirmfotos.py`: Status Deutsch und Englisch während
  einer Übertragung (Knopf, Zustand, Zahlen, Größen), Auswahl auf
  Französisch (Größen mit Komma), Über-Fenster „Details" auf Deutsch.
  Die Bilder der 0.3.1 liegen unter `docs/historie/abnahme-0.3.1/`.
- **Praxisnachweis (Stefan, drei Schritte):** Status Deutsch mit
  „Jetzt sichern" und „Sicherung läuft", Leiste „Jetzt sichern";
  Englisch „Back up now", „9,253", „957.1 MB"; Hilfe → Über Crosswalk
  → Details: „© 2026 Stefan Fehr · Entwickelt mit KI-Unterstützung".

## 6. Beobachtungen (nicht Teil des Auftrags, nicht behoben)

1. `install.sh` trägt in der Desktop-Datei die Suchbegriffe
   `Keywords=synology;sync;backup;`. Das sind Such-Stichworte für das
   Startmenü, keine sichtbaren Sätze; der Auftrag nennt die Stelle
   nicht. Wer „sync" ins Menü tippt, findet Crosswalk so weiterhin.
2. `crosswalk/gui/tray.py` importiert `N_`, nutzt es nicht (bereits in
   0.3.1 gemeldet).
3. Die vom Über-Fenster eingebaute Zeile „Legal" erscheint in der
   Test-Sandbox auf Deutsch-Seiten englisch – Umgebungsartefakt (die
   Übersetzung liegt im System-paketierten libadwaita, in der Sandbox
   nicht verfügbar); auf ZorinOS erscheint sie übersetzt (bereits in
   0.3.1 gemeldet).
4. Die unverbindliche Empfehlung aus dem Auftrag, die englische Zeile
   „Gesichert werden: …" als „Included in the backup: …" zu formulieren,
   wurde nicht umgesetzt – sie ist ausdrücklich „nicht geprüft", die
   vorhandene Übersetzung ist korrekt, und Änderungen außerhalb der
   verbindlichen Liste bleiben dem Prüfer vorbehalten.

## 7. Testergebnisse

| Lauf | Ergebnis |
|---|---|
| Basislauf: Abnahme 0.3.2 gegen 0.3.1 (entpacktes Archiv) | **genau 52 rot, 171 grün** (Soll exakt) |
| Abnahme `acceptance/` gegen 0.3.2 | **223/223 grün** |
| Headless `tests/` | **268 bestanden, 1 übersprungen** (Skip wie in 0.3.1) |
| GUI-Smoke `tests/test_gui_smoke.py` | **33/33 grün** |
| Leisten-Nachweis (GTK3-Prozess, 4 Sprachen) | **32/32 OK** – „Jetzt sichern" und „Sicherung läuft" überall |
| Caches im Archiv | 0 (Beleg unten) |

Abnahme-Bedingungen: `PATH=/tmp/pywrap:$PATH PYTHONPATH=. python3 -m
pytest acceptance/ -q` aus dem Paketordner; GUI unter Xvfb mit
Sitzungsbus wie in den Skriptköpfen. `sha256sum -c
acceptance/SHA256SUMS` aus dem Ordner `acceptance/` heraus: alle OK.

```
Abnahme acceptance/ (0.3.2):      223 passed
Headless tests/:                  268 passed, 1 skipped
GUI tests/test_gui_smoke.py:      33 passed
Leiste (4 Sprachen):              32/32 OK
```

## 8. Prüfsummen der Nachweise (sha256)

```
d1bdf8cad38590cc391ecbe0e68661732f699ab516d2f66463a858ac466a07ba  auswahl-fr.png
36a8fe04408953b940236fab81c436c82563ade60d4d4548234129c4afd64f06  status-uebertragung-de.png
0a6044d3703e5bb9e90916c67a65829adb3cbf9a623754e9267b688db536e7b0  status-uebertragung-en.png
a61719d5d6822f06ade4571f19d83144e6cee0ca2eaa6d37b7a0a3e96714b8f5  ueber-details-de.png
e2425a3ef9713b1f9ad0028e59e3f06010d89a5ba05526d9486ee44fb77b915c  nachweis-leiste.txt
```

Die Bilder stecken in `docs/abnahme-0.3.2/` und sind augenprüft:
Status DE mit „Jetzt sichern", „Sicherung läuft", „9.253 von 12.345
Dateien", „4,6 von 8,9 GB", „957,1 MB"; Status EN mit „Back up now",
„Backup in progress", „9,253 of 12,345 files", „4.6 of 8.9 GB",
„957.1 MB"; Auswahl FR mit „1,2 MB" und „146,2 KB"; Über-Details DE
mit „© 2026 Stefan Fehr · Entwickelt mit KI-Unterstützung".
