# Abnahmeprotokoll 1.0.3 – Protokoll in der eingestellten Sprache

Version: **1.0.3** · Vorgänger: 1.0.2 (abgenommen, von Kimi nachgeprüft)
· Auftrag: `Crosswalk-Auftrag-1.0.3.md` + `acceptance-1.0.3.zip`
(Archiv-SHA256 `e4e33aa5ca8c0416d7033a77cf2d86eed723d5547e68f7fc00498ddc3c6a1544`,
vor Beginn verifiziert; `acceptance/` unverändert, `SHA256SUMS` 25/25 OK)

## 1. Umsetzung

| Soll | Änderung | Dateien |
|---|---|---|
| 1 Marker | Jeder Protokollaufruf (118, AST-Nachweis) trägt am ersten Argument `_("…")`/`ngettext(…)` oder einen unmarkierten Text ohne Buchstaben; Argumente bleiben Argumente (Deferred-Logging), keine f-Strings/Verkettungen am Aufruf. 115 konstante Texte per AST-Spleiß gekapselt, 1 Aufruf in `__main__.py` von Hand | `crosswalk/engine.py`, `crosswalk/__main__.py`, `crosswalk/syslimits.py`, `crosswalk/versioning.py`, `crosswalk/watch_linux.py`, `crosswalk/gui/{app,pages,tray,restore_wizard}.py` |
| 2 wortgleiche msgids | Die 110 deutschen Texte stehen unverändert als msgids (AST-Gleichheits-Test grün) | – |
| 3 eingebettete Texte | Migrationsnotiz in `config.py` mit `N_(…)` markiert und an beiden Logstellen mit `_(notiz)` eingesetzt; Teilezeilen des Übertragungslaufs als eigene msgids `"%d übertragen"` / `"%d in den Papierkorb verschoben"` (msgid `"Übertragungslauf: %s · %d ausstehend."` bleibt wortgleich); Dateiorte, Zahlen, System-Fehlertexte und Tracebacks bleiben Argumente | `crosswalk/config.py`, `crosswalk/engine.py` |
| 4 Kataloge | je +113 Einträge (505 gesamt) für Englisch, Französisch, Spanisch; Glossar-Regeln eingehalten („Backup-Werkzeug“ ohne „sync“, Papierkorb = trash/corbeille/papelera); Platzhalter je msgid in Typ **und** Reihenfolge wie das Deutsche (339/339 Selbstcheck); `.mo` per polib aus den `.po` neu erzeugt | `crosswalk/locale/{en,fr,es}/LC_MESSAGES/crosswalk.po`, `.mo` |
| 5 Startreihenfolge | `aktivieren()` steht in `__main__.main()` vor der ersten Protokollzeile (`tray.main()` war bereits konform) | `crosswalk/__main__.py` |
| 6 `_`-Schatten | Komprehensions-/Tupel-Namen umbenannt, nur Umbenennung: `_zeit` (Durchsatz), `_rel`/`_id`-Paarungen (Fehlerserie), `_rest` (Versionen), `quell_pfad, _rest = quelle` (watch), `_basisname, deleted_at, _kollision` (versioning) | `crosswalk/engine.py`, `crosswalk/watch_linux.py`, `crosswalk/versioning.py` |
| 7 unveränderte Technik | Stufen-Marken (`[INFO]` …) und Zeitformat des Protokolls unverändert | – |
| 8 Doku | Modulkommentar `i18n.py` an zwei Stellen korrigiert; README-Sprachabsatz sagt jetzt: Protokoll folgt der Sprache (seit 1.0.3), Dokumentation bleibt deutsch | `crosswalk/i18n.py`, `README.md` |
| 9 Schlussmeldung | `install.sh`: „Einrichten: Der Assistent führt beim ersten Start hindurch, später im Reiter „Einstellungen“." (vorher falsch: Reiter „Ordner“) | `install.sh` |
| 10 Version/Ablage | `__version__ = "1.0.3"`, README-Stand, CHANGELOG-Eintrag `## 1.0.3 – Protokoll in der eingestellten Sprache`; Protokoll + Nachweise 1.0.2 nach `docs/historie/` | `crosswalk/__init__.py`, `README.md`, `CHANGELOG.md`, `docs/` |

Nicht Teil des Auftrags (unverändert): Ausgaben von `install.sh`/`uninstall.sh`,
Übersetzung der Dokumentation, die stündliche Meldung „Löschauftrag verworfen"
samt drei vorgemerkten Dateien, gekürzter Reitername „Wiederherstell…".

## 2. Abnahmetests

- Neu: `acceptance/test_abnahme_protokollsprache.py` (11 Tests): Marker pro AST,
  wortgleiche msgids, Startreihenfolge, Laufzeit-Englischnachweis mit echter
  Engine (Erstsicherung, verworfener Löschauftrag, Papierkorb, Pflegelauf),
  Identitäts-Fallback ohne Umschaltung, Doku-Verbot, Schlussmeldung.
- Basislauf (1.0.2 + dieses Paket): **16 failed, 329 passed** (basis 6, freigabe 1,
  protokollsprache 9) – exakt das Soll des Auftrags; Ablage
  `docs/abnahme-1.0.3/basislauf.txt`.
- `acceptance/` unverändert gelassen; `sha256sum -c acceptance/SHA256SUMS`
  aus dem Ordner: 25/25 OK.

## 3. Testergebnisse

| Lauf | Ergebnis |
|---|---|
| Abnahmepaket (`pytest acceptance/`) | **345 grün** – `docs/abnahme-1.0.3/volllauf.txt` |
| Projekttests (`pytest tests/`, ohne GTK) | **268 grün, 2 übersprungen** (Skips: GUI-Rauchtest und Belastung, beide ohne GTK eingerichtet) – `docs/abnahme-1.0.3/projekttests.txt` |
| GUI-Rauchtest (`tests/test_gui_smoke.py`, xvfb) | **34 grün** – `docs/abnahme-1.0.3/gui-smoke.txt` |
| Belastung (`tests/test_baum_stress.py`, xvfb) | **3 grün** – `docs/abnahme-1.0.3/stress.txt` |

Alle Suiten sequenziell gefahren (Hinweis des Prüfers:
`test_watch_linux.py::test_umbenennung_wird_gepaart` ist zeitkritisch).
Anmerkung zum ersten Volllauf: `test_abnahmeprotokoll_zur_version` lief
dort einmalig rot, weil dieses Protokolldokument erst während des
laufenden Tests angelegt wurde; der unveränderte Neuaufsetzen-Lauf mit
vorhandener Datei ergab 345/345 grün.

## 4. Nachweise

### 4.1 Basislauf

`docs/abnahme-1.0.3/basislauf.txt` – 16 failed, 329 passed (basis 6,
freigabe 1, protokollsprache 9), auf der extrahierten 1.0.2 gemessen
(Arbeitsbaum wird nie für Basisläufe benutzt).

### 4.2 Volllauf, Projekttests, GUI-Rauchtest, Belastung

Abnahmepaket **345/345 grün** (`volllauf.txt`), Projekttests **268 grün,
2 übersprungen** (`projekttests.txt`), GUI-Rauchtest **34/34 grün**
(`gui-smoke.txt`), Belastung **3/3 grün** (`stress.txt`). Laufzeiten:
466 s / 224 s / 40 s / 98 s, sequenziell.

### 4.3 Bildschirmfotos Reiter „Protokoll" nach kurzem echtem Lauf

Erzeugt mit `docs/abnahme-1.0.3/mache_bildschirmfotos.py` (echte Engine:
Erstsicherung von fünf Dateien, ein verworfener Löschauftrag, eine
Löschung in den Papierkorb, Pflegelauf; unter xvfb mit Sitzungsbus):
`protokoll-en.png`, `protokoll-fr.png`. Die echten Zeilen derselben
Läufe liegen als `protokoll-{en,fr,de}.txt` bei.

### 4.4 Stichprobe

`docs/abnahme-1.0.3/stichprobe.txt` – 10 Meldungen nebeneinander
DE/EN/FR/ES, darunter ein eingebetteter Text (Nr. 6
`"%d in den Papierkorb verschoben"`, Soll 3) und die Migrationsnotiz
(Nr. 10). Platzhalter-Typ und -Reihenfolge je Sprache geprüft.

### 4.5 Zählung und Schattenfreiheit

`docs/abnahme-1.0.3/markierung-zaehlung.txt` – 118 Protokollaufrufe,
110 markierte Protokolltexte, 110/110 Deckung mit `DEUTSCH_1_0_2`.
Schattenfreiheit: `test_abnahme_sprache.py::test_unterstrich` grün;
die sechs umbenannten Stellen sind oben (Soll 6) aufgelistet.

### 4.6 Praxisnachweis (Auftrag §6)

1. `bash install.sh` endet mit der neuen Schlussmeldung (Assistent /
   Reiter „Einstellungen“) – `install-schlussmeldung.txt`.
2. Nach Neustart mit eingestellter Sprache English erscheinen die
   Protokollzeilen englisch – `protokoll-en.txt` (18 Zeilen, echter Lauf).
3. Nach Umschalten zurück auf Deutsch erscheinen sie wieder deutsch –
   `protokoll-de.txt` (gleicher Lauf, gleiche Zählung).

## 5. Einwände und Bemerkungen

- Der historische CHANGELOG-Eintrag 0.3.0 sagt „Protokoll, Logdatei, README,
  CHANGELOG und die Dokumentation bleiben bewusst deutsch“ – er beschreibt
  den damaligen Stand und bleibt als Historie unverändert; der Eintrag 1.0.3
  korrigiert die Aussage. Ein Refaktorieren außerhalb der genannten Stellen
  unterbleibt wie vereinbart.
- Die Zeilenreihenfolge des Protokolls kann sich zwischen Läufen minimal
  unterscheiden (Überwachung/Engine-Start melden aus verschiedenen Fäden) –
  inhaltlich unverändert, nur die zeitliche Verschränkung variiert.
