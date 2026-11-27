#!/usr/bin/env bash
# Umzug-Nachweis 0.3.7 (Nachweis 5.1): install.sh in einem Wegwerf-Home
# mit Altbestand aus 0.3.6 (Menü alt+neu, Autostart, Symbole,
# Programmordner, Einstellungen, Datenbank). Systemwerkzeuge sind
# Platzhalter wie in der Abnahme-Umgebung (test_abnahme_installation).
set -euo pipefail

W=/tmp/umzug-037
rm -rf "$W"; HOME_TEST="$W/home"; BIN="$W/stub-bin"; PY="$W/stub-py"
mkdir -p "$HOME_TEST/Dokumente" "$BIN" "$PY/gi/repository"
LOG="$W/aufrufe.log"

# --- Platzhalter-Systemwerkzeuge (Verhalten wie in der Abnahme) ------
for n in dpkg update-desktop-database; do
  printf '#!/bin/sh\necho "%s $*" >> "%s"\nexit 0\n' "$n" "$LOG" > "$BIN/$n"; chmod +x "$BIN/$n"
done
# pkill: „kein Prozess" (exit 1) – darf das Skript nicht abbrechen.
printf '#!/bin/sh\necho "pkill $*" >> "%s"\nexit 1\n' "$LOG" > "$BIN/pkill"; chmod +x "$BIN/pkill"
# gtk-update-icon-cache: verweigert Ziel ohne index.theme (wie Abnahme).
cat > "$BIN/gtk-update-icon-cache" <<EOF
#!/bin/sh
ziel=""; for a in "\$@"; do case "\$a" in -*) ;; *) ziel="\$a";; esac; done
if [ -f "\$ziel/index.theme" ]; then echo "gtk-update-icon-cache MIT-INDEX \$*" >> "$LOG"
else echo "VERBOTEN gtk-update-icon-cache OHNE-INDEX \$*" >> "$LOG"; fi
exit 0
EOF
chmod +x "$BIN/gtk-update-icon-cache"
# xdg-icon-resource: verweigert Namen ohne Herstellerkürzel (Bindestrich)
# ohne --novendor; ohne --mode user: Fehler (wie Abnahme).
cat > "$BIN/xdg-icon-resource" <<'EOF'
#!/bin/sh
echo "xdg-icon-resource $*" >> "/tmp/umzug-037/aufrufe.log"
mode=""; novendor=""; size=""; aktion="$1"; shift
while [ $# -gt 0 ]; do
  case "$1" in
    --mode) mode="$2"; shift 2;; --novendor) novendor=1; shift;;
    --size) size="$2"; shift 2;; --context|--theme) shift 2;; --noupdate) shift;;
    *) break;;
  esac
done
[ "$aktion" = "forceupdate" ] && exit 0
if [ "$mode" != "user" ]; then echo "VERBOTEN xdg-icon-resource ohne --mode user" >> "/tmp/umzug-037/aufrufe.log"; exit 1; fi
if [ "$aktion" = "install" ]; then
  datei="$1"; name="${2:-$(basename "$1" .png")}"
  case "$name" in *-*) ;; *) [ -n "$novendor" ] || exit 1;; esac
  d="$HOME/.local/share/icons/hicolor/${size}x${size}/apps"; mkdir -p "$d" && cp "$datei" "$d/$name.png"
elif [ "$aktion" = "uninstall" ]; then
  name="$1"; case "$name" in *-*) ;; *) [ -n "$novendor" ] || exit 1;; esac
  rm -f "$HOME/.local/share/icons/hicolor/${size}x${size}/apps/$name.png"
fi
exit 0
EOF
chmod +x "$BIN/xdg-icon-resource"
# gi-Platzhalter für den Selbsttest in install.sh
printf 'def require_version(*a, **k):\n    pass\n' > "$PY/gi/__init__.py"
cat > "$PY/gi/repository/__init__.py" <<'EOF'
class _V:
    @staticmethod
    def get_major_version(): return 4
    @staticmethod
    def get_minor_version(): return 14
Gtk = _V
Adw = _V
class GIRepository:
    class Repository:
        @staticmethod
        def get_default():
            class R:
                def enumerate_versions(self, n): return []
            return R()
EOF

# --- Altbestand 0.3.6 (wie _altbestand der Abnahme) -------------------
APPS="$HOME_TEST/.local/share/applications"; AUTO="$HOME_TEST/.config/autostart"
mkdir -p "$APPS" "$AUTO"
printf '[Desktop Entry]\nType=Application\nName=Crosswalk\nIcon=crosswalk\nStartupWMClass=org.crosswalk.Crosswalk\n' > "$APPS/org.crosswalk.Crosswalk.desktop"
printf '[Desktop Entry]\nType=Application\nName=Crosswalk\n' > "$APPS/crosswalk.desktop"
printf '[Desktop Entry]\nName=Fremd\n' > "$APPS/fremd.desktop"
printf '[Desktop Entry]\nType=Application\nName=Crosswalk\nExec=crosswalk --hidden\nIcon=crosswalk\n' > "$AUTO/crosswalk.desktop"
printf '[Desktop Entry]\nName=Fremd\n' > "$AUTO/fremd.desktop"
for g in 16 48 256; do
  d="$HOME_TEST/.local/share/icons/hicolor/${g}x${g}/apps"; mkdir -p "$d"; printf 'alt' > "$d/crosswalk.png"
done
printf 'alt' > "$HOME_TEST/.local/share/icons/crosswalk.png"
mkdir -p "$HOME_TEST/.local/share/crosswalk/app/crosswalk"
printf '__version__ = "0.3.6"  # ALTBESTAND\n' > "$HOME_TEST/.local/share/crosswalk/app/crosswalk/__init__.py"
mkdir -p "$HOME_TEST/.config/crosswalk"
printf '{"target": "/mnt/nas"}' > "$HOME_TEST/.config/crosswalk/config.json"
printf 'DATENBANK' > "$HOME_TEST/.local/share/crosswalk/state.db"

echo "===== VORHER ====="
echo "--- applications/:"; ls "$APPS"
echo "--- autostart/:"; ls "$AUTO"
echo "--- hicolor/*/apps/ + lose:"; find "$HOME_TEST/.local/share/icons" -type f | sort

# --- Installation -----------------------------------------------------
cd "$HOME_TEST"
set +e
env -i HOME="$HOME_TEST" PATH="$BIN:/tmp/pywrap:/usr/bin:/bin" PYTHONPATH="$PY" LANG=C.UTF-8 \
  bash /mnt/agents/output/Crosswalk/install.sh > "$W/install-ausgabe.txt" 2>&1
rc=$?
set -e
echo "install.sh Rückgabewert: $rc"

echo "===== NACHHER ====="
echo "--- applications/:"; ls "$APPS"
echo "--- autostart/:"; ls "$AUTO"
echo "--- hicolor/*/apps/ + lose:"; find "$HOME_TEST/.local/share/icons" -type f | sort
echo "--- Menüeintrag neu:"; cat "$APPS/de.f43.Crosswalk.desktop"
echo "--- Autostart neu:"; cat "$AUTO/de.f43.Crosswalk.desktop"
echo "--- Einstellungen/Datenbank unangetastet?"
cat "$HOME_TEST/.config/crosswalk/config.json"; echo
cat "$HOME_TEST/.local/share/crosswalk/state.db"; echo
echo "--- pkill-Aufrufe:"; grep pkill "$LOG" || true
echo "--- Verbotene Aufrufe:"; grep "^VERBOTEN" "$LOG" || echo "(keine)"
