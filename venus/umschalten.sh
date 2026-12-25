#!/bin/sh
# Schaltet auf diesen Treiber um und von selbst zurück, wenn er nicht alle drei Packs meldet.
ordner=$(dirname "$(realpath "$0")")
. "$ordner/gemeinsam.sh"

sh "$ordner/einschalten.sh"
if auf_alle_packs_warten; then
    echo "Umgeschaltet, alle drei Packs antworten."
else
    echo "Nicht alle Packs antworten. Zurück zum abgelösten Treiber."
    sh "$ordner/ausschalten.sh"
    exit 1
fi
