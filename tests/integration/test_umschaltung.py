"""Prüft die Umschaltskripte in einem nachgebauten Dateibaum. Die Befehle von Venus sind Attrappen."""

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

SKRIPTE = Path(__file__).parents[2] / "venus"
RC_LOCAL_VORHER = "#!/bin/bash\nsh /data/anderes.sh\n\nbash /data/apps/alt/enable.sh --boot > /dev/null 2>&1 &\n"
BEFEHLE = ("svc", "udevadm", "dbus", "sleep")

pytestmark = pytest.mark.skipif(os.name == "nt", reason="braucht eine Unix-Shell")


@dataclass
class Venus:
    wurzel: Path

    def __post_init__(self) -> None:
        for ordner in ("service", "tmp", "dev/serial/by-path", "opt/victronenergy/serial-starter", "attrappen"):
            (self.wurzel / ordner).mkdir(parents=True)
        shutil.copytree(SKRIPTE, self.skripte)
        self.rc_local.write_text(RC_LOCAL_VORHER)
        for befehl in BEFEHLE:
            self.attrappe(befehl)
        (self.wurzel / "opt/victronenergy/serial-starter/stop-tty.sh").write_text(self._mitschrift("stop-tty"))
        for nummer, buchse in enumerate((2, 4, 5), start=1):
            (self.wurzel / f"dev/ttyUSB{nummer}").touch()
            anschluss = self.wurzel / f"dev/serial/by-path/platform-3f980000.usb-usb-0:1.{buchse}:1.0-port0"
            anschluss.symlink_to(self.wurzel / f"dev/ttyUSB{nummer}")
            (self.wurzel / f"tmp/ttyUSB{nummer}.prog").touch()

    @property
    def skripte(self) -> Path:
        return self.wurzel / "data/apps/venus-jk-battery/venus"

    @property
    def rc_local(self) -> Path:
        return self.wurzel / "data/rc.local"

    @property
    def dienst(self) -> Path:
        return self.wurzel / "service/venus-jk-battery"

    @property
    def udev_regel(self) -> Path:
        return self.wurzel / "run/udev/rules.d/zz-venus-jk-battery.rules"

    @property
    def aufrufe(self) -> list[str]:
        return (self.wurzel / "aufrufe").read_text().splitlines()

    def attrappe(self, befehl: str, danach: str = "") -> None:
        datei = self.wurzel / "attrappen" / befehl
        datei.write_text(self._mitschrift(befehl) + danach)
        datei.chmod(0o755)

    def _mitschrift(self, befehl: str) -> str:
        return f'#!/bin/sh\necho "{befehl} $*" >> "{self.wurzel}/aufrufe"\n'

    def ausfuehren(self, skript: str) -> int:
        umgebung = {
            "PATH": f"{self.wurzel}/attrappen:{os.environ['PATH']}",
            "WURZEL": str(self.wurzel),
            "SEKUNDEN_BIS_ZUR_UMKEHR": "2",
        }
        return subprocess.run(["sh", str(self.skripte / skript)], env=umgebung, check=False).returncode  # noqa: S603, S607

    @property
    def programm(self) -> Path:
        return self.skripte.parent / "src"

    def fassungen_anlegen(self) -> None:
        for ordner, fassung in ((self.programm, "alt"), (self.skripte.parent / "neu/src", "neu")):
            ordner.mkdir(parents=True)
            (ordner / "fassung").write_text(fassung)

    def laufende_fassung(self) -> str:
        return (self.programm / "fassung").read_text()

    def ist_eingeschaltet(self) -> bool:
        return (self.dienst / "run").exists() and self.udev_regel.exists()

    def ist_wie_vorher(self) -> bool:
        spuren = [self.dienst, self.udev_regel, self.wurzel / "var/volatile/services/venus-jk-battery"]
        return self.rc_local.read_text() == RC_LOCAL_VORHER and not any(map(os.path.lexists, spuren))


@pytest.fixture
def venus(tmp_path: Path) -> Venus:
    return Venus(tmp_path)


def test_einschalten_haelt_den_abgeloesten_treiber_fern_bevor_der_neue_startet(venus: Venus) -> None:
    assert venus.ausfuehren("einschalten.sh") == 0
    assert venus.ist_eingeschaltet()
    assert venus.aufrufe[-1] == "stop-tty ttyUSB1 ttyUSB2 ttyUSB3"
    assert [aufruf.split()[1] for aufruf in venus.aufrufe[:-1]] == ["control", "trigger", "settle"]


def test_mehrfaches_einschalten_wie_bei_jedem_start_schadet_nicht(venus: Venus) -> None:
    venus.ausfuehren("einschalten.sh")
    assert venus.ausfuehren("einschalten.sh") == 0
    assert venus.ist_eingeschaltet()
    assert venus.rc_local.read_text().count("venus-jk-battery/venus/einschalten.sh") == 1


def test_ausschalten_hinterlaesst_keine_spuren(venus: Venus) -> None:
    venus.ausfuehren("einschalten.sh")
    assert venus.ausfuehren("ausschalten.sh") == 0
    assert venus.ist_wie_vorher()
    assert list((venus.wurzel / "tmp").iterdir()) == []
    assert "udevadm trigger" in venus.aufrufe[-2]


def test_umschalten_bleibt_wenn_alle_packs_antworten(venus: Venus) -> None:
    venus.attrappe("dbus", "echo 3\n")
    assert venus.ausfuehren("umschalten.sh") == 0
    assert venus.ist_eingeschaltet()


@pytest.mark.parametrize("antwort", ["echo 2", "echo 'value = []'", "exit 1"])
def test_umschalten_kehrt_von_selbst_um_wenn_ein_pack_fehlt(venus: Venus, antwort: str) -> None:
    venus.attrappe("dbus", antwort + "\n")
    assert venus.ausfuehren("umschalten.sh") == 1
    assert venus.ist_wie_vorher()


def test_aktualisieren_tauscht_nur_bei_gestopptem_dienst(venus: Venus) -> None:
    venus.fassungen_anlegen()
    venus.attrappe("dbus", "echo 3\n")
    venus.attrappe(
        "svc", f'cat "{venus.programm}/fassung" >> "{venus.wurzel}/aufrufe"; echo >> "{venus.wurzel}/aufrufe"\n'
    )

    assert venus.ausfuehren("aktualisieren.sh") == 0
    assert venus.laufende_fassung() == "neu"
    dienst = venus.dienst
    assert venus.aufrufe[:5] == [f"svc -d {dienst}", "alt", "sleep 2", f"svc -u {dienst}", "neu"]


def test_aktualisieren_kehrt_zur_vorherigen_fassung_zurueck(venus: Venus) -> None:
    venus.fassungen_anlegen()
    venus.attrappe("dbus", "echo 2\n")

    assert venus.ausfuehren("aktualisieren.sh") == 1
    assert venus.laufende_fassung() == "alt"
    assert venus.aufrufe[-1] == f"svc -u {venus.dienst}"


def test_aktualisieren_ohne_neue_fassung_laesst_den_dienst_laufen(venus: Venus) -> None:
    assert venus.ausfuehren("aktualisieren.sh") == 2
    assert not (venus.wurzel / "aufrufe").exists()
