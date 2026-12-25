from typing import cast

import pytest
import serial
from builders import OLD_LF304
from case_files import RECORDED, SYNTHETIC, load_telegrams

from venus_jk_battery.measurement import parse_measurement
from venus_jk_battery.polling import Mailbox, poll_once
from venus_jk_battery.read_request import read_all_request

GOOD = load_telegrams(RECORDED)["old_lf304/discharge/01"]
DEFECTIVE = {case: data for case, data in load_telegrams(SYNTHETIC).items() if case.startswith("defective/")}


class FakePort:
    """Responds to every request with the same telegram."""

    port = "fake"

    def __init__(self, response: bytes) -> None:
        self._response = response
        self._input = b"remains of the last response"
        self.sent: list[bytes] = []

    @property
    def in_waiting(self) -> int:
        return len(self._input)

    def write(self, data: bytes) -> None:
        self.sent.append(data)
        self._input += self._response

    def read(self, count: int) -> bytes:
        result, self._input = self._input[:count], self._input[count:]
        return result


def polled(response: bytes) -> tuple[Mailbox, FakePort]:
    mailbox, port = Mailbox(), FakePort(response)
    poll_once(cast(serial.Serial, port), mailbox)
    return mailbox, port


def test_good_response_reaches_the_right_pack() -> None:
    mailbox, port = polled(GOOD)

    assert port.sent == [read_all_request()]
    assert {pack: reception.measurement for pack, reception in mailbox.collect().items()} == {
        OLD_LF304: parse_measurement(GOOD)
    }


@pytest.mark.parametrize("case", DEFECTIVE)
def test_corrupted_response_is_rejected(case: str) -> None:
    mailbox, _ = polled(DEFECTIVE[case])

    assert mailbox.collect() == {}
