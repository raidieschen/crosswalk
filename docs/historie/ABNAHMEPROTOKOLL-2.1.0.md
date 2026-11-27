# Abnahmeprotokoll Crosswalk 2.1.0

**Datum:** 18.11.2026
**Auftrag:** Crosswalk-Arbeitsauftrag 2.1.0 – Auswahlmodell („Was wird
gesichert?“), Abschnitt 10
**Ergebnis:** **12/12 Prüfpunkte bestanden** · 83 automatische Tests grün
(75 Engine/Auswahl + 8 Oberfläche)

Die Prüfung lief mit der echten Engine (keine Stelvertreter) gegen eine
frisch aufgebaute Beispiel-Umgebung: persönlicher Ordner mit den Ordnern
`Dokumente`, `Bilder`, `snap` (abgewählt), `.cache` (Müll-Dateien),
einem Thunderbird-Profil (`logins.json`, `key4.db`, `prefs.js`),
einem Brave-Profil (`Bookmarks`, `Preferences`, `Local State`) und
`.config/dconf/user`. Das Skript liegt zur Wiederholung bei:
`docs/abnahme_2.1.0.py`.

## 1. Dateianzahlen vorher / nachher (Erstabgleich)

| | Dateien im Sicherungsordner |
|---|---|
| **Vorher** | 0 |
| **Nachher** | 10 (exakt die erwartete Auswahl) |

Gesichert wurden: `Dokumente/bericht.txt`, `Bilder/foto.jpg`,
`.thunderbird/profiles.ini` + 3 Profildateien, 3 Brave-Dateien,
`.config/dconf/user`.
**Nicht** gesichert (Absicht, geprüft): `.cache/muell.bin`, `snap/kram.txt`.

## 2. Beobachtungspunkte (inotify) vorher / nachher

| | Beobachtung |
|---|---|
| **Vorher** (Verhalten 2.0.0) | gesamter persönlicher Ordner rekursiv = **25 Kernel-Watches**, inkl. aller versteckten Programm-Ordner |
| **Nachher** (2.1.0) | **6 Beobachtungspunkte**: Wurzel flach (nur Erkennung neuer Ordner) + `Dokumente`, `Bilder`, `.thunderbird`, `.config/BraveSoftware/Brave-Browser`, `.config/dconf` (je rekursiv) |

- Die Wurzel ist **nicht** rekursiv → `.cache` hat keinen Watch.
- Die Anzahl steht im Protokoll („Echtzeit-Überwachung: N
  Beobachtungspunkte …“).
- Zusatzprüfung: Neue Datei in `.cache` erzeugt → **kein** Ereignis,
  **kein** Warteschlangen-Eintrag, **nichts** übertragen (Abschnitt 3).

## 3. Wiederherstellung Thunderbird + Brave

**Thunderbird (Gruppen-Konsistenz, Abschnitt 4.3):** Nur `key4.db`
geändert → `key4.db` **und** `logins.json` wurden mit identischem Stand
`20261118-190151` versioniert. Danach beide Dateien am Notebook
„kaputt“ gemacht und über die Baustein-Wiederherstellung auf diesen
Stand zurückgeholt: **2 Dateien restauriert, Inhalte stimmen** mit dem
gesicherten Stand überein. (Die Prüfung, ob das Programm läuft, samt
Knopf „Erneut prüfen“ ist in der Oberfläche eingebaut und durch die
Oberflächen-Tests abgedeckt.)

**Brave:** `Bookmarks` geändert, dann „kaputt“ gemacht, auf den Stand
`20261118-190153` zurückgeholt: **Inhalt stimmt** mit dem gesicherten
Stand überein.

## 4. Hinweis bei neuem Ordner über 5 GB (Abschnitt 5)

- Neuer Ordner `Urlaubsfilme` mit einer **realen 6-GB-Datei**
  (Sparse-Datei) angelegt, Schwellenwert unverändert bei 5 GB.
- **Genau ein Hinweis** erschien: „Urlaubsfilme, 6,0 GB“.
- Die Datei wurde **trotzdem vollständig gesichert** (6 GB im
  Sicherungsordner, Größe stimmt) – der Hinweis ist reine Information,
  „In Ordnung“ ist die Voreinstellung.
- Nach „In Ordnung“ kam **kein weiterer Hinweis**.

## 5. Automatische Tests

```
python3 -m pytest tests/ -q                     → 75 bestanden
xvfb-run … pytest tests/test_gui_smoke.py -q    →  8 bestanden
```

Darunter die Auftrags-Tests: Auswahl-Regeln 1–4 samt Markierungsdateien
(`test_selection.py`, 23 Tests), Engine-Integration inkl. `.cache`-
Stille, Gruppen-Stempel (Queue- **und** Ereignis-Pfad), neuer Ordner
mit Schwellenwert, Migration ohne Fehl-Löschungen inkl. Aufräumen
(`test_engine_selection.py`, 13 Tests).
