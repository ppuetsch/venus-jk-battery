#!/bin/sh
# Schaltet auf diesen Treiber um und von selbst zurück, wenn er nicht alle drei Packs meldet.
ordner=$(dirname "$(realpath "$0")")
SEKUNDEN_BIS_ZUR_UMKEHR=${SEKUNDEN_BIS_ZUR_UMKEHR:-60}

alle_packs_antworten() {
    dbus -y com.victronenergy.battery.jkpacks /System/NrOfModulesOnline GetValue 2>/dev/null | grep -qE '(^|= )3$'
}

auf_alle_packs_warten() {
    for _ in $(seq "$SEKUNDEN_BIS_ZUR_UMKEHR"); do
        alle_packs_antworten && return 0
        sleep 1
    done
    return 1
}

sh "$ordner/einschalten.sh"
if auf_alle_packs_warten; then
    echo "Umgeschaltet, alle drei Packs antworten."
else
    echo "Nicht alle Packs antworten. Zurück zum abgelösten Treiber."
    sh "$ordner/ausschalten.sh"
    exit 1
fi
