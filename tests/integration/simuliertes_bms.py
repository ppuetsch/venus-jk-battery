"""Ein BMS an einem USB-Adapter, der sich abziehen und wieder anstecken lässt."""

import os
import select
import time
from pathlib import Path
from threading import Thread

from venus_jk_battery.leseanfrage import alles_lesen

PRUEFABSTAND_SEKUNDEN = 0.05


class SimuliertesBms:
    def __init__(self, pfad: Path, antwort: bytes) -> None:
        self.pfad = pfad
        self.antwort = antwort
        self.antwortet = True
        self.verzoegerung_sekunden = 0.0
        self.anstecken()

    def anstecken(self) -> None:
        steuerseite, geraeteseite = os.openpty()
        self.pfad.symlink_to(os.ttyname(geraeteseite))
        self._steckt = True
        self._bedienung = Thread(target=self._bedienen, args=(steuerseite, geraeteseite), daemon=True)
        self._bedienung.start()

    def abziehen(self) -> None:
        self.pfad.unlink()
        self._steckt = False
        self._bedienung.join()

    def _bedienen(self, steuerseite: int, geraeteseite: int) -> None:
        eingang = b""
        while self._steckt:
            if select.select([steuerseite], [], [], PRUEFABSTAND_SEKUNDEN)[0]:
                eingang += os.read(steuerseite, 1024)
            if eingang.endswith(alles_lesen()):
                eingang = b""
                self._antworten(steuerseite)
        os.close(steuerseite)
        os.close(geraeteseite)

    def _antworten(self, steuerseite: int) -> None:
        if self.antwortet:
            time.sleep(self.verzoegerung_sekunden)
            os.write(steuerseite, self.antwort)
