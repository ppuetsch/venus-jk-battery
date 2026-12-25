#!/bin/sh
# Hands the three adapters to this driver. Also runs on every boot of Venus and may run repeatedly.
# Nothing changes in the replaced driver, switch_off.sh brings it back.
. "$(dirname "$(realpath "$0")")/common.sh"

keep_replaced_driver_away() {
    mkdir -p "$(dirname "$UDEV_RULE")"
    echo 'ACTION=="add", SUBSYSTEM=="tty", ENV{ID_VENDOR_ID}=="1a86", ENV{ID_MODEL_ID}=="7523", ENV{VE_SERVICE}="ignore"' \
        > "$UDEV_RULE"
    detect_adapters_again
}

release_ports() {
    # shellcheck disable=SC2046
    sh "$SERIAL_STARTER/stop-tty.sh" $(port_names)
}

start_service() {
    mkdir -p "$SERVICE_DIRECTORY"
    cp -R "$SOURCE/service/." "$SERVICE_DIRECTORY"
    chmod +x "$SERVICE_DIRECTORY/run" "$SERVICE_DIRECTORY/log/run"
    ln -s "$SERVICE_DIRECTORY" "$SERVICE"
}

stop_service
keep_replaced_driver_away
release_ports
start_service
switch_on_at_every_boot
