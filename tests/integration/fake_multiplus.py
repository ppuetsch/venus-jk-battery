"""Publishes voltage and current of a MultiPlus on the test bus."""

from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib
from vedbus import VeDbusService

VOLTAGE = 53.4
CURRENT = 0.0


def main() -> None:
    DBusGMainLoop(set_as_default=True)
    service = VeDbusService("com.victronenergy.vebus.fake", register=False)
    service.add_path("/Dc/0/Voltage", VOLTAGE, writeable=True)
    service.add_path("/Dc/0/Current", CURRENT, writeable=True)
    service.register()
    GLib.MainLoop().run()


if __name__ == "__main__":
    main()
