# Dieselbe Python-Version wie Venus OS 3.8x, dazu D-Bus und die Bibliothek von Victron.
# docker build -t venus-jk-battery-test tests/integration
# docker run --rm -v "$PWD:/repo:ro" venus-jk-battery-test
FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends \
    dbus python3-dbus python3-gi python3-serial python3-pytest && rm -rf /var/lib/apt/lists/*
ARG VELIB_COMMIT=17bbcd4c632d3eda484cde611dc78bf8c2ba469f
ADD https://raw.githubusercontent.com/victronenergy/velib_python/${VELIB_COMMIT}/vedbus.py \
    https://raw.githubusercontent.com/victronenergy/velib_python/${VELIB_COMMIT}/ve_utils.py /velib/
RUN chmod -R a+rX /velib && useradd --create-home pruefer
USER pruefer
ENV PYTHONPATH=/repo/src:/velib PYTHONDONTWRITEBYTECODE=1
WORKDIR /repo
# Jeder Test bekommt seinen eigenen Bus, deshalb können alle gleichzeitig laufen.
CMD ["sh", "-c", "python3 -m pytest -q --collect-only -p no:cacheprovider tests/integration | grep :: | \
     xargs -d '\\n' -P 8 -I{} dbus-run-session -- python3 -m pytest -q -p no:cacheprovider {}"]
