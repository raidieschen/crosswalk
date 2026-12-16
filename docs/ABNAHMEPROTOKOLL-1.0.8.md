# Abnahmeprotokoll 1.0.8 – Ein Paket, Autostart ab der Einrichtung

Auftrag: `Crosswalk-Auftrag-1.0.8.md` + `acceptance-1.0.8.zip`
(Archiv-SHA-256
`7c3254701c78b5fa07c6ce82309bd8767f5f71d892bf4acfd354c160f80a524f`,
vor Beginn verifiziert; `acceptance/` vollständig ersetzt,
`SHA256SUMS` 34/34 OK; neu: `test_abnahme_autostart.py`, geändert:
`test_abnahme_paketquelle.py`, `test_abnahme_paketquelle_nachtrag.py`,
`test_abnahme_paket.py`, `test_abnahme_basis.py`, Rest unverändert
übernommen, keine Abnahmedatei verändert).
Paket: **`crosswalk_1.0.8-1_all.deb`** (`__version__` = `1.0.8`,
`REVISION` = `1`) – nur noch dieses eine.

## 1. Umsetzung

| Soll | Änderung | Dateien |
|---|---|---|
| Ein Paket (§2.1) | `crosswalk.sources` → `packaging/deb/paket/etc/apt/sources.list.d/`, Schlüssel → `…/etc/apt/keyrings/crosswalk.asc`, `FINGERPRINT` → `packaging/apt/` – alle drei byte-gleich (SHA-256 vor/nach identisch); `packaging/apt-source/` ganz entfernt | `packaging/` |
| conffiles (§2.2) | `DEBIAN/conffiles` mit genau den beiden `/etc`-Dateien (remove behält, purge entfernt); `md5sums` weiter nur über `usr/` | `packaging/deb/build.sh` |
| Recommends (§2.3) | `Recommends: pkexec` (ohne Quellpaket) | `packaging/deb/build.sh` |
| lintian-Ausnahme (§2.4) | `usr/share/lintian/overrides/crosswalk`: genau eine Begründungszeile + genau eine Regel (`package-installs-apt-sources` mit dem Quell-Eintrag), 0644 | `packaging/deb/paket/` |
| paketquelle.py (§2.5) | `ERLAUBTE_PAKETE = ("crosswalk",)`; Texte auf ein Paket angepasst; Katalog, Symbole und Signatur unverändert | `packaging/apt/paketquelle.py` |
| postinst (§2.6) | unverändert, ruft kein `apt update` | – |
| Autostart (§3) | `MERKER = "autostart_eingerichtet"` (Zustandsdatenbank); `enable()`/`disable()` liefern `bool` (`OSError` → Protokollwarnung + `False`, keine Ausnahme; fehlender Eintrag ist kein Fehler); `einmal_einrichten(engine)` nur aus dem Paket, nur mit Quelle und Ziel, nur ohne Merker – bei Erfolg Merker `"1"` + Protokollzeile, bei Misserfolg kein Merker (nächster Start versucht erneut) | `crosswalk/autostart.py` |
| Aufrufe (§3) | `Einrichtung.abschliessen()`: nach `setup_ts`, vor `set_paused(False)`; `gui/app.py do_startup`: im vorhandenen Zweig `if laeuft_aus_paket():` (holt es für bestehende Einrichtungen nach) | `crosswalk/einrichtung.py`, `crosswalk/gui/app.py` |
| Schalter (§1.3) | `pages.py` unverändert – mit den Rückgabewerten stimmt die Meldung | – |
| Übersetzungen (§3) | 3 neue Protokolltexte in en/fr/es, `.mo` neu gebaut (je 514 Einträge) | `crosswalk/locale/` |
| Version (§4.1) | `__version__` 1.0.8, `.TH` beider Handbuchseiten, `packaging/deb/changelog` (1.0.8-1 oben), CHANGELOG `## 1.0.8` (nennt 1.0.8-1), AppStream-`release` 1.0.8 als erster Eintrag (2026-12-16) | diverse |
| README (§4.2/§4.3) | Installation als Paket: zwei Schritte (Doppelklick mit `sha256sum`-Prüfung, dann Assistent bis „Fertig"); danach Start bei jeder Anmeldung, abschaltbar; „Warum zwei Pakete?" und „Abmelden und wieder anmelden" entfallen dort; Umstiegs-Absatz bleibt. Deinstallation: `sudo apt purge crosswalk` entfernt Paketquelle und Schlüssel; Autostart-Satz korrigiert (Eintrag bleibt, dank `TryExec` wirkungslos) | `README.md` |
| Handbuchseiten (§4.4) | Quell-Eintrag kommt von diesem Paket; `sudo apt purge crosswalk`; Autostart-Eintrag entsteht beim Abschluss der Einrichtung | `packaging/deb/man/` |
| PAKETQUELLE.md (§4.5) | ein Paket, neue Ablageorte, `--schluessel "$(cat packaging/apt/FINGERPRINT)"`; Begründung berichtigt: apt lehnt nur bei Widerspruch zwischen Datei und Index ab – die Regel „nie neu bauen" bleibt (Prüfsumme auf der Webseite, eine Version = eine Datei) | `docs/PAKETQUELLE.md` |
| Historie (§4.7) | Protokoll und Nachweise 1.0.7 nach `docs/historie/`; neu `docs/ABNAHMEPROTOKOLL-1.0.8.md` + `docs/abnahme-1.0.8/` | `docs/` |

Keine Änderung an Sicherungslogik, Wiederherstellung,
Assistentenseiten, `install.sh`/`uninstall.sh` (Auftragskopf).
Beobachtungen: keine aus diesem Auftrag.

## 2. Abnahmetests

`acceptance/` vollständig durch das Paket des Prüfers ersetzt
(`sha256sum -c acceptance/SHA256SUMS`: 34/34 OK). Dateien nie
verändert; Einwände keine (§6).

## 3. Testergebnisse (alles neu erzeugt)

| Lauf | Ergebnis |
|---|---|
| Basislauf (1.0.7 mit Nachtrag 2 + 1.0.8-Abnahme, kombiniert `pytest acceptance/ tests/`) | **30 failed, 692 passed, 8 skipped** – exakt die Auftrags-Erwartung (autostart 11, paketquelle 8, basis 6, nachtrag 3, paket 1, freigabe 1) – `basislauf.txt` |
| Abnahmepaket (`pytest acceptance/`) | **454 grün, 6 übersprungen** (460 Läufe) – `volllauf.txt` |
| Projekttests (`pytest tests/`) | **268 grün, 2 übersprungen** – `projekttests.txt` |
| GUI-Rauchtest (xvfb) | **36 grün** – `gui-smoke.txt` |
| Schalter-Nachweis (xvfb, echte Einstellungsseite, temporäres HOME) | ein/aus **ohne Fehlermeldung**, Eintrag folgt dem Schalter – `gui-autostart.txt` |
| Extrahiertes Archiv (Zip erneut gelaufen) | **454 grün, 6 übersprungen** – `archiv-lauf.txt` |

## 4. Paket und Probe

- `crosswalk_1.0.8-1_all.deb`, SHA-256
  `6fd0211f0113fcb56ffe2116c1fd1681acb6f11e892a7107905f2b6eca6a15d4`
  – gebaut aus diesem Baum, wird nach der Abnahme nicht neu gebaut.
  `dpkg-deb -I`/`conffiles`: `paket-info.txt`; `dpkg-deb -c`:
  `paket-inhalt.txt`.
- `apt-probe.tar.gz` (unsigniert, nur zur Ansicht; enthält genau dieses
  Paket), SHA-256
  `a5f2573d8b07e840532746bd2a93ded5f348b5b985cede42410d16de195c24fc`
  – `apt-probe.txt`.

## 5. Umgebungsdifferenzen

Hier fehlen lintian, groff und appstreamcli; die 6 Übersprungenen im
Abnahmepaket sind genau diese Werkzeug-Lücken (lintian ×2, groff ×2,
appstreamcli ×2), der Prüfer führt sie aus. Die 2 Übersprungenen der
Projekttests sind die GUI-Module (headless) – sie laufen separat unter
xvfb (s. o.). Der GUI-Schalter-Nachweis lief ohne Tray-Erweiterung
(AyatanaAppIndicator fehlt in der xvfb-Umgebung – bekannte, harmlose
Meldung). Wie seit 1.0.6 liegt meine Gesamtzahl um 1 über der des
Prüfers (Referenzlösung: 728 grün + 1 übersprungen, lintian ohne
`E:`/`W:`).

## 6. Einwände

Keine. Die Abnahmetests sind unverändert übernommen.
