# The same Python version as on the GX device (see .python-version), plus D-Bus and the library by Victron.
# docker build -t venus-jk-battery-test tests/integration
# docker run --rm -v "$PWD:/repo:ro" venus-jk-battery-test
FROM python:3.12.16-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
    dbus gcc pkg-config libcairo2-dev libdbus-1-dev libgirepository1.0-dev && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir dbus-python==1.3.2 PyGObject==3.48.2 pyserial==3.5 pytest==7.4.4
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
