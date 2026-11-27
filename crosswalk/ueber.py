# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Daten für das Fenster „Über Crosswalk“ (0.3.0, A5; 0.3.3: eine Seite).

Reine Daten und Texte, ohne GTK importierbar und prüfbar. Die Texte
werden bei jedem Aufruf neu übersetzt (späte Bindung) – so zeigt das
Fenster die gerade aktive Sprache.

0.3.3: Alle Angaben stehen auf einer Seite (keine Unterseiten mehr).
``ueber_absaetze`` liefert die sieben Absätze mit Links als
``[Name](https://…)``; ``als_pango`` macht daraus Pango-Markup.
Links zu Projekten und Adressen werden nicht übersetzt – sie stehen
als benannte Platzhalter in den Katalogen; übersetzt wird nur der
umgebende Satz (Ausnahme: der Linktext der GPL selbst)."""
from __future__ import annotations

import re

from . import __version__
from .i18n import _

#: Links, die in allen Sprachen gleich bleiben (Projektname + Adresse).
_LINKS = {
    "gtk4": "[GTK 4](https://docs.gtk.org/gtk4/)",
    "libadwaita": "[libadwaita]"
                  "(https://gnome.pages.gitlab.gnome.org/libadwaita/)",
    "gtk3": "[GTK 3](https://docs.gtk.org/gtk3/)",
    "ayatana": "[Ayatana AppIndicator]"
               "(https://github.com/AyatanaIndicators/libayatana-appindicator)",
    "adresse": "[crosswalk.f43.de](https://crosswalk.f43.de/)",
    "zorin": "[Zorin OS](https://zorin.com/os/)",
}

#: [Name](Adresse) – wie im Abnahmetest.
_LINK = re.compile(r"\[([^\[\]]+)\]\((https://[^()\s]+)\)")


def ueber_absaetze() -> list[str]:
    """Die sieben Absätze des Über-Fensters in der aktiven Sprache
    (0.3.3). Der Titel trägt die echte Version; die übrigen Absätze
    kommen als ganze Sätze aus dem Katalog."""
    platzhalter = {
        **_LINKS,
        "lizenz": _("[GNU General Public License v3.0 oder später]"
                    "(https://www.gnu.org/licenses/gpl-3.0.html)"),
    }
    return [
        f"Crosswalk {__version__}",
        _("Crosswalk ist ein freies, quelloffenes Werkzeug zur "
          "Datensicherung."),
        _("Copyright © 2026 Stefan Fehr\n"
          "Veröffentlicht unter der {lizenz}.").format(**platzhalter),
        _("Crosswalk baut auf diesen freien Projekten auf:\n"
          "– [Python](https://www.python.org/)\n"
          "– {gtk4} und {libadwaita} für das Fenster\n"
          "– {gtk3} und {ayatana} für das Leistensymbol\n"
          "– [PyGObject](https://pygobject.gnome.org/)\n"
          "– [SQLite](https://sqlite.org/)\n"
          "– [gettext](https://www.gnu.org/software/gettext/)\n"
          "– [watchdog](https://github.com/gorakhargosh/watchdog)"
          ).format(**_LINKS),
        _("Den Quelltext gibt es unter {adresse}.").format(**_LINKS),
        _("Die Veröffentlichung dieses Programms erfolgt in der "
          "Hoffnung, dass es dir von Nutzen sein wird, aber OHNE "
          "IRGENDEINE GARANTIE, sogar ohne die implizite Garantie der "
          "MARKTREIFE oder der VERWENDBARKEIT FÜR EINEN BESTIMMTEN "
          "ZWECK."),
        _("Entwickelt mit KI-Unterstützung, aus Dankbarkeit für "
          "{zorin} und als Beitrag zu seiner Verbreitung."
          ).format(**_LINKS),
    ]


def als_pango(absatz: str) -> str:
    """Macht aus einem Absatz Pango-Markup: zuerst wird der Text
    maskiert (``&``, ``<``, ``>``), dann werden die Links
    ``[Name](https://…)`` zu ``<a href="…">Name</a>`` (0.3.3)."""
    maskiert = (absatz.replace("&", "&amp;")
                      .replace("<", "&lt;")
                      .replace(">", "&gt;"))
    return _LINK.sub(r'<a href="\2">\1</a>', maskiert)


def ueber_info() -> dict:
    """Angaben des Über-Fensters: Name, Version, Entwickler, Copyright,
    KI-Hinweis, Kurzbeschreibung und Lizenz."""
    return {
        "name": "Crosswalk",
        "version": __version__,
        "entwickler": "Stefan Fehr",
        "copyright": "© 2026 Stefan Fehr",
        "ki": _("Entwickelt mit KI-Unterstützung"),
        "kommentar": _(
            "Sichert deine Dateien automatisch auf dem Netzlaufwerk – "
            "mit älteren Ständen, Papierkorb und Schutz vor Fehlgriffen."),
        "lizenz": "GPL-3.0-or-later",
        "lizenz_url": "https://www.gnu.org/licenses/gpl-3.0.html",
    }
