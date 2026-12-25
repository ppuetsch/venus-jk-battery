#!/bin/sh
# The way back: stops this driver and returns the adapters to the replaced one.
. "$(dirname "$(realpath "$0")")/common.sh"

# Otherwise serial-starter first tries all other programs on the adapters.
prefer_last_used_program() {
    for name in $(port_names); do
        rm -f "$TEST_ROOT/tmp/$name.prog"
    done
}

no_longer_switch_on_at_boot
stop_service
rm -f "$UDEV_RULE"
prefer_last_used_program
detect_adapters_again
