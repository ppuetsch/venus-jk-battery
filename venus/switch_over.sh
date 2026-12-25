#!/bin/sh
# Switches over to this driver, and back by itself if it does not report all three packs.
directory=$(dirname "$(realpath "$0")")
. "$directory/common.sh"

sh "$directory/switch_on.sh"
if wait_for_all_packs; then
    echo "Switched over, all three packs respond."
else
    echo "Not all packs respond. Returning to the replaced driver."
    sh "$directory/switch_off.sh"
    exit 1
fi
