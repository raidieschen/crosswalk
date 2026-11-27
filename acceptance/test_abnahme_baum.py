"""Abnahmetests Crosswalk 0.3.4 – Absturz im Wiederherstellungs-Baum –
gestellt vom Prüfer.

Diese Datei darf vom Entwickler NICHT verändert werden. Hält der
Entwickler einen Test für falsch, begründet er das im Abnahmeprotokoll.

Befund (Stefan 25.11.2026, absturz.log, 4× identisch): Segmentation
fault im GTK-Hauptfaden in ``pages.py _einfuegen_kinder``. Ursache: Ein
spät eintreffendes Ladeergebnis setzt Kinder eines Ordners ein, dessen
Zeile gar nicht mehr in der Liste steht (Elternordner inzwischen
zugeklappt). Beim erneuten Aufklappen werden dieselben Zeilen ein
zweites Mal eingefügt – die Liste von GTK gerät durcheinander.

Festlegung: Welche Zeilen in welcher Reihenfolge sichtbar sind,
entscheidet das GTK-freie Modell ``crosswalk.baum.BaumModell``. Die
Oberfläche gleicht die Liste nur noch mit ``sichtbar()`` ab.

Schlüssel sind beliebige hashbare Werte (die Oberfläche nimmt z. B.
``(typ, rel)``). Ein Kind ist ``(schluessel, aufklappbar)``.
"""
from __future__ import annotations

import importlib
import random
import subprocess
import sys
from pathlib import Path

import pytest

WURZEL = Path(__file__).resolve().parent.parent


def _modell():
    return importlib.import_module("crosswalk.baum").BaumModell()


def _leer(schluessel):
    return importlib.import_module("crosswalk.baum").leer_schluessel(schluessel)


def test_baum_ist_ohne_gtk_importierbar():
    code = ("import sys, crosswalk.baum; "
            "sys.exit(1 if any(m == 'gi' or m.startswith('gi.') "
            "for m in sys.modules) else 0)")
    erg = subprocess.run([sys.executable, "-c", code], cwd=WURZEL,
                         capture_output=True, text=True)
    assert erg.returncode == 0, erg.stderr[-400:]


def test_wurzel_und_aufklappen():
    m = _modell()
    m.setze_wurzel([("A", True), ("B", True), ("x.txt", False)])
    assert m.sichtbar() == ["A", "B", "x.txt"]
    assert m.aufklappen("A") is True, "erstes Aufklappen muss Laden anstoßen"
    assert m.ist_aufgeklappt("A")
    assert m.sichtbar() == ["A", "B", "x.txt"], "vor dem Laden keine Kinder"
    m.kinder_geladen("A", [("A/1", True), ("A/f", False)])
    assert m.sichtbar() == ["A", "A/1", "A/f", "B", "x.txt"]
    m.zuklappen("A")
    assert m.sichtbar() == ["A", "B", "x.txt"]
    assert m.aufklappen("A") is False, "zweites Aufklappen lädt nicht erneut"
    assert m.sichtbar() == ["A", "A/1", "A/f", "B", "x.txt"]


def test_doppelklick_waehrend_des_ladens_laedt_nur_einmal():
    m = _modell()
    m.setze_wurzel([("A", True)])
    assert m.aufklappen("A") is True
    m.zuklappen("A")
    assert m.aufklappen("A") is False, "Laden läuft schon"
    m.kinder_geladen("A", [("A/f", False)])
    assert m.sichtbar() == ["A", "A/f"]


def test_absturzfolge_von_stefan():
    """A auf, B (in A) auf – lädt –, A zu, Ergebnis für B kommt, A auf."""
    m = _modell()
    m.setze_wurzel([("A", True), ("C", True)])
    m.aufklappen("A")
    m.kinder_geladen("A", [("A/B", True), ("A/g", False)])
    assert m.aufklappen("A/B") is True
    m.zuklappen("A")
    m.kinder_geladen("A/B", [("A/B/1", False), ("A/B/2", False)])
    sicht = m.sichtbar()
    assert sicht == ["A", "C"], f"Kinder eines versteckten Ordners sichtbar: {sicht}"
    m.aufklappen("A")
    sicht = m.sichtbar()
    assert sicht == ["A", "A/B", "A/B/1", "A/B/2", "A/g", "C"], sicht
    assert len(sicht) == len(set(sicht))


def test_leerer_ordner_zeigt_eine_infozeile():
    m = _modell()
    m.setze_wurzel([("A", True)])
    m.aufklappen("A")
    m.kinder_geladen("A", [])
    assert m.sichtbar() == ["A", _leer("A")]
    m.zuklappen("A")
    assert m.sichtbar() == ["A"]


def test_spaetes_ergebnis_nach_neu_einlesen_wird_verworfen():
    m = _modell()
    m.setze_wurzel([("A", True)])
    m.aufklappen("A")
    m.setze_wurzel([("A", True), ("Z", True)])   # Neu einlesen
    m.kinder_geladen("A", [("A/alt", False)])    # Ergebnis des alten Laufs
    assert m.sichtbar() == ["A", "Z"]
    assert not m.ist_aufgeklappt("A")
    assert m.aufklappen("A") is True, "nach Neu einlesen muss neu geladen werden"


def test_unbekannter_oder_doppelter_ladebescheid_schadet_nicht():
    m = _modell()
    m.setze_wurzel([("A", True)])
    m.kinder_geladen("gibt-es-nicht", [("q", False)])
    m.aufklappen("A")
    m.kinder_geladen("A", [("A/1", False)])
    m.kinder_geladen("A", [("A/1", False), ("A/2", False)])  # zweiter Bescheid
    assert m.sichtbar() == ["A", "A/1"], m.sichtbar()


def test_zuklappen_einer_datei_oder_unbekannt_schadet_nicht():
    m = _modell()
    m.setze_wurzel([("A", True), ("f", False)])
    assert m.aufklappen("f") is False
    m.zuklappen("f")
    m.zuklappen("nix")
    assert m.aufklappen("nix") is False
    assert m.sichtbar() == ["A", "f"]


def _pruefe_invarianten(m, eltern: dict):
    sicht = m.sichtbar()
    assert len(sicht) == len(set(sicht)), f"Zeile doppelt: {sicht}"
    gesehen = set()
    for k in sicht:
        e = eltern.get(k)
        if e is not None:
            assert e in gesehen, f"{k} sichtbar, Elternteil {e} nicht davor"
            assert m.ist_aufgeklappt(e), f"{k} sichtbar, {e} zugeklappt"
        gesehen.add(k)


@pytest.mark.parametrize("saat", range(40))
def test_zufaellige_klickfolgen_mit_verspaeteten_ergebnissen(saat):
    """Wie schnelles Klicken: Auf/Zu und Neu einlesen in beliebiger
    Folge, Ladeergebnisse kommen verspätet und in beliebiger Reihenfolge."""
    rnd = random.Random(saat)
    baumdaten = {}

    def kinder_von(k):
        if k not in baumdaten:
            n = rnd.randint(0, 4)
            baumdaten[k] = [(f"{k}/{i}", rnd.random() < 0.6) for i in range(n)]
        return baumdaten[k]

    wurzeln = [(f"W{i}", True) for i in range(3)] + [("datei", False)]
    m = _modell()
    m.setze_wurzel(wurzeln)
    eltern: dict = {}
    offen: list = []          # ausstehende Ladeaufträge
    bekannt = [k for k, _a in wurzeln]
    for _schritt in range(300):
        wahl = rnd.random()
        if wahl < 0.45 and bekannt:
            k = rnd.choice(bekannt)
            if m.aufklappen(k):
                offen.append(k)
        elif wahl < 0.75 and bekannt:
            m.zuklappen(rnd.choice(bekannt))
        elif wahl < 0.97 and offen:
            k = offen.pop(rnd.randrange(len(offen)))
            kinder = kinder_von(k)
            for kk, _a in kinder:
                eltern[kk] = k
                if kk not in bekannt:
                    bekannt.append(kk)
            eltern[_leer(k)] = k
            m.kinder_geladen(k, kinder)
        else:
            m.setze_wurzel(wurzeln)      # Neu einlesen; alte Aufträge laufen weiter
        _pruefe_invarianten(m, eltern)
