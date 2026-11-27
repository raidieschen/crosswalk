#!/usr/bin/env python3
# Leisten-Nachweis 0.3.2: fährt den Treiber je Sprache unter
# xvfb-run + dbus-run-session und prüft Menü, Statuszeile, Tooltip
# und den Pause/Fortsetzen-Wechsel gegen die Erwartungswerte.
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PAKET = Path(__file__).resolve().parents[2]
TREIBER = Path(__file__).resolve().parent / "treiber_leiste.py"
ZIEL = Path(sys.argv[1] if len(sys.argv) > 1
            else Path(__file__).resolve().parent / "nachweis-leiste.txt")

ERWARTET = {
    "de": {
        "knopf": "Jetzt sichern",
        "laufend": ("Crosswalk: Sicherung läuft", "Sicherung läuft"),
        "ausstehend3": "Crosswalk: 3 Dateien ausstehend",
        "pausiert": ("Crosswalk: Die Sicherung ist pausiert.",
                     "Fortsetzen"),
        "einzahl": "Crosswalk: 1 Datei ausstehend",
    },
    "en": {
        "knopf": "Back up now",
        "laufend": ("Crosswalk: Backup in progress", "Backup in progress"),
        "ausstehend3": "Crosswalk: 3 files pending",
        "pausiert": ("Crosswalk: The backup is paused.", "Resume"),
        "einzahl": "Crosswalk: 1 file pending",
    },
    "fr": {
        "knopf": "Sauvegarder maintenant",
        "laufend": ("Crosswalk : Sauvegarde en cours",
                    "Sauvegarde en cours"),
        "ausstehend3": "Crosswalk : 3 fichiers en attente",
        "pausiert": ("Crosswalk : La sauvegarde est en pause.",
                     "Reprendre"),
        "einzahl": "Crosswalk : 1 fichier en attente",
    },
    "es": {
        "knopf": "Hacer copia ahora",
        "laufend": ("Crosswalk: Copia de seguridad en curso",
                    "Copia de seguridad en curso"),
        "ausstehend3": "Crosswalk: 3 archivos pendientes",
        "pausiert": ("Crosswalk: La copia de seguridad está en pausa.",
                     "Reanudar"),
        "einzahl": "Crosswalk: 1 archivo pendiente",
    },
}

bericht = []
ok_gesamt = 0
fehler = []


def pruefe(sprache, was, ist, soll):
    global ok_gesamt
    if ist == soll:
        bericht.append(f"  [OK] {was}: {ist}")
        ok_gesamt += 1
    else:
        bericht.append(f"  [ABWEICHUNG] {was}: ist {ist!r}, soll {soll!r}")
        fehler.append(f"{sprache}: {was}")


for sprache, soll in ERWARTET.items():
    home = Path(tempfile.mkdtemp(prefix=f"crosswalk-leiste-{sprache}-"))
    konf = home / ".config" / "crosswalk"
    konf.mkdir(parents=True)
    (konf / "config.json").write_text(
        json.dumps({"sprache": sprache}), encoding="utf-8")
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["PYTHONPATH"] = str(PAKET)
    env.pop("LANGUAGE", None)
    aus = subprocess.run(
        ["xvfb-run", "-a", "dbus-run-session", "--",
         "/usr/bin/python3", str(TREIBER)],
        capture_output=True, text=True, env=env, timeout=180)
    text = "\n".join(z for z in aus.stdout.splitlines()
                     if not z.startswith("SpiRegistry daemon"))
    if aus.returncode != 0:
        bericht.append(f"## {sprache}: Treiber rc={aus.returncode}\n"
                       f"{aus.stderr[-800:]}")
        fehler.append(f"{sprache}: Treiber rc={aus.returncode}")
        continue

    bericht.append(f"########## Sprache: {sprache} ##########")
    bericht.append(text.rstrip())

    zeilen = text.splitlines()
    menue = [z.strip() for z in zeilen
             if not z.startswith(("==", "zeile:", "tooltip:", "pause:"))
             and z.strip()]
    status_bloecke = []
    akt = None
    for z in zeilen:
        if z.startswith("== STATUS"):
            akt = {"kopf": z}
            status_bloecke.append(akt)
        elif akt is not None and z.startswith(("zeile:", "tooltip:",
                                               "pause:")):
            akt[z.split(":", 1)[0]] = z.split(":", 1)[1].strip()

    pruefe(sprache, "Knopf im Menü",
           soll["knopf"] if soll["knopf"] in menue
           else " | ".join(menue), soll["knopf"])
    laufend = status_bloecke[1]
    pruefe(sprache, "Statuszeile laufend", laufend.get("zeile"),
           soll["laufend"][0])
    pruefe(sprache, "Tooltip laufend", laufend.get("tooltip"),
           soll["laufend"][1])
    pruefe(sprache, "Statuszeile 3 ausstehend",
           status_bloecke[2].get("zeile"), soll["ausstehend3"])
    einzahl = status_bloecke[3]
    pruefe(sprache, "Einzahl ausstehend", einzahl.get("zeile"),
           soll["einzahl"])
    pruefe(sprache, "Pause/Fortsetzen-Umschaltung sichtbar",
           einzahl.get("pause"), soll["pausiert"][1])
    pausiert = status_bloecke[4]
    pruefe(sprache, "Statuszeile pausiert", pausiert.get("zeile"),
           soll["pausiert"][0])
    pruefe(sprache, "Pause-Label pausiert", pausiert.get("pause"),
           soll["pausiert"][1])

gesamt = sum(1 for z in bericht if "[OK]" in z or "[ABWEICHUNG]" in z)
bericht.append("")
bericht.append(f"ERGEBNIS: {ok_gesamt}/{gesamt} OK – "
               + ("ALLE SPRACHEN OK" if not fehler
                  else "ABWEICHUNGEN: " + "; ".join(fehler)))
ZIEL.write_text("\n".join(bericht) + "\n", encoding="utf-8")
print("\n".join(bericht[-3:]))
sys.exit(1 if fehler else 0)
