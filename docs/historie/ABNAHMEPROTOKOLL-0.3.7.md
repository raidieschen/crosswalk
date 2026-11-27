# Abnahmeprotokoll 0.3.7 – Anwendungskennung `de.f43.Crosswalk`

Version: **0.3.7** · Vorgänger: 0.3.6 · Auftrag: D6 (Kennung zur
eigenen Domain, Umzug der bestehenden Installation) · Schema:
0.MINOR.PATCH (Beta)

Abnahmepaket `acceptance-0.3.7.zip`, Archiv-SHA-256 verifiziert:
`73ff310af4bb830112d14400d98f6331f22ad9032896d79b863ec704482015ab`

## 1. Auftrag in einem Satz

GTK-Anwendung und Leiste bekommen die Kennung `de.f43.Crosswalk`
(statt einer Kennung unter fremder Domain); Symbole, Menüeintrag und
Autostart-Datei heißen wie die Kennung (E1/E2), `install.sh` zieht
eine bestehende Installation um (laufende Instanz vorher beenden,
Altbestand entfernen) – Einstellungen, Datenbank, Befehl und
Übersetzungsdomäne bleiben unverändert.

## 2. Basislauf gegen 0.3.6 (vor der Umsetzung)

Gegen das frisch entpackte Archiv `Crosswalk-Quellcode-0.3.6.zip`
(SHA-256 `5c916e81…20bb`) mit der Abnahme 0.3.7
(`docs/abnahme-0.3.7/basislauf.txt`):

- **27 failed, 286 passed in 443.44s** – exakt das Soll und exakt
  die Messung des Prüfers.
- Verteilung der 27 roten Tests:
  - `test_abnahme_basis.py`: 6 (erwarten „0.3.7")
  - `test_abnahme_kennung.py`: 11
  - `test_abnahme_taskleiste.py`: 6
  - `test_abnahme_installation.py`: 4
- Gegen 0.3.6 grün blieben die Bestandstests (Pfade unverändert,
  `disable()`/`is_enabled()` mit altem Namen, Deinstallation) –
  wie im Auftrag angenommen.

## 3. Umsetzung

### 3.1 Kennung im Code

- `gui/app.py`: `APP_ID = "de.f43.Crosswalk"`,
  `STATUS_IFACE = "de.f43.Crosswalk.Status"`. Der Objektpfad wird
  nicht hart gesetzt – `publish_status()` sendet weiterhin über
  `self.get_dbus_object_path()`, den GApplication aus der Kennung
  ableitet (`/de/f43/Crosswalk`).
- `gui/tray.py`: `APP_ID`, `STATUS_IFACE`, `OBJECT_PATH =
  "/de/f43/Crosswalk"` (statisch, muss zur Ableitung passen); die
  beiden Vorkommen der alten Kennung im Modulkommentar mit
  umgestellt – danach kommt `org.crosswalk` im ganzen Paket nicht
  mehr vor (Nachweis 5.3).
- `gui/window.py`: Fenster (`set_icon_name`) und Über-Fenster
  (`new_from_icon_name`) nutzen `de.f43.Crosswalk` als Symbolname.
- `crosswalk/__init__.py` `APP_ID = "crosswalk"` (Pfad-Bildung),
  gettext-Domäne `crosswalk`, Befehl `crosswalk`: unverändert,
  wie gefordert.

### 3.2 Symbole im Paket (E1)

Alle acht Größen (16–512) heißen `icons/hicolor/<g>x<g>/apps/
de.f43.Crosswalk.png`; keine `crosswalk.png` mehr im Paket.
Die Leistensymbole `gui/assets/crosswalk-*.png` bleiben (sie werden
als Datei geladen, nicht über den Themen-Namen).

### 3.3 Autostart (E2), `autostart.py`

- Neue Datei `~/.config/autostart/de.f43.Crosswalk.desktop` mit
  `Icon=de.f43.Crosswalk`; Altbestand `crosswalk.desktop` ist als
  Konstante bekannt.
- `enable()` schreibt die neue Datei und entfernt die alte (sonst
  Doppelstart nach dem Update).
- `disable()` entfernt beide.
- `is_enabled()` ist wahr, wenn eine von beiden da ist – der
  Schalter zeigt zwischen Update und erstem Schalten den
  wirklichen Zustand.

### 3.4 Umzug in `install.sh`

- **Beenden vor dem Anfassen:** Direkt nach dem Kopf (vor der
  Altbestand-Migration und vor dem Ersetzen des Programmordners)
  laufen `pkill -f "crosswalk.gui.tray"` und
  `pkill -f "python3 -m crosswalk"`, jeweils mit `|| true`
  („kein Prozess" ist kein Fehler). Die Muster treffen den
  Starter-Aufruf der Hauptanwendung und den Leisten-Prozess, nicht
  aber das Skript selbst (Nachweis 5.1 und der Abnahmetest mit
  pkill-Platzhalter).
- **Altbestand entfernt:** beide alten Menüeinträge
  (`crosswalk.desktop`, `org.crosswalk.Crosswalk.desktop`), der
  alte Autostart-Eintrag, `crosswalk.png` je hicolor-Größe (vor der
  jeweiligen Neuinstallation) und die lose Kopie unter
  `~/.local/share/icons/` (bestehende Regel 1e).
- **Neu geschrieben:** Menüeintrag `de.f43.Crosswalk.desktop` mit
  `StartupWMClass=de.f43.Crosswalk` und `Icon=de.f43.Crosswalk`;
  Autostart `de.f43.Crosswalk.desktop` mit `Icon=de.f43.Crosswalk`;
  Symbole je Größe als `de.f43.Crosswalk.png` (über
  `xdg-icon-resource --mode user --novendor`, Ausweichweg Kopie –
  beide Wege in beiden Werkzeug-Varianten der Abnahme grün).
- **Kein Selbststart am Ende (Entscheidung):** Das Skript startet
  Crosswalk nicht selbst, sondern sagt am Ende, wie zu starten ist
  (Menü oder `crosswalk --show`; Autostart greift ab der nächsten
  Anmeldung). Begründung: Ein aus dem Terminal gestarteter
  Hintergrundprozess hängt an der Sitzung des Terminals (Abmelden
  oder Schließen des Fensters risikiert einen unsauberen Tod mitten
  im ersten Lauf), und ein skriptseitiger Start liefe außerhalb der
  Sitzung, die der Nutzer gleich sieht. Der bewusste, sichtbare
  Start ist nach einem Kennungs-Umzug – der ohnehin genau einmal
  je Installation ansteht – die sicherere Strecke; der Hinweis
  steht in der Abschlussmeldung.

### 3.5 `uninstall.sh`

Entfernt neue **und** alte Namen bei Menü (3 Dateien), Autostart
(2 Dateien) und Symbolen (beide Namen je Größe, beide losen
Kopien). Fremde Einträge und `index.theme` bleiben unangetastet
(Regeln aus 0.2.7 gelten weiter).

## 4. Nachweise (Pflichtprogramm des Auftrags)

### 5.1 Echter Umzug im Wegwerf-Home

`docs/abnahme-0.3.7/umzug-wegwerf-home.txt` (Instrument:
`umzug_nachweis.sh`, Altbestand wie die Abnahme-Fixture:
0.3.6-Menüeintrag, uralter `crosswalk.desktop` in Menü und
Autostart, `crosswalk.png` in drei Größen plus lose Kopie,
Programmordner mit 0.3.6-Markierung, `config.json`, `state.db`;
pkill-Platzhalter antwortet „kein Prozess" mit Rückgabewert 1).

Ergebnis (Ausschnitt der Auflistung):

- vorher `applications/`: `crosswalk.desktop`, `fremd.desktop`,
  `org.crosswalk.Crosswalk.desktop` – nachher:
  `de.f43.Crosswalk.desktop`, `fremd.desktop`
- vorher `autostart/`: `crosswalk.desktop`, `fremd.desktop` –
  nachher: `de.f43.Crosswalk.desktop`, `fremd.desktop`
- vorher Symbole: `crosswalk.png` (3 Größen + lose) – nachher:
  `de.f43.Crosswalk.png` in allen 8 Größen, keine alte Datei
- `config.json` und `state.db`: Byte für Byte unverändert
- pkill lief zweimal (Leiste, Hauptanwendung) **vor** dem Ersetzen
  des Programmordners; Rückgabewert 1 brach das Skript nicht ab
  (Ende: Rückgabewert 0); kein verbotener Werkzeugaufruf
  (`gtk-update-icon-cache` ohne index.theme, `xdg-icon-resource`
  ohne `--mode user`) im Protokoll.

### 5.2 GUI-Lauf (xvfb): Kennung, Aktionen, Statussignal

`docs/abnahme-0.3.7/dbus-nachweis.txt` (Instrument:
`dbus_nachweis.py`, echter GTK4-Prozess unter xvfb mit eigenem
Session-Bus):

1. `Gtk.Application.get_application_id()` → `de.f43.Crosswalk`
2. `get_dbus_object_path()` → `/de/f43/Crosswalk` (Ableitung aus
   der Kennung, deckt sich mit `OBJECT_PATH` aus `tray.py`)
3. `Gio.DBusActionGroup.get` mit Kennung und Objektpfad aus
   `tray.py` findet die Aktionen (`show`, `show-tab`, `sync-now`,
   …); `activate_action("show")` öffnet das Fenster
   (`get_visible() == True`)
4. Das Statussignal `Changed` auf `de.f43.Crosswalk.Status` am
   Objektpfad kommt an (Nutzlast mit Status „Gestoppt" im
   Protokoll sichtbar)

### 5.3 Alte Kennung im Programm und in den Skripten

`docs/abnahme-0.3.7/grep-altkennung.txt` –
`grep -rn "org.crosswalk" crosswalk/ install.sh uninstall.sh`:

```
install.sh:288:#    org.crosswalk.Crosswalk.desktop 0.2.12–0.3.6) werden entfernt,
install.sh:292:rm -f "$HOME/.local/share/applications/org.crosswalk.Crosswalk.desktop"
uninstall.sh:17:rm -f "$HOME/.local/share/applications/org.crosswalk.Crosswalk.desktop"
```

Im Programm kein Vorkommen mehr; in den Skripten nur eine
`rm -f`-Zeile je Skript plus ein Kommentar – wie gefordert.

### 5.4 GUI-Rauchtest und Stresstest

Ergebnisse stehen in Abschnitt 6 (wie bisher getrennt gelaufen).

## 5. Beobachtungen (kein Teil des Auftrags, keine Aktion)

- `install.sh` enthält weiterhin die SynoSync-Migration aus der
  Vor-Beta-Zeit (Schritt 0); sie ist tot, sobald keine
  SynoSync-Installation mehr existiert, und stört den Umzug nicht.
- Die Leisten-Prozess-Kommentare in `tray.py` nannten die alte
  Kennung in der Modul-Dokumentation; mit dieser Lieferung
  mitgezogen (gehört zum Thema „kommt im Programm nicht mehr vor").

## 6. Einwände

Keine. Die Abnahmetests wurden nicht verändert
(`sha256sum -c acceptance/SHA256SUMS` aus dem Ordner heraus: alle
Zeilen OK).

## 7. Testergebnisse

| Lauf | Ergebnis | Dauer |
|---|---|---|
| Basislauf 0.3.6 + Abnahme 0.3.7 | 27 failed (Soll: 6+11+6+4), 286 passed | 443.4s |
| Zieltests kennung+taskleiste+installation | 40/40 grün (beide Werkzeug-Varianten) | 6.1s |
| Umzug Wegwerf-Home (Nachweis 5.1) | nur neue Einträge, Einstellungen/Datenbank unangetastet | – |
| D-Bus-Nachweis (Nachweis 5.2) | 4/4 bestanden | ~10s |
| Vollabnahme 0.3.7 im Quellbaum | **313/313 grün** | 452.6s |
| Projekttests ohne Bildschirm | **268 grün, 2 übersprungen** (die beiden Bildschirm-Suiten überspringen sich selbst) | 224.3s |
| Bildschirm-Rauchtest | **34/34 grün** | 39.1s |
| Bildschirm-Belastungstest | **3/3 grün** | 99.3s |
| Vollabnahme aus dem entpackten Archiv | wird nach dem Packen geprüft; Ergebnis in der Übergabenachricht | – |

Die Ablage der Protokoll-Dateien: `docs/abnahme-0.3.7/`
(`basislauf.txt`, `umzug-wegwerf-home.txt`, `umzug_nachweis.sh`,
`dbus-nachweis.txt`, `dbus_nachweis.py`, `grep-altkennung.txt`,
`vollabnahme-baum.txt`, `projekttests.txt`, `bildschirm.txt`).

## 8. Prüfsummen und Archiv

- Abnahmepaket: Archiv-SHA-256 verifiziert (Kopf dieses Protokolls);
  `sha256sum -c acceptance/SHA256SUMS` aus dem Ordner heraus: alle
  Dateien OK.
- Das Auslieferungs-Archiv `Crosswalk-Quellcode-0.3.7.zip` wird ohne
  Oberordner und ohne Cache-Dateien gebaut; der Beleg
  (`unzip -l … | grep -cE 'pytest-cache|__pycache__|\.pyc'` = 0), die
  Archiv-Prüfsumme und das Ergebnis der Vollabnahme aus der
  entpackten Fassung stehen in der Übergabenachricht.
