# Abnahmeprotokoll 0.3.0 – Mehrsprachigkeit, GPL-Lizenz und „Über Crosswalk" (Befunde A4 + A5)

Stand: 25.11.2026 · Entwickler: Kimi · Basis: 0.2.13 (geliefert, Praxistest ausstehend)

## 1. Befunde (aus dem Arbeitsauftrag)

**A4 (Mehrsprachigkeit):** Die Oberfläche läuft in Deutsch
(Quellsprache), Englisch, Französisch und Spanisch. Neu unter
„Einstellungen → Verhalten → Sprache": Systemsprache (Standard),
Deutsch, English, Français, Español; die Auswahl wirkt nach dem
nächsten Start (Hinweis in den Einstellungen und als Toast). Die
Systemsprache folgt `LANGUAGE` → `LC_ALL` → `LC_MESSAGES` → `LANG`;
eine nicht unterstützte Sprache fällt auf Englisch zurück. Übersetzt
werden Fenster, Leistenmenü, Dialoge, Benachrichtigungen und der
Kommentar des Menüeintrags; deutsch bleiben bewusst Protokoll,
README, CHANGELOG und docs/. Kataloge für en/fr/es liegen als
`.po`/`.mo` im Paket; verbindliche Begriffe folgen dem 18er-Glossar
des Auftrags. Da fr/es 15–30 % längere Texte haben, müssen die
0.2.11-Höhenregeln und die 0.2.13-Knopfregeln in allen vier Sprachen
gelten.

**A5 (Lizenz und „Über Crosswalk"):** Der Volltext der GPL 3.0 liegt
als `LICENSE` im Paket und wird mitinstalliert; jede Quelldatei trägt
einen SPDX-Kopf; der Vermerk „Privates Projekt – alle Rechte
vorbehalten." entfällt überall. Das neue Modul `crosswalk/ueber.py`
liefert die Fakten für das Über-Fenster (ohne Grafik testbar); das
Fenster zeigt Entwickler, ©-Vermerk, KI-Hinweis und die GPL-Lizenz.

**Nachtrag zum Auftrag (Stefan, 25.11.2026):** Der KI-Hinweis nennt
keine Werkzeugnamen mehr. `ueber_info()["ki"]` lautet „Entwickelt mit
KI-Unterstützung (Vibe Coding)" (en/fr/es-Übersetzungen wörtlich
vorgegeben); im Über-Fenster steht mit dem ©-Vermerk eine Zeile:
„© 2026 Stefan Fehr · Entwickelt mit KI-Unterstützung (Vibe Coding)".
Im README-Abschnitt „Lizenz" dürfen die Werkzeuge weiter genannt
werden (dort unverändert). Zwei Abnahmetests, die noch die alten
Namen erwarten, sind damit begründet rot – siehe Abschnitt 6.

## 2. Basislauf gegen 0.2.13 (Pflicht vor Umsetzung)

Abnahmepaket `acceptance-0.3.0.zip`, Archiv-sha256
`6846218d90e9b0438de7737d305b7a5829007a833bc1d0bb9bf765bfada73697`
(stimmt mit dem Auftrag überein). Dateien unverändert in
`acceptance/` abgelegt; `sha256sum -c acceptance/SHA256SUMS` aus dem
Ordner heraus: alle Dateien OK.

Ergebnis vor der Umsetzung: **exakt 67 rote Tests, wie im Auftrag
erwartet** (die neuen A4-/A5-Tests plus die versionsgebundenen
Basis-Tests). Keine Abweichung zu melden.

## 3. Umsetzung

**A4:**

- Neues Modul `crosswalk/i18n.py`: `SPRACHEN = ("de", "en", "fr",
  "es")`, `LOCALE_DIR` im Paket, `SPRACH_NAMEN`, reine Funktion
  `sprache_waehlen()` (Einstellung + Umgebung → Code, unbekannt →
  Englisch), `aktivieren()` (lädt den Katalog und setzt `LANGUAGE`,
  damit GTK-eigene Texte mitziehen) sowie `_()`/`N_()`/`ngettext()`
  mit später Bindung. `__main__.py` aktiviert die Sprache direkt nach
  dem Laden der Konfiguration, vor dem ersten GTK-Import.
- Neue Konfiguration `sprache` (Standard `"system"`), dokumentiert in
  `docs/KONFIGURATION.md`. Auswahlzeile in den Einstellungen mit
  Untertitel „Wird beim nächsten Start von Crosswalk wirksam."; beim
  Wechsel erscheint derselbe Hinweis als Toast.
- 371 Textstellen markiert (360 einfache, 11 mit Pluralform):
  Anzeige-Texte mit `_()`, Konstanten (Zustände, Themen,
  Baustein-Texte) mit `N_()` + Übersetzung am Anzeigeort, Zahlen-
  Sätze mit `ngettext()`; ausschließlich ganze Sätze mit benannten
  Platzhaltern. Die Engine bleibt deutsch (Vergleiche, Protokoll);
  übersetzt wird erst bei der Anzeige.
- Kataloge `crosswalk/locale/{en,fr,es}/LC_MESSAGES/crosswalk.po` +
  `.mo` im Paket; Pluralformen en/es `nplurals=2; plural=(n != 1);`,
  fr `nplurals=2; plural=(n > 1);`; Kopf mit `Language:` und
  `charset=UTF-8`. Die drei Datumsformate tragen einen
  Übersetzerkommentar (de `24.11.2026 21:15`, en `2026-11-24 21:15`,
  fr/es `24/11/2026 21:15`).
- Menüeintrag: `Comment=` deutsch plus `Comment[en/fr/es]` in beiden
  .desktop-Dateien (install.sh).

**A5:**

- `LICENSE` (GPL-3.0-Volltext, 35.149 Zeichen) im Paket; install.sh
  kopiert sie nach `~/.local/share/crosswalk/`. Alle 26
  `crosswalk/**/*.py` tragen den SPDX-Kopf in den ersten drei Zeilen.
- Neues Modul `crosswalk/ueber.py` (`ueber_info() -> dict`); das
  Über-Fenster baut daraus auf (`Gtk.License.GPL_3_0`), zeigt
  Entwickler, Kommentar und – als eine Zeile – ©-Vermerk und
  KI-Hinweis (auf der Unterseite „Details", übersetzt).

**Drei Anzeigefehler auf dem Weg behoben** (Details im CHANGELOG):
Komma/Punkt-Dreher im Bestandsdialog des Einrichtungs-Assistenten,
wörtliches „\n\n" im Aufräumen-Dialog, und die Untertitel im
Wiederherstellungs-Baum („gesichert · 1 älterer Stand" u. a.), die
unmarkiert geblieben waren und erst bei der Durchsicht der
Fremdsprachen-Fotos auffielen – sie sind jetzt markiert und in allen
Katalogen übersetzt.

## 4. Nachweise des Entwicklers (Abschnitt 4 des Auftrags)

### 4.1 Oberfläche je Sprache gegen das Glossar + Sprachfallback

Skript `docs/historie/abnahme-0.3.0/nachweis_sprachen.py` fährt das echte
Fenster je Prozess in einer Sprache hoch und prüft die fünf
Reitertitel, den Hauptknopf und die Sprach-Auswahlzeile (Titel und
Eintrag „Systemsprache") gegen das Glossar des Auftrags; danach
baut es beide Assistenten (Einrichtung mit allen drei Schritten,
Wiederherstellung) in derselben Sprache. Ergebnis
(`nachweis-sprachen.txt` im selben Ordner):

```
[de] OK: 5 Reiter, Hauptknopf, Sprachzeile und beide Assistenten stimmen mit dem Glossar überein.
[en] OK: 5 Reiter, Hauptknopf, Sprachzeile und beide Assistenten stimmen mit dem Glossar überein.
[fr] OK: 5 Reiter, Hauptknopf, Sprachzeile und beide Assistenten stimmen mit dem Glossar überein.
[es] OK: 5 Reiter, Hauptknopf, Sprachzeile und beide Assistenten stimmen mit dem Glossar überein.
system (LANG=it_IT.UTF-8): aktiv → en
[en] OK: 5 Reiter, Hauptknopf, Sprachzeile und beide Assistenten stimmen mit dem Glossar überein.
```

Damit sind zugleich die Pflichtpunkte „jeder Reiter und beide
Assistenten in vier Sprachen gebaut" und „nicht unterstützte Sprache
(Italienisch) → Englisch" abgedeckt.

### 4.2 Höhen- und Knopfregeln in allen vier Sprachen

Der 0.2.11-Höhentest
(`test_gerade_eben_hoehe_in_allen_zustaenden_gleich`) und der
0.2.13-Knopftest (`test_knoepfe_oben_immer_sichtbar`) laufen über
den neuen Schalter `CROSSWALK_TEST_SPRACHE` je Sprache mit
aktiviertem Katalog (geometrie-4-sprachen.txt):

```
=== Geometrie: de ===  2 passed
=== Geometrie: en ===  2 passed
=== Geometrie: fr ===  2 passed
=== Geometrie: es ===  2 passed
```

Gerade die längeren fr/es-Texte bleiben damit unter den
Höhenregeln der 0.2.11 und die Knöpfe ohne Scrollen sichtbar.

### 4.3 Bildschirmfotos

16 Fotos aus dem echten Fenster in `docs/historie/abnahme-0.3.0/`, je Sprache
vier: Status, Einstellungen mit der Zeile „Sprache",
Wiederherstellung mit der Ständeliste einer gelöschten Datei
(„Letzter Stand vor dem Löschen", „Älterer Stand" – übersetzt, mit
dem jeweiligen Datumsformat) und das Über-Fenster (Unterseite
„Details" mit Kommentar und der Zeile aus ©-Vermerk und KI-Hinweis –
dort zeigt libadwaita 1.2 diese Texte). Erzeugerskript
`mache_bildschirmfotos.py` liegt daneben
(ein Durchlauf je Sprache, Aufruf wie die GUI-Tests). Die
Untertitel im Wiederherstellungs-Baum (Abschnitt 3, dritter Fix)
sind auf den Fremdsprachen-Fotos mitübersetzt – genau daran war der
Fehler aufgefallen.

sha256 der 16 Bilder:

```
db5cd1e8abfe6270b25e77184df90e8c5f9f881da36e26e65528e3ae63ca2c79  einstellungen-sprache-de.png
fc5a98deed7b76b2a6e93cc9e3130a450577de2d94bc1dd851afefd0c0b724c8  einstellungen-sprache-en.png
d530bcfbbc161a88bb78a49749dfe6773532602c39eae5d00ba60526959db0d5  einstellungen-sprache-es.png
e4a9db856c89ce6408cf39a96d93577052e3850e7d78d040aea8bbf5c3d28f40  einstellungen-sprache-fr.png
649e6e66d8ecc38943831969a1f6d9f3bb4b6bc9886d3bf99b34c8b24c798ed2  status-de.png
d8e84e3496ca4c3d1bf315a1f325e746e0cd5b4bf489d180d6bd73a52d028a5c  status-en.png
a0c63d1700797aebf0c8bef2042eadbd43b748aaa3a713c8d390ebdf3e1b692b  status-es.png
5719011bc7384fe32bc62eca50c49877af6485d993279c36eea5774aa2767204  status-fr.png
36b06d23d8296676b22bcc82df6bc4864e76ca781903a5ab9243940a1fe7c80e  ueber-de.png
83a2d7f408121d73267c8e3f202ca1461f2078f4d343b833adcbc2441c3b5324  ueber-en.png
54db62704c18a62773c8c0498be832070f08bef9ccb8bf221f94f2ab22d2b925  ueber-es.png
06558f3d80bab7b7f585f612146e44496de94b1688f1fa3b8a3fd1292771933f  ueber-fr.png
2ebe947ed714dc074ab4be3fc8013eaa769d97a80b3d50159c9b040568651cc5  wiederherstellung-de.png
3227b948a79197cb0d9e6c12ed410f3c939677d20a592283b18e4292941513c8  wiederherstellung-en.png
b86cb00d04eb06f29b5e35443bdfa2fb0a3873284cb7e449271c4bf482e5cf44  wiederherstellung-es.png
cfbfe929626eb517d9d9efecc409e1a2ef12f1f3b3b661506e6d7225323e9094  wiederherstellung-fr.png
```

Der Bilderordner der 0.2.13 liegt jetzt unter
`docs/historie/abnahme-0.2.13/`, ihr Protokoll unter
`docs/historie/ABNAHMEPROTOKOLL-0.2.13.md` (Verweise dort und im
CHANGELOG angepasst).

Zwei Umgebungsnotizen zu den Fotos: Die Zeilen „Details"/„Legal" im
Über-Fenster sind libadwaita-eigene Texte – in der Prüfumgebung
fehlen die libadwaita-Übersetzungen, darum erscheinen sie dort
englisch; auf dem Zielsystem folgen sie der Systemsprache (durch das
gesetzte `LANGUAGE`). Das Anwendungssymbol ist in der Prüfumgebung
nicht installiert und wird aus dem Paketordner eingeblendet; auf dem
Zielsystem installiert es install.sh.

### 4.4 Katalognachweise

- Umfang je Katalog: **360 übersetzte Meldungen + 11 Meldungen mit
  Pluralformen = 371 Einträge** (en/fr/es gleich).
- `msgfmt` steht in der Prüfumgebung nicht zur Verfügung; die
  Prüfung lief mit dem Äquivalent (babel, strenge
  Katalog-Verarbeitung – wirft bei Syntaxfehlern), Ergebnis je
  Sprache (`katalog-statistik.txt` im Fotoordner):
  `en/fr/es: 360 übersetzte Meldungen, 11 Meldungen mit Pluralformen
  – 0 Fehler, 0 fuzzy, 0 leer`.
- Glossar: 18 Einträge × 3 Sprachen exakt – geprüft durch
  `test_glossar` im Abnahmepaket (grün).
- Katalog ↔ Code exakt in beiden Richtungen, keine Platzhalter-
  Abweichungen, keine unübersetzten Sätze ab drei Wörtern – geprüft
  durch das Abnahmepaket (`test_abnahme_sprache.py`, 55/55 grün).

**Bewusst deutsch bleiben** (Auftrag A4): die Logzeilen im
Protokoll-Tab und in der Logdatei; die Fehlertexte der Engine, die
im Status-Hinweis hinter „Details: …" erscheinen und als Grund bei
Problemdateien (derselbe Text wie im Protokoll); die Hinweise des
Helfers syslimits (Protokoll und install.sh); README, CHANGELOG und
alle Dateien in docs/ (dieses Protokoll eingeschlossen).

### 4.5 Cache-Ausschluss im Archiv

Vor dem Packen ausgeschlossen bzw. entfernt: `pytest-cache-files-*`,
`.pytest_cache`, `__pycache__`, `*.pyc`. Nachweis am fertigen Archiv:

```
unzip -l Crosswalk-Quellcode-0.3.0.zip | grep -cE 'pytest-cache-files-|\.pytest_cache|__pycache__|\.pyc'
0
```

## 5. Gesamtläufe

- Headless-Suite (`tests/`, ohne GUI): **268/268 grün**.
- GUI-Suite (`tests/test_gui_smoke.py`): **33/33 grün**; dazu die
  Geometrie-Pflichttests in vier Sprachen (4.2) und der
  Sprach-Oberflächennachweis in fünf Läufen (4.1).
- Abnahmepaket: **163 grün, 2 rot** – die zwei Roten sind die in
  Abschnitt 6 gemeldeten KI-Hinweis-Assertions aus
  `test_abnahme_lizenz.py` (alter Wortlaut, siehe Nachtrag zum
  Auftrag); alle übrigen 67 zuvor roten Tests sind grün, keiner neu
  rot.

## 6. Einwände gegen die Abnahmetests

Zwei Tests in `acceptance/test_abnahme_lizenz.py` prüfen noch den
alten Wortlaut des KI-Hinweises und sind mit dem Nachtrag zum Auftrag
(Stefan, 25.11.2026 – KI-Hinweis ohne Werkzeugnamen) begründet rot;
die Tests sind unverändert übernommen, eine neue Testdatei wurde
beim Prüfer angefragt:

- `test_ueber_info_angaben` (Zeile 88):
  `assert "Kimi" in info["ki"] and "Claude" in info["ki"]` – der
  Auftrag verlangt jetzt `ki = "Entwickelt mit KI-Unterstützung
  (Vibe Coding)"` und ausdrücklich keine Werkzeugnamen in der
  Anwendung.
- `test_ueber_info_wird_uebersetzt` (Zeile 102): dieselbe Bedingung
  auf der englischen Übersetzung; die eigentliche
  Übersetzungsbedingung (de ≠ en) ist erfüllt, erst die
  Namens-Assertion schlägt fehl.

Alle übrigen Bedingungen dieser Datei (LICENSE-Inhalt und
-Installation, SPDX-Köpfe, kein „Privates Projekt" mehr, `ueber_info`
vollständig, `Gtk.License.GPL_3_0`) sind grün.

## 7. Offener Praxisnachweis (Anwender, Praxisnotebook)

1. 0.3.0 als Update installieren und das Fenster öffnen: Unter
   „Einstellungen → Verhalten" steht die neue Zeile „Sprache" mit
   „Systemsprache".
2. Auf „English" stellen → Hinweis-Toast „Wird beim nächsten Start
   von Crosswalk wirksam." Crosswalk beenden und neu starten: Fenster,
   Tabs und Knöpfe englisch (u. a. „Restore", „Sync now"); in der
   Wiederherstellung heißen die Stände „Current version on the NAS"
   bzw. „Last version before deletion", das Datum in ISO-Form.
3. Menü → „About Crosswalk": Entwickler, unter „Details" der
   Kommentar und die Zeile „© 2026 Stefan Fehr · Developed with AI
   assistance (vibe coding)", unter „Legal" die GPL.
4. Zurück auf „Deutsch" (oder „Systemsprache"), neu starten – alles
   wieder deutsch.
5. Optional: `LANG=it_IT.UTF-8 crosswalk` bei Einstellung
   „Systemsprache" startet auf Englisch (Fallback).
