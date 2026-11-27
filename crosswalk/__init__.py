# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Stefan Fehr
"""Crosswalk – native Linux-Sicherungs-App fürs Netzlaufwerk.

Startet beim Systemstart, läuft im Hintergrund mit Tray-Symbol und
sichert den persönlichen Ordner zeitnah auf das Netzlaufwerk – mit
älteren Ständen, Papierkorb und Offline-Puffer für unterwegs.

Ab Version 2.1.0 gilt das Auswahlmodell „Was du im Dateimanager siehst,
wird gesichert": Sichtbare Ordner ja, versteckte Programmdaten nur als
ausdrücklich angekreuzte Bausteine (z. B. Thunderbird, Brave).
"""

__version__ = "1.0.2"
APP_ID = "crosswalk"
APP_NAME = "Crosswalk"
