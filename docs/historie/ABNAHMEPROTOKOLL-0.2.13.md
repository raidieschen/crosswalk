# Abnahmeprotokoll 0.2.13 – Knöpfe immer sichtbar, Suche meldet sich sofort (Befunde C10 + C11)

Stand: 25.11.2026 · Entwickler: Kimi · Basis: 0.2.12 (geliefert, Praxistest ausstehend)

## 1. Befunde (aus dem Arbeitsauftrag)

**C10 (Tab „Status"):** Im Standardfenster (980 × 680) lag die
Knopfzeile („Jetzt synchronisieren", „Pausieren", „Sicherungsordner
öffnen") unterhalb des sichtbaren Bereichs – erreichbar erst nach
Scrollen. Soll: Die drei Knöpfe sind ab einer Fensterhöhe von 680 px
und jeder erlaubten Breite ohne Scrollen sichtbar; vorgegebener Weg:
Die Knöpfe ziehen in die Statuskarte oben (neben bzw. unter
„Alles aktuell" / „Synchronisiere"), die eigene Knopfkarte am
Seitenende entfällt; „Gerade eben" zeigt fünf statt acht Zeilen; die
0.2.11-Regeln bleiben (feste Höhe in allen Zuständen, einzeilige erste
Zeile, leere Zeilen behalten ihren Platz); die Seite darf bei
kleineren Fenstern scrollen, die Knöpfe bleiben oben.

**C11 (Tab „Wiederherstellung"):** Beim Start jeder Suche (nach der
Tipp-Pause, ab zwei Zeichen) wird die linke Liste sofort geleert und
zeigt eine Läuft-Anzeige mit Spinner („Suche läuft …") – alte Hinweise
oder Treffer bleiben nicht stehen. Muss der Datenbestand dabei erst
einmalig aufgebaut werden, lautet der Text „Sicherung wird
eingelesen …" (gilt auch für den Baum, falls er das auslöst). Bei
einem Zeichen: „Mindestens zwei Zeichen eingeben." ohne Spinner. Eine
überholte Suche ersetzt die Anzeige ohne Flackern. Pro Suche eine
DEBUG-Zeile mit Dauer und Trefferzahl. Die Endzustände bleiben:
Treffer, „Keine Treffer für „…"", „Mehr als 200 Treffer – bitte
genauer suchen.".

Nicht Teil dieser Lieferung: C6-Rest (Zucken), F2, A4
(Mehrsprachigkeit), A5 („Über Crosswalk").

Neue Vorgabe aus der Rückmeldung zu 0.2.12: Vor dem Packen alle
`pytest-cache-files-*`, `.pytest_cache`, `__pycache__` und `*.pyc`
ausschließen und das mit `unzip -l … | grep -c …` = 0 belegen
(Nachweis in Abschnitt 4.5).

## 2. Basislauf gegen 0.2.12 (Pflicht vor Umsetzung)

Abnahmepaket `acceptance-0.2.13.zip`, Archiv-sha256
`8a9a3e40a9daf12367b0b7fab77edb89379f495b1b99e386a39cf6d26f1007b4`
(stimmt mit dem Auftrag überein). Dateien unverändert in
`acceptance/` abgelegt; `sha256sum -c acceptance/SHA256SUMS` aus dem
Ordner heraus: alle 12 Dateien OK. Paketinhalt gegen das
ausgelieferte 0.2.12-Zip geprüft: `test_abnahme_basis.py`
unterscheidet sich nur in `VERSION = "0.2.13"` / `VORGAENGER =
"0.2.12"`, die übrigen elf Dateien sind identisch.

Ergebnis: **exakt 6 rote Tests, wie im Auftrag erwartet** – alle in
`test_abnahme_basis.py` (Versionsnummer, Protokoll, Änderungsliste).
Keine Abweichung zu melden.

## 3. Umsetzung

Geändert wurden ausschließlich `crosswalk/gui/pages.py` und
`crosswalk/engine.py` (kein Refactoring außerhalb dieser Stellen):

**C10 (`pages.py`, Statusseite):**

- Die drei Knöpfe stehen jetzt innerhalb der Statuskarte oben, direkt
  unter der Zeile „Gesichert werden: …". Dieselben Knöpfe, dieselben
  Anschlüsse – nur der Platz ist neu. Die bisherige eigene Knopfkarte
  am Seitenende ist entfernt.
- „Gerade eben": fünf vorgebaute Zeilen statt acht. Die
  0.2.11-Regeln sind unverändert (feste Höhe in allen Zuständen –
  eine leere Zeile belegt in GTK4 volle Zeilenhöhe, ganz ohne
  Behelfswerte –, einzeilige erste Zeile, leere Zeilen behalten ihren
  Platz).

**C11 (`pages.py`, Wiederherstellung; `engine.py`):**

- `_suche_starten` räumt die Trefferliste als Erstes auf und zeigt
  eine Wartezeile mit Spinner: „Suche läuft …" – oder, wenn der
  Datenbestand der Zeitleiste erst einmalig aufgebaut werden muss,
  „Sicherung wird eingelesen …". Die Unterscheidung liest der neue
  reine Lesezugriff `engine.zeitleiste_bestand_vorhanden()` aus dem
  Bestandsvermerk der Zustandsdatenbank (er verändert nichts).
- Baumansicht: der Ladetitel wählt denselben ehrlichen Text –
  „Sicherung wird gelesen …" bei aufgebautem Bestand, „Sicherung
  wird eingelesen …" beim einmaligen Erstaufbau.
- Bei genau einem Zeichen steht weiterhin nur der Hinweis
  „Mindestens zwei Zeichen eingeben." – ohne Spinner (früher
  Rücksprung, bevor die Wartezeile gebaut wird).
- Überholte Suche: die laufende Nummer verwirft das spät eintreffende
  alte Ergebnis; die neue Wartezeile ersetzt die alte direkt, ohne
  Zwischenzustand.
- Jede Suche schreibt eine DEBUG-Zeile mit Dauer und Trefferzahl in
  das Protokoll (Logger `crosswalk.gui`):
  `Suche „<Begriff>": <Dauer> s, <n> Treffer`.

## 4. Nachweise des Entwicklers (Abschnitt 4 des Auftrags)

### 4.1 Oberflächentest C10 (`test_knoepfe_oben_immer_sichtbar`, neu)

Fenster auf 980 × 680 gesetzt, drei Zustände nacheinander: Ruhe,
Übertragung mit 300-stelligem Weg, fünf Einträge plus
Programmdaten-Zeile. In jedem Zustand wird für alle drei Knöpfe die
Lage gegen die Bildlauffläche vermessen (`compute_bounds`): Knopf
vollständig innerhalb des sichtbaren Ausschnitts. Zusätzlich der
Höhennachweis: Mindesthöhe des Seiteninhalts + Fensterrahmen ≤ 680 px.
Grün. Der 0.2.11-Höhengleichheitstest
(`test_gerade_eben_hoehe_in_allen_zustaenden_gleich`, auf fünf Zeilen
angepasst) bleibt grün.

### 4.2 Oberflächentest C11 (`test_suche_meldet_sich_sofort`, neu)

Künstlich auf 2 s verlangsamte Suche: sofort nach dem Start steht
genau eine Zeile mit Spinner und „Suche läuft …" in der Liste – keine
alten Treffer, kein alter Hinweis. Eine überholte Suche (zweite
Anfrage, während die erste noch läuft) zeigt weiterhin genau eine
Wartezeile, kein Flackern. Nach Abschluss: Treffer, kein Spinner. Ein
Zeichen: Hinweis „Mindestens zwei Zeichen eingeben." ohne Spinner.
Gelöschter Bestandsvermerk: „Sicherung wird eingelesen …" mit
Spinner. Grün.

(Verfahrensanmerkung: Unter dem virtuellen Bildschirm ohne
Fensterverwaltung können Stapel-Übergänge den Ereigniskreis blockieren
– die Oberflächentests schalten die Übergänge dafür aus. Das betrifft
nur die Prüfumgebung, nicht das Produkt.)

### 4.3 Bildschirmfotos

Vier Fotos aus dem echten Fenster in `docs/historie/abnahme-0.2.13/`,
Erzeugerskript `mache_bildschirmfotos.py` liegt daneben (Aufruf wie
die GUI-Tests, mit virtuellem Bildschirm und Sitzungsbus). Ohne
Fensterverwaltung öffnet das Fenster mit seiner Mindestbreite
(1049 px); die Höhe beträgt die geforderten 680 px. Für C10 ist die
sichtbare Höhe entscheidend; die Lage bei 980 × 680 belegt zusätzlich
der Oberflächentest (4.1).

- `status-ruhe.png` – Status in Ruhe, alle drei Knöpfe vollständig im
  Bild.
- `status-uebertragung.png` – während einer Übertragung (300-stelliger
  Weg gekürzt dargestellt, fünf Einträge, Programmdaten-Zeile), alle
  drei Knöpfe vollständig im Bild.
- `suche-laeuft.png` – Suchfeld „bericht", links Spinner mit
  „Suche läuft …", keine alten Einträge.
- `suche-treffer.png` – Suchfeld „bericht", vier Treffer.

sha256 der vier Bilder:

```
acc8c5e0297341b8a1d9cbfcc6f9eeb1151671af9f80b50c52f660575070f329  status-ruhe.png
04fbdd82d72403b8c9ffe061ba2506c0dfd495496b84e01cbb3f29a2c4fd4bd0  status-uebertragung.png
d63881cd449d22daa686e66ca242b8ee1e377bfb11312ec1f81f703acddbe46a  suche-laeuft.png
369b97cb0a56a9a6740c35ff491b667b2f7fd7a55dec814368c1de11df0ea2ea  suche-treffer.png
```

Hinweis zum Arbeitslaufwerk: Es verlor während der Läufe vereinzelt
eine frisch geschriebene Datei wieder aus der Ordneransicht (ein
erneutes Anlegen meldete „File exists" – der Eintrag hing im
Hintergrund fest; nach `rm` und erneutem Kopieren war die Datei
dauerhaft da). Das Skript prüft jede Aufnahme darum sofort nach dem
Schreiben (vorhanden, nicht leer, PNG-Kennung), hält eine
Sicherungskopie außerhalb des Laufwerks und erneuert Verlorenes am
Ende. Der ausgelieferte Stand ist prüfsummengleich mit diesen Kopien
und über die Zeit stabil (mehrfach nachgemessen).

Bilderordner 0.2.12: hat nie existiert (0.2.12 enthielt keine
Fotopflicht) – der im Auftrag genannte Umzug nach `docs/historie/`
entfällt damit; aufbewahrt wurde wie immer das Protokoll
(`docs/historie/ABNAHMEPROTOKOLL-0.2.12.md`).

### 4.4 Gemessene Suchdauer (Testsicherung mit 10.005 Dateien)

Testsicherung: 10.005 Dateien (100 Ordner à 100 Dateien plus fünf
gezielt suchbare Dateien), angelegt vor dem ersten Start – der
Neuinstallation-Sonderfall (leerer Sicherungsordner gilt von Anfang an
als aufgebaut) greift nicht, die erste Suche baut den Datenbestand
nachweislich selbst einmalig auf. DEBUG-Zeilen aus dem Lauf:

```
Suche „keepass": 0.12 s, 1 Treffer     (erste Suche, inkl. einmaligem
                                        Einlesen des Bestands)
Suche „notiz": 0.01 s, 1 Treffer       (zweite Suche, aufgebauter
                                        Bestand)
```

### 4.5 Cache-Ausschluss im Archiv

Vor dem Packen ausgeschlossen bzw. entfernt: `pytest-cache-files-*`,
`.pytest_cache`, `__pycache__`, `*.pyc`. Nachweis am fertigen Archiv:

```
unzip -l Crosswalk-Quellcode-0.2.13.zip | grep -cE 'pytest-cache-files-|\.pytest_cache|__pycache__|\.pyc'
0
```

## 5. Gesamtläufe

- Headless-Suite (`tests/`, ohne GUI): **268/268 grün**.
- GUI-Suite (`tests/test_gui_smoke.py`): **33/33 grün** (31 aus 0.2.12,
  davon zwei angepasst, plus die zwei neuen Pflichttests aus 4.1/4.2).
- Abnahmepaket: **101/101 grün** (Referenz des Prüfers: 101/101).

## 6. Einwände gegen die Abnahmetests

Keine. Das Paket wurde unverändert übernommen.

## 7. Offener Praxisnachweis (Anwender, Praxisnotebook)

1. 0.2.13 als Update installieren und das Fenster öffnen, **ohne** die
   Größe zu ändern: Die drei Knöpfe („Jetzt synchronisieren",
   „Pausieren", „Sicherungsordner öffnen") stehen sofort sichtbar oben
   in der Statuskarte.
2. Tab „Wiederherstellung": `k` tippen → Hinweis „Mindestens zwei
   Zeichen eingeben." (ohne Läuft-Anzeige). Dann `ee` → sofort
   „Suche läuft …" mit Spinner, danach die Treffer.
3. Optional: Beim Start mit `crosswalk --verbose` steht die Dauer
   jeder Suche als Zeile „Suche …" (Ebene DEBUG) im Protokoll-Tab.
