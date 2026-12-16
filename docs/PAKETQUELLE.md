# Paketquelle pflegen (nur Stefan)

Die eigene Paketquelle unter `https://crosswalk.f43.de/apt` liefert
Crosswalk-Aktualisierungen aus und macht das Programm im
Software-Store installier- und wieder entfernbar (AppStream-Katalog).
Das Paket `crosswalk` trägt Quell-Eintrag und öffentlichen Schlüssel
seit 1.0.8 selbst ein – ein separates Quellpaket gibt es nicht mehr.
Diese Seite beschreibt den kompletten Ablauf: einmalig den
Schlüssel erzeugen, danach pro Version bauen, signieren, hochladen.

Grundregeln:

- **Der geheime Schlüssel bleibt auf deinem Notebook** und wird
  zusätzlich offline gesichert. Im Quelltext und im Paket liegt nur
  der öffentliche Schlüssel.
- Die Quelle heißt `stable`, Komponente `main`, Architekturen
  `amd64` und `arm64`. Die Release-Datei trägt bewusst **kein**
  `Valid-Until` – die Quelle darf nach keiner Frist „ablaufen".

## Einmalig: Schlüssel erzeugen

Auf deinem Notebook im Terminal:

```bash
gpg --quick-generate-key "Crosswalk Paketquelle <4680256+raidieschen@users.noreply.github.com>" ed25519 sign never
FPR=$(gpg --list-keys --with-colons "Crosswalk Paketquelle" | awk -F: '/^fpr/{print $10; exit}')
echo "$FPR" > FINGERPRINT
gpg --armor --export "$FPR" > crosswalk-archive-keyring.asc
```

gpg fragt nach einer Passphrase – wähle eine gute und bewahre sie
auf (Keepass). Danach:

1. `FINGERPRINT` nach `packaging/apt/` legen und
   `crosswalk-archive-keyring.asc` nach
   `packaging/deb/paket/etc/apt/keyrings/crosswalk.asc` (beide sind
   öffentlich, sie kommen ins Quellcode-Paket; der Schlüssel liegt so
   direkt im Paket `crosswalk`).
2. Den geheimen Schlüssel offline sichern, z. B. auf einen
   verschlüsselten USB-Stick:

   ```bash
   gpg --armor --export-secret-keys "$FPR" > crosswalk-geheim.asc
   ```

   Diese Datei gehört **nirgendwohin sonst** – schon gar nicht in
   den Quelltext oder an Kimi.

## Pro Version: Paket bauen

```bash
mkdir -p ~/crosswalk-bau
bash packaging/deb/build.sh ~/crosswalk-bau
```

Das Skript gibt den Pfad der gebauten Datei als letzte Zeile aus.

> **Wichtig:** Bereits veröffentlichte Pakete **nie neu bauen**. apt
> lehnt eine Quelle zwar nicht grundsätzlich ab, wenn ein Paket neu
> gebaut wurde – sondern nur, wenn Datei und Index nicht
> zusammenpassen. Aber ein zweiter Bau derselben Version ergäbe eine
> andere Datei mit anderer Prüfsumme (Zeitstempel): Dann stimmt die
> Prüfsumme auf der Webseite nicht mehr, und dieselbe Versionsnummer
> bezeichnete zwei verschiedene Dateien. Hat sich nur der
> AppStream-Katalog geändert, kommt die veröffentlichte `.deb`-Datei
> unverändert in `--pakete` (nächster Schritt); gebaut wird nur bei
> einer neuen Programmversion.

## Paketquelle bauen und signieren

```bash
python3 packaging/apt/paketquelle.py --pakete ~/crosswalk-bau --ziel ~/crosswalk-apt --schluessel "$(cat packaging/apt/FINGERPRINT)"
```

Das Skript (reine Standardbibliothek plus `dpkg-deb`, `dpkg`, `gpg`)
legt unter dem Ziel an:

- `pool/main/c/crosswalk/` – das Paket,
- `dists/stable/main/binary-amd64/` und `binary-arm64/` – je
  `Packages` und `Packages.gz`,
- `dists/stable/main/dep11/` – den AppStream-Katalog
  (`Components-*.yml` mit der `Package`-Zuordnung, die der Store zum
  Deinstallieren braucht) und die Symbol-Tarballs,
- `dists/stable/Release` plus Signatur (`InRelease`, `Release.gpg`).

gpg fragt bei Bedarf selbst nach der Passphrase (Agent). Ohne
`--schluessel` bleibt die Quelle unsigniert – nur zum Ausprobieren,
nicht zum Hochladen. Der Bau ist wiederholbar: Zwei Läufe unterscheiden
sich nur im Datum der Release-Datei.

## Hochladen

Den Inhalt von `~/crosswalk-apt` (also `pool/` und `dists/`) nach
`httpdocs/apt/` auf den Webspace laden, z. B. per rsync. Bei einer
neuen Version den Ordnerinhalt **ganz ersetzen**, damit die alten
Pakete aus dem Pool verschwinden.

Danach die Auslieferung kontrollieren – der klassische Fehler ist ein
Webserver, der `.gz`-Dateien mit einem `Content-Encoding`-Header
versieht; apt entpackt dann doppelt und meldet **„Hash Sum mismatch"**:

```bash
curl -sI https://crosswalk.f43.de/apt/dists/stable/Release
curl -sI https://crosswalk.f43.de/apt/dists/stable/main/binary-amd64/Packages.gz
```

Der zweite Aufruf darf **keine** Zeile `Content-Encoding` enthalten.
Doch eine da? Beim Hoster „vorkomprimierte Dateien" / mod_deflate für
diesen Ordner abstellen.

Zum Schluss die Gegenprobe auf dem eigenen Rechner:

```bash
sudo apt update
apt-cache policy crosswalk
ls /var/lib/swcatalog/icons/crosswalk/64x64/
```

`apt update` darf keine Warnung bringen; das Paket muss als Kandidat
die neue Version zeigen. Die dritte Ausgabe muss
`crosswalk_de.f43.Crosswalk.png` enthalten – das Symbol, das AppStream
aus dem Katalog entpackt hat. Fehlt die Datei, zeigt der Store kein
Symbol; `sudo appstreamcli refresh-cache --force` meldet dann, warum
AppStream den Katalog verwirft.

## Paketquelle wieder entfernen (Anwender-Seite)

```bash
sudo apt purge crosswalk
```

entfernt Programm, Quell-Eintrag und Schlüssel; ohne `purge` (nur
`remove`) bleiben Quell-Eintrag und Schlüssel erhalten.
