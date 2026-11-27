"""D-Bus-Nachweis für Auftrag 0.3.7 (Nachweis 5.2): Die Leiste erreicht
die Anwendung unter der neuen Kennung.

Prüft mit echtem Fenster (xvfb) und eigenem Session-Bus
(dbus-run-session):

1. ``Gtk.Application.get_application_id()`` ergibt ``de.f43.Crosswalk``.
2. Der D-Bus-Objektpfad der Anwendung ist ``/de/f43/Crosswalk`` (so
   leitet GApplication ihn aus der Kennung ab).
3. Über ``Gio.DBusActionGroup.get`` mit Kennung und Objektpfad aus
   ``crosswalk/gui/tray.py`` wird die Aktion ``show`` ausgelöst – das
   Fenster erscheint (genau der Aufruf, den die Leiste macht).
4. Das Statussignal „Changed" auf ``de.f43.Crosswalk.Status`` am
   Objektpfad kommt an (Abonnement wie in ``tray.py``).

Aufruf (im Quellbaum):

    xvfb-run -a dbus-run-session -- python3 dbus_nachweis.py

Das Skript ist Nachweisinstrument und gehört nicht zur Anwendung.
"""
from __future__ import annotations

import logging
import sys
import tempfile
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gio, GLib  # noqa: E402

from crosswalk import i18n as _i18n  # noqa: E402
from crosswalk.config import Config  # noqa: E402
from crosswalk.engine import SyncEngine  # noqa: E402
from crosswalk.state import StateDB  # noqa: E402

_i18n.aktivieren("de")


def _pump(ms: int = 50) -> None:
    ende = time.monotonic() + ms / 1000
    ctx = GLib.MainContext.default()
    while time.monotonic() < ende:
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.005)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="cw-kennung-"))
    (tmp / "quelle").mkdir()
    (tmp / "ziel").mkdir()
    db = StateDB(tmp / "state.db")
    cfg = Config(tmp / "config.json")
    cfg.set("source", str(tmp / "quelle"))
    cfg.set("target", str(tmp / "ziel"))
    engine = SyncEngine(cfg, db, logging.getLogger("crosswalk-kennung"))

    from crosswalk.gui.app import CrosswalkApp
    from crosswalk.logger import ring_handler

    # Kennung und Objektpfad aus tray.py – gelesen wie der Abnahmetest,
    # ohne das Modul zu laden (es zieht GTK3 an, unverträglich mit GTK4
    # in diesem Prozess).
    import re as _re
    import crosswalk as _cw
    _tray = (Path(_cw.__file__).resolve().parent / "gui/tray.py"
             ).read_text(encoding="utf-8")
    tray_app_id = _re.search(r'^APP_ID\s*=\s*"([^"]+)"', _tray, _re.M).group(1)
    tray_pfad = _re.search(r'^OBJECT_PATH\s*=\s*"([^"]+)"', _tray, _re.M).group(1)
    tray_iface = _re.search(r'^STATUS_IFACE\s*=\s*"([^"]+)"', _tray, _re.M).group(1)

    app = CrosswalkApp(engine, ring_handler, start_hidden=True)
    if not app.register(None):
        print("ÜBERSPRUNGEN: kein Session-Bus (dbus-run-session nötig)")
        return 2
    _pump(300)

    # 1. Kennung der Anwendung
    app_id = app.get_application_id()
    print(f"1. get_application_id(): {app_id}")
    assert app_id == "de.f43.Crosswalk", app_id

    # 2. Objektpfad, wie GApplication ihn aus der Kennung ableitet
    pfad = app.get_dbus_object_path()
    print(f"2. get_dbus_object_path(): {pfad}")
    assert pfad == "/de/f43/Crosswalk", pfad
    assert pfad == tray_pfad, (pfad, tray_pfad)

    # 3. Aktion „show" über D-Bus auslösen – wie die Leiste es tut
    conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    actions = Gio.DBusActionGroup.get(conn, tray_app_id, tray_pfad)
    for _ in range(100):
        _pump(30)
        if "show" in actions.list_actions():
            break
    verfuegbar = actions.list_actions()
    print(f"3. Aktionen am Bus ({tray_app_id}, {tray_pfad}): "
          f"{sorted(verfuegbar)}")
    assert "show" in verfuegbar, verfuegbar
    assert app.window is None or not app.window.get_visible()
    actions.activate_action("show", None)
    for _ in range(100):
        _pump(30)
        if app.window is not None and app.window.get_visible():
            break
    sichtbar = app.window is not None and app.window.get_visible()
    print(f"   Aktion „show“ ausgelöst – Fenster sichtbar: {sichtbar}")
    assert sichtbar, "Fenster erscheint nicht über die D-Bus-Aktion"

    # 4. Statussignal „Changed" abonnieren und empfangen
    empfangen: list[tuple] = []

    def _bei_status(_c, _sender, _pfad, _iface, _signal, nutzlast):
        empfangen.append(nutzlast.unpack())

    conn.signal_subscribe(
        tray_app_id,
        tray_iface,
        "Changed",
        tray_pfad,
        None,
        Gio.DBusSignalFlags.NONE,
        _bei_status,
    )
    app.publish_status(engine.snapshot())
    for _ in range(100):
        _pump(30)
        if empfangen:
            break
    print(f"4. Statussignal auf {tray_iface} empfangen: "
          f"{bool(empfangen)} – Nutzlast: {empfangen[:1]}")
    assert empfangen, "Statussignal kam nicht an"

    try:
        app.window.destroy()
    except Exception:
        pass
    engine.state_db.close()
    print("D-Bus-Nachweis 0.3.7: alle vier Punkte bestanden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
