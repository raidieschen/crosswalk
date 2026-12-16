# Abnahmeprotokoll 1.0.7 – Eigene Paketquelle, Selbst-Neustart

Version: **1.0.7** (Paketversion **1.0.7-1**), neu daneben
**crosswalk-apt-source 1.0-1** · Vorgänger: 1.0.6 (abgenommen:
Volllauf 676 grün / 1 übersprungen, lintian ohne E/W, groff ohne
Warnung) · Auftrag: `Crosswalk-Auftrag-1.0.7.md` +
`acceptance-1.0.7.zip` (Archiv-SHA256
`4b4be1d3df1ea1af655bde41e266beb1668bab2b52ce269cf90dae669532a5ae`,
vor Beginn verifiziert; `acceptance/` vollständig ersetzt,
`SHA256SUMS` 31/31 OK) · Voraussetzung erfüllt: Stefans öffentlicher
Schlüssel (`packaging/apt-source/crosswalk-archive-keyring.asc`,
ed25519, Fingerabdruck `DE11A553…0334` in `FINGERPRINT`) liegt bei;
der geheime Schlüssel war und ist Kimi nie zugänglich.

## 1. Umsetzung

| Soll | Änderung | Dateien |
|---|---|---|
| Paket `crosswalk-apt-source` (1) | Eigenes Paket (Debian-Regel: nur „*-apt-source" darf Paketquellen eintragen): `crosswalk.sources` (deb822: URIs `https://crosswalk.f43.de/apt`, Suite stable, main, amd64+arm64, Signed-By auf den mitgelieferten Schlüssel), öffentlicher Schlüssel byte-gleich unter `/etc/apt/keyrings/crosswalk.asc`, copyright (DEP-5) und `changelog.Debian.gz` (gzip -9n); `DEBIAN/conffiles` nennt genau die beiden /etc-Dateien – `apt remove` behält sie, `apt purge crosswalk-apt-source` entfernt Quelle und Schlüssel. Keine Paketskripte. `build.sh [ZIEL]`: dpkg-deb --root-owner-group, kein Netz, Paketpfad als letzte stdout-Zeile | `packaging/apt-source/` |
| `paketquelle.py` (2) | Baut die Quelle unter `--ziel`: Pool `pool/main/c/crosswalk/`, `Packages`(+`.gz`) für binary-amd64 und binary-arm64 (Steuerfelder + Filename/Size/MD5sum/SHA256), DEP-11-Katalog aus dem jeweils **neuesten** crosswalk-Paket (Versionsvergleich per dpkg) – mit dem entscheidenden Feld `Package: crosswalk`, das Store-Eintrag und Paket verbindet („nothing adopted"-Befund) –, Symbol-Tarballs in vier Kanten/Dichten byte-gleich aus dem Paket, Release-Datei mit MD5Sum+SHA256 über alle Index-Dateien, bewusst **ohne Valid-Until**. Signatur nur mit `--schluessel` (gpg `--local-user`, SHA512, InRelease + Release.gpg; kein Kennwort im Skript – gpg fragt selbst). Fremde Pakete → Abbruch. Reine Standardbibliothek + dpkg-deb/dpkg/gpg, kein Netz; wiederholbar (gzip ohne Name/Zeitstempel, tar mtime 0 root/root) – zwei Läufe unterscheiden sich nur im Release-Datum | `packaging/apt/paketquelle.py` |
| Selbst-Neustart (3) | Neues Modul ohne GTK: `VERSION_DATEI=/usr/lib/crosswalk/VERSION`, `STARTER=/usr/bin/crosswalk`, `PRUEF_TAKT=60`; `installierte_version` (fehlend/leer/unlesbar → None), `neustart_noetig` (nur bei bekannter, abweichender Version), `neustart_befehl` (`--show`/`--hidden`), `neustart_ausfuehren` (`os.execv`). In `app.py`: nur wenn `laeuft_aus_paket()`, prüft `GLib.timeout_add_seconds(PRUEF_TAKT, …)`; offene Assistenten/Dialoge (`get_windows`, alles außer dem Hauptfenster) werden abgewartet; dann Protokollzeile „Crosswalk wurde auf Version %s aktualisiert – starte neu.", Befehl gemerkt, `quit()`; in `run_app` nach `engine.stop()` der `execv` | `crosswalk/aktualisierung.py`, `crosswalk/gui/app.py` |
| Paket crosswalk (4) | `build.sh` schreibt `usr/lib/crosswalk/VERSION` (Inhalt genau `__version__` + Zeilenumbruch); `Recommends: pkexec, crosswalk-apt-source`; das Programmpaket trägt selbst nichts unter `/etc/apt` ein | `packaging/deb/build.sh` |
| Doku (5) | `__version__ = "1.0.7"`, `REVISION` bleibt `1`; `.TH` beider Handbuchseiten „Crosswalk 1.0.7"; `packaging/deb/changelog` 1.0.7-1 oben; CHANGELOG `## 1.0.7 – Eigene Paketquelle, Selbst-Neustart` (nennt 1.0.7-1); AppStream-`release` 1.0.7 als erster Eintrag; README: Installation über `crosswalk-apt-source_1.0-1_all.deb` + Store, Store-Warnung mit `sha256sum` nur noch für diese eine Datei, kurzer Absatz „Warum zwei Pakete?", Deinstallation (Store / `apt remove crosswalk`; `sudo apt purge crosswalk-apt-source` für Quelle+Schlüssel), „Bekannte Grenzen" und „Version & Updates": Neustart innerhalb einer Minute statt „bis zur nächsten Anmeldung"; neu `docs/PAKETQUELLE.md` (Schlüssel einmalig, bauen, `--schluessel`, Hochladen, `Content-Encoding`-Falle → „Hash Sum mismatch", Gegenprobe); 1.0.6-Protokoll + Nachweise nach `docs/historie/` | diverse |
| Texte | Neue Protokollzeile im Katalog: en/fr/es nachgezogen (je 511 Einträge), `.mo` neu gebaut | `crosswalk/locale/**` |

Nicht Teil des Auftrags (unverändert, Auftrag §4): Sicherungslogik,
Assistent, Wiederherstellung, Einstellungen; `install.sh`/
`uninstall.sh` bleiben. Beobachtungen unten in §5.

## 2. Abnahmetests

- Neu: `test_abnahme_paketquelle.py` (17 Tests: Paketbau/-inhalt,
  Schlüssel nur öffentlich, Quell-Aufbau, Release, Packages,
  Katalog-Zuordnung, Symbole, Wiederholbarkeit, Fremdpaket-Abbruch,
  Skript ohne Kennwort, keine privaten Angaben, Ende-zu-Ende mit
  echtem gpg + `apt-get update`, Doku) und `test_abnahme_neustart.py`
  (10 Tests: Modul ohne GTK, Konstanten, Funktionen, statische
  app.py-Prüfungen, VERSION-Datei im Paket).
- Geändert: `test_abnahme_basis.py` (VERSION/VORGAENGER),
  `test_abnahme_paket.py` (VERSION-Datei im Programmordner erlaubt;
  README nennt `crosswalk-apt-source_…_all.deb`). Rest unverändert.
- `acceptance/` unverändert gelassen; `sha256sum -c acceptance/SHA256SUMS`
  aus dem Ordner: 31/31 OK.

## 3. Testergebnisse

| Lauf | Ergebnis |
|---|---|
| Basislauf (1.0.6 + dieses Abnahmepaket, kombiniert `pytest acceptance/ tests/`) | **20 failed, 667 passed, 5 skipped, 13 errors** – `docs/abnahme-1.0.7/basislauf.txt`; Rotzahl exakt das Soll **33 = 20 + 13** (paketquelle 16 davon 13 errors, neustart 10, basis 5, freigabe 1, paket 1); kein einziger weitere roter Test |
| Abnahmepaket (`pytest acceptance/`) | **432 grün, 3 übersprungen** (435 Läufe; groff ×2, lintian – Werkzeuge fehlen hier) – `docs/abnahme-1.0.7/volllauf.txt` |
| Projekttests (`pytest tests/`, ohne GTK) | **268 grün, 2 übersprungen** – `docs/abnahme-1.0.7/projekttests.txt` |
| GUI-Rauchtest (`tests/test_gui_smoke.py`, xvfb) | **36 grün** – `docs/abnahme-1.0.7/gui-smoke.txt` |
| Belastung (`tests/test_baum_stress.py`, xvfb) | **3 grün** – `docs/abnahme-1.0.7/stress.txt` |

Alle Suiten sequenziell gefahren (`test_watch_linux.py::
test_umbenennung_wird_gepaart` ist zeitkritisch). Abnahme unter
demselben bwrap-Overlay wie zuletzt.

Der Ende-zu-Ende-Test `test_signiert_und_apt_liest_alles` ist hier
**nicht übersprungen, sondern gelaufen**: gpg, gpgv, apt-get und
apt-cache sind in dieser Umgebung vorhanden. Er signiert die Quelle
mit einem Wegwerf-Schlüssel, prüft InRelease/Release.gpg per gpgv und
lässt ein echtes `apt-get update` (file://) dagegen laufen – Katalog
und Symbole werden geladen, beide Pakete zeigen die richtigen
Kandidaten (`1.0.7-1` und `1.0-1`). Ebenso grün: `test_wiederholbar`
(zwei Bauten byte-gleich bis auf das Release-Datum) und
`test_katalog_ordnet_dem_paket_zu` mit voller YAML-Prüfung (PyYAML
vorhanden).

## 4. Nachweise

- `crosswalk_1.0.7-1_all.deb`, SHA-256
  `535ee4756933650e7dbaaba9f408b10e5200a861811165248b337808d4230228`;
  `crosswalk-apt-source_1.0-1_all.deb`, SHA-256
  `a101100da3b87b40d10e611dd91c03ee3a4cffda0b275ac145d828e2be03a6db`
  – `dpkg-deb -I`/`-c`: `docs/abnahme-1.0.7/paket-info.txt`,
  `paket-inhalt.txt`
- Unsigniertes Probe-Repository `apt-probe.tar.gz` (nur zur Ansicht,
  nicht zum Hochladen), SHA-256
  `14115eb31a072a9fb2ec10ee64699c4b4b3e2d0fb918ea7758aae9dec120701b` –
  Inhalt und Release-Datei: `docs/abnahme-1.0.7/apt-probe.txt`
- Werkzeuge hier: `dpkg-deb`, `dpkg`, `gpg`, `gpgv`, `apt-get`,
  `apt-cache` vorhanden; **lintian und groff fehlen** in dieser
  Umgebung – die drei betreffenden Abnahmetests überspringen hier
  (dokumentierte Umgebungsdifferenz, siehe §5), lintian-Sauberkeit
  beider Pakete bestätigt der Prüfer.
- Extrahiertes Archiv: Abnahmepaket aus dem ausgelieferten Zip erneut
  gelaufen – `docs/abnahme-1.0.7/archiv-lauf.txt`.

## 5. Umgebungsdifferenzen und Beobachtungen

- Übersprungen hier: 3 Werkzeugtests (groff ×2, lintian) plus – im
  kombinierten Lauf – die beiden GUI-Module (laufen bei mir separat
  unter xvfb, s. o.). Prüfer-Referenz: 703 grün + 1 übersprungen
  (704 Läufe); mein kombinierter Lauf zählt 705 – die Differenz von 1
  besteht seit 1.0.6 zwischen den Umgebungen (Modul-Skip-Zählung),
  die verbindlichen Größen (Rotzahl des Basislaufs, alles grün sonst)
  stimmen.
- Dialoge erscheinen in der Aufnahmeumgebung (libadwaita 1.2.2) als
  eigene Fenster oben links statt zentriert – bestehende
  Umgebungsbeobachtung seit 1.0.6, produktiv (libadwaita ≥ 1.4)
  unverändert zentriert; bewusst nicht angefasst (Auftrag §4).

## 6. Einwände

Keine. Die Abnahmetests sind unverändert übernommen.

---

# Nachtrag 1 (11.12.2026) – sauberer Stand vor dem Hochladen

Auftrag: `Crosswalk-Auftrag-1.0.7-Nachtrag1.md` +
`acceptance-1.0.7-n1.zip` (Archiv-SHA256
`b95f8066dfd3754eb167810f3a1a7c04718e481dc47f39748b713266af8dc299`,
vor Beginn verifiziert; `acceptance/` vollständig ersetzt,
`SHA256SUMS` 32/32 OK; einzig neu: `test_abnahme_paketquelle_nachtrag.py`).
Versionen unverändert: **1.0.7-1** und **1.0-1** (noch nichts
veröffentlicht); `__version__`, `REVISION`, `apt-source/VERSION`,
Changelogs und Metainfo unverändert.

## N1.1 Umsetzung

| Soll | Änderung | Dateien |
|---|---|---|
| Ausnahmedatei (2.1) | `packaging/apt-source/overrides/crosswalk-apt-source` mit genau einer Kommentarzeile (Begründung: ITP gilt nur für das Debian-Archiv) und genau einer Regel für `initial-upload-closes-no-bugs`; `build.sh` kopiert sie als `/usr/share/lintian/overrides/crosswalk-apt-source` (0644) vor den md5sums. Keine weiteren Ausnahmen. | `packaging/apt-source/` |
| Handbuchseiten (2.2) | FILES/DATEIEN: neuer Eintrag `/etc/apt/sources.list.d/crosswalk.sources` (Paketquelle samt `/etc/apt/keyrings/crosswalk.asc`, eingerichtet von `crosswalk\-apt\-source`). NOTES/ANMERKUNGEN: Paketquelle bleibt beim Entfernen von crosswalk erhalten, `sudo apt purge crosswalk\-apt\-source` entfernt sie samt Schlüssel; nach einem Update startet sich ein laufendes Crosswalk innerhalb einer Minute selbst neu („restarts itself"), nicht bei offenem Assistenten/Dialog. `.TH` bleibt „Crosswalk 1.0.7". | `packaging/deb/man/crosswalk.1`, `crosswalk.de.1` |

Sonst nichts (Auftrag §2.3). Keine Beobachtungen aus diesem Nachtrag.

## N1.2 Testergebnisse (alles neu erzeugt)

| Lauf | Ergebnis |
|---|---|
| Basislauf (gelieferte 1.0.7-1 + Nachtrag-Paket, kombiniert `pytest acceptance/ tests/`) | **5 failed, 700 passed, 7 skipped** – exakt die Erwartung für diese Umgebung (5 rot: Ausnahmedatei, 2 × Handbuch-Paketquelle, 2 × Handbuch-Neustart; die 2 lintian-Läufe überspringen hier; beim Prüfer mit lintian 6 rot) |
| Abnahmepaket (`pytest acceptance/`) | **437 grün, 5 übersprungen** (442 Läufe; groff ×2, lintian ×3 – Werkzeuge fehlen hier) – `docs/abnahme-1.0.7/volllauf.txt` |
| Projekttests (`pytest tests/`) | **268 grün, 2 übersprungen** – `projekttests.txt` |
| GUI-Rauchtest (xvfb) | **36 grün** – `gui-smoke.txt` |
| Belastung (xvfb) | **3 grün** – `stress.txt` |
| Extrahiertes Archiv (Zip erneut gelaufen) | **437 grün, 5 übersprungen** – `archiv-lauf.txt` |

Die Nachweise unter `docs/abnahme-1.0.7/` sind vollständig durch die
neuen Läufe ersetzt.

## N1.3 Pakete (neu gebaut) und Probe

- `crosswalk_1.0.7-1_all.deb`, SHA-256
  `2aa2c92e549147d586fe64c2b8a6d324386967450838a15200112f38cd76ecf4`
- `crosswalk-apt-source_1.0-1_all.deb`, SHA-256
  `fceac7039099c26cc74d14d96fc379966804f6ebebbfe99ad7600aed6d5c88bf`
  (mit `/usr/share/lintian/overrides/crosswalk-apt-source`, 0644)
- `dpkg-deb -I`/`-c`: `paket-info.txt`, `paket-inhalt.txt`
- `apt-probe.tar.gz` (unsigniert, nur zur Ansicht), SHA-256
  `b27fbe4b87ae87b0111cf0d7e3d16b76975f6e423d34c7eeca4f05fa9d7c226e`
  – `apt-probe.txt`
- lintian und groff fehlen hier weiterhin; die Ausnahmedatei zielt auf
  genau die eine vom Prüfer gemeldete Warnung. lintian-Sauberkeit
  beider Pakete und die groff-Prüfung bestätigt der Prüfer
  (Referenzlösung: 710 grün + 1 übersprungen, lintian ohne E/W).

## N1.4 Einwände

Keine.

---

# Nachtrag 2 (16.12.2026) – Symbol im Software-Store

Auftrag: `Crosswalk-Auftrag-1.0.7-Nachtrag2.md` +
`acceptance-1.0.7-n2.zip` (Archiv-SHA256
`bf4bcb9ca100549562f7b2e145650b9c15d749e141360ec8cb17fc303b4efa45`,
vor Beginn verifiziert; `acceptance/` vollständig ersetzt,
`SHA256SUMS` 33/33 OK; einzig neu: `test_abnahme_paketquelle_symbole.py`).
**Keine neuen Pakete, keine neue Version:** Die veröffentlichten
Pakete bleiben unverändert (`crosswalk_1.0.7-1_all.deb` SHA-256
`2aa2c92e549147d586fe64c2b8a6d324386967450838a15200112f38cd76ecf4`,
`crosswalk-apt-source_1.0-1_all.deb` SHA-256
`fceac7039099c26cc74d14d96fc379966804f6ebebbfe99ad7600aed6d5c88bf`);
`__version__`, `REVISION`, `apt-source/VERSION`, Changelogs, Metainfo,
README und Handbuchseiten unverändert.

Vorbemerkung: Der Arbeitsbaum stand zu Beginn dieses Nachtrags
fälschlich auf einem Vor-1.0.7-Stand und wurde aus dem hash-geprüften
n1-Archiv (SHA-256 `b53c79b84403503e328c04f28afb5a251ae41e75f999528210208fb50e28d7b8`,
entspricht dem veröffentlichten GitHub-Stand) vollständig
wiederhergestellt, bevor irgendetwas geändert wurde.

## N2.1 Umsetzung

| Soll | Änderung | Dateien |
|---|---|---|
| Dokumentanfang (2.1, 1.) | `Components-*.yml` beginnt mit `---` (Kommentar im Skript: Ohne ihn erkennt AppStream den Katalog nicht als DEP-11 – „No origin found" – und entpackt das Symbolarchiv nie); `Origin: crosswalk` bleibt ohne Anführungszeichen, das Komponenten-Dokument ist unverändert | `packaging/apt/paketquelle.py` |
| Symbol-Höhe (2.1, 2.) | Jeder `cached:`-Eintrag erhält `height` gleich `width` (Reihenfolge name, width, height, scale); ohne `height` verwirft appstreamcli das Symbol | `packaging/apt/paketquelle.py` |
| Altersfreigabe (2.1, 3.) | `ContentRating:` jetzt `oars-1.1: {}` (Schema als Schlüssel, leere Map als Wert). Korrektur meiner Abweichung aus 1.0.7: Der Auftrag 1.0.7 (§4.3) gab `oars-1.1: {}` vor, ich lieferte `type: oars-1.1`; der damalige Abnahmetest prüfte das Schema nicht | `packaging/apt/paketquelle.py` |
| Doku: nie neu bauen (2.2, 1.) | Abschnitt „Pro Version: Pakete bauen": bereits veröffentlichte Pakete **nie neu bauen** (zweiter Bau derselben Version → andere Datei/Prüfsumme durch Zeitstempel; apt lehnt die Quelle dann ab). Ändert sich nur der Katalog, kommen die veröffentlichten `.deb`-Dateien unverändert in `--pakete`. Hier direkt belegt: Der Nachbau von `crosswalk-apt-source_1.0-1_all.deb` aus dem unveränderten Baum ergab SHA-256 `1479da2ddafa956a41865005f471582e8ad697c69f47b03a1a006f738fc5542d` ≠ veröffentlicht `fceac703…88bf` | `docs/PAKETQUELLE.md` |
| Doku: Gegenprobe Symbol (2.2, 2.) | Abschnitt „Hochladen": Nach `apt update` muss `ls /var/lib/swcatalog/icons/crosswalk/64x64/` die Datei `crosswalk_de.f43.Crosswalk.png` zeigen; fehlt sie, erklärt `sudo appstreamcli refresh-cache --force`, warum AppStream den Katalog verwirft | `docs/PAKETQUELLE.md` |

Sonst nichts (Auftrag §2.3). Skript-Diff: `diff-paketquelle.txt`.

## N2.2 Testergebnisse (alles neu erzeugt)

| Lauf | Ergebnis |
|---|---|
| Basislauf (veröffentlichter Stand + N2-Abnahme, kombiniert `pytest acceptance/ tests/`) | **5 failed, 705 passed, 9 skipped** – exakt die Erwartung für diese Umgebung (5 rot: 2 × Dokumentanfang, Symbolhöhe, Altersfreigabe, Doku-Fallen; die 2 appstreamcli-Läufe überspringen hier; beim Prüfer mit appstreamcli 7 rot, 1 übersprungen) – `basislauf.txt` |
| Abnahmepaket (`pytest acceptance/`) | **442 grün, 7 übersprungen** (449 Läufe; groff ×2, lintian ×3, appstreamcli ×2) – `volllauf.txt` |
| Projekttests (`pytest tests/`) | **268 grün, 2 übersprungen** – `projekttests.txt` |
| GUI-Rauchtest | entfällt (Auftrag §3.2: Programm unverändert) |
| Extrahiertes Archiv (Zip erneut gelaufen) | **442 grün, 7 übersprungen** – `archiv-lauf.txt` |

Zwischenstand belegt: Vor dem hier dokumentierten Volllauf lief die
kombinierte Suite (`acceptance/ tests/`) bereits einmal mit
**710 grün, 9 übersprungen, 0 rot** durch; der Volllauf im Protokoll
folgt der bisherigen Dateiform (Abnahmepaket allein).

Beobachtung zur Umgebung: Ein Zwischenlauf zeigte 1 rot
(`test_keine_privaten_angaben`, UnicodeDecodeError) – Ursache war ein
durch meinen eigenen Katalog-Sichtcheck entstandenes
`packaging/apt/__pycache__/` (Bytecode), kein Produktfehler; nach
Bereinigung lief alles grün. Die Übersprungenen hier (9: groff ×2,
lintian ×3, GUI-Module ×2, appstreamcli ×2) sind reine
Werkzeug-/Umgebungslücken; die Gesamtzahl liegt um die seit 1.0.6
dokumentierte Differenz (+1) über der Prüfer-Referenz
(717 grün + 1 übersprungen).

## N2.3 Probe (keine Pakete)

- Es werden **keine** `.deb`-Dateien geliefert; die veröffentlichten
  Pakete (Hashes oben) bleiben die einzig gültigen.
- `apt-probe.tar.gz` (unsigniert, nur zur Ansicht), SHA-256
  `95be7f46757695870e98e842dce22c95f01100907b78e9f787e550a96d1ab107`
  – `apt-probe.txt` (Release, Katalog-Kopf, Dateiliste).
- Beobachtung zur Probe: Der Pool enthält das veröffentlichte
  crosswalk-Paket (hash-geprüft) und einen **Nachbau** von
  crosswalk-apt-source aus dem unveränderten Baum (SHA-256
  `1479da2d…5542d`, s. o.). Der Nachbau weicht nur in Zeitstempeln vom
  veröffentlichten Paket ab – Inhalt identisch (gleiche Dateimenge,
  Größen und Steuerdaten wie im Nachweis `paket-inhalt.txt`/
  `paket-info.txt` aus Nachtrag 1) – und belegt nebenbei die neue
  Doku-Regel. crosswalk.f43.de ist aus dieser Umgebung per TLS nicht
  erreichbar, das veröffentlichte apt-source-Paket liegt hier nicht
  vor; die echte Quelle baut Stefan nach §5 des Auftrags aus den
  veröffentlichten Paketen.
- appstreamcli fehlt hier; `test_appstream_versteht_katalog` und
  `test_store_bekommt_symbol` (der eigentliche Entpack-Nachweis im
  Mount-Namensraum) laufen beim Prüfer (Referenzlösung:
  717 grün + 1 übersprungen).

## N2.4 Einwände

Keine.
