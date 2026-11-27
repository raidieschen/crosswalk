# Abnahmeprotokoll 1.0.1 – Dokumentation: ehrliche Einleitung zu „Bekannte Grenzen", kein Überversprechen im CHANGELOG

Version: **1.0.1** · Vorgänger: 1.0.0 · Auftrag: Dokumentation
(Bekannte Grenzen, CHANGELOG) · Nummernschema: MAJOR.MINOR.PATCH
(Fehlerbehebung → dritte Stelle)

Abnahmepaket `acceptance-1.0.1.zip`, Archiv-SHA-256 verifiziert:
`49aae92e908d31721177a0426fa5c8d5d46760a138236b81feaf5d0268832bc9`

## 1. Auftrag in einem Satz

Die Einleitung zu „Bekannte Grenzen" wird sachlich (kein
Gesamturteil über die Punkte, keine Versionsnummer), der
CHANGELOG-Eintrag 1.0.0 verliert das unbelegte Versprechen
„ohne Fehlalarme", und ein neuer Eintrag `## 1.0.1 – Dokumentation`
nennt beide Korrekturen – einziger Eingriff im Code ist die
Versionsnummer.

## 2. Basislauf gegen 1.0.0 (vor der Umsetzung)

Gegen das frisch entpackte Archiv `Crosswalk-Quellcode-1.0.0.zip`
(SHA-256 `167bec74…5596`) mit der Abnahme 1.0.1
(`docs/abnahme-1.0.1/basislauf.txt`):

- **11 failed, 320 passed in 444.41s** – exakt das Soll und exakt
  die Messung des Prüfers.
- Verteilung der 11 roten Tests:
  - `test_abnahme_basis.py`: 6 (Nummer, `--version`, CHANGELOG
    fortlaufend, Protokoll, CHANGELOG-Spitze, README nennt die
    Version)
  - `test_abnahme_freigabe.py`: 1 (Stand-Zeile)
  - `test_abnahme_grenzen.py`: 4 – rot sind genau die Tests zu den
    beiden Befunden; „Alle acht Grenzen bleiben" ist schon gegen
    1.0.0 grün, wie im Auftrag angenommen.

## 3. Umsetzung

### 3.1 Versionsnummer

- `crosswalk/__init__.py`: `__version__ = "1.0.1"` – der einzige
  Eingriff in `crosswalk/`; `install.sh`, `uninstall.sh`, Kataloge
  und `tests/` bleiben unangetastet (Auftrag).

### 3.2 README

- Stand-Zeile: „Aktueller Stand: **1.0.1** – stabile Version. …" –
  der Rest des Absatzes bleibt; „die erste stabile Version" passte
  nicht mehr wörtlich.
- „Bekannte Grenzen": Die Einleitung ist ersetzt (Wortlaut in
  Abschnitt 4.2) – ohne Gesamturteil über die Punkte, ohne
  Versionsnummer. Die acht Punkte bleiben wörtlich und in derselben
  Reihenfolge.

### 3.3 CHANGELOG

- Eintrag 1.0.0: „Hänger-Wächter ohne Fehlalarme" →
  „Hänger-Wächter", sonst unverändert.
- Neuer Eintrag darüber: `## 1.0.1 – Dokumentation` (Wortlaut in
  Abschnitt 4.2); der Kopf bleibt, wie er in 1.0.0 war.

## 4. Nachweise (Pflichtprogramm des Auftrags)

### 4.1 Basislauf mit der erwarteten Rotzahl

Abschnitt 2 – 11 failed, 320 passed, exakt das Soll
(`docs/abnahme-1.0.1/basislauf.txt`).

### 4.2 Neue Einleitung und CHANGELOG-Eintrag 1.0.1 (Wortlaut)

Einleitung zu „Bekannte Grenzen" in `README.md`:

> Diese Grenzen solltest du kennen:

Eintrag in `CHANGELOG.md`:

> ## 1.0.1 – Dokumentation
>
> Der Abschnitt „Bekannte Grenzen" in der README bekommt eine
> sachliche Einleitung – der bisherige Rahmentext („Absicht oder auf
> dem Plan", „keiner gefährdet deine gesicherten Dateien") stimmte
> nicht. Im Eintrag 1.0.0 heißt es jetzt „Hänger-Wächter" statt
> „Hänger-Wächter ohne Fehlalarme" – belegt ist der Wächter, nicht
> die Abwesenheit jedes Fehlalarms.

### 4.3 Volllauf Abnahmepaket und Projekttests ohne GUI

- Vollabnahme 1.0.1 im Quellbaum: **331/331 grün**
  (`docs/abnahme-1.0.1/vollabnahme-baum.txt`).
- Projekttests ohne Bildschirm: **268 grün, 2 übersprungen** (die
  beiden Bildschirm-Suiten überspringen sich selbst)
  (`docs/abnahme-1.0.1/projekttests.txt`).

### 4.4 GUI-Rauchtest

**34/34 grün** (`docs/abnahme-1.0.1/bildschirm.txt`). Stresstest und
Bildschirmfoto entfallen laut Auftrag – keine Codeänderung.

## 5. Beobachtungen (kein Teil des Auftrags, keine Aktion)

Keine. Der Eingriff blieb im abgesteckten Umfang; unterwegs nichts
gefunden, das eine Meldung brauchte.

## 6. Einwände

Keine. Die Abnahme-Tests wurden nicht verändert;
`sha256sum -c acceptance/SHA256SUMS` aus dem Ordner heraus: alle
Dateien OK.

## 7. Testergebnisse

| Lauf | Ergebnis | Dauer |
|---|---|---|
| Basislauf 1.0.0 + Abnahme 1.0.1 | 11 failed (Soll: 6+1+4), 320 passed | 444.4s |
| Zieltests grenzen+basis+freigabe | 26/27 grün (einziger Rest: Protokolltest, bevor dieses Protokoll existierte) | 6.4s |
| Vollabnahme 1.0.1 im Quellbaum | **331/331 grün** | 449.0s |
| Projekttests ohne Bildschirm | **268 grün, 2 übersprungen** | 225.7s |
| Bildschirm-Rauchtest | **34/34 grün** | 42.4s |
| Vollabnahme aus dem entpackten Archiv | wird nach dem Packen geprüft; Ergebnis in der Übergabenachricht | – |

Die Ablage der Nachweis-Dateien: `docs/abnahme-1.0.1/`
(`basislauf.txt`, `vollabnahme-baum.txt`, `projekttests.txt`,
`bildschirm.txt`).

## 8. Prüfsummen und Archiv

- Abnahmepaket: Archiv-SHA-256 verifiziert (Kopf dieses Protokolls);
  `sha256sum -c acceptance/SHA256SUMS` aus dem Ordner heraus: alle
  Dateien OK.
- Das Auslieferungs-Archiv `Crosswalk-Quellcode-1.0.1.zip` wird ohne
  Oberordner und ohne Cache-Dateien gebaut; der Beleg
  (`unzip -l … | grep -cE 'pytest-cache|__pycache__|\.pyc'` = 0), die
  Archiv-Prüfsumme und das Ergebnis der Vollabnahme aus der
  entpackten Fassung stehen in der Übergabenachricht.
