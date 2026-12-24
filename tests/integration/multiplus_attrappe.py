"""Meldet auf dem Testbus Spannung und Strom eines MultiPlus."""

from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib
from vedbus import VeDbusService

SPANNUNG = 53.4
STROM = 0.0


def main() -> None:
    DBusGMainLoop(set_as_default=True)
    dienst = VeDbusService("com.victronenergy.vebus.attrappe", register=False)
    dienst.add_path("/Dc/0/Voltage", SPANNUNG, writeable=True)
    dienst.add_path("/Dc/0/Current", STROM, writeable=True)
    dienst.register()
    GLib.MainLoop().run()


if __name__ == "__main__":
    main()
