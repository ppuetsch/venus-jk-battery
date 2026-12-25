"""Starts the driver: python -m venus_jk_battery <port> <port> <port>"""

import logging
import os
import signal
import sys
import threading
import traceback
from collections.abc import Callable
from time import monotonic

from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

from venus_jk_battery.battery import Battery
from venus_jk_battery.dbus_values import dbus_values
from venus_jk_battery.polling import DevicePath, Mailbox, start_polling
from venus_jk_battery.venus import BatteryService, MultiPlus, connect_bus

TICK_MILLISECONDS = 1000
TICK_COUNTS_AS_HANGING_AFTER = 15
"""Seconds. A hanging driver would stay on the bus with frozen values."""


class Driver:
    def __init__(self, mailbox: Mailbox) -> None:
        self._bus = connect_bus()
        self._mailbox = mailbox
        self._multiplus = MultiPlus(self._bus)
        self._battery = Battery()
        self._service: BatteryService | None = None

    def tick(self) -> None:
        """Registers only once a pack has responded. Before that there would be nothing but guesses to publish."""
        _set_deadline_for_next_tick()
        receptions = self._mailbox.collect()
        if not receptions:
            return
        values = dbus_values(self._battery.update(monotonic(), receptions, self._multiplus.read()))
        if self._service is None:
            self._service = BatteryService(self._bus, values)
        self._service.publish(values)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    threading.excepthook = lambda error: _exit_process(error.exc_value)
    DBusGMainLoop(set_as_default=True)
    _poll_and_publish(sys.argv[1:])


def _poll_and_publish(ports: list[DevicePath]) -> None:
    mailbox = Mailbox()
    for path in ports:
        start_polling(path, mailbox)
    GLib.timeout_add(TICK_MILLISECONDS, _or_exit(Driver(mailbox).tick))
    GLib.MainLoop().run()


def _set_deadline_for_next_tick() -> None:
    """When the deadline passes, the kernel ends the process. That works even if Python itself is stuck."""
    signal.alarm(TICK_COUNTS_AS_HANGING_AFTER)


def _or_exit(task: Callable[[], None]) -> Callable[[], bool]:
    """GLib swallows exceptions and would then publish the last values forever. Restarting is better."""

    def run() -> bool:
        try:
            task()
        except Exception as error:
            _exit_process(error)
        return True

    return run


def _exit_process(error: BaseException | None) -> None:
    traceback.print_exception(error)
    os._exit(1)


if __name__ == "__main__":
    main()
