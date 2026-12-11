#!/usr/bin/env bash
# Crosswalk-Installation für ZorinOS (und andere Ubuntu-basierte Systeme).
# Seit 2.0: native GTK4/libadwaita-Oberfläche aus Systempaketen – kein venv,
# keine pip-GUI-Abhängigkeiten mehr.
# Aufruf:  bash install.sh
set -euo pipefail

APP_DIR="$HOME/.local/share/crosswalk"
BIN_DIR="$HOME/.local/bin"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# 1.0.4: Neben einem installierten Debian-Paket nichts tun – beide
# Installationen würden sich sonst gegenseitig überschreiben. Wer vom
# Paket auf den Quelltext (oder umgekehrt) wechseln will, entfernt den
# anderen Stand vorher. Fehlt dpkg-query (fremde Distribution), läuft
# die Installation wie bisher weiter.
if command -v dpkg-query >/dev/null 2>&1 && \
   [ "$(dpkg-query -W -f='${Status}' crosswalk 2>/dev/null || true)" = "install ok installed" ]; then
    echo "FEHLER: Crosswalk ist bereits als Paket installiert." >&2
    echo "        Entferne das Paket zuerst (Software-Store oder" >&2
    echo "        sudo apt remove crosswalk), dann rufe install.sh erneut auf." >&2
    exit 1
fi

echo "==> Crosswalk wird installiert …"

# 0.3.7 (Umzug der Kennung): Eine laufende Instanz beenden, BEVOR der
# Programmordner angefasst wird – Hauptanwendung und Leiste. Alte und
# neue Version erkennen sich mit verschiedener Kennung nicht als
# Einzelinstanz; ohne das Beenden würden zwei Instanzen gleichzeitig
# auf dieselbe Zustandsdatenbank arbeiten. „Kein Prozess gefunden"
# (Rückgabewert 1) ist kein Fehler.
pkill -f "crosswalk.gui.tray" 2>/dev/null || true
pkill -f "python3 -m crosswalk" 2>/dev/null || true

# 0. Migration von „SynoSync“ (Vorgängername):
#    Einstellungen, Warteschlange und Protokolle übernehmen,
#    alte Menü-/Autostart-Einträge entfernen.
OLD_CONFIG="$HOME/.config/synosync"
OLD_DATA="$HOME/.local/share/synosync"
if [ -d "$OLD_CONFIG" ] && [ ! -d "$HOME/.config/crosswalk" ]; then
    echo "==> Übernehme Einstellungen von SynoSync"
    mv "$OLD_CONFIG" "$HOME/.config/crosswalk"
fi
if [ -d "$OLD_DATA" ]; then
    mkdir -p "$APP_DIR"
    [ -f "$OLD_DATA/state.db" ] && mv -n "$OLD_DATA/state.db" "$APP_DIR/state.db"
    [ -f "$OLD_DATA/synosync.log" ] && mv -n "$OLD_DATA/synosync.log" "$APP_DIR/crosswalk.log"
    [ -f "$OLD_DATA/last_start.log" ] && mv -n "$OLD_DATA/last_start.log" "$APP_DIR/last_start.log"
    rm -rf "$OLD_DATA/venv" "$OLD_DATA/app"  # werden gleich frisch angelegt
    find "$OLD_DATA" -type d -empty -delete 2>/dev/null || true
fi
rm -f "$HOME/.config/autostart/synosync.desktop" \
      "$HOME/.local/share/applications/synosync.desktop" \
      "$HOME/.local/share/icons/synosync.png" \
      "$HOME/.local/bin/synosync"

# 1. Systempakete: GTK4 + libadwaita + AppIndicator (PyGObject) + watchdog.
#    Die GUI kommt bewusst aus den Systempaketen – so passen Theme, Schriften
#    und Dialoge exakt zum System und es gibt keine pip-Abhängigkeit für die
#    Oberfläche.
GTK_PKGS=(
    python3-gi
    gir1.2-gtk-4.0
    gir1.2-adw-1
    gir1.2-ayatanaappindicator3-0.1
    adwaita-icon-theme
    python3-watchdog
)
install_system_pkgs() {
    if ! command -v apt-get >/dev/null || ! command -v dpkg >/dev/null; then
        echo "WARNUNG: Kein Debian/Ubuntu-System erkannt." >&2
        echo "Bitte selbst installieren: GTK4, libadwaita, PyGObject," >&2
        echo "AyatanaAppIndicator3 sowie das Python-Modul 'watchdog'." >&2
        return 0
    fi
    local missing=()
    for pkg in "${GTK_PKGS[@]}"; do
        dpkg -s "$pkg" >/dev/null 2>&1 || missing+=("$pkg")
    done
    if [ "${#missing[@]}" -gt 0 ]; then
        echo "==> Installiere Systempakete (sudo nötig):"
        echo "    ${missing[*]}"
        sudo apt-get update || true
        sudo apt-get install -y "${missing[@]}" || {
            echo "WARNUNG: Konnte Pakete nicht installieren." >&2
            echo "Bitte manuell: sudo apt install ${missing[*]}" >&2
        }
    fi
}
install_system_pkgs

# 1b. Aufräumen: Die Python-Umgebung (venv) aus Installationen vor 2.0
# wird nicht mehr gebraucht (Qt/PySide6 ist Geschichte).
if [ -d "$APP_DIR/venv" ]; then
    echo "==> Entferne alte Python-Umgebung (wird seit 2.0 nicht mehr benötigt)"
    rm -rf "$APP_DIR/venv"
fi

# 2. Anwendungsdateien kopieren
echo "==> Kopiere Anwendung nach $APP_DIR/app"
mkdir -p "$APP_DIR/app"
rm -rf "$APP_DIR/app/crosswalk"  # Reste älterer Versionen entfernen
cp -r "$SRC_DIR/crosswalk" "$APP_DIR/app/"
# Doku fuer das Hilfe-Menue mit installieren (0.3.0: LICENSE dazu, A5)
for doc in README.md CHANGELOG.md LICENSE; do
    [ -f "$SRC_DIR/$doc" ] && cp "$SRC_DIR/$doc" "$APP_DIR/$doc"
done
cp "$SRC_DIR/requirements.txt" "$APP_DIR/app/"

# 3. Prüfen: 'watchdog' muss als Systempaket da sein. Ein pip-Fallback
# scheidet aus (Ubuntu 24.04 sperrt pip --user per PEP 668); stattdessen
# klar auf das Systempaket verweisen.
if ! python3 -c "import watchdog" 2>/dev/null; then
    echo "FEHLER: Das Python-Modul 'watchdog' fehlt noch." >&2
    echo "Bitte nachinstallieren: sudo apt install python3-watchdog" >&2
    echo "Danach dieses Skript erneut aufrufen." >&2
    exit 1
fi

# 3a+ (2.1.3, Befund 0d): Systemgrenzen der Dateiüberwachung prüfen.
# Crosswalk braucht seit 2.1.3 nur EINE inotify-Instanz für alle
# Ordner – die Watches wachsen aber mit der Ordnerzahl der Auswahl.
# Geprüft: fs.inotify.max_user_watches gegen 2× Ordnerzahl (Reserve)
# und fs.inotify.max_user_instances gegen mindestens 512. Bei Bedarf
# Klartext-Angebot, die Grenze einmalig anzuheben (sysctl.d).
SYSCTL_DATEI="/etc/sysctl.d/60-crosswalk-inotify.conf"
grenzen_pruefen() {
    local watches instanzen ordner benoetigt
    watches=$(cat /proc/sys/fs/inotify/max_user_watches 2>/dev/null || echo 0)
    instanzen=$(cat /proc/sys/fs/inotify/max_user_instances 2>/dev/null || echo 0)
    # Schätzung der Auswahl: sichtbare Top-Level-Ordner komplett plus
    # Flatpak-Einstellungsordner (.var/app/*/config) – eher großzügig,
    # die Reserve (×2) wird obendrauf gerechnet.
    # 0.2.7 (1g): nullglob, sonst bricht das Skript bei einem Home ohne
    # sichtbare Unterordner wortlos ab (Glob trifft nichts, find
    # scheitert, pipefail beendet das Skript).
    ordner=0
    local d c
    shopt -s nullglob
    for d in "$HOME"/*/; do
        ordner=$((ordner + $(find "$d" -type d 2>/dev/null | wc -l || true)))
    done
    if [ -d "$HOME/.var/app" ]; then
        for c in "$HOME"/.var/app/*/config; do
            [ -d "$c" ] && ordner=$((ordner + $(find "$c" -type d 2>/dev/null | wc -l || true)))
        done
    fi
    shopt -u nullglob
    benoetigt=$((ordner * 2))
    if [ "$watches" -ge "$benoetigt" ] && [ "$instanzen" -ge 512 ]; then
        return 0  # alles ausreichend
    fi
    echo "HINWEIS: Deine Auswahl umfasst etwa $ordner Ordner; die"
    echo "         Systemeinstellung für die Dateiüberwachung ist dafür"
    echo "         zu niedrig (beobachtbare Ordner: $watches, Instanzen: $instanzen)."
    echo "         Crosswalk sichert trotzdem alles – neue Änderungen würden"
    echo "         dann bis zu 5 Minuten später übernommen."
    if [ ! -t 0 ]; then
        # Kein Terminal: nur Hinweis + manuelle Anleitung ausgeben.
        echo "         Anheben (einmalig):"
        echo "         echo -e 'fs.inotify.max_user_watches=524288\\nfs.inotify.max_user_instances=1024' | sudo tee $SYSCTL_DATEI && sudo sysctl --system"
        return 0
    fi
    local antwort=""
    read -r -p "Systemeinstellung jetzt einmalig anheben (Passwort nötig)? [J/n] " antwort || antwort="n"
    case "$antwort" in
        n|N|nein|Nein)
            echo "         Abgelehnt – Crosswalk prüft betroffene Ordner alle 5 Minuten."
            ;;
        *)
            local neu_watches=524288 neu_instanzen=1024
            [ "$benoetigt" -gt "$neu_watches" ] && neu_watches=$benoetigt
            local inhalt
            inhalt=$(printf '# Angehoben durch Crosswalk (Befund 0d)\nfs.inotify.max_user_watches=%s\nfs.inotify.max_user_instances=%s\n' "$neu_watches" "$neu_instanzen")
            if command -v pkexec >/dev/null; then
                printf '%s\n' "$inhalt" | pkexec sh -c "tee '$SYSCTL_DATEI' >/dev/null && sysctl --system >/dev/null" \
                    && echo "         Einstellung erhöht." \
                    || echo "         Nicht erhöht (abgebrochen?) – Crosswalk prüft alle 5 Minuten."
            else
                printf '%s\n' "$inhalt" | sudo sh -c "tee '$SYSCTL_DATEI' >/dev/null && sysctl --system >/dev/null" \
                    && echo "         Einstellung erhöht." \
                    || echo "         Nicht erhöht (abgebrochen?) – Crosswalk prüft alle 5 Minuten."
            fi
            ;;
    esac
}
grenzen_pruefen

# 3b. Selbsttest: Laden GTK4 und libadwaita wirklich?
echo "==> Selbsttest der Oberfläche (GTK4 + libadwaita)"
if python3 - <<'PYEOF'
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk
print(f"    OK: GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()} / "
      f"libadwaita {Adw.get_major_version()}.{Adw.get_minor_version()}")
PYEOF
then
    :
else
    echo "FEHLER: GTK4/libadwaita konnte nicht geladen werden." >&2
    echo "Bitte einmal manuell ausführen:" >&2
    echo "    sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1" >&2
    echo "Danach dieses Skript erneut starten." >&2
    exit 1
fi

# 3c. Hinweis, falls kein AppIndicator-Typelib da ist (kein Abbruch:
# die App läuft dann halt ohne Tray-Symbol und meldet das).
if ! python3 -c "
from gi.repository import GIRepository
import sys
repo = GIRepository.Repository.get_default()
sys.exit(0 if repo.enumerate_versions('AyatanaAppIndicator3') else 1)
" 2>/dev/null; then
    echo "HINWEIS: gir1.2-ayatanaappindicator3-0.1 fehlt – es gibt dann"
    echo "         kein Tray-Symbol; das Fenster bleibt stattdessen offen."
fi

# 4. Starter-Skript (Fehlerausgaben landen in last_start.log –
#    damit „Klick bewirkt nichts“ diagnostizierbar bleibt)
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/crosswalk" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="$APP_DIR/app"
exec python3 -m crosswalk "\$@" 2>>"$APP_DIR/last_start.log"
EOF
chmod +x "$BIN_DIR/crosswalk"

# 5. Icons installieren (0.2.7, Teil 1): je Größe über
#    xdg-icon-resource in den hicolor-Baum des Nutzers.
#    0.3.7 (E1): Das Symbol heißt wie die Kennung (de.f43.Crosswalk) –
#    Flathub verlangt das später ebenfalls, so bleibt ein zweiter Umzug
#    erspart. --novendor, weil der Name kein Herstellerkürzel mit
#    Bindestrich trägt (das Werkzeug verweigert sonst die Installation);
#    --mode user, damit alles im Home bleibt – auch falls das Skript
#    einmal als root läuft, sonst gingen die Icons systemweit nach
#    /usr/share/icons. Fehlt das Werkzeug oder scheitert es: Ausweichweg
#    per Kopie.
#    KEINE index.theme mehr: Die von 0.2.2–0.2.6 mitgelieferte Datei
#    hatte eine unvollständige Directories-Liste (kein scalable/apps)
#    und hat systemweit alle nur als SVG vorliegenden App-Icons
#    verdrängt. Crosswalk legt eigene Icon-Dateien ab und rührt weder
#    index.theme noch fremde Dateien an.
echo "==> Installiere App-Icons"
HICOLOR="$HOME/.local/share/icons/hicolor"
ICON_GROESSEN="16 24 32 48 64 128 256 512"
# 1d: Altlast aus 0.2.2–0.2.6 beseitigen – aber nur, wenn die Datei
#     exakt die von Crosswalk verteilte ist (sha256). Eine fremde
#     index.theme wird nie angefasst. Die icon-theme.cache geht mit,
#     denn die konnte nur wegen dieser Datei entstehen.
ALTLAST_SHA256="380e464acd07db275df8bbbdb21754ebb76e89ad3c024e4e0b2bbaf8b24e55b6"
if [ -f "$HICOLOR/index.theme" ]; then
    altlast_summe=$(sha256sum "$HICOLOR/index.theme" 2>/dev/null | cut -d' ' -f1 || true)
    if [ "$altlast_summe" = "$ALTLAST_SHA256" ]; then
        echo "==> Entferne fehlerhafte index.theme aus Crosswalk 0.2.2–0.2.6"
        rm -f "$HICOLOR/index.theme" "$HICOLOR/icon-theme.cache"
    fi
fi
for g in $ICON_GROESSEN; do
    quelldatei="$SRC_DIR/icons/hicolor/${g}x${g}/apps/de.f43.Crosswalk.png"
    [ -f "$quelldatei" ] || continue
    # Altbestand unter dem bisherigen Namen entfernen (0.3.7).
    rm -f "$HICOLOR/${g}x${g}/apps/crosswalk.png"
    if command -v xdg-icon-resource >/dev/null 2>&1 && \
       xdg-icon-resource install --mode user --novendor --noupdate \
           --size "$g" "$quelldatei" de.f43.Crosswalk 2>/dev/null; then
        continue
    fi
    # Ausweichweg ohne (funktionierendes) Werkzeug: direkt ablegen.
    mkdir -p "$HICOLOR/${g}x${g}/apps"
    cp "$quelldatei" "$HICOLOR/${g}x${g}/apps/de.f43.Crosswalk.png"
done
# 1c: Den Zwischenspeicher nur erneuern, wenn der Nutzer bereits eine
#     eigene index.theme hat – sonst würde genau die Störung erzeugt,
#     die diese Version behebt.
if [ -f "$HICOLOR/index.theme" ]; then
    gtk-update-icon-cache -q "$HICOLOR" 2>/dev/null || true
fi
# 1e: Die lose Kopie aus alten Versionen entfällt – Reste entfernen.
rm -f "$HOME/.local/share/icons/crosswalk.png"
# F6 (1.0.0): Den Themenordner anstoßen, NACHDEM alle Symbole liegen.
# Die Symbole werden mit --noupdate bzw. per Kopie abgelegt – die
# Änderungszeit des Ordners bliebe sonst alt: Laufende Programme
# (GNOME Shell) lesen das Thema nur neu ein, wenn sich diese Zeit
# ändert, und GTK verwirft einen vorhandenen (fremden)
# icon-theme.cache nur, wenn er älter ist als der Ordner. Das ist
# dasselbe, was xdg-icon-resource ohne --noupdate selbst tut.
# Fehlt der Ordner, ist das kein Fehler.
[ -d "$HICOLOR" ] && touch "$HICOLOR" || true

# 6. Eintrag im Anwendungsmenü
#    Die Datei heißt wie die Anwendungskennung (0.2.12, C9; seit 0.3.7
#    de.f43.Crosswalk) – nur so ordnet die Shell das Fenster dem
#    Eintrag zu, wenn es über das Leistensymbol geöffnet wird (D-Bus,
#    keine Startbenachrichtigung). StartupWMClass deckt X11 ab. Alte
#    Einträge früherer Versionen (crosswalk.desktop bis 0.2.11,
#    org.crosswalk.Crosswalk.desktop 0.2.12–0.3.6) werden entfernt,
#    damit der Eintrag im Menü nicht doppelt steht.
mkdir -p "$HOME/.local/share/applications"
rm -f "$HOME/.local/share/applications/crosswalk.desktop"
rm -f "$HOME/.local/share/applications/org.crosswalk.Crosswalk.desktop"
cat > "$HOME/.local/share/applications/de.f43.Crosswalk.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Crosswalk
Comment=Sichert deine Dateien auf dem Netzlaufwerk
Comment[en]=Backs up your files on the network drive
Comment[fr]=Sauvegarde vos fichiers sur le lecteur réseau
Comment[es]=Guarda tus archivos en la unidad de red
Exec=$BIN_DIR/crosswalk --show
Icon=de.f43.Crosswalk
Terminal=false
Categories=Utility;FileTools;
Keywords=synology;sync;backup;
StartupNotify=true
StartupWMClass=de.f43.Crosswalk
EOF

# 7. Autostart beim Anmelden (0.3.7, E2: Datei heißt wie die Kennung;
#    Altbestand unter dem bisherigen Namen wird entfernt, damit
#    Crosswalk nach der nächsten Anmeldung genau einmal startet).
mkdir -p "$HOME/.config/autostart"
rm -f "$HOME/.config/autostart/crosswalk.desktop"
cat > "$HOME/.config/autostart/de.f43.Crosswalk.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Crosswalk
Comment=Sichert deine Dateien auf dem Netzlaufwerk
Comment[en]=Backs up your files on the network drive
Comment[fr]=Sauvegarde vos fichiers sur le lecteur réseau
Comment[es]=Guarda tus archivos en la unidad de red
Exec=$BIN_DIR/crosswalk --hidden
Icon=de.f43.Crosswalk
Terminal=false
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=3
EOF

update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

echo ""
VERSION=$(grep -oP '__version__ = "\K[^"]+' "$APP_DIR/app/crosswalk/__init__.py" 2>/dev/null || echo "?")
echo "==> Fertig! Crosswalk $VERSION ist installiert."
echo "    • Eine zuvor laufende Instanz wurde für die Installation beendet."
echo "    • Start:      jetzt über das Anwendungsmenü („Crosswalk“) oder: crosswalk --show"
echo "    • Autostart:  aktiv – läuft nach der nächsten Anmeldung automatisch"
echo "    • Einrichten: Der Assistent führt beim ersten Start hindurch, später im Reiter „Einstellungen“."
