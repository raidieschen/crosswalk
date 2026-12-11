"""Abnahmetests Crosswalk 1.0.7 – Selbst-Neustart nach Update – gestellt
vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden (Arbeitsauftrag
„Entwicklungsprozess“, Abschnitt 4). Hält der Entwickler einen Test für
falsch, begründet er das im Abnahmeprotokoll.

Bisher (README „Bekannte Grenzen“): Nach einem Paket-Update läuft die
alte Instanz bis zur nächsten Anmeldung weiter – Paketskripte dürfen
keine laufenden Programme beenden. Festlegung (Stefan, 10.12.2026):
Crosswalk startet sich nach einem Update selbst neu.

Neues Modul ``crosswalk/aktualisierung.py`` (ohne GTK):

  VERSION_DATEI = Path("/usr/lib/crosswalk/VERSION")
  STARTER       = "/usr/bin/crosswalk"
  PRUEF_TAKT    Sekunden zwischen zwei Prüfungen (1 … 60)
  installierte_version(pfad=VERSION_DATEI) -> str | None
  neustart_noetig(laufend, installiert) -> bool
  neustart_befehl(fenster_sichtbar) -> list[str]
  neustart_ausfuehren(befehl)          os.execv – ersetzt den Prozess
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import crosswalk

WURZEL = Path(__file__).resolve().parent.parent
APP = WURZEL / "crosswalk" / "gui" / "app.py"


def _modul():
    try:
        from crosswalk import aktualisierung
    except ImportError as exc:
        pytest.fail(f"crosswalk/aktualisierung.py fehlt: {exc}")
    return aktualisierung


def test_ohne_gtk_importierbar():
    code = ("import sys, crosswalk.aktualisierung; "
            "sys.exit(1 if any(m == 'gi' or m.startswith('gi.') "
            "for m in sys.modules) else 0)")
    r = subprocess.run([sys.executable, "-c", code], cwd=WURZEL,
                       capture_output=True, text=True)
    assert r.returncode == 0, f"lädt GTK/gi oder fehlt: {r.stderr[-400:]}"


def test_konstanten():
    a = _modul()
    assert a.VERSION_DATEI == Path("/usr/lib/crosswalk/VERSION")
    assert a.STARTER == "/usr/bin/crosswalk"
    assert 1 <= a.PRUEF_TAKT <= 60, "spätestens nach einer Minute neu starten"


def test_installierte_version(tmp_path):
    a = _modul()
    p = tmp_path / "VERSION"
    assert a.installierte_version(p) is None, "fehlende Datei → None"
    p.write_text("")
    assert a.installierte_version(p) is None, "leere Datei → None"
    p.write_text("1.2.3\n")
    assert a.installierte_version(p) == "1.2.3"


def test_neustart_noetig():
    a = _modul()
    assert a.neustart_noetig("1.0.7", "1.0.8") is True
    assert a.neustart_noetig("1.0.7", "1.0.7") is False
    assert a.neustart_noetig("1.0.7", None) is False, "ohne VERSION-Datei kein Neustart"
    assert a.neustart_noetig("1.0.7", "") is False


def test_neustart_befehl():
    a = _modul()
    assert a.neustart_befehl(True) == ["/usr/bin/crosswalk", "--show"]
    assert a.neustart_befehl(False) == ["/usr/bin/crosswalk", "--hidden"]


def test_neustart_ausfuehren(monkeypatch):
    a = _modul()
    aufrufe = []
    monkeypatch.setattr(a.os, "execv", lambda prog, args: aufrufe.append((prog, args)))
    a.neustart_ausfuehren(["/usr/bin/crosswalk", "--hidden"])
    assert aufrufe == [("/usr/bin/crosswalk", ["/usr/bin/crosswalk", "--hidden"])]


# ============================================================ App (statisch)
def _quelle() -> str:
    return APP.read_text(encoding="utf-8")


def _funktion(text: str, name: str) -> str:
    for k in ast.walk(ast.parse(text)):
        if isinstance(k, ast.FunctionDef) and k.name == name:
            return ast.get_source_segment(text, k) or ""
    pytest.fail(f"gui/app.py: Funktion {name} fehlt")


def test_app_prueft_regelmaessig_nur_im_paket():
    text = _quelle()
    assert "aktualisierung" in text, "gui/app.py nutzt crosswalk.aktualisierung nicht"
    assert "timeout_add_seconds" in text and "PRUEF_TAKT" in text, (
        "Regelmäßige Prüfung (GLib.timeout_add_seconds mit PRUEF_TAKT) fehlt")
    assert "laeuft_aus_paket" in text, "Nur aus dem Paket neu starten (laeuft_aus_paket)"


def test_kein_neustart_mitten_im_dialog():
    rumpf = _funktion(_quelle(), "_update_pruefen")
    assert "neustart_noetig" in rumpf
    assert "get_windows" in rumpf, (
        "Offene Assistenten/Dialoge abwarten (get_windows), dann neu starten")
    assert "Crosswalk wurde auf Version %s aktualisiert – starte neu." in rumpf, (
        "Protokollzeile zum Neustart fehlt")


def test_neustart_erst_nach_sauberem_ende():
    rumpf = _funktion(_quelle(), "run_app")
    a, b = rumpf.find("engine.stop()"), rumpf.find("neustart_ausfuehren(")
    assert a != -1 and b != -1 and a < b, (
        "Erst Sicherung sauber stoppen (engine.stop), dann neu starten")


def test_version_datei_im_paket(tmp_path):
    from test_abnahme_paket import _bauen, _dpkg_deb
    deb = _bauen(tmp_path / "dist")
    ziel = tmp_path / "inhalt"
    subprocess.run([_dpkg_deb(), "-x", str(deb), str(ziel)], check=True)
    datei = ziel / "usr/lib/crosswalk/VERSION"
    assert datei.is_file(), "usr/lib/crosswalk/VERSION fehlt im Paket"
    assert datei.read_text() == crosswalk.__version__ + "\n"
