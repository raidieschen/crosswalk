# Abnahmeprotokoll 0.2.12 – Symbol und Name in der Taskleiste (Befund C9)

Stand: 25.11.2026 · Entwickler: Kimi · Basis: 0.2.11 (geliefert, Praxistest bestanden)

## 1. Befund (aus dem Arbeitsauftrag)

Praxistest 0.2.11: Wird das Fenster über das Leistensymbol geöffnet,
zeigt die Taskleiste ein Allerwelts-Symbol und als Namen die rohe
Kennung „org.crosswalk.Crosswalk". Ursache: Die Anwendung meldet sich
als `org.crosswalk.Crosswalk` (unter Wayland die app_id des Fensters),
der Menüeintrag hieß aber `crosswalk.desktop` und hatte kein
`StartupWMClass`. Die Shell ordnet ein Fenster über den Dateinamen
`<app_id>.desktop` zu; beim Öffnen über das Leistensymbol (D-Bus-Aktion,
keine Startbenachrichtigung) fand sie keinen passenden Eintrag.

Soll: Menüeintrag `~/.local/share/applications/org.crosswalk.Crosswalk.desktop`
mit bisherigem Inhalt plus `StartupWMClass=org.crosswalk.Crosswalk` und
`StartupNotify=true`; `install.sh` entfernt den alten Eintrag;
`uninstall.sh` entfernt beide Namen; Kennung im Code unverändert.
Umfang bewusst eng: genau dieses Thema.

## 2. Basislauf gegen 0.2.11 (Pflicht vor Umsetzung)

Abnahmepaket `acceptance-0.2.12.zip`, Archiv-sha256
`a7a55ec39905bb9f006af2291b3b570acefd0da99401c16e0fa5db4a83ca40dc`
(stimmt mit dem Auftrag überein). Das Paket enthält diesmal keinen
Oberordner – die Dateien wurden nach dem Entpacken unverändert in
`acceptance/` abgelegt (Byte-identisch, nichts angefasst);
`sha256sum -c acceptance/SHA256SUMS` aus dem Ordner heraus: alle 12
Dateien OK. Paketinhalt gegen das ausgelieferte 0.2.11-Zip geprüft:
`test_abnahme_basis.py` unterscheidet sich nur in
`VERSION = "0.2.12"` / `VORGAENGER = "0.2.11"`,
`test_abnahme_taskleiste.py` ist neu (6 Tests),
`test_abnahme_installation.py` liest den Menüeintrag unter dem neuen
Namen und enthält den neuen echten Lauf
(`test_c9_installation_echter_lauf_menueintrag_umbenannt`), die übrigen
neun Dateien sind identisch.

Ergebnis: **exakt 15 rote Tests, wie im Auftrag erwartet** –
6 in `test_abnahme_basis.py` (Versionsnummer), 4 in
`test_abnahme_installation.py` (2 × bestehender Test mit neuem Namen,
2 × neuer C9-Test, je Variante mit und ohne xdg-utils), 5 in
`test_abnahme_taskleiste.py`. Der sechste Taskleisten-Test (gleiche
Kennung in `gui/app.py` und `gui/tray.py`) war von Anfang an grün.
Keine Abweichung zu melden.

## 3. Umsetzung

Geändert wurden ausschließlich `install.sh` und `uninstall.sh`
(kein Code, kein Refactoring):

- `install.sh`, Schritt 6: Der Menüeintrag wird als
  `~/.local/share/applications/org.crosswalk.Crosswalk.desktop`
  geschrieben – Dateiname = Anwendungskennung, wie die Shell sie
  sucht. Inhalt wie bisher (`Type=Application`, `Name=Crosswalk`,
  `Icon=crosswalk`, `Exec=… --show`, Kommentar/Kategorien/Schlagworte),
  dazu `StartupNotify=true` und `StartupWMClass=org.crosswalk.Crosswalk`
  (Zuordnung auch unter X11). Unmittelbar davor entfernt
  `rm -f "$HOME/.local/share/applications/crosswalk.desktop"` den
  Eintrag früherer Versionen, damit nach dem Update nicht zwei
  Einträge im Menü stehen; `update-desktop-database` läuft wie bisher
  danach.
- `uninstall.sh`: entfernt jetzt beide Namen –
  `org.crosswalk.Crosswalk.desktop` (aktuell) und `crosswalk.desktop`
  (Altbestand).

Unverändert: die Kennung `org.crosswalk.Crosswalk` in
`crosswalk/gui/app.py` und `crosswalk/gui/tray.py`, der
Autostart-Eintrag `~/.config/autostart/crosswalk.desktop` (für die
Fensterzuordnung nicht maßgeblich), die Symbole und das Icon-Thema.

## 4. Nachweise des Entwicklers (Abschnitt 4 des Auftrags)

### 4.1 Inhalt des neuen Menüeintrags nach einer Testinstallation

Echter Lauf von `install.sh` in einem leeren Test-Home
(Systemwerkzeuge durch Platzhalter ersetzt, gleiches Verfahren wie die
Prüfer-Fixture; Rückgabewert 0). Danach liegt im Ordner
`~/.local/share/applications/` genau eine neue Datei; der alte Name
existiert nicht. Inhalt:

```
[Desktop Entry]
Type=Application
Name=Crosswalk
Comment=Synchronisiert Dateien auf die Synology
Exec=<Test-Home>/.local/bin/crosswalk --show
Icon=crosswalk
Terminal=false
Categories=Utility;FileTools;
Keywords=synology;sync;backup;
StartupNotify=true
StartupWMClass=org.crosswalk.Crosswalk
```

(`Exec` zeigt auf das Installationsverzeichnis des jeweiligen Systems;
hier das Test-Home.) Ein zusätzlich vorab angelegter alter
`crosswalk.desktop` war nach dem Lauf entfernt – ebenso wie im echten
Prüfer-Lauf `test_c9_installation_echter_lauf_menueintrag_umbenannt`
(beide Varianten grün), der anschließend auch die saubere
Deinstallation belegt.

### 4.2 desktop-file-validate

In der Entwicklerumgebung **nicht verfügbar** (keine Root-Rechte für
die Nachinstallation von `desktop-file-utils`). Stattdessen statische
Gegenprüfung: Der Eintrag wird vom Abnahmepaket selbst eingelesen
(configparser, `test_abnahme_taskleiste.py`, 6/6 grün) und enthält
genau die geforderten Felder; Syntax entspricht der bisherigen,
bewährten Datei (gleiche Struktur, zwei neue Schlüssel).

### 4.3 Bildschirmfoto Taskleiste

Die Entwicklerumgebung hat **keine Taskleiste** (headless, virtueller
Bildschirm ohne Fensterverwaltung und ohne Shell) – ein Foto der
Zuordnung in der Taskleiste ist hier nicht möglich. Der Nachweis
erfolgt daher statisch (Abschnitt 3) und über den echten
Installationslauf (4.1); die sichtbare Bestätigung liefert der
Praxistest (Abschnitt 5 des Auftrags). Der Bildordner der 0.2.11 liegt
unter `docs/historie/abnahme-0.2.11/`.

## 5. Gesamtläufe

- Headless-Suite (`tests/`, ohne GUI): **268/268 grün**.
- GUI-Suite (`tests/test_gui_smoke.py`): **31/31 grün**.
- Abnahmepaket: **101/101 grün** (Referenz des Prüfers: 101/101) –
  darunter `test_abnahme_taskleiste.py` 6/6 und
  `test_abnahme_installation.py` 14/14.

## 6. Einwände gegen die Abnahmetests

Keine. Das Paket wurde unverändert übernommen.

## 7. Offener Praxisnachweis (Anwender, Praxisnotebook)

1. 0.2.12 als Update installieren.
2. Im Anwendungsmenü steht Crosswalk genau einmal.
3. Fenster schließen, über das Leistensymbol öffnen: Taskleiste zeigt
   das Crosswalk-Symbol und „Crosswalk", nicht die Kennung.
4. Kontrolle: `ls ~/.local/share/applications/ | grep -i crosswalk`
   → nur `org.crosswalk.Crosswalk.desktop`.
5. Hängt das alte Symbol: einmal ab- und wieder anmelden.
