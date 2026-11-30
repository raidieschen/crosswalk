# Abnahmeprotokoll 1.0.2 – Veröffentlichung vorbereitet: keine Gerätenamen aus dem Praxishaushalt

Version: **1.0.2** · Vorgänger: 1.0.1 · Grundlage: Datenschutzprüfung 1.0.1 (27.11.2026),
Punkte C1–C3 · Freigabe der Umsetzung: Stefan (27.11.2026: „freie Hand“)

**Abweichung vom üblichen Ablauf:** Diese Lieferung hat der Prüfer (Claude) selbst umgesetzt,
nicht der Entwickler (Kimi). Eine unabhängige Zweitprüfung fehlt damit. Vertretbar, weil die
Änderung nur Beispieltexte, Kommentare, Testdaten und Dokumente betrifft; die Programmlogik ist
unberührt.

## 1. Umsetzung

| Punkt | Änderung | Dateien |
|---|---|---|
| C2 NAS-Name | Beispiel beim Prüfpunkt jetzt `/mnt/nas/home` (sichtbar unter Einstellungen → Erweitert: Netzlaufwerk-Prüfung), Kommentar in `config.py`, alte Changelog-Historie | `crosswalk/gui/pages.py`, `crosswalk/config.py`, `crosswalk/locale/{en,es,fr}/LC_MESSAGES/crosswalk.po` und `.mo` (mit polib neu erzeugt), `docs/historie/CHANGELOG-vor-0.2.2.md` |
| C2 Bilder | NAS-Name in fünf alten Bildschirmfotos abgedeckt (Fläche in Feldfarbe) | `docs/historie/abnahme-0.3.0/einstellungen-sprache-{de,en,es,fr}.png`, `docs/historie/abnahme-2.1.2-einstellungen-nach-assistent.png` |
| C1 Rechnername | ersetzt durch „Praxisnotebook“ bzw. entfallen | 7 Protokolle unter `docs/historie/`, `docs/historie/pytest-baseline-2.1.3.txt`, `acceptance/test_abnahme_echtzeit.py` (nur Docstring) |
| C3 Ordnernamen | im Belastungstest „obsidian“, „keepass“ → „Notizen“, „Archiv“ (Testdaten, Anzahl unverändert) | `acceptance/test_abnahme_echtzeit.py`, `docs/historie/pytest-baseline-2.1.3.txt` |
| Version | `__version__ = "1.0.2"`, README-Stand, CHANGELOG-Eintrag 1.0.2 | `crosswalk/__init__.py`, `README.md`, `CHANGELOG.md` |
| Ablage | Protokoll und Nachweise 1.0.1 nach `docs/historie/` | – |

## 2. Abnahmetests

- Neu: `acceptance/test_abnahme_veroeffentlichung.py` (3 Tests). Prüft jedes Wort in allen
  Textdateien, Datei-/Ordnernamen und Übersetzungskatalogen gegen Rechner-, NAS- und
  Benutzernamen. Die Namen stehen nur als SHA-256 im Test, damit er sie nicht selbst veröffentlicht.
- Gegenprobe gegen 1.0.1: 2 von 3 rot (Textdateien, Kataloge), Dateinamen schon vorher sauber.
- Geändert: `test_abnahme_basis.py` (`VERSION = "1.0.2"`, `VORGAENGER = "1.0.1"`),
  `test_abnahme_echtzeit.py` (Docstring, Ordnernamen der Testdaten). `SHA256SUMS` neu erzeugt.
- Bilder prüft der Test nicht; die fünf betroffenen Bilder per Texterkennung gefunden und nach
  dem Abdecken per Auge kontrolliert.

## 3. Testergebnisse

| Lauf | Ergebnis |
|---|---|
| Abnahmepaket + Projekttests ohne GUI | **602 grün, 1 übersprungen** (1.0.1: 599 + 3 neue); Ausgabe `docs/abnahme-1.0.2/volllauf.txt` |
| GUI-Rauchtest | in der Prüfumgebung nicht ausführbar (kein GTK) – ersetzt durch Praxisnachweis |

## 4. Praxisnachweis Stefan

1. `bash install.sh` aus 1.0.2, Über Crosswalk zeigt 1.0.2.
2. Einstellungen → „Erweitert: Netzlaufwerk-Prüfung“: Das Feld zeigt als Beispiel `/mnt/nas/home`.
3. Sicherung läuft wie bisher.

## 5. Beobachtung (nicht behoben)

- `install.sh` verweist in der Schlussmeldung auf einen Reiter „Ordner“, den es nicht mehr gibt.
