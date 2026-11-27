# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Anzeigetexte, die über Variablen an die Oberfläche gehen (0.3.1).

Reine Funktionen ohne GTK-Abhängigkeit – so sind sie headless prüfbar
und können aus dem Fenster, dem Leisten-Prozess (GTK3) und den
Assistenten gleichermaßen gerufen werden. Die Übersetzung erfolgt zur
Laufzeit über :mod:`crosswalk.i18n`; die deutschen Texte sind mit
0.3.0 wortgleich (Ausnahmen: die neuen Einzahlformen von
``gesichert_werden_text`` und ``wiederherstellung_ergebnis``).

Befund P1 (Leistenmenü blieb deutsch): Der Leisten-Prozess aktivierte
die Sprache nie. ``leisten_statuszeile`` baut die Statuszeile jetzt
zentral; ``tray.main()`` ruft vor dem Aufbau ``i18n.aktivieren``.
"""
from __future__ import annotations

from .i18n import _, aktive_sprache, ngettext

#: Zustandsschlüssel der Engine für den ersten Abgleich (Vergleich
#: bleibt deutsch – die Engine liefert ihre Schlüssel immer deutsch).
INDIZIERUNG = "Erster Abgleich (Indizierung)"


def zahl(n: int) -> str:
    """Ganze Zahl mit Tausendertrennzeichen der aktiven Sprache
    (0.3.2): de/es „9.253", en „9,253", fr „9 253" (schmales
    geschütztes Leerzeichen U+202F)."""
    trenner = {"de": ".", "en": ",", "fr": "\u202f", "es": "."}.get(
        aktive_sprache(), ".")
    return f"{n:,}".replace(",", trenner) if trenner != "," else f"{n:,}"


def dezimal(x: float) -> str:
    """Dezimalzahl mit einer Nachkommastelle (0.3.2): Komma in
    de/fr/es, Punkt in en – „12,4" bzw. „12.4"."""
    text = f"{x:.1f}"
    return text if aktive_sprache() == "en" else text.replace(".", ",")


def groesse(n: int) -> str:
    """Größenangabe wie bisher ``human_size`` (dezimal /1000, eine
    Nachkommastelle), 0.3.2 sprachgerecht: Dezimalzeichen über
    :func:`dezimal`, „Byte/Bytes" über ``ngettext`` übersetzt;
    KB/MB/GB bleiben in allen Sprachen gleich."""
    wert = float(n)
    for einheit in ("Bytes", "KB", "MB", "GB"):
        if wert < 1000 or einheit == "GB":
            if einheit == "Bytes":
                anzahl = int(round(wert))
                return ngettext("{n} Byte", "{n} Bytes",
                                anzahl).format(n=anzahl)
            return f"{dezimal(wert)} {einheit}"
        wert /= 1000
    return ngettext("{n} Byte", "{n} Bytes", n).format(n=n)


def leisten_statuszeile(zustand: str, ausstehend: int) -> str:
    """Statuszeile des Leistenmenüs (Reihenfolge wie 0.3.0):

    laufende Indizierung schlägt die Zahl ausstehender Dateien, die
    wiederum den eigentlichen Zustandstext schlägt. Ein unbekannter
    Text (z. B. die Problemdateien-Meldung, die die App schon
    übersetzt schickt) geht unverändert durch – ``_()`` ist dann die
    Identität.
    """
    if zustand == INDIZIERUNG:
        text = _("Erster Abgleich läuft …")
    elif ausstehend > 0:
        text = ngettext("{anzahl} Datei ausstehend",
                        "{anzahl} Dateien ausstehend",
                        ausstehend).format(anzahl=ausstehend)
    else:
        text = _(zustand)
    return _("Crosswalk: {text}").format(text=text)


def problemdateien_text(anzahl: int) -> str:
    """Meldung der Leiste bei Dateien ohne Sicherung (0.2.9)."""
    return ngettext("{anzahl} Datei konnte nicht gesichert werden",
                    "{anzahl} Dateien konnten nicht gesichert werden",
                    anzahl).format(anzahl=anzahl)


def fortschritt_groessen(erledigt: int, gesamt: int) -> str:
    """„12,4 von 80 GB" – beide Werte in der Einheit des Gesamtwerts
    (0.2.8: eine gemeinsame Einheit, damit das Auge die Zahlen direkt
    vergleichen kann); erledigt mit einer Nachkommastelle, gesamt ohne
    „,0". 0.3.2: das Dezimalzeichen folgt über :func:`dezimal` der
    aktiven Sprache – übersetzt wird nur das Satzgerüst."""
    wert = float(gesamt)
    einheit = "GB"
    for kandidat in ("Bytes", "KB", "MB", "GB"):
        einheit = kandidat
        if wert < 1000 or kandidat == "GB":
            break
        wert /= 1000
    teiler = {"Bytes": 1, "KB": 1000, "MB": 1000**2, "GB": 1000**3}[einheit]
    if einheit == "Bytes":
        e_text, g_text = str(erledigt), str(gesamt)
    else:
        e_text = dezimal(erledigt / teiler)
        g_text = dezimal(gesamt / teiler)
        if g_text.endswith((",0", ".0")):
            g_text = g_text[:-2]
    return _("{erledigt} von {gesamt} {einheit}").format(
        erledigt=e_text, gesamt=g_text, einheit=einheit)


def ordner_oeffnen_fehler() -> str:
    """Standard-Meldung, wenn der Dateimanager nicht öffnet (0.3.1:
    wird erst beim Anzeigen ausgewertet, nicht beim Verpacken)."""
    return _("Konnte den Ordner nicht öffnen – "
             "ist das Netzlaufwerk verbunden?")


def datenbank_hinweis(programm: str | None) -> str:
    """Datenbank-Hinweis in der Wiederherstellung (3c/C2) – nennt das
    Programm beim lesbaren Namen, wenn es sich aus dem Dateiort
    bestimmen lässt."""
    if programm:
        return _(
            "Das ist eine Programm-Datenbank von „{programm}“. "
            "Crosswalk holt alle dazugehörigen Dateien gemeinsam "
            "zurück – „{programm}“ muss dabei geschlossen sein, "
            "sonst überschreibt das Programm den wiederhergestellten "
            "Stand sofort wieder.").format(programm=programm)
    return _(
        "Das ist eine Programm-Datenbank. Crosswalk holt alle "
        "dazugehörigen Dateien gemeinsam zurück – das Programm muss "
        "dabei geschlossen sein, sonst überschreibt es den "
        "wiederhergestellten Stand sofort wieder.")


def ueberwachung_erklaerung(zustand: str) -> str:
    """Klartext-Erklärung der eingeschränkten Überwachung (0c/0d) –
    je Fassung ein ganzer Text (keine zusammengesetzten Bruchstücke)."""
    if zustand == "ausgefallen":
        return _(
            "Linux begrenzt, wie viele Ordner ein Programm gleichzeitig "
            "beobachten darf. Diese Grenze ist auf deinem Rechner "
            "erreicht – mehrere Programme (z. B. Dateisuche oder andere "
            "Sicherungsprogramme) teilen sie sich.\n\n"
            "Die Sofort-Überwachung ist derzeit ganz aus. Crosswalk "
            "sichert weiterhin alles – neue Änderungen kommen "
            "spätestens nach 5 Minuten auf das Netzlaufwerk.\n\n"
            "Du kannst die Systemeinstellung einmalig anheben "
            "(Passwort nötig). Danach bemerkt Crosswalk jede Änderung "
            "wieder sofort.")
    return _(
        "Linux begrenzt, wie viele Ordner ein Programm gleichzeitig "
        "beobachten darf. Diese Grenze ist auf deinem Rechner "
        "erreicht – mehrere Programme (z. B. Dateisuche oder andere "
        "Sicherungsprogramme) teilen sie sich.\n\n"
        "Die Sofort-Überwachung ist teilweise aus. Crosswalk "
        "sichert weiterhin alles – Ordner ohne Sofort-Überwachung "
        "werden alle 5 Minuten geprüft.\n\n"
        "Du kannst die Systemeinstellung einmalig anheben "
        "(Passwort nötig). Danach bemerkt Crosswalk jede Änderung "
        "wieder sofort.")


def systemgrenze_angebot(ordner: int) -> str:
    """Klartext-Angebot im Assistenten, die Systemgrenze einmalig
    anzuheben (0d)."""
    return _(
        "Damit Crosswalk alle Ordner sofort bemerkt, muss eine "
        "Systemeinstellung erhöht werden (einmalig, Passwort nötig).\n\n"
        "Deine Auswahl umfasst etwa {ordner} Ordner; die "
        "Systemgrenze deines Rechners ist dafür zu niedrig gesetzt. "
        "Lehnst du ab, sichert Crosswalk trotzdem alles – neue "
        "Änderungen werden dann bis zu 5 Minuten später übernommen "
        "und der Status zeigt das ehrlich an.").format(ordner=ordner)


def wiederherstellung_ergebnis(dateien: int, konflikte: int,
                               probleme: int) -> str:
    """Ergebniszeile des Wiederherstellungs-Assistenten: bis zu drei
    Teile (je ein ngettext), mit einem Leerzeichen verbunden. Der
    Zusatz „(wiederhergestellt)" ist der echte Dateinamenszusatz der
    Engine und bleibt in allen Sprachen deutsch – sonst findet ihn
    niemand im Dateimanager."""
    teile = [ngettext("{anzahl} Datei wiederhergestellt.",
                      "{anzahl} Dateien wiederhergestellt.",
                      dateien).format(anzahl=dateien)]
    if konflikte:
        teile.append(ngettext(
            "{anzahl} danebengelegt als „(wiederhergestellt)“, "
            "weil es sie hier schon gab.",
            "{anzahl} danebengelegt als „(wiederhergestellt)“, "
            "weil es sie hier schon gab.",
            konflikte).format(anzahl=konflikte))
    if probleme:
        teile.append(ngettext(
            "{anzahl} Hinweis – Details stehen im Protokoll.",
            "{anzahl} Hinweise – Details stehen im Protokoll.",
            probleme).format(anzahl=probleme))
    return " ".join(teile)


def gesichert_werden_text(ordner: int, bausteine: int) -> str:
    """Statuszeile „Gesichert werden: …" (P3, 0.3.1): beide Zahlen mit
    eigener Einzahl/Mehrzahl, eingesetzt in einen Satz – die einzige
    zulässige Ausnahme von „ganze Sätze markieren", weil ein Satz mit
    zwei Zahlen anders nicht sauber in Einzahl und Mehrzahl geht."""
    ordner_text = ngettext("{anzahl} Ordner", "{anzahl} Ordner",
                           ordner).format(anzahl=ordner)
    bausteine_text = ngettext("{anzahl} Programmdaten-Baustein",
                              "{anzahl} Programmdaten-Bausteine",
                              bausteine).format(anzahl=bausteine)
    return _("Gesichert werden: {ordner} und {bausteine}.").format(
        ordner=ordner_text, bausteine=bausteine_text)
