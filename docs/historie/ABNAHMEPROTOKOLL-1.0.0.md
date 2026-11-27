# Abnahmeprotokoll 1.0.0 – Freigabe der ersten stabilen Version, F6 (Symbol nach dem Update)

Version: **1.0.0** · Vorgänger: 0.3.7 · Auftrag: Freigabe (erste
stabile Version) + F6 (Symbol nach dem Update) · Nummernschema ab
jetzt: MAJOR.MINOR.PATCH

Abnahmepaket `acceptance-1.0.0.zip`, Archiv-SHA-256 verifiziert:
`ceae5cb78f6c35facc2bf5ad51a5838f7f546f683acf95c87b3259ae8c35c0c2`

## 1. Auftrag in einem Satz

Crosswalk wird **1.0.0 – erste stabile Version** (Nummernschema
MAJOR.MINOR.PATCH ab jetzt, die Beta-Reihe bleibt als Vorgeschichte
erhalten), die Anwenderdoku nennt ehrlich die bekannten Grenzen, und
`install.sh`/`uninstall.sh` stoßen nach dem Ablegen bzw. Entfernen
der Symbole den Themenordner an, damit das Symbol nach einem Update
erscheint, ohne dass sich der Anwender ab- und anmelden muss (F6).

## 2. Basislauf gegen 0.3.7 (vor der Umsetzung)

Gegen das frisch entpackte Archiv `Crosswalk-Quellcode-0.3.7.zip`
(SHA-256 `1f441fb4…04b7`) mit der Abnahme 1.0.0
(`docs/abnahme-1.0.0/basislauf.txt`):

- **15 failed, 311 passed in 443.48s** – exakt das Soll und exakt
  die Messung des Prüfers.
- Verteilung der 15 roten Tests:
  - `test_abnahme_basis.py`: 5 (erwarten „1.0.0", Protokoll,
    CHANGELOG-Spitze)
  - `test_abnahme_freigabe.py`: 10 – alle vier Doku-Tests
    (Stand ohne „Beta", Abschnitt Bekannte Grenzen, CHANGELOG-Kopf,
    CHANGELOG-Eintrag) und 6 der 8 F6-Läufe (Update/Cache/Deinstallation,
    je beide Werkzeug-Varianten)
- Wie im Auftrag angenommen bereits grün gegen 0.3.7:
  Frischinstallation ohne Themenordner, „kein Beta", der
  Anwenderdoku-Basistest.

## 3. Umsetzung

### 3.1 Versionsnummer und CHANGELOG

- `crosswalk/__init__.py`: `__version__ = "1.0.0"`.
- CHANGELOG-Kopf neu: Nummernschema ab 1.0.0
  (**MAJOR.MINOR.PATCH** – Fehlerbehebungen erhöhen die dritte
  Stelle (1.0.x), neue Funktionen die zweite (1.x.0)); als Nächstes
  geplant **1.1.0 Komplettes Recovery**; die Beta-Reihe
  **0.MINOR.PATCH** (ab 0.2.2) bleibt als Vorgeschichte unten
  erhalten. Kein Eintrag 0.4.0/0.4.1/0.5.0 im Kopf; die 0.x-Einträge
  bleiben unverändert darunter.
- Neuer Eintrag `## 1.0.0 – erste stabile Version` mit einem Absatz,
  was die Version kann, und `### Behoben` mit dem F6-Eintrag.

### 3.2 README

- Stand-Absatz: „Aktueller Stand: **1.0.0** – die erste stabile
  Version." – ohne das Wort „Beta"; der Satz mit der Beta-Zählweise
  ist entfallen.
- Neuer Abschnitt `## Bekannte Grenzen` in Anwendersprache mit den
  acht Punkten des Auftrags (Wortlaut in Nachweis 5.3).

### 3.3 F6: Themenordner nach dem Ablegen anstoßen

- `install.sh`: NACHDEM alle Symbole liegen:
  `[ -d "$HICOLOR" ] && touch "$HICOLOR" || true` (mit Kommentarblock).
  Das ist dasselbe, was `xdg-icon-resource` ohne `--noupdate` selbst
  tut. Fehlt der Ordner, ist das kein Fehler.
- `uninstall.sh`: nach dem Entfernen der Symbole ebenso.
- Die 0.2.7-Regeln bleiben unverändert: keine eigene index.theme,
  fremde Dateien werden nie angefasst, `gtk-update-icon-cache` nur,
  wenn der Anwender bereits eine eigene index.theme hat.
- Wie im Auftrag verlangt ist einer der beiden doppelten
  Kommentarblöcke („--novendor … KEINE index.theme mehr") in
  `install.sh` entfernt; die Begründung steht einmal am
  Werkzeugaufruf.

### 3.4 Kein „Beta" mehr

Das Wort „Beta" kommt in `crosswalk/**/*.py` und den
Übersetzungskatalogen nicht mehr vor (Abnahmetest der Prüferin);
der Stand-Absatz in README und CHANGELOG wurde entsprechend
bereinigt.

## 4. Nachweise (Pflichtprogramm des Auftrags)

### 5.1 F6 echt nachgestellt (xvfb, Wegwerf-Home)

Protokoll `docs/abnahme-1.0.0/f6-echtnachweis.txt`, Skript
`docs/abnahme-1.0.0/f6_nachweis.py`. Aufbau: Altbestand wie nach
0.3.6 (`crosswalk.png` in allen acht Größen, dazu fremde Symbole,
alle Ordnerzeiten unter `hicolor` auf dem 14.11.2023); eine laufende
GTK4-Anwendung mit präsentiertem Fenster fragt ihr `GtkIconTheme`
nach `de.f43.Crosswalk`. Der `xdg-icon-resource`-Platzhalter verhält
sich wie das echte Werkzeug: Er kopiert die Datei ins Thema und
lässt bei `--noupdate` den Themenordner unangetastet – genau die
F6-Falle.

- **Schritt 1 – Altbestand:** Symbol nicht gefunden (erwartet);
  Ordnerzeit 1700000000.
- **Schritt 2 – `install.sh` aus dem gelieferten 0.3.7:** Die
  Symboldateien liegen danach im Thema (wer neu einliest, findet
  sie), aber die Ordnerzeit bleibt 1700000000 – genau der
  F6-Befund: Ein Konsument, der anhand der Ordnerzeit neu einliest
  (GNOME Shell), erfährt nichts von den neuen Dateien.
- **Schritt 3 – `install.sh` aus 1.0.0:** Die Ordnerzeit springt auf
  jetzt; wer danach neu einliest, findet das Symbol sofort. Ohne
  Neustart des laufenden Prüfprozesses.
- **Ehrliche Einschränkung (vom Auftrag so vorgesehen):** Das einmal
  geladene `GtkIconTheme` eines laufenden Prozesses liest seine
  Symbolliste nicht noch einmal ein – die Abfrage im selben Objekt
  bleibt in beiden Fällen unverändert (GTK-Eigenschaft, kein
  Skriptverhalten). Der Unterschied zwischen 0.3.7 und 1.0.0 zeigt
  sich an der Ordnerzeit und am frisch gelesenen Thema.

### 5.2 Über-Fenster mit 1.0.0 (Bildschirmfoto)

`docs/abnahme-1.0.0/ueber-1.0.0.png` (Skript
`docs/abnahme-1.0.0/ueber_nachweis.py`): deutsches Über-Fenster,
Überschrift „Crosswalk 1.0.0" – die Nummer kommt aus
`__version__` (`crosswalk/ueber.py`). Aufgenommen in dem
Wegwerf-Home, das `install.sh` aus 1.0.0 eingerichtet hat: Das
Anwendungssymbol wird gefunden und angezeigt (Nebenbeleg zu F6).

### 5.3 Abschnitt „Bekannte Grenzen" (Wortlaut)

Aus `README.md`:

> ## Bekannte Grenzen
>
> Diese Grenzen hat Crosswalk 1.0.0 – sie sind Absicht oder stehen auf
> dem Plan, keiner davon gefährdet deine gesicherten Dateien:
>
> 1. **Komplettes Zurückholen** auf ein neues oder neu aufgesetztes
>    Notebook gibt es noch nicht. Es kommt mit **1.1**. Einzelne
>    Dateien und Ordner holst du im Reiter „Wiederherstellung" zurück.
> 2. **Programmdaten aus mehreren Dateien** (z. B. Signal: Datenbank
>    und Begleitdatei) werden nicht im selben Moment gesichert.
>    Zurückgeholt passen sie unter Umständen nicht zueinander.
> 3. Eine **Datei, die sich nicht lesen lässt**, wird über etwa
>    2,5 Stunden mehrfach erneut versucht. In dieser Zeit zeigt der
>    Status „Sicherung läuft", danach erscheint sie gelb als
>    Problemdatei.
> 4. Eine **Datei, in die ununterbrochen geschrieben wird** (langer
>    Download, Aufnahme), wird erst gesichert, wenn sie fertig ist. So
>    lange warten auch der Abgleich und die Pflege.
> 5. **Hängt das Netzlaufwerk**, während Crosswalk gerade nichts zu
>    tun hat, kann „Alles aktuell" stehen bleiben, obwohl neue
>    Änderungen nicht ankommen. Im Zweifel ins Protokoll sehen.
> 6. Nach einem Abgleich bleibt der **Fortschrittsbalken** im
>    Ruhezustand stehen. Das ist nur eine Anzeige.
> 7. **Ältere Stände** bleiben nur so lange, wie eingestellt
>    (Standard 14 Tage). Eine unbemerkt beschädigte Datei wird weiter
>    gesichert.
> 8. Nur Linux, geprüft auf Zorin OS. Eine Windows-Version ist nicht
>    geplant.

### 5.4 GUI-Rauchtest und Stresstest

Wie gehabt in getrennten Prozessen nacheinander
(`docs/abnahme-1.0.0/bildschirm.txt`):

- Bildschirm-Rauchtest: **34/34 grün** (40,0s)
- Bildschirm-Belastungstest: **3/3 grün** (110,6s)

## 5. Beobachtungen (kein Teil des Auftrags, keine Aktion)

- Unter xvfb meldet GTK „Locale not supported by C library"
  (`de_DE.UTF-8` ist in der Prüfumgebung nicht eingerichtet); die
  Texte kommen aus den Übersetzungskatalogen und stehen im Bild
  deutsch – erkennbar am Bildschirmfoto.
- `AyatanaAppIndicator3` fehlt in der Prüfumgebung; das Fenster
  bleibt geöffnet, wie dafür vorgesehen.

## 6. Einwände

Keine. Die Abnahme-Tests wurden nicht verändert;
`sha256sum -c acceptance/SHA256SUMS` aus dem Ordner heraus: alle
Dateien OK.

## 7. Testergebnisse

| Lauf | Ergebnis | Dauer |
|---|---|---|
| Basislauf 0.3.7 + Abnahme 1.0.0 | 15 failed (Soll: 5+10), 311 passed | 443.5s |
| F6-Echtnachweis (Nachweis 5.1) | Ordnerzeit 1700000000 → 1700000000 → jetzt; frisch gelesen: gefunden | ~15s |
| Über-Fenster (Nachweis 5.2) | „Crosswalk 1.0.0", deutsch, Symbol sichtbar | – |
| Vollabnahme 1.0.0 im Quellbaum | **326/326 grün** | 452.5s |
| Projekttests ohne Bildschirm | **268 grün, 2 übersprungen** (die beiden Bildschirm-Suiten überspringen sich selbst) | 223.3s |
| Bildschirm-Rauchtest | **34/34 grün** | 40.0s |
| Bildschirm-Belastungstest | **3/3 grün** | 110.6s |
| Vollabnahme aus dem entpackten Archiv | wird nach dem Packen geprüft; Ergebnis in der Übergabenachricht | – |

Die Ablage der Nachweis-Dateien: `docs/abnahme-1.0.0/`
(`basislauf.txt`, `f6-echtnachweis.txt`, `f6_nachweis.py`,
`ueber-1.0.0.png`, `ueber_nachweis.py`, `vollabnahme-baum.txt`,
`projekttests.txt`, `bildschirm.txt`).

## 8. Prüfsummen und Archiv

- Abnahmepaket: Archiv-SHA-256 verifiziert (Kopf dieses Protokolls);
  `sha256sum -c acceptance/SHA256SUMS` aus dem Ordner heraus: alle
  Dateien OK.
- Das Auslieferungs-Archiv `Crosswalk-Quellcode-1.0.0.zip` wird ohne
  Oberordner und ohne Cache-Dateien gebaut; der Beleg
  (`unzip -l … | grep -cE 'pytest-cache|__pycache__|\.pyc'` = 0), die
  Archiv-Prüfsumme und das Ergebnis der Vollabnahme aus der
  entpackten Fassung stehen in der Übergabenachricht.
