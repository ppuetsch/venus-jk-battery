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

The tests in `tests/integration` start the real driver on simulated serial ports. They need Linux, D-Bus and Victron's
[velib_python](https://github.com/victronenergy/velib_python); `tests/integration/Dockerfile` contains the rest.

License: [AGPL-3.0](LICENSE)
