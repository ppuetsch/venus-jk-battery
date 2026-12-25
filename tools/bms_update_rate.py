"""Measures how often a BMS renews its current reading, with several single requests per pause.

    python3 bms_update_rate.py ttyUSB2 > rate.jsonl

The interval of 100 ms is the smallest the protocol allows. The safety rules of bms_experiments.py apply.
"""

import json
import sys
import time

import serial
from bms_experiments import BAUDRATE, PROTOCOL_INTERVAL_SECONDS, Observer
from read_requests import read_field_request

CURRENT = 0x84
ROUNDS = 25
REQUESTS_PER_PAUSE = 6


def use_pause(observer: Observer, interface: serial.Serial, round_number: int) -> None:
    request = read_field_request(CURRENT)
    observer.wait_for_regular_response()
    time.sleep(PROTOCOL_INTERVAL_SECONDS)
    for _ in range(REQUESTS_PER_PAUSE):
        recorded_at = time.time()
        interface.write(request)
        response = observer.collect_response(request, PROTOCOL_INTERVAL_SECONDS)
        print(json.dumps({"round_number": round_number, "time": recorded_at, "response": response.hex()}), flush=True)


def main() -> None:
    port = sys.argv[1]
    observer = Observer(port)
    with serial.Serial(f"/dev/{port}", baudrate=BAUDRATE, timeout=0) as interface:
        for round_number in range(ROUNDS):
            use_pause(observer, interface, round_number)
        observer.wait_for_regular_response()
    print("The BMS still responds regularly to the old driver.", file=sys.stderr)


if __name__ == "__main__":
    main()
