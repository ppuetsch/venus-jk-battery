"""Records what the replaced driver and the MultiPlus publish on the D-Bus. Only reads.

Runs on the GX device without installation:

    ssh root@venus 'nice -n 19 python3 - --duration 60' < venus_values.py > old.jsonl
"""

import argparse
import json
import time

import dbus

BATTERY_PREFIX = "com.victronenergy.battery."
MULTIPLUS_PREFIX = "com.victronenergy.vebus."
TICK_SECONDS = 1.0
TICKS_PER_BATTERY_QUERY = 5
"""A battery publishes about 300 values. Asking more often would slow down the running driver."""

type Values = dict[str, float | str | None]


def services(bus: dbus.SystemBus, prefix: str) -> list[str]:
    return [str(name) for name in bus.list_names() if name.startswith(prefix)]


def read(bus: dbus.SystemBus, service: str, path: str) -> object:
    return bus.call_blocking(service, path, None, "GetValue", "", [], timeout=2)


def to_value(result: object) -> float | str | None:
    """Venus reports unknown values as an empty list."""
    if isinstance(result, int | float):
        return float(result)
    return str(result) if isinstance(result, str) else None


def battery_values(bus: dbus.SystemBus, service: str) -> Values:
    result = read(bus, service, "/")
    return {str(path): to_value(value) for path, value in result.items()} if isinstance(result, dict) else {}


def multiplus_values(bus: dbus.SystemBus, service: str) -> Values:
    return {path: to_value(read(bus, service, f"/{path}")) for path in ("Dc/0/Voltage", "Dc/0/Current", "Soc")}


def print_values(service: str, values: Values) -> None:
    print(json.dumps({"time": time.time(), "service": service, "values": values}), flush=True)


def tick(bus: dbus.SystemBus, *, with_batteries: bool) -> None:
    for service in services(bus, MULTIPLUS_PREFIX):
        print_values(service, multiplus_values(bus, service))
    for service in services(bus, BATTERY_PREFIX) if with_batteries else []:
        print_values(service, battery_values(bus, service))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--duration", type=float, required=True, help="seconds until it ends by itself")
    end = time.monotonic() + parser.parse_args().duration
    bus = dbus.SystemBus()
    number = 0
    while time.monotonic() < end:
        try:
            tick(bus, with_batteries=number % TICKS_PER_BATTERY_QUERY == 0)
        except dbus.DBusException as error:
            print(json.dumps({"time": time.time(), "error": str(error)}), flush=True)
        number += 1
        time.sleep(TICK_SECONDS)


if __name__ == "__main__":
    main()
