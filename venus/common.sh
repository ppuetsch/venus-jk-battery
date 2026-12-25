# Paths and steps shared by the other scripts. TEST_ROOT is only set in tests.

SERVICE_NAME=venus-jk-battery
SOURCE="$TEST_ROOT/data/apps/$SERVICE_NAME/venus"
SERVICE="$TEST_ROOT/service/$SERVICE_NAME"
# Lives in memory, so that the service supervision does not write to the SD card.
SERVICE_DIRECTORY="$TEST_ROOT/var/volatile/services/$SERVICE_NAME"

PORT_PREFIX=/dev/serial/by-path/platform-3f980000.usb-usb-0:
PORTS="${PORT_PREFIX}1.2:1.0-port0 ${PORT_PREFIX}1.4:1.0-port0 ${PORT_PREFIX}1.5:1.0-port0"

SERIAL_STARTER="$TEST_ROOT/opt/victronenergy/serial-starter"
# Has to be read after serial-starter.rules of Venus, hence zz.
UDEV_RULE="$TEST_ROOT/run/udev/rules.d/zz-$SERVICE_NAME.rules"
RC_LOCAL="$TEST_ROOT/data/rc.local"
RC_LOCAL_LINE="sh /data/apps/$SERVICE_NAME/venus/switch_on.sh > /var/log/$SERVICE_NAME-start.log 2>&1 &"

detect_adapters_again() {
    udevadm control --reload
    udevadm trigger --action=add --subsystem-match=tty --property-match=ID_MODEL_ID=7523
    udevadm settle --timeout=10
}

port_names() {
    for port in $PORTS; do
        [ -e "$TEST_ROOT$port" ] && basename "$(realpath "$TEST_ROOT$port")"
    done
}

stop_service() {
    [ -e "$SERVICE" ] || return 0
    svc -dx "$SERVICE" "$SERVICE/log"
    rm "$SERVICE"
    sleep 2
    rm -rf "$SERVICE_DIRECTORY"
}

# An unchanged file is left alone, because at boot the shell is still reading it.
switch_on_at_every_boot() {
    grep -qxF "$RC_LOCAL_LINE" "$RC_LOCAL" && return 0
    no_longer_switch_on_at_boot
    echo "$RC_LOCAL_LINE" >> "$RC_LOCAL"
}

# Matches the directory instead of the script, because the scripts had German names until 2026-12-25.
no_longer_switch_on_at_boot() {
    other_lines=$(grep -vF "/data/apps/$SERVICE_NAME/venus/" "$RC_LOCAL")
    echo "$other_lines" > "$RC_LOCAL"
}

SECONDS_UNTIL_ROLLBACK=${SECONDS_UNTIL_ROLLBACK:-60}

all_packs_respond() {
    dbus -y com.victronenergy.battery.jkpacks /System/NrOfModulesOnline GetValue 2>/dev/null | grep -qE '(^|= )3$'
}

wait_for_all_packs() {
    for _ in $(seq "$SECONDS_UNTIL_ROLLBACK"); do
        all_packs_respond && return 0
        sleep 1
    done
    return 1
}
