# Abnahmeprotokoll 0.2.10 – Ruhe nach Änderungen (Befund F0)

Stand: 24.11.2026 · Entwickler: Kimi · Basis: 0.2.9 (F1 geliefert)

## 1. Befund (aus dem Arbeitsauftrag)

Praxistest 0.2.8 (23.11.2026): Nach EINER dconf-Änderung lief alle
~2,5 s ein „Übertragungslauf: 3 übertragen"; auf dem NAS lagen danach
4.501 inhaltsgleiche Stände von `.config/dconf/user` und 2.251 von
`dconf-sicherung.txt` (335 MB). Ursachen (in 0.2.8 und 0.2.9 gleich):

1. `_write_dconf_dump()` lief bei jedem Lauf VOR der Drosselprüfung
   und ersetzte den Abzug im überwachten Ordner ohne Inhaltsvergleich
   → die eigene Überwachung zündete den nächsten Lauf.
2. Nach Ablauf der Drossel wurde sie nie wieder scharf
   (`_preset_uebertragen` griff nur, wenn der Queue-Eintrag selbst
   übertragen wurde; die unveränderte Binärdatei kam nur über den
   Partner-Zweig) → je Lauf 2 Stände `user` + 1 Abzug (das Verhältnis
   4.501 : 2.251).
3. Der Partner-Zweig zog unveränderte Partner mit `force=True` mit,
   auch ohne jede echte Übertragung im Lauf; Doppel-Aufträge
   derselben Datei in einem Lauf erzwangen je einen weiteren Stand.
4. `upserts` zählte verarbeitete Aufträge statt echter Kopien → die
   Protokollzeile „3 übertragen" im Leerlauf.

## 2. Basislauf gegen 0.2.9 (Pflicht vor Umsetzung)

Abnahmepaket `acceptance-0.2.10.zip`, Archiv-sha256
`29f91d1a6087ea2cee40491179997db21271bd00d52e52a5329944a8684ee089`
(stimmt mit dem Auftrag überein); `acceptance/` vollständig ersetzt,
`sha256sum -c acceptance/SHA256SUMS` aus dem Ordner heraus: alle 10
Dateien OK. Paketinhalt geprüft: `test_abnahme_basis.py` unterscheidet
sich vom 0.2.8-Stand nur in `VERSION = "0.2.10"` /
`VORGAENGER = "0.2.9"`, `test_abnahme_ruhe.py` ist neu, die übrigen
acht Dateien sind identisch.

Ergebnis: **exakt 12 rote Tests, wie im Auftrag erwartet** –
6 in `test_abnahme_basis.py` (Versionsnummer), 6 in
`test_abnahme_ruhe.py` (F0). Keine Abweichung zu melden.

## 3. Umsetzung (nur `crosswalk/engine.py`, dazu eigene Tests)

### 2.1 Abzug nur bei geändertem Inhalt

`_write_dconf_dump()` vergleicht die `dconf dump /`-Ausgabe mit der
vorhandenen `dconf-sicherung.txt`: gleich → Datei bleibt unangetastet
(kein `os.replace`, keine neue mtime, kein neuer Inode), Rückgabe
`False`; verschieden → Schreiben wie bisher (Temp-Datei +
`os.replace`), Rückgabe `True`. Ein nicht angefasster Abzug bekommt
auch keinen Queue-Anker mehr (`frisch is not False` – die
Testattrappe in `tests/test_dconf.py`, die `None` zurückgibt, läuft
damit unverändert weiter).

### 2.2 Erst die Drossel, dann der Abzug; Drossel bleibt scharf

Der H2-Block (Abzug schreiben + verankern) steht jetzt HINTER der
Drosselprüfung: In der Wartezeit wird weder geschrieben noch
übertragen; die Nachlauf-Regel (letzter Stand am Intervallende,
genau einmal) bleibt unverändert. `_preset_uebertragen(key)` wird
jetzt auch bei einer Übertragung über den Partner-Zweig aufgerufen –
die Drossel wird scharf, sobald IRGENDEIN Mitglied der Gruppe
übertragen wurde, auch bei der Erstsicherung. Damit die eigene
Scharfschaltung nicht die restlichen Mitglieder desselben Laufs
blockiert (Schlüssel = Gruppe), merkt `drossel_im_lauf` die in diesem
Lauf bereits übertragenen Schlüssel und lässt deren restliche
Mitglieder passieren – die Gruppe wird vollständig, das Intervall
gilt ab dem Lauf.

### 2.3 Gruppen: ein Stand nur bei echter Änderung

- Der Partner-Zweig läuft nur noch, wenn in der Gruppe in diesem Lauf
  wirklich etwas übertragen wurde (`gkey in aktive_gruppen`) – ohne
  echte Änderung: kein Stand, keine Übertragung.
- Ein Partner, der in diesem Lauf bereits übertragen wurde
  (`im_lauf`), wird in beiden Zweigen (mit und ohne Drossel)
  übersprungen – kein zweiter Stand durch Doppel-Aufträge.
- `erzwinge` (Gruppenstempel für unveränderte Mitglieder) greift
  nicht mehr für Dateien, die in diesem Lauf schon übertragen wurden;
  ihre Aufträge laufen über den normalen Inhaltsvergleich leer.

### 2.4 Ehrliche Zählung

`upserts` zählt nur noch echte Kopien: der Auftrag selbst nur bei
`uebertragen`, Partner-Kopien werden mitgezählt („Partner
eingeschlossen"). Die Zeile „Übertragungslauf" erscheint nur, wenn
mindestens eine Datei kopiert oder in den Papierkorb verschoben
wurde. `synced_total` stieg im Leerlauf nur über die erzwungenen
Schein-Kopien – mit 2.3 entfallen die, der Zähler ruht.

### 2.5 Unverändert (geprüft)

Ablage des Abzugs in der Quelle, Gruppe `user` + Abzug,
Wiederherstellung per `dconf load` und die Sperre gegen rohes
Überschreiben von `user` unverändert (`restore_version` unangetastet);
F1 aus 0.2.9 (Staffel, Problemdateien, Hinweis-Zustand) und die
Löschregeln aus 0.2.4 unverändert – die F1-Tests laufen ohne
Anpassung weiter (17/17 grün). Andere Gruppen (z. B. Thunderbird)
folgen denselben Regeln – abgedeckt durch den Pflicht-Test.

### Bewusste Entscheidungen (keine Abweichungen vom Soll)

- `drossel_im_lauf` ist eine Lauf-lokale Ergänzung der
  Drossel-Mechanik, keine Änderung des Drossel-Modells (7c bleibt:
  höchstens einmal je Intervall, letzter Stand nachlaufend).
- `tests/test_dconf.py` ist unverändert (Auftrag) und läuft 6/6 grün:
  Die Attrappe ersetzt `_write_dconf_dump` ganz, die neue
  Inhaltsprüfung liegt innerhalb der echten Methode.
- Während der Entwicklung sichtbar geworden (eigener Bestandstest
  `test_gruppe_wird_gemeinsam_gedrosselt_und_gesichert` fiel zunächst
  rot): Der Partner-Zweig eines späten Gruppenauftrags erzwang einen
  zweiten Stand derselben Datei im selben Lauf (Stempel-Kollision
  `…-1`) – behoben durch den `im_lauf`-Schutz, exakt Punkt 2.3,
  letzter Spiegelstrich.

## 4. Tests

| Abnahmepunkt (Auftrag) | Nachweis |
|---|---|
| Ruhe-Tests 1–6 (`test_abnahme_ruhe.py`, echte Überwachung) | 6/6 grün (Basislauf: 6/6 rot) |
| Pflicht-Test Thunderbird (nur `key4.db` geändert → je 1 Stand, gleicher Stempel, danach Ruhe) | `tests/test_0_2_10.py::test_thunderbird_ein_mitglied_geaendert_ein_stand_dann_ruhe` |
| 2.1 Inhaltsvergleich des Abzugs (Inode/mtime stabil) | `test_abzug_nur_bei_inhaltsaenderung_neu` |
| 2.2 Drossel scharf durch Partner, kein Abzug in der Wartezeit | `test_drossel_scharf_durch_partner_und_kein_abzug_in_der_wartezeit` |
| 2.3 kein Doppel-Stand bei Doppel-Auftrag | `test_kein_zweiter_stand_bei_doppeltem_auftrag_im_lauf` |
| 2.4 Zählung nur echter Kopien (Partner mitgezählt) | `test_protokoll_zaehlt_nur_echte_kopien` |
| Bestand (inkl. `test_dconf.py` unverändert, F1 0.2.9) | volle Suite, siehe unten |

### Ergebnisse (2026-11-24)

- Eigene Suite `tests/`: **262 bestanden**, 1 übersprungen
  (257 aus 0.2.9 + 5 neu für 0.2.10; kein Bestandstest angepasst).
- GUI-Suite `tests/test_gui_smoke.py`: **29 bestanden** (unverändert,
  keine GUI-Änderung in diesem Auftrag).
- Abnahmepaket 0.2.10 (unverändert, sha256-Nachweis oben):
  **82/82 bestanden** (76 bisherige + 6 Ruhe-Tests).
- Kein Refactoring außerhalb der genannten Stellen.

## 5. Offene Punkte

- **Praxisnachweis (Anwender, Abschnitt 5 des Auftrags):**
  0.2.10 installieren, Nautilus öffnen/schließen, dann
  `tail -f ~/.local/share/crosswalk/crosswalk.log` – höchstens eine
  Zeile zum Baustein, keine 2,5-s-Takte;
  `for i in $(seq 8); do stat -c '%y' ~/.config/dconf/dconf-sicherung.txt; sleep 3; done`
  muss 8× dieselbe Zeit zeigen; Ruhetest über Nacht. Danach der
  noch offene F1-Praxisnachweis aus 0.2.9 (Datei ohne Leserecht).
- Das Aufräumen der vorhandenen Duplikate auf dem NAS übernimmt der
  Pflegelauf nach seinen Regeln (Auftrag, Abschnitt 3).
- Nicht Teil dieses Auftrags (unverändert eingeplant): C6, C7, F2.
