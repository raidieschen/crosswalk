# Abnahmeprotokoll 0.3.4 – Absturz im Wiederherstellungs-Baum

**Version:** 0.3.4 (Beta) · **Vorgänger:** 0.3.3 · **Datum:** 26.11.2026
**Auftrag:** Crosswalk-Auftrag-0.3.4.md (Wortlaut: Absturz beim Auf-
und Zuklappen im Reiter „Wiederherstellung" beheben – GTK-freies
Modell `crosswalk/baum.py`, Oberfläche gleicht die Liste mit
`sichtbar()` ab. Nicht Teil: die Ladezeit beim Aufklappen, alle
übrigen offenen Punkte.)

---

## 1. Basislauf gegen 0.3.3

Gegen den unveränderten 0.3.3-Stand (entpacktes Archiv, keine
Arbeitskopie) mit den 0.3.4-Abnahmetests: **genau 54 rot, 228 grün** –
wie gefordert. Verteilung:

| Datei | rot |
|---|---|
| test_abnahme_basis.py | 6 |
| test_abnahme_baum.py | 48 |

Keine Abweichung vom Soll.

## 2. Ursache und Behebung

**Ursache (bestätigt):** Ein verspätet eintreffendes Ladeergebnis
prüfte nur „ist der Ordner aufgeklappt", nicht „steht seine Zeile
noch in der Liste". Die Kinder eines zwischenzeitlich versteckten
Ordners landeten ab Position 0; beim erneuten Aufklappen wurden
dieselben Zeilen ein zweites Mal eingefügt – GTKs interne Folge
korrumpierte, der nächste Zugriff darauf las freigegebenen Speicher
(Segfault im Hauptfaden in `_einfuegen_kinder`, wie in Stefans
`absturz.log`).

**Behebung:** Neues GTK-freies Modul `crosswalk/baum.py` mit
`BaumModell`: Es allein kennt Offen/Geschlossen, Geladen und
Lade-zur-Zeit; `sichtbar()` liefert die Zeilenfolge (Kinder nur, wenn
der Ordner und alle Vorfahren offen und geladen sind; leere Ordner
bekommen die Infozeile `leer_schluessel`). Die Oberfläche hält kein
eigenes Auf-/Zu-Wissen mehr in den Zeilen; nach jeder Änderung
(Aufklappen, Zuklappen, Ladeergebnis, Neu einlesen) wird die
`Gtk.ListBox` mit `sichtbar()` abgeglichen. Ladeergebnisse tragen
weiterhin die Lauf-Nummer (`_laden_nr`) und werden verworfen, bevor
das Modell sie verwerfen müsste; das Modell verwirft späte und
doppelte Bescheide zusätzlich selbst.

**Der Abgleich in drei Sätzen:** Er geht die Soll-Folge
`sichtbar()` und die Ist-Folge der Liste gemeinsam von oben nach
unten durch: Steht an der aktuellen Position nicht die richtige
Zeile, wird die richtige Zeile – vorher falls nötig aus ihrer alten
Position gelöst, nie mit Elternteil erneut eingefügt – vor die
Ist-Position gesetzt; steht sie schon richtig, wandern beide Zeiger
weiter. Übrig gebliebene Ist-Zeilen am Ende werden entfernt. Zeilen
werden einmal je Schlüssel erzeugt und danach nur noch umgehängt;
die Auswahl rechts wird nach dem Abgleich wiederhergestellt, solange
ihre Zeile sichtbar ist.

**Laufzeit des Abgleichs bei 2.000 sichtbaren Zeilen** (Sandbox,
Xvfb, flacher Ordner mit 2.000 Dateien, gemessen in
`tests/test_baum_stress.py`, Werte des letzten Laufs): unveränderte
Folge **1,4 ms**, 2.000 Zeilen entfernen **19,6 ms**, 2.000 Zeilen
aufbauen **24,7 ms** – der Abgleich ist damit auch bei sehr großen
Ordnern kein spürbarer Schritt. (Der Zeiger-Lauf vermeidet
positionsbasierte Zugriffe, die bei Gtk.ListBox jeweils die Folge
durchlaufen.)

## 3. Nachweise (Pflicht, Auftrag §5)

1. **Stresstest Oberfläche** (`tests/test_baum_stress.py`, echtes
   Fenster, vier Ebenen, Laden künstlich auf 50–300 ms verzögert,
   Log-Handler macht Gtk-CRITICAL/WARNING zum Fehler):
   - `test_absturzfolge_aus_dem_befund` – die Folge aus Auftrag §2
     als eigener Test,
   - `test_500_zufaellige_aktionen` – 500 zufällige Aktionen (Pfeil
     auf/zu, Zeile wählen, Reiter wechseln und zurück, Neu einlesen);
     danach entspricht die Liste `sichtbar()` (Reihenfolge gleich,
     jede Zeile genau einmal),
   - `test_abgleich_laufzeit_bei_2000_zeilen` – die Messung oben.
   **3/3 grün, keine Gtk-Meldungen, kein Absturz.**
2. **Basislauf-Gegenprobe:** Derselbe Stresstest gegen das entpackte
   0.3.3-Archiv: **Segmentation fault** (Exit 139), Hauptfaden in
   `pages.py _einfuegen_kinder`, ausgelöst im 500er-Lauf – derselbe
   Befund wie in Stefans `absturz.log`. Auszug:
   `docs/abnahme-0.3.4/gegenprobe-0.3.3.txt`. Anmerkung dazu: Die
   Absturzfolge als Einzeltest erzeugt unter 0.3.3 weder Warnung noch
   Absturz – die Liste korrumpiert dort still, der Absturz folgt erst
   bei späteren Aktionen (darum trägt der Nachweis der 500er-Lauf;
   er stürzte in beiden Versuchen ab).
3. **Algorithmus und Laufzeit:** Abschnitt 2.

## 4. Beobachtungen (nicht Teil des Auftrags, nicht behoben)

1. Die Ladezeit beim Aufklappen bleibt wie beauftragt unangetastet –
   jedes Aufklappen liest den Bestand erneut (Auftrag §4: eigener
   Auftrag danach).
2. `install.sh` trägt in der Desktop-Datei die Suchbegriffe
   `Keywords=synology;sync;backup;` (bereits in 0.3.2 gemeldet).
3. `crosswalk/gui/tray.py` importiert `N_`, nutzt es nicht (bereits in
   0.3.1 gemeldet).
4. `ueber_info()` in `crosswalk/ueber.py` wird vom Über-Fenster seit
   0.3.3 nicht mehr aufgerufen (bereits in 0.3.3 gemeldet).

## 5. Testergebnisse

| Lauf | Ergebnis |
|---|---|
| Basislauf: Abnahme 0.3.4 gegen 0.3.3 (entpacktes Archiv) | **genau 54 rot, 228 grün** (Soll exakt) |
| Abnahme `acceptance/` gegen 0.3.4 | **282/282 grün** (234 + 48 neue) |
| Headless `tests/` | **268 bestanden, 2 übersprungen** (Smoke- und Stress-Modul überspringen sich ohne Bildschirm selbst) |
| GUI-Smoke `tests/test_gui_smoke.py` | **34/34 grün** |
| GUI-Stress `tests/test_baum_stress.py` | **3/3 grün**, keine Gtk-Meldungen |
| Gegenprobe 0.3.3 (Stress) | **Segfault** (wie erwartet, Beleg oben) |
| Caches im Archiv | 0 (Beleg im Liefervermerk) |

Abnahme-Bedingungen: `PATH=/tmp/pywrap:$PATH PYTHONPATH=. python3 -m
pytest acceptance/ -q` aus dem Paketordner; GUI unter Xvfb mit
Sitzungsbus wie in den Skriptköpfen. `sha256sum -c
acceptance/SHA256SUMS` aus dem Ordner `acceptance/` heraus: alle OK.

```
Abnahme acceptance/ (0.3.4):      282 passed
Headless tests/:                  268 passed, 2 skipped
GUI tests/test_gui_smoke.py:      34 passed
GUI tests/test_baum_stress.py:    3 passed (kein Gtk-CRITICAL/WARNING)
Gegenprobe 0.3.3:                 Segmentation fault (Exit 139)
```

## 6. Prüfsummen der Nachweise (sha256)

```
6dbfe42da243e736f02cd99ba8a10f6db68f4840846126b98284456c4f3b43d7  gegenprobe-0.3.3.txt
```

Der Beleg steckt in `docs/abnahme-0.3.4/`: Segmentation fault unter
0.3.3, Hauptfaden in `pages.py _einfuegen_kinder` ← `_on_umschalten`,
Ladefaden parallel in `wiederherstellung_inhalt` – dasselbe Bild wie
Stefans `absturz.log` zum ursprünglichen Befund.
