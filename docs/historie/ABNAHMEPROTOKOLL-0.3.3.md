# Abnahmeprotokoll 0.3.3 – „Über Crosswalk" auf einer Seite

**Version:** 0.3.3 (Beta) · **Vorgänger:** 0.3.2 · **Datum:** 26.11.2026
**Auftrag:** Crosswalk-Auftrag-0.3.3.md (Wortlaut: Das Fenster „Über
Crosswalk" zeigt alle Angaben auf einer Seite – keine Unterseiten
„Details" und „Rechtliches" mehr; alle Texte mit anklickbaren Links;
vier Sprachen. Nicht Teil des Auftrags: die Webseite selbst,
App-ID-Wechsel, alle übrigen offenen Punkte.)

---

## 1. Basislauf gegen 0.3.2

Gegen den unveränderten 0.3.2-Stand (entpacktes Archiv, keine
Arbeitskopie) mit den 0.3.3-Abnahmetests: **genau 17 rot, 217 grün** –
wie gefordert. Verteilung:

| Datei | rot |
|---|---|
| test_abnahme_basis.py | 6 |
| test_abnahme_ueber.py | 10 |
| test_abnahme_lizenz.py | 1 |

Keine Abweichung vom Soll. Der elfte Test in `test_abnahme_ueber.py`
(`ueber.py` ohne GTK importierbar) ist gegen 0.3.2 grün, weil es das
Modul seit 0.3.0 gibt.

## 2. Umsetzung

**`crosswalk/ueber.py` (umgebaut, weiterhin ohne GTK importierbar):**

- `ueber_absaetze() -> list[str]` liefert die sieben Absätze in der
  vorgegebenen Reihenfolge: Titelzeile `Crosswalk <Version>` (aus
  `__version__`, nicht festgeschrieben), Zweck, Copyright/Lizenz,
  Aufbau-Projekte, Quelltext-Adresse, Gewährleistung, KI/Zorin-Satz.
- `als_pango(absatz)` wandelt `[Text](https://…)` in
  `<a href="…">Text</a>` um und maskiert alles andere (`&`, `<`, `>`
  zuerst, dann die Links – Klammern bleiben von der Maskierung
  unberührt).
- `ueber_info()` bleibt unverändert erhalten (Schlüssel wie bisher);
  das Fenster nutzt sie nicht mehr.
- Platzhalter: `{lizenz}` ist ein eigener Katalogeintrag, weil der
  Linktext übersetzt wird (en „or later", fr „ou ultérieure", es „o
  posterior"); `{gtk4}`, `{libadwaita}`, `{gtk3}`, `{ayatana}`,
  `{adresse}`, `{zorin}` sind feste, nicht übersetzte Bausteine im
  Modul; die Links zu Python, PyGObject, SQLite, gettext und watchdog
  stehen als fester Text im msgid des vierten Absatzes.

**`crosswalk/gui/window.py` (`show_about` neu):**

Eigenes Fenster statt `Adw.AboutWindow`: ein `Adw.Window` (modal,
Titel „Über Crosswalk", Kopfzeile mit Schließen-Knopf, 460 px breit),
darunter ein Scrollbereich mit dem App-Symbol und sieben umbrechenden
`Gtk.Label`s – eins pro Absatz, Titelzeile groß und fett. Links öffnen
beim Klick den Browser (Standardverhalten von `Gtk.Label`, nicht
blockiert). Die Unterseiten „Details" und „Rechtliches" und die
Aktion `about.subpage` entfallen; „AboutWindow"/„AboutDialog" kommen
im Quelltext nicht mehr vor.

## 3. Katalogzahlen

| | vorher (0.3.2) | nachher (0.3.3) |
|---|---|---|
| Einträge je Sprache | 385 | 392 |
| davon mit Mehrzahl | 17 | 17 |
| leer | 0 | 0 |
| fuzzy | 0 | 0 |

Sieben neue Einträge je Sprache (msgid = deutscher Text):

1. „Crosswalk ist ein freies, quelloffenes Werkzeug zur Datensicherung."
2. „Copyright © 2026 Stefan Fehr\nVeröffentlicht unter der {lizenz}."
3. „[GNU General Public License v3.0 oder später](https://www.gnu.org/licenses/gpl-3.0.html)"
4. „Crosswalk baut auf diesen freien Projekten auf:\n– [Python](…) … – [watchdog](…)"
5. „Den Quelltext gibt es unter {adresse}."
6. Gewährleistungsabsatz (englisch im exakten GPL-Wortlaut)
7. „Entwickelt mit KI-Unterstützung, aus Dankbarkeit für {zorin} und als Beitrag zu seiner Verbreitung."

Die .mo-Dateien sind aus den .po-Dateien neu gebaut.

## 4. Nachweise

- **Basislauf:** genau 17 rot (Verteilung siehe Abschnitt 1).
- **Abnahmetests (Arbeitsstand):** siehe Abschnitt 6.
- **Verknüpfungs-Nachweis (GUI):** neuer Test
  `test_ueber_fenster_auf_einer_seite_mit_klickbaren_links` in
  `tests/test_gui_smoke.py` – prüft im laufenden Fenster: kein
  `Adw.AboutWindow`, mindestens sieben Textfelder, genau vier Felder
  mit insgesamt zwölf `<a href=`-Verweisen, und dass bei keinem das
  `activate-link`-Signal blockiert ist (Browser-Öffnung also möglich).
- **Bildschirmfotos** unter `docs/abnahme-0.3.3/` mit Erzeuger
  `mache_bildschirmfotos.py`: das Über-Fenster in allen vier Sprachen,
  vollständig sichtbar. Die 0.3.2-Nachweise liegen unter
  `docs/historie/abnahme-0.3.2/`.
- **Praxisnachweis (Stefan, drei Schritte):** Über Crosswalk zeigt
  alles auf einer Seite ohne Unterseiten; jeder Verweis öffnet den
  Browser; auf Englisch erscheinen nach Neustart alle Absätze
  englisch.

## 5. Beobachtungen (nicht Teil des Auftrags, nicht behoben)

1. `install.sh` trägt in der Desktop-Datei die Suchbegriffe
   `Keywords=synology;sync;backup;` (bereits in 0.3.2 gemeldet, nicht
   Teil dieses Auftrags).
2. `crosswalk/gui/tray.py` importiert `N_`, nutzt es nicht (bereits in
   0.3.1 gemeldet).
3. `ueber_info()` wird seit dieser Version vom Fenster nicht mehr
   aufgerufen; es bleibt auftragsgemäß mit allen bisherigen
   Schlüsseln erhalten.
4. Die Beobachtung 3 aus 0.3.2 (englische Zeile „Legal" in der
   Test-Sandbox) entfällt mit dem alten Über-Fenster – die Zeile
   existiert nicht mehr.
5. Die unverbindliche Empfehlung aus Auftrag 0.3.2 zur englischen
   Zeile „Gesichert werden: …" wurde weiterhin nicht umgesetzt
   (ausdrücklich „nicht geprüft"; siehe Protokoll 0.3.2).

## 6. Testergebnisse

| Lauf | Ergebnis |
|---|---|
| Basislauf: Abnahme 0.3.3 gegen 0.3.2 (entpacktes Archiv) | **genau 17 rot, 217 grün** (Soll exakt) |
| Abnahme `acceptance/` gegen 0.3.3 | **234/234 grün** (223 + 11 neue) |
| Headless `tests/` | **268 bestanden, 1 übersprungen** (Skip wie in 0.3.2: das GUI-Modul überspringt sich ohne Bildschirm selbst) |
| GUI-Smoke `tests/test_gui_smoke.py` | **34/34 grün** (33 + neuer Verknüpfungs-Test) |
| Caches im Archiv | 0 (Beleg im Liefervermerk) |

Abnahme-Bedingungen: `PATH=/tmp/pywrap:$PATH PYTHONPATH=. python3 -m
pytest acceptance/ -q` aus dem Paketordner; GUI unter Xvfb mit
Sitzungsbus wie in den Skriptköpfen. `sha256sum -c
acceptance/SHA256SUMS` aus dem Ordner `acceptance/` heraus: alle OK.

```
Abnahme acceptance/ (0.3.3):      234 passed
Headless tests/:                  268 passed, 1 skipped
GUI tests/test_gui_smoke.py:      34 passed
```

## 7. Prüfsummen der Nachweise (sha256)

```
05bf2ac765da5e60360e03016370abb30ee27ec78440ecd168a953d3bca358ea  ueber-de.png
720c3346754602147d68a902f96e8d163c54bd4d58693a3a92491be15df7583c  ueber-en.png
6ebbf07b3d2f9eeca53618ec9406107e13e010906ebf377c4ed9bfb1ebdab27a  ueber-fr.png
098de4bbf2b1f14ab95116d555634b82b000fbacbf52a400f335890c13b725e0  ueber-es.png
```

Die Bilder stecken in `docs/abnahme-0.3.3/` und sind augenprüft: je
Sprache alle sieben Absätze vollständig auf einer Seite, Titel „Crosswalk
0.3.3" groß, App-Symbol oben, alle Verweise als solche dargestellt –
Deutsch „GNU General Public License v3.0 oder später" und „dir",
Englisch im exakten GPL-Wortlaut mit „or later", Französisch „ou
ultérieure" und „IA", Spanisch „o posterior" und „IA"; überall „Zorin
OS" als Verweis. Kein Bild musste wegen Scrollens geteilt werden.
