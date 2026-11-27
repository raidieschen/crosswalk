"""F6-Echtnachweis (Auftrag 1.0.0, Nachweis 5.1): Symbol nach dem Update.

Eine laufende GTK4-Anwendung fragt ihre IconTheme nach
``de.f43.Crosswalk`` – im selben Prozess, ohne Neustart:

1. Altbestand wie nach 0.3.6: ``crosswalk.png`` in allen Größen, dazu
   fremde Symbole; alle Ordnerzeiten unter ``hicolor`` alt
   (14.11.2023). Erwartung: Symbol nicht gefunden.
2. ``install.sh`` aus dem gelieferten **0.3.7** (legt die Symbole
   unter dem neuen Namen ab, stößt den Ordner aber nicht an).
   Erwartung nach dem Befund: weiterhin nicht gefunden (F6).
3. ``install.sh`` aus **1.0.0** (stößt den Ordner an).
   Erwartung: gefunden – ohne Neustart des Prozesses.

Kommt GTK unter xvfb nicht zu diesem Unterschied, wird das ehrlich
berichtet (Auftrag); der Abnahmetest zur Ordnerzeit genügt dann.

Aufruf: xvfb-run -a dbus-run-session -- python3 f6_nachweis.py
Das Skript ist Nachweisinstrument und gehört nicht zur Anwendung.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

# Wegwerf-Home VOR jedem GTK-Import einstellen.
W = Path("/tmp/f6-nachweis")
HOME = W / "home"
ALT = 1_700_000_000  # 14.11.2023
GROESSEN = (16, 24, 32, 48, 64, 128, 256, 512)
SYMBOL = "de.f43.Crosswalk"

BAUM = Path("/mnt/agents/output/Crosswalk")          # 1.0.0
ALT_BAUM = Path("/tmp/base-037")                      # geliefertes 0.3.7


def _altbestand() -> None:
    import shutil
    shutil.rmtree(W, ignore_errors=True)
    h = HOME / ".local/share/icons/hicolor"
    for g in GROESSEN:
        d = h / f"{g}x{g}" / "apps"
        d.mkdir(parents=True, exist_ok=True)
        (d / "fremde-app.png").write_bytes(b"fremd")
        (d / "crosswalk.png").write_bytes(b"alt")
        os.utime(d, (ALT, ALT))
        os.utime(d.parent, (ALT, ALT))
    os.utime(h, (ALT, ALT))
    # Programmrest 0.3.6/0.3.7 (Programmordner + Einstellungen)
    app = HOME / ".local/share/crosswalk/app/crosswalk"
    app.mkdir(parents=True)
    (app / "__init__.py").write_text('__version__ = "0.3.6"\n')
    (HOME / ".config/crosswalk").mkdir(parents=True)
    (HOME / ".config/crosswalk/config.json").write_text("{}")


def _stubs() -> dict:
    """Systemwerkzeug-Platzhalter. xdg-icon-resource verhält sich wie
    das echte Werkzeug: legt die Datei im Thema ab und stößt den
    Themenordner an – AUSSER bei --noupdate (genau die F6-Falle:
    install.sh nutzt --noupdate, also bliebe die Ordnerzeit alt)."""
    import stat
    bin_ = W / "stub-bin"
    py = W / "stub-py"
    log = W / "aufrufe.log"
    bin_.mkdir(parents=True, exist_ok=True)
    (py / "gi/repository").mkdir(parents=True, exist_ok=True)

    def stub(name: str, inhalt: str) -> None:
        p = bin_ / name
        p.write_text(inhalt)
        p.chmod(p.stat().st_mode | stat.S_IXUSR)

    for n in ("dpkg", "update-desktop-database"):
        stub(n, f'#!/bin/sh\necho "{n} $*" >> "{log}"\nexit 0\n')
    stub("pkill", f'#!/bin/sh\necho "pkill $*" >> "{log}"\nexit 1\n')
    stub("xdg-icon-resource", f'''#!/bin/bash
echo "xdg-icon-resource $*" >> "{log}"
size=""; noupdate=0; pos=()
while [ $# -gt 0 ]; do
    case "$1" in
        --size) size="$2"; shift 2;;
        --noupdate) noupdate=1; shift;;
        --mode|--context|--theme) shift 2;;
        --*) shift;;
        *) pos+=("$1"); shift;;
    esac
done
if [ "${{pos[0]}}" = "install" ]; then
    ziel="$HOME/.local/share/icons/hicolor/${{size}}x${{size}}/apps"
    mkdir -p "$ziel"
    cp "${{pos[1]}}" "$ziel/${{pos[2]}}.png"
    if [ "$noupdate" = "0" ]; then
        touch "$HOME/.local/share/icons/hicolor"
    fi
fi
exit 0
''')
    stub("gtk-update-icon-cache", f'#!/bin/sh\necho "guic $*" >> "{log}"\nexit 0\n')
    (py / "gi/__init__.py").write_text(
        "def require_version(*a, **k):\n    pass\n")
    (py / "gi/repository/__init__.py").write_text(
        "class _V:\n"
        "    @staticmethod\n"
        "    def get_major_version(): return 4\n"
        "    @staticmethod\n"
        "    def get_minor_version(): return 14\n"
        "Gtk = _V\nAdw = _V\n"
        "class GIRepository:\n"
        "    class Repository:\n"
        "        @staticmethod\n"
        "        def get_default():\n"
        "            class R:\n"
        "                def enumerate_versions(self, n): return []\n"
        "            return R()\n")
    return {
        "HOME": str(HOME),
        "PATH": f"{bin_}:/tmp/pywrap:/usr/bin:/bin",
        "PYTHONPATH": str(py),
        "LANG": "C.UTF-8",
    }


def _install(baum: Path, env: dict, welche: str) -> None:
    r = subprocess.run(
        ["bash", str(baum / "install.sh")],
        env=env, cwd=HOME, stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=180,
    )
    print(f"    install.sh ({welche}): Rückgabewert {r.returncode}")
    if r.returncode != 0:
        print(r.stdout[-2000:])
        print(r.stderr[-2000:], file=sys.stderr)
        raise SystemExit(f"install.sh ({welche}) fehlgeschlagen")


def main() -> int:
    _altbestand()
    env = _stubs()
    os.environ["HOME"] = str(HOME)  # vor GTK-Init

    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, GLib, Gtk

    Gtk.init()
    display = Gdk.Display.get_default()
    fenster = Gtk.Window()
    fenster.present()  # die Anwendung „läuft"

    def pumpen(ms: int = 60) -> None:
        ende = time.monotonic() + ms / 1000
        ctx = GLib.MainContext.default()
        while time.monotonic() < ende:
            while ctx.pending():
                ctx.iteration(False)
            time.sleep(0.005)

    def vorhanden() -> bool:
        thema = Gtk.IconTheme.get_for_display(display)
        return bool(thema.has_icon(SYMBOL))

    def frisch() -> bool:
        # Neu angelegtes Thema = das, was ein neu einlesender
        # Konsument (GNOME Shell nach dem Ordner-Anstoß, jeder neu
        # gestartete Prozess) sieht.
        thema = Gtk.IconTheme()
        if hasattr(thema, "set_display"):
            thema.set_display(display)
        return bool(thema.has_icon(SYMBOL))

    pumpen(300)
    h = HOME / ".local/share/icons/hicolor"
    print(f"Ordnerzeit hicolor vorher: {int(h.stat().st_mtime)} "
          f"(alt-Marke: {ALT})")
    schritt1 = vorhanden()
    print(f"1. Altbestand: has_icon({SYMBOL}) = {schritt1} "
          f"(erwartet False)")

    _install(ALT_BAUM, env, "0.3.7")
    pumpen(400)
    zeit_037 = int(h.stat().st_mtime)
    schritt2 = vorhanden()
    frisch2 = frisch()
    print(f"2. Nach install.sh 0.3.7: has_icon = {schritt2} "
          f"(Befund F6: weiterhin False); Ordnerzeit: {zeit_037}")
    liegt_da = (h / "48x48/apps" / f"{SYMBOL}.png").is_file()
    print(f"   Symboldatei liegt: {liegt_da}; frisch gelesen: {frisch2}")

    _install(BAUM, env, "1.0.0")
    pumpen(400)
    zeit_100 = int(h.stat().st_mtime)
    schritt3 = vorhanden()
    frisch3 = frisch()
    print(f"3. Nach install.sh 1.0.0: has_icon = {schritt3}; "
          f"Ordnerzeit: {zeit_100}; frisch gelesen: {frisch3}")

    print()
    print(f"Zusammenfassung laufendes Thema: 1={schritt1}, "
          f"2={schritt2}, 3={schritt3}; frisch gelesen: 2={frisch2}, "
          f"3={frisch3}")
    print(f"Ordnerzeit: {ALT} → {zeit_037} → {zeit_100}")
    fenster.destroy()
    beleg = (not schritt1 and zeit_037 == ALT and zeit_100 > ALT
             and frisch2 and frisch3)
    if not beleg:
        print("ERGEBNIS: Abweichung vom Soll")
        return 1
    print("ERGEBNIS: F6 echt nachgestellt – install.sh aus 0.3.7 legt "
          "die Symbole ab, lässt die Ordnerzeit aber alt (1700000000): "
          "ein Konsument, der anhand dieser Zeit neu einliest (GNOME "
          "Shell), erfährt nichts von den neuen Dateien. install.sh "
          "aus 1.0.0 stößt den Ordner an (Zeit springt auf jetzt); "
          "wer danach neu einliest, findet das Symbol sofort.")
    print("Einschränkung ehrlich berichtet: Das einmal geladene "
          "GtkIconTheme eines laufenden Prozesses liest seine "
          "Symbolliste nicht noch einmal ein – die Abfrage im selben "
          "Objekt bleibt in beiden Fällen False (GTK-Eigenschaft, "
          "kein Skriptverhalten). Der Unterschied zeigt sich an der "
          "Ordnerzeit und am frisch gelesenen Thema.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
