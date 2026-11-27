# Abnahmeprotokoll 0.2.11 – Gelöschte Dateien (Befund C5) und fester Bereich „Gerade eben" (Befund C6, Ausschnitt)

Stand: 25.11.2026 · Entwickler: Kimi · Basis: 0.2.10 (F0 geliefert)

## 1. Befund (aus dem Arbeitsauftrag)

Zwei Oberflächenpunkte, sonst nichts:

- **C5 (Reiter „Wiederherstellung"):** Bei einer gelöschten Datei war
  der neueste „Ältere Stand" vorgewählt statt des Papierkorb-Eintrags
  (letzter Inhalt vor dem Löschen). Ein unbedachter Klick auf
  „Wiederherstellen" holte so eine veraltete Fassung zurück.
  Vorgeschrieben: zwei reine Funktionen in
  `crosswalk/wiederherstellung.py` – `vorauswahl_index(eintraege)` und
  `stand_art_text(eintrag, eintraege)` –, die die Oberfläche zwingend
  benutzt (keine Zweitlogik). Anzeige je Zeile: links der Zeitpunkt,
  rechts „<Text> · <Größe>".
- **C6-Ausschnitt (Reiter „Status"):** Der Bereich „Gerade eben"
  springt in der Höhe (lange Dateiangabe bricht um, Eintragszeilen
  tauchen auf und ab). Vorgeschrieben: gleiche Höhe in allen
  Zuständen; erste Zeile einzeilig mit Mittelkürzung („…"); Tempo
  „N Dateien/Minute · X MB/s" in eigenem Label am rechten Rand, nie
  gekürzt oder umgebrochen; die acht Eintragszeilen und die
  Programmdaten-Zeile belegen ihren Platz immer (unsichtbar, nicht
  ausgeblendet); schmales Fenster kürzt stärker, Höhe bleibt.
- **Ausdrücklich NICHT Teil dieser Version:** Rest von C6 (Zucken),
  der Vorschlag „Programmdaten · Signal", C7, F2.

## 2. Basislauf gegen 0.2.10 (Pflicht vor Umsetzung)

Abnahmepaket `acceptance-0.2.11.zip`, Archiv-sha256
`7a7758c94abb7b249d0d43ef6327fc59ba37fac3a23ae4181fead9d846447d42`
(stimmt mit dem Auftrag überein); `acceptance/` vollständig ersetzt,
`sha256sum -c acceptance/SHA256SUMS` aus dem Ordner heraus: alle 11
Dateien OK. Paketinhalt geprüft: `test_abnahme_vorauswahl.py` ist neu
(11 Tests), `test_abnahme_basis.py` unterscheidet sich nur in
`VERSION = "0.2.11"` / `VORGAENGER = "0.2.10"`, die übrigen neun
Dateien sind identisch zum 0.2.10-Stand.

Ergebnis: **exakt 17 rote Tests, wie im Auftrag erwartet** –
6 in `test_abnahme_basis.py` (Versionsnummer), 11 in
`test_abnahme_vorauswahl.py` (AttributeError: Modul hat kein
`vorauswahl_index`). 76 Tests grün. Keine Abweichung zu melden.

## 3. Umsetzung

### C5 – Vorauswahl und Beschriftung (`crosswalk/wiederherstellung.py`)

Zwei neue reine Funktionen, kein bestehender Code angefasst:

- `vorauswahl_index(eintraege)`: leere Liste → `None`; liegt KEIN
  „aktuell"-Eintrag vor UND mindestens ein Papierkorb-Eintrag →
  jüngster Papierkorb-Eintrag (Eintrag ohne Zeitstempel gilt als
  ältester; das Vergleichstupel `(timestamp is not None, timestamp)`
  vergleicht `None` dabei nie mit einem Zeitstempel). Sonst wie
  bisher: erster „version"-Eintrag, sonst „aktuell", sonst „trash".
- `stand_art_text(eintrag, eintraege)`: „aktuell" → „Aktueller Stand
  auf dem NAS"; „version" → „Älterer Stand"; der per
  `vorauswahl_index` vorgewählte Papierkorb-Eintrag (Identität per
  `is`, nicht Wertgleichheit – wertgleiche Kopien bekommen „Im
  Papierkorb") → „Letzter Stand vor dem Löschen"; jeder andere
  Papierkorb-Eintrag → „Im Papierkorb".

Die Oberfläche (`crosswalk/gui/pages.py`, Reiter Wiederherstellung)
nutzt genau diese beiden Funktionen: `_zeige_auswahl` beschriftet je
Zeile links den Zeitpunkt und rechts „<stand_art_text> · <Größe>";
`_vorauswahl_stand` wählt die Zeile mit dem Index aus
`vorauswahl_index(self._stand_eintraege)` – die Eintragsliste ist im
Datei-Zweig exakt die Rückgabe von
`SyncEngine.wiederherstellung_staende(rel)`, Index und Objekte passen
daher 1:1 auf die Zeilen. Es gibt keine zweite Regel in der
Oberfläche.

### C6 – Fester Bereich „Gerade eben" (`crosswalk/gui/pages.py`)

- Erste Zeile ist eine horizontale Box: links die laufende Angabe
  (einzeilig, Kürzung in der Mitte mit „…", nimmt den freien Platz),
  rechts das Tempo als eigenes Label (rechtsbündig, ohne Kürzung und
  ohne Umbruch – es bleibt dadurch immer vollständig lesbar).
- Die acht Eintragszeilen und die Programmdaten-Zeile werden nicht
  mehr ein-/ausgeblendet (`set_visible`), sondern belegen ihren Platz
  immer: ohne Inhalt steht dort eine leere Zeile ohne Rahmen und Text.
  Ein leeres Label belegt in GTK4 die volle Zeilenhöhe (gemessen:
  17 px Mindest- und Naturhöhe) – die Karte behält so ihre Höhe ganz
  ohne CSS oder feste Pixelwerte.
- Schmales Fenster: die Mittelkürzung kürzt stärker, die Höhe bleibt
  gleich (Nachweis über `measure()` bei voller und halber Breite).

Kein Refactoring außerhalb dieser Stellen; das Tempo-Format
(„N Dateien/Minute · X MB/s", Komma) und die Ruhe-Texte sind
unverändert.

## 4. Nachweise (Abschnitt 3 des Auftrags)

### GUI-Test Höhengleichheit (`tests/test_gui_smoke.py::test_gerade_eben_hoehe_in_allen_zustaenden_gleich`)

Die Karte „Gerade eben" (`activity_card`) wird in fünf Zuständen
vermessen: a) Ruhe ohne Einträge, b) kurzer Weg, c) 300-Zeichen-Weg,
d) acht Einträge + Programmdaten-Zeile, e) wie c bei halber Breite.
Ergebnis: `measure(VERTICAL, 688)` = 350 und `measure(VERTICAL, 344)`
= 350 in allen Zuständen (350 = 326 Kartenhöhe + 24 Außenränder, die
`measure` mitzählt); zusätzlich `get_height()` = 326 in a) und d)
gleich. Invarianten geprüft: erste Zeile Mittelkürzung ohne Umbruch,
Tempo-Label ohne Kürzung/Umbruch, alle acht Zeilen und die
Programmdaten-Zeile sichtbar.

### GUI-Test Vorauswahl (`tests/test_gui_smoke.py::test_vorauswahl_geloescht_letzter_stand_vor_loeschen`)

Echte Welt mit Fenster: `weg.odt` gelöscht (zwei ältere Stände
15:01/15:02, Papierkorb 15:04 mit dem letzten Inhalt), `brief.odt`
vorhanden (aktueller Stand + ein älterer Stand). Bei `weg.odt` ist der
Papierkorb-Eintrag vorgewählt, Zeile 0 = („24.11.2026 15:04",
„Letzter Stand vor dem Löschen · 16 Bytes"), Zeilen 1/2 = „Älterer
Stand · 9 Bytes". Bei `brief.odt` bleibt der ältere Stand vorgewählt,
Zeile 0 rechts = „Aktueller Stand auf dem NAS · 3 Bytes" – das
bisherige Verhalten ist unverändert.

### Bildschirmfotos (`docs/abnahme-0.2.11/`)

Erzeugt mit `docs/abnahme-0.2.11/mache_bildschirmfotos.py` aus dem
echten Fenster (virtueller Bildschirm, echte App, echte Engine;
Ausschnitt via `xwininfo` + ffmpeg-Bildschirmaufzeichnung):

- `status-a-ruhe.png`, `status-b-kurzer-pfad.png`,
  `status-c-langer-pfad.png`, `status-d-voll.png`,
  `status-e-langer-pfad-schmal.png` – exakt derselbe Ausschnitt (nur
  die Karte „Gerade eben", 664×326 bzw. bei e 530×326), gleiche Höhe
  in allen fünf Zuständen.
- `wiederherstellung-geloescht.png` – gelöschte Datei: „Letzter Stand
  vor dem Löschen" oben und vorgewählt.
- `wiederherstellung-vorhanden.png` – vorhandene Datei: unverändert
  der neueste ältere Stand vorgewählt.

Hinweis zu Zustand e: Das Hauptfenster lässt sich unter seine
Mindestbreite (~1040 px) nicht verkleinern, auch nicht nachträglich;
Zustand e zeigt darum ein eigenes schmales Fenster (530 px Kartenbreite
statt 664 px) mit einer frischen, echten Status-Seite desselben Laufs.
Das Skript dokumentiert das am Code.

## 5. Gesamtläufe

- Headless-Suite (`tests/`, ohne GUI): **268/268 grün** (darunter die
  6 neuen Entwickler-Tests `tests/test_0_2_11.py` zu
  Vorauswahl/Beschriftung: jüngster Papierkorb gewinnt, alle ohne
  Zeitstempel, „aktuell" ohne Zeitstempel zählt als vorhanden,
  undatierter Stand verliert gegen datierten Papierkorb,
  Beschriftungen bei vorhandener Datei, `is`-Identität statt
  Wertgleichheit).
- GUI-Suite (`tests/test_gui_smoke.py`): **31/31 grün**.
- Abnahmepaket: **93/93 grün** (11/11 `test_abnahme_vorauswahl.py`),
  aufgeteilt in drei Läufe (39 + 20 + 34 Tests; der eine rote
  Protokoll-Test des ersten Laufs wurde nach Anlegen dieses
  Protokolls grün).

## 6. Einwände gegen die Abnahmetests

Keine. Das Paket wurde unverändert übernommen.

## 7. Offener Praxisnachweis (Anwender)

1. Eine Testdatei dreimal speichern, dann löschen → Reiter
   „Wiederherstellung": oben steht „Letzter Stand vor dem Löschen"
   und ist vorgewählt → „Wiederherstellen" liefert die letzte
   Speicherung zurück.
2. Erstsicherung beobachten: Der Bereich „Gerade eben" springt nicht;
   Fenster schmal ziehen → die Zeilen kürzen stärker, die Höhe
   bleibt.
3. Weiterhin offen aus früheren Versionen: F1 (Datei ohne Leserecht)
   und F0 (Ruhetest über Nacht, Nautilus geöffnet).
