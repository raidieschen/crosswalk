#!/usr/bin/env bash
# Baut crosswalk_<__version__>-<REVISION>_all.deb.
# Aufruf: bash packaging/deb/build.sh [ZIELORDNER]   (Standard: dist/)
# Werkzeuge: Bash, Coreutils, dpkg-deb --root-owner-group. Kein
# debhelper, kein fakeroot, kein Netz. Gebaut wird in einem Arbeitsordner
# unter mktemp -d, nie im Quellordner.
set -euo pipefail
shopt -s globstar nullglob
export LC_ALL=C

HIER="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WURZEL="$(cd "$HIER/../.." && pwd)"

# Version einzig aus crosswalk/__init__.py lesen – nirgends ein zweites
# Mal von Hand eingetragen.
VERSION=""
while IFS= read -r zeile; do
    case $zeile in
        '__version__ = "'*'"')
            rest="${zeile#__version__ = \"}"
            VERSION="${rest%\"}"
            ;;
    esac
done < "$WURZEL/crosswalk/__init__.py"
[ -n "$VERSION" ] || { echo "FEHLER: __version__ in crosswalk/__init__.py nicht gefunden" >&2; exit 1; }
REVISION="$(tr -d '[:space:]' < "$HIER/REVISION")"
[ -n "$REVISION" ] || { echo "FEHLER: packaging/deb/REVISION ist leer" >&2; exit 1; }

NAME="crosswalk_${VERSION}-${REVISION}_all.deb"
ZIEL="${1:-$WURZEL/dist}"
mkdir -p "$ZIEL"
ZIEL="$(cd "$ZIEL" && pwd)"
OUT="$ZIEL/$NAME"

BAU="$(mktemp -d)"
trap 'rm -rf "$BAU"' EXIT
P="$BAU/paket"
mkdir -p "$P"

# 1. Statischer Paketinhalt: Starter, Menüeintrag, AppStream,
#    Systemgrenze, copyright (Vorlagen unter packaging/deb/paket/).
cp -a "$HIER/paket/." "$P/"

# 2. Python-Paket byte-gleich mit der Quelle, ohne Caches.
mkdir -p "$P/usr/lib/crosswalk"
cp -a "$WURZEL/crosswalk" "$P/usr/lib/crosswalk/"
rm -rf "$P"/usr/lib/crosswalk/**/__pycache__ 2>/dev/null || true
rm -f "$P"/usr/lib/crosswalk/**/*.pyc 2>/dev/null || true

# 2b. Programmversion als eigene Datei (1.0.7): daran erkennt eine
#     laufende Instanz nach einem Paket-Update, dass sie sich selbst
#     neu starten soll (crosswalk/aktualisierung.py).
printf '%s\n' "$VERSION" > "$P/usr/lib/crosswalk/VERSION"

# 3. Symbole byte-gleich mit icons/hicolor/.
mkdir -p "$P/usr/share/icons"
cp -a "$WURZEL/icons/hicolor" "$P/usr/share/icons/"

# 4. Dokumente für die Hilfe byte-gleich (dpkg schließt /usr/share/doc
#    auf manchen Systemen aus, darum zusätzlich /usr/share/crosswalk).
mkdir -p "$P/usr/share/crosswalk"
cp -a "$WURZEL/README.md" "$WURZEL/CHANGELOG.md" "$WURZEL/LICENSE" "$P/usr/share/crosswalk/"

# 4b. Handbuchseiten und Debian-Änderungsprotokoll (1.0.5): gzip -9n
#     ohne Namen und Zeitstempel – wiederholbarer Bau.
mkdir -p "$P/usr/share/man/man1" "$P/usr/share/man/de/man1" \
         "$P/usr/share/doc/crosswalk"
gzip -9n -c "$HIER/man/crosswalk.1"    > "$P/usr/share/man/man1/crosswalk.1.gz"
gzip -9n -c "$HIER/man/crosswalk.de.1" > "$P/usr/share/man/de/man1/crosswalk.1.gz"
gzip -9n -c "$HIER/changelog"          > "$P/usr/share/doc/crosswalk/changelog.Debian.gz"

# 5. Steuerdaten.
mkdir -p "$P/DEBIAN"
cat > "$P/DEBIAN/control" <<EOF
Package: crosswalk
Version: ${VERSION}-${REVISION}
Architecture: all
Maintainer: Stefan Fehr <4680256+raidieschen@users.noreply.github.com>
Section: utils
Priority: optional
Homepage: https://crosswalk.f43.de
Depends: python3 (>= 3.12), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1, gir1.2-ayatanaappindicator3-0.1, adwaita-icon-theme, python3-watchdog, dconf-cli
Recommends: pkexec
Description: Real-time backup of your home folder to a NAS
 Crosswalk watches your home folder and copies new and changed files to
 your network storage (NAS) right away. Older versions of files and a
 recycle bin protect you against mistakes. Made for families with a
 Synology NAS: set up once, then it runs quietly in the background.
EOF
cp -a "$HIER/steuer/postinst" "$P/DEBIAN/postinst"
# Quell-Eintrag und Schlüssel sind conffiles: remove behält sie (der
# Store findet Crosswalk weiter), purge entfernt sie (1.0.8).
printf '%s\n' /etc/apt/sources.list.d/crosswalk.sources \
    /etc/apt/keyrings/crosswalk.asc > "$P/DEBIAN/conffiles"

# 6. md5sums über alle Nutzdaten (DEBIAN selbst gehört nicht hinein).
(
    cd "$P"
    for f in usr/**/*; do
        [ -f "$f" ] && md5sum "$f"
    done | sort -k2 > DEBIAN/md5sums
)

# 7. Rechte: Ordner 0755, Dateien 0644, nur Starter und postinst 0755.
#    Besitzer root/root setzt dpkg-deb --root-owner-group.
chmod 0755 "$P"
for d in "$P"/**/; do chmod 0755 "$d"; done
for f in "$P"/**/*; do [ -f "$f" ] && chmod 0644 "$f"; done
chmod 0755 "$P/usr/bin/crosswalk" "$P/DEBIAN/postinst"

# 8. Bauen. Gleicher Name wird vorher entfernt, damit im Zielordner
#    genau ein Ergebnis dieses Baus liegt.
rm -f "$OUT"
dpkg-deb --root-owner-group --build "$P" "$OUT" >&2

echo "==> Gebaut: $NAME" >&2
printf '%s\n' "$OUT"
