#!/usr/bin/env bash
# Crosswalk entfernen. Konfiguration und Logs bleiben erhalten,
# damit bei einer Neuinstallation alles wieder da ist.
set -euo pipefail

echo "==> Entferne Crosswalk …"
# Laufende Prozesse beenden (Haupt-App und seit 2.0 der Tray-Prozess)
pkill -f "crosswalk.gui.tray" 2>/dev/null || true
pkill -f "python3 -m crosswalk" 2>/dev/null || true
# Autostart: aktueller Name (0.3.7, E2) und alter Name früherer
# Versionen – beide entfernen.
rm -f "$HOME/.config/autostart/de.f43.Crosswalk.desktop"
rm -f "$HOME/.config/autostart/crosswalk.desktop"
# Menüeintrag: aktueller Name (0.3.7) und beide alte Namen früherer
# Versionen (0.2.12–0.3.6 bzw. bis 0.2.11) – alle entfernen.
rm -f "$HOME/.local/share/applications/de.f43.Crosswalk.desktop"
rm -f "$HOME/.local/share/applications/org.crosswalk.Crosswalk.desktop"
rm -f "$HOME/.local/share/applications/crosswalk.desktop"
# Icons (0.2.7, Teil 1; 0.3.7: neuer Name wie die Kennung): nur die
# eigenen Dateien, je Größe einzeln. Die lose Kopie älterer Versionen
# (1e) gleich mit.
rm -f "$HOME/.local/share/icons/crosswalk.png" \
      "$HOME/.local/share/icons/de.f43.Crosswalk.png"
HICOLOR="$HOME/.local/share/icons/hicolor"
for g in 16 24 32 48 64 128 256 512; do
    rm -f "$HICOLOR/${g}x${g}/apps/crosswalk.png" \
          "$HICOLOR/${g}x${g}/apps/de.f43.Crosswalk.png"
    # 1f: höchstens die eigenen Größenordner, und nur wenn sie leer
    # sind – kein pauschales „leere Ordner löschen" über den ganzen
    # hicolor-Baum mehr, das erwischte auch fremde Ordner.
    rmdir --ignore-fail-on-non-empty \
        "$HICOLOR/${g}x${g}/apps" "$HICOLOR/${g}x${g}" 2>/dev/null || true
done
# F6 (1.0.0): Den Themenordner anstoßen, nachdem die eigenen Symbole
# entfernt sind – laufende Programme lesen das Thema nur neu ein, wenn
# sich die Änderungszeit des Ordners ändert. Fehlt der Ordner, ist das
# kein Fehler.
[ -d "$HICOLOR" ] && touch "$HICOLOR" || true
# 1d: Altlast aus 0.2.2–0.2.6 beseitigen – nur mit exakt passender
# Prüfsumme, fremde index.theme wird nie angefasst.
ALTLAST_SHA256="380e464acd07db275df8bbbdb21754ebb76e89ad3c024e4e0b2bbaf8b24e55b6"
if [ -f "$HICOLOR/index.theme" ]; then
    altlast_summe=$(sha256sum "$HICOLOR/index.theme" 2>/dev/null | cut -d' ' -f1 || true)
    if [ "$altlast_summe" = "$ALTLAST_SHA256" ]; then
        echo "==> Entferne fehlerhafte index.theme aus Crosswalk 0.2.2–0.2.6"
        rm -f "$HICOLOR/index.theme" "$HICOLOR/icon-theme.cache"
    fi
fi
rm -f "$HOME/.local/bin/crosswalk"
rm -rf "$HOME/.local/share/crosswalk/venv"
rm -rf "$HOME/.local/share/crosswalk/app"

echo "==> Fertig."
echo "    Deine Einstellungen und Protokolle liegen noch unter:"
echo "    • ~/.config/crosswalk/"
echo "    • ~/.local/share/crosswalk/state.db, crosswalk.log"
echo "    Zum vollständigen Löschen:  rm -rf ~/.config/crosswalk ~/.local/share/crosswalk"
echo "    Deine Daten auf der Synology (inkl. Versionen & Papierkorb) bleiben unangetastet."
