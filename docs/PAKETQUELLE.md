# Paketquelle pflegen (nur Stefan)

Die eigene Paketquelle unter `https://crosswalk.f43.de/apt` liefert
Crosswalk-Aktualisierungen aus und macht das Programm im
Software-Store installier- und wieder entfernbar (AppStream-Katalog).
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

1. `FINGERPRINT` und `crosswalk-archive-keyring.asc` nach
   `packaging/apt-source/` legen (beide sind öffentlich, sie kommen
   ins Quellcode-Paket und ins Paket `crosswalk-apt-source`).
2. Den geheimen Schlüssel offline sichern, z. B. auf einen
   verschlüsselten USB-Stick:

   ```bash
   gpg --armor --export-secret-keys "$FPR" > crosswalk-geheim.asc
   ```

   Diese Datei gehört **nirgendwohin sonst** – schon gar nicht in
   den Quelltext oder an Kimi.

## Pro Version: Pakete bauen

```bash
mkdir -p ~/crosswalk-bau
bash packaging/deb/build.sh ~/crosswalk-bau
bash packaging/apt-source/build.sh ~/crosswalk-bau
```

Beide Skripte geben den Pfad der gebauten Datei als letzte Zeile aus.

## Paketquelle bauen und signieren

```bash
python3 packaging/apt/paketquelle.py --pakete ~/crosswalk-bau --ziel ~/crosswalk-apt --schluessel "$FPR"
```

Das Skript (reine Standardbibliothek plus `dpkg-deb`, `dpkg`, `gpg`)
legt unter dem Ziel an:

- `pool/main/c/crosswalk/` – die Pakete,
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
`httpdocs/apt/` auf den Webspace laden, z. B. per rsync.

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
apt-cache policy crosswalk crosswalk-apt-source
```

`apt update` darf keine Warnung bringen; beide Pakete müssen als
Kandidaten die neue Version zeigen.

## Paketquelle wieder entfernen (Anwender-Seite)

```bash
sudo apt purge crosswalk-apt-source
```

entfernt Quell-Eintrag und Schlüssel; das Programm selbst geht über
den Software-Store oder `sudo apt remove crosswalk`.
