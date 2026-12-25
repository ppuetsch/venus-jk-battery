# venus-jk-battery

Victron Venus OS driver for parallel LiFePO4 packs with JK BMS, presented to the system as one battery.

**Status:** under construction. The driver runs in tests against recorded telegrams and a private D-Bus, but has not
been installed on a Venus device yet.

It is written for one specific installation: three packs in parallel, three USB adapters, fixed limits. Do not use it
for other batteries without changing `packs.py` and `stromgrenzen.py`.

## Documentation (German)

- [Decisions and their reasons](docs/fachlogik.md): limits, failure handling, voltages
- [What is known about the JK BMS protocol](docs/protokoll.md)

## Development

```sh
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

The tests in `tests/integration` start the real driver on simulated serial ports and a private D-Bus, then unplug
adapters, silence packs and kill processes:

```sh
docker build -t venus-jk-battery-test tests/integration
docker run --rm -v "$PWD:/repo:ro" venus-jk-battery-test
```

Mutation tests run on GitHub Actions; locally they need Linux: `uv run --with mutmut==3.10.0 mutmut run`.

## Installing on the GX device

The scripts in `venus/` leave `dbus-serialbattery` installed. They only take the USB adapters away from it, so the way
back is one command.

```sh
git archive HEAD src venus | ssh root@venus 'mkdir -p /data/apps/venus-jk-battery && tar x -C /data/apps/venus-jk-battery'
ssh root@venus 'nohup sh /data/apps/venus-jk-battery/venus/umschalten.sh > /tmp/umschalten.log 2>&1 &'
```

`umschalten.sh` switches over and returns to the old driver by itself unless all three packs answer within a minute.
`ausschalten.sh` returns to the old driver at any time. The driver logs to `/var/log/venus-jk-battery/current`.
The USB ports of the adapters are set in `venus/gemeinsam.sh`.

Charging and discharging stop while switching, for about 15 seconds when it was first done.

To update a running driver, unpack the new version next to it. `aktualisieren.sh` swaps the two and returns to the
previous version by itself unless all three packs answer within a minute:

```sh
git archive --prefix=neu/ HEAD src venus | ssh root@venus 'cd /data/apps/venus-jk-battery && rm -rf neu && tar x && cp -R neu/venus .'
ssh root@venus 'nohup sh /data/apps/venus-jk-battery/venus/aktualisieren.sh > /tmp/aktualisieren.log 2>&1 &'
```

## Comparing with the old driver

The new driver can be checked against real data without installing it. Record on the GX device, both at the same time,
then replay the telegrams on a PC:

```sh
ssh root@venus 'nice -n 19 python3 - --dauer 600 ttyUSB1 ttyUSB2 ttyUSB3' < werkzeuge/usb_mitschnitt.py > new.jsonl &
ssh root@venus 'nice -n 19 python3 - --dauer 600' < werkzeuge/venus_werte.py > old.jsonl
PYTHONPATH=src uv run python werkzeuge/vergleich.py new.jsonl old.jsonl
```

Recordings contain serial numbers and the BMS password. Do not publish them.

License: [AGPL-3.0](LICENSE)
