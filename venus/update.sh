#!/bin/sh
# Swaps the running driver for the version in the directory "new". If not all three packs respond afterwards, the
# previous version runs again by itself.
. "$(dirname "$(realpath "$0")")/common.sh"
PROGRAM="$(dirname "$SOURCE")/src"
NEW="$(dirname "$SOURCE")/new/src"
PREVIOUS="$PROGRAM.previous"

# Start only after the swap: otherwise the check might still get its answer from the old process.
replace_program() {
    svc -d "$SERVICE"
    sleep 2
    rm -rf "$2"
    mv "$PROGRAM" "$2"
    mv "$1" "$PROGRAM"
    svc -u "$SERVICE"
}

[ -d "$NEW" ] || { echo "$NEW is missing."; exit 2; }
replace_program "$NEW" "$PREVIOUS"
if wait_for_all_packs; then
    switch_on_at_every_boot
    echo "Updated, all three packs respond."
else
    echo "Not all packs respond. Returning to the previous version."
    replace_program "$PREVIOUS" "$PROGRAM.failed"
    exit 1
fi
