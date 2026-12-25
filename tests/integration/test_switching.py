"""Checks the switching scripts in a replica of the file tree. The commands of Venus are fakes."""

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[2] / "venus"
ORIGINAL_RC_LOCAL = "#!/bin/bash\nsh /data/other.sh\n\nbash /data/apps/old/enable.sh --boot > /dev/null 2>&1 &\n"
START_LINE_BEFORE_RENAMING = "sh /data/apps/venus-jk-battery/venus/einschalten.sh > /dev/null 2>&1 &\n"
"""The scripts had German names until 2026-12-25. An installation from that time must find its way back too."""
START_LINE_MARKER = "/data/apps/venus-jk-battery/venus/"
COMMANDS = ("svc", "udevadm", "dbus", "sleep")

pytestmark = pytest.mark.skipif(os.name == "nt", reason="needs a Unix shell")


@dataclass
class Venus:
    root: Path

    def __post_init__(self) -> None:
        for directory in ("service", "tmp", "dev/serial/by-path", "opt/victronenergy/serial-starter", "fakes"):
            (self.root / directory).mkdir(parents=True)
        shutil.copytree(SCRIPTS, self.scripts)
        self.rc_local.write_text(ORIGINAL_RC_LOCAL)
        for command in COMMANDS:
            self.fake(command)
        (self.root / "opt/victronenergy/serial-starter/stop-tty.sh").write_text(self._call_log_script("stop-tty"))
        for number, socket in enumerate((2, 4, 5), start=1):
            (self.root / f"dev/ttyUSB{number}").touch()
            serial_port = self.root / f"dev/serial/by-path/platform-3f980000.usb-usb-0:1.{socket}:1.0-port0"
            serial_port.symlink_to(self.root / f"dev/ttyUSB{number}")
            (self.root / f"tmp/ttyUSB{number}.prog").touch()

    @property
    def scripts(self) -> Path:
        return self.root / "data/apps/venus-jk-battery/venus"

    @property
    def rc_local(self) -> Path:
        return self.root / "data/rc.local"

    @property
    def service(self) -> Path:
        return self.root / "service/venus-jk-battery"

    @property
    def udev_rule(self) -> Path:
        return self.root / "run/udev/rules.d/zz-venus-jk-battery.rules"

    @property
    def calls(self) -> list[str]:
        return (self.root / "calls").read_text().splitlines()

    def fake(self, command: str, afterwards: str = "") -> None:
        file = self.root / "fakes" / command
        file.write_text(self._call_log_script(command) + afterwards)
        file.chmod(0o755)

    def _call_log_script(self, command: str) -> str:
        return f'#!/bin/sh\necho "{command} $*" >> "{self.root}/calls"\n'

    def run(self, script: str) -> int:
        environment = {
            "PATH": f"{self.root}/fakes:{os.environ['PATH']}",
            "TEST_ROOT": str(self.root),
            "SECONDS_UNTIL_ROLLBACK": "2",
        }
        return subprocess.run(["sh", str(self.scripts / script)], env=environment, check=False).returncode  # noqa: S603, S607

    @property
    def program(self) -> Path:
        return self.scripts.parent / "src"

    def create_versions(self) -> None:
        for directory, version in ((self.program, "old"), (self.scripts.parent / "new/src", "new")):
            directory.mkdir(parents=True)
            (directory / "version").write_text(version)

    def running_version(self) -> str:
        return (self.program / "version").read_text()

    def start_as_before_renaming(self) -> None:
        self.rc_local.write_text(ORIGINAL_RC_LOCAL + START_LINE_BEFORE_RENAMING)

    def start_scripts(self) -> list[str]:
        lines = self.rc_local.read_text().splitlines()
        return [line.split()[1].removeprefix(START_LINE_MARKER) for line in lines if START_LINE_MARKER in line]

    def is_switched_on(self) -> bool:
        return (self.service / "run").exists() and self.udev_rule.exists()

    def is_back_to_original(self) -> bool:
        traces = [self.service, self.udev_rule, self.root / "var/volatile/services/venus-jk-battery"]
        return self.rc_local.read_text() == ORIGINAL_RC_LOCAL and not any(map(os.path.lexists, traces))


@pytest.fixture
def venus(tmp_path: Path) -> Venus:
    return Venus(tmp_path)


def test_switching_on_keeps_the_replaced_driver_away_before_the_new_one_starts(venus: Venus) -> None:
    assert venus.run("switch_on.sh") == 0
    assert venus.is_switched_on()
    assert venus.calls[-1] == "stop-tty ttyUSB1 ttyUSB2 ttyUSB3"
    assert [call.split()[1] for call in venus.calls[:-1]] == ["control", "trigger", "settle"]


def test_switching_on_repeatedly_as_on_every_boot_does_no_harm(venus: Venus) -> None:
    venus.run("switch_on.sh")
    assert venus.run("switch_on.sh") == 0
    assert venus.is_switched_on()
    assert venus.rc_local.read_text().count("venus-jk-battery/venus/switch_on.sh") == 1


def test_switching_off_leaves_no_traces(venus: Venus) -> None:
    venus.run("switch_on.sh")
    assert venus.run("switch_off.sh") == 0
    assert venus.is_back_to_original()
    assert list((venus.root / "tmp").iterdir()) == []
    assert "udevadm trigger" in venus.calls[-2]


def test_switching_over_stays_when_all_packs_respond(venus: Venus) -> None:
    venus.fake("dbus", "echo 3\n")
    assert venus.run("switch_over.sh") == 0
    assert venus.is_switched_on()


@pytest.mark.parametrize("response", ["echo 2", "echo 'value = []'", "exit 1"])
def test_switching_over_reverts_by_itself_when_a_pack_is_missing(venus: Venus, response: str) -> None:
    venus.fake("dbus", response + "\n")
    assert venus.run("switch_over.sh") == 1
    assert venus.is_back_to_original()


def test_update_swaps_only_while_the_service_is_stopped(venus: Venus) -> None:
    venus.create_versions()
    venus.fake("dbus", "echo 3\n")
    venus.fake("svc", f'cat "{venus.program}/version" >> "{venus.root}/calls"; echo >> "{venus.root}/calls"\n')

    assert venus.run("update.sh") == 0
    assert venus.running_version() == "new"
    service = venus.service
    assert venus.calls[:5] == [f"svc -d {service}", "old", "sleep 2", f"svc -u {service}", "new"]


def test_update_returns_to_the_previous_version(venus: Venus) -> None:
    venus.create_versions()
    venus.fake("dbus", "echo 2\n")

    assert venus.run("update.sh") == 1
    assert venus.running_version() == "old"
    assert venus.calls[-1] == f"svc -u {venus.service}"


def test_update_without_a_new_version_leaves_the_service_running(venus: Venus) -> None:
    assert venus.run("update.sh") == 2
    assert not (venus.root / "calls").exists()


def test_switching_on_replaces_the_start_line_from_before_renaming(venus: Venus) -> None:
    venus.start_as_before_renaming()
    assert venus.run("switch_on.sh") == 0
    assert venus.start_scripts() == ["switch_on.sh"]


def test_switching_off_removes_the_start_line_from_before_renaming(venus: Venus) -> None:
    venus.start_as_before_renaming()
    assert venus.run("switch_off.sh") == 0
    assert venus.is_back_to_original()


@pytest.mark.parametrize(("packs", "start_script"), [(3, "switch_on.sh"), (2, "einschalten.sh")])
def test_only_a_successful_update_replaces_the_start_line(venus: Venus, packs: int, start_script: str) -> None:
    venus.start_as_before_renaming()
    venus.create_versions()
    venus.fake("dbus", f"echo {packs}\n")
    venus.run("update.sh")
    assert venus.start_scripts() == [start_script]
