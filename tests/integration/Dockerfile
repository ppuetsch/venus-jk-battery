# The same Python version as Venus OS 3.8x, plus D-Bus and the library by Victron.
# docker build -t venus-jk-battery-test tests/integration
# docker run --rm -v "$PWD:/repo:ro" venus-jk-battery-test
FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends \
    dbus python3-dbus python3-gi python3-serial python3-pytest && rm -rf /var/lib/apt/lists/*
ARG VELIB_COMMIT=17bbcd4c632d3eda484cde611dc78bf8c2ba469f
ADD https://raw.githubusercontent.com/victronenergy/velib_python/${VELIB_COMMIT}/vedbus.py \
    https://raw.githubusercontent.com/victronenergy/velib_python/${VELIB_COMMIT}/ve_utils.py /velib/
RUN chmod -R a+rX /velib && useradd --create-home tester
USER tester
ENV PYTHONPATH=/repo/src:/velib PYTHONDONTWRITEBYTECODE=1
WORKDIR /repo
# Each test gets a bus of its own, so all of them can run at the same time.
CMD ["sh", "-c", "python3 -m pytest -q --collect-only -p no:cacheprovider tests/integration | grep :: | \
     xargs -d '\\n' -P 8 -I{} dbus-run-session -- python3 -m pytest -q -p no:cacheprovider {}"]
