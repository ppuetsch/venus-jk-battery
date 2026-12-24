# Dieselbe Python-Version wie Venus OS 3.8x, dazu D-Bus.
FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends \
    dbus python3-dbus python3-gi python3-serial python3-pytest python3-hypothesis && rm -rf /var/lib/apt/lists/*
WORKDIR /repo
# Jeder Test bekommt seinen eigenen Bus, deshalb können alle gleichzeitig laufen.
CMD ["sh", "-c", "python3 -m pytest -q --collect-only -p no:cacheprovider tests/integration | grep :: | \
     xargs -P 4 -I{} dbus-run-session -- python3 -m pytest -q -p no:cacheprovider {}"]
