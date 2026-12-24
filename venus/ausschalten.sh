#!/bin/sh
# Der Rückweg: beendet diesen Treiber und gibt die Adapter an den abgelösten zurück.
. "$(dirname "$(realpath "$0")")/gemeinsam.sh"

nicht_mehr_beim_start_einschalten() {
    uebrige_zeilen=$(grep -vxF "$RC_LOCAL_ZEILE" "$RC_LOCAL")
    echo "$uebrige_zeilen" > "$RC_LOCAL"
}

# serial-starter probiert sonst erst alle anderen Programme an den Adaptern durch.
zuletzt_benutztes_programm_bevorzugen() {
    for name in $(namen_der_anschluesse); do
        rm -f "$WURZEL/tmp/$name.prog"
    done
}

nicht_mehr_beim_start_einschalten
dienst_beenden
rm -f "$UDEV_REGEL"
zuletzt_benutztes_programm_bevorzugen
adapter_neu_erkennen
