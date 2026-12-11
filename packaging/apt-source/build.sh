#!/usr/bin/env bash
# Baut crosswalk-apt-source_<VERSION>_all.deb – das Paket trägt die
# Paketquelle (sources-Eintrag) und den öffentlichen Schlüssel ein.
# Aufruf: bash packaging/apt-source/build.sh [ZIELORDNER]
# Werkzeuge: Bash, Coreutils, gzip, dpkg-deb --root-owner-group. Kein
# debhelper, kein fakeroot, kein Netz. Gebaut wird in einem Arbeitsordner
# unter mktemp -d, nie im Quellordner.
set -euo pipefail
export LC_ALL=C

HIER="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WURZEL="$(cd "$HIER/../.." && pwd)"

VERSION="$(tr -d '[:space:]' < "$HIER/VERSION")"
[ -n "$VERSION" ] || { echo "FEHLER: packaging/apt-source/VERSION ist leer" >&2; exit 1; }

SCHLUESSEL="$HIER/crosswalk-archive-keyring.asc"
[ -f "$SCHLUESSEL" ] || {
    echo "FEHLER: $SCHLUESSEL fehlt – den öffentlichen Schlüssel vorher" >&2
    echo "        ablegen (docs/PAKETQUELLE.md, Abschnitt „Einmalig“)." >&2
    exit 1
}

NAME="crosswalk-apt-source_${VERSION}_all.deb"
ZIEL="${1:-$WURZEL/dist}"
mkdir -p "$ZIEL"
ZIEL="$(cd "$ZIEL" && pwd)"
OUT="$ZIEL/$NAME"

BAU="$(mktemp -d)"
trap 'rm -rf "$BAU"' EXIT
P="$BAU/paket"
mkdir -p "$P"

# 1. Nutzdaten: Quell-Eintrag, öffentlicher Schlüssel (byte-gleich),
#    copyright, Änderungsprotokoll (gzip -9n: wiederholbarer Bau).
mkdir -p "$P/etc/apt/sources.list.d" "$P/etc/apt/keyrings" \
         "$P/usr/share/doc/crosswalk-apt-source"
cp -a "$HIER/crosswalk.sources" "$P/etc/apt/sources.list.d/crosswalk.sources"
cp -a "$SCHLUESSEL" "$P/etc/apt/keyrings/crosswalk.asc"
cp -a "$HIER/copyright" "$P/usr/share/doc/crosswalk-apt-source/copyright"
gzip -9n -c "$HIER/changelog" \
    > "$P/usr/share/doc/crosswalk-apt-source/changelog.Debian.gz"

# 1b. lintian-Ausnahme (genau eine, Begründung steht als Kommentar in
#     der Datei): Das ITP-Verfahren gilt nur für Pakete im Debian-Archiv.
if [ -d "$HIER/overrides" ]; then
    mkdir -p "$P/usr/share/lintian/overrides"
    cp -a "$HIER/overrides/." "$P/usr/share/lintian/overrides/"
fi

# 2. Steuerdaten. Beide /etc-Dateien sind conffiles: „apt remove“
#    behält sie, erst „apt purge crosswalk-apt-source“ entfernt
#    Paketquelle und Schlüssel wieder. Keine Paketskripte.
mkdir -p "$P/DEBIAN"
cat > "$P/DEBIAN/control" <<EOF
Package: crosswalk-apt-source
Version: ${VERSION}
Architecture: all
Maintainer: Stefan Fehr <4680256+raidieschen@users.noreply.github.com>
Section: admin
Priority: optional
Homepage: https://crosswalk.f43.de
Description: APT source for Crosswalk updates
 Adds the Crosswalk package repository and its public signing key, so
 the software store can offer Crosswalk, deliver updates and remove the
 package again cleanly.
 .
 The repository and the key stay installed when the package is removed;
 both go away with:
   sudo apt purge crosswalk-apt-source
EOF
cat > "$P/DEBIAN/conffiles" <<EOF
/etc/apt/keyrings/crosswalk.asc
/etc/apt/sources.list.d/crosswalk.sources
EOF

# 3. md5sums über alle Nutzdaten (DEBIAN selbst gehört nicht hinein).
(
    cd "$P"
    find etc usr -type f | sort | xargs md5sum > DEBIAN/md5sums
)

# 4. Rechte: Ordner 0755, Dateien 0644. Besitzer root/root setzt
#    dpkg-deb --root-owner-group.
find "$P" -type d -exec chmod 0755 {} +
find "$P" -type f -exec chmod 0644 {} +

# 5. Bauen. Gleicher Name wird vorher entfernt, damit im Zielordner
#    genau ein Ergebnis dieses Baus liegt.
rm -f "$OUT"
dpkg-deb --root-owner-group --build "$P" "$OUT" >&2

echo "==> Gebaut: $NAME" >&2
printf '%s\n' "$OUT"
