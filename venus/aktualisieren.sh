#!/bin/sh
# Tauscht den laufenden Treiber gegen die Fassung im Ordner "neu". Antworten danach nicht alle drei Packs, läuft von
# selbst wieder die vorherige Fassung.
. "$(dirname "$(realpath "$0")")/gemeinsam.sh"
PROGRAMM="$(dirname "$QUELLE")/src"
NEUES="$(dirname "$QUELLE")/neu/src"
VORHERIGES="$PROGRAMM.vorher"

# Erst nach dem Tausch starten: Sonst käme die Antwort auf die Prüfung womöglich noch vom alten Prozess.
programm_ersetzen() {
    svc -d "$DIENST"
    sleep 2
    rm -rf "$2"
    mv "$PROGRAMM" "$2"
    mv "$1" "$PROGRAMM"
    svc -u "$DIENST"
}

[ -d "$NEUES" ] || { echo "Es fehlt $NEUES."; exit 2; }
programm_ersetzen "$NEUES" "$VORHERIGES"
if auf_alle_packs_warten; then
    echo "Aktualisiert, alle drei Packs antworten."
else
    echo "Nicht alle Packs antworten. Zurück zur vorherigen Fassung."
    programm_ersetzen "$VORHERIGES" "$PROGRAMM.gescheitert"
    exit 1
fi
