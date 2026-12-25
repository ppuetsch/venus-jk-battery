"""A BMS on a USB adapter that can be unplugged and plugged in again."""

import os
import select
import time
from pathlib import Path
from threading import Thread

from venus_jk_battery.read_request import read_all_request

CHECK_INTERVAL_SECONDS = 0.05


class SimulatedBms:
    def __init__(self, path: Path, response: bytes) -> None:
        self.path = path
        self.response = response
        self.responds = True
        self.delay_seconds = 0.0
        self.plug_in()

    def plug_in(self) -> None:
        controller_side, device_side = os.openpty()
        self.path.symlink_to(os.ttyname(device_side))
        self._plugged_in = True
        self._server = Thread(target=self._serve, args=(controller_side, device_side), daemon=True)
        self._server.start()

    def unplug(self) -> None:
        self.path.unlink()
        self._plugged_in = False
        self._server.join()

    def _serve(self, controller_side: int, device_side: int) -> None:
        received = b""
        while self._plugged_in:
            if select.select([controller_side], [], [], CHECK_INTERVAL_SECONDS)[0]:
                received += os.read(controller_side, 1024)
            if received.endswith(read_all_request()):
                received = b""
                self._respond(controller_side)
        os.close(controller_side)
        os.close(device_side)

    def _respond(self, controller_side: int) -> None:
        if self.responds:
            time.sleep(self.delay_seconds)
            os.write(controller_side, self.response)
