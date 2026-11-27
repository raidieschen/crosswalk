# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""GTK-freies Modell des Wiederherstellungs-Baums (0.3.4).

Befund: Beim schnellen Auf- und Zuklappen stürzte Crosswalk ab – ein
spät eintreffendes Ladeergebnis setzte die Kinder eines Ordners ein,
dessen Zeile gar nicht mehr in der Liste stand; beim erneuten
Aufklappen wurden dieselben Zeilen ein zweites Mal eingefügt und die
GTK-Liste geriet durcheinander (Segfault im Hauptfaden).

Festlegung (Arbeitsauftrag 0.3.4): Welche Zeilen in welcher
Reihenfolge sichtbar sind, entscheidet allein dieses Modell. Die
Oberfläche hält kein eigenes Auf-/Zu-Wissen mehr, sondern gleicht
ihre Liste nach jeder Änderung mit ``sichtbar()`` ab.

Das Modell importiert bewusst kein GTK – die Abnahmetests prüfen es
in einem Prozess ohne ``gi``.

Schlüssel sind beliebige hashbare Werte (die Oberfläche nimmt
``(typ, rel)``). Ein Kind ist ``(schluessel, aufklappbar)``;
``aufklappbar`` ist True für Ordner, False für Dateien.
"""
from __future__ import annotations

__all__ = ["BaumModell", "leer_schluessel"]


def leer_schluessel(schluessel):
    """Schlüssel der Infozeile „(leer)" eines leeren Ordners."""
    return ("leer", schluessel)


class BaumModell:
    """Zustand des Baums: offen/geschlossen, geladen, im Laden.

    Drei Mengen je bekanntem Ordner: ``_offen`` (aufgeklappt),
    ``_geladen`` (Kinder liegen vor), ``_laedt`` (Laden unterwegs).
    ``_ordnung`` merkt sich je Ordner die gelieferte Reihenfolge der
    Kinder; ``_aufklappbar`` ob ein Schlüssel ein Ordner ist.
    """

    def __init__(self) -> None:
        self.setze_wurzel([])

    # ------------------------------------------------------- Zustand
    def setze_wurzel(self, eintraege) -> None:
        """Neu einlesen: setzt **alles** zurück – kein Ordner offen,
        nichts geladen, nichts im Laden. ``eintraege`` ist die Liste
        ``(schluessel, aufklappbar)`` der Wurzelebene."""
        self._wurzel = [s for s, _a in eintraege]
        self._aufklappbar = {s: bool(a) for s, a in eintraege}
        self._ordnung: dict = {}
        self._offen: set = set()
        self._geladen: set = set()
        self._laedt: set = set()

    def aufklappen(self, schluessel) -> bool:
        """Markiert den Ordner als offen. True genau dann, wenn jetzt
        geladen werden muss (noch nicht geladen, kein Laden unterwegs).
        Dateien und unbekannte Schlüssel: False, keine Wirkung."""
        if not self._aufklappbar.get(schluessel, False):
            return False
        self._offen.add(schluessel)
        if schluessel in self._geladen or schluessel in self._laedt:
            return False
        self._laedt.add(schluessel)
        return True

    def zuklappen(self, schluessel) -> None:
        """Markiert als geschlossen. Geladene Kinder bleiben im
        Speicher; ein laufendes Laden läuft weiter."""
        self._offen.discard(schluessel)

    def kinder_geladen(self, schluessel, kinder) -> None:
        """Nimmt das Ladeergebnis entgegen – **nur**, wenn für diesen
        Ordner ein Laden unterwegs ist. Späte Ergebnisse nach
        ``setze_wurzel``, doppelte Bescheide und unbekannte Schlüssel
        werden verworfen. Eine leere Liste hinterlegt die Infozeile
        ``leer_schluessel(schluessel)``."""
        if schluessel not in self._laedt:
            return
        self._laedt.discard(schluessel)
        self._geladen.add(schluessel)
        if not kinder:
            leer = leer_schluessel(schluessel)
            self._ordnung[schluessel] = [leer]
            self._aufklappbar[leer] = False
            return
        self._ordnung[schluessel] = [s for s, _a in kinder]
        for s, a in kinder:
            self._aufklappbar[s] = bool(a)

    def ist_aufgeklappt(self, schluessel) -> bool:
        return schluessel in self._offen

    # ------------------------------------------------------- Ansicht
    def sichtbar(self) -> list:
        """Die sichtbaren Schlüssel in Anzeigereihenfolge: Kinder
        stehen direkt hinter ihrem Ordner und nur, wenn dieser **und
        alle seine Vorfahren** offen und geladen sind. Kein Schlüssel
        kommt doppelt vor."""
        raus: list = []

        def zweig(schluessel) -> None:
            raus.append(schluessel)
            if schluessel in self._offen and schluessel in self._geladen:
                for kind in self._ordnung.get(schluessel, ()):  # noqa: B007
                    zweig(kind)

        for s in self._wurzel:
            zweig(s)
        return raus
