# Pfade und Schritte, die Einschalten und Ausschalten teilen. WURZEL ist nur in Tests gesetzt.

DIENSTNAME=venus-jk-battery
QUELLE="$WURZEL/data/apps/$DIENSTNAME/venus"
DIENST="$WURZEL/service/$DIENSTNAME"
# Liegt im Arbeitsspeicher, damit die Dienstverwaltung nicht auf die SD-Karte schreibt.
DIENSTORDNER="$WURZEL/var/volatile/services/$DIENSTNAME"

ANSCHLUSS_PRAEFIX=/dev/serial/by-path/platform-3f980000.usb-usb-0:
ANSCHLUESSE="${ANSCHLUSS_PRAEFIX}1.2:1.0-port0 ${ANSCHLUSS_PRAEFIX}1.4:1.0-port0 ${ANSCHLUSS_PRAEFIX}1.5:1.0-port0"

SERIAL_STARTER="$WURZEL/opt/victronenergy/serial-starter"
# Muss nach serial-starter.rules von Venus gelesen werden, daher zz.
UDEV_REGEL="$WURZEL/run/udev/rules.d/zz-$DIENSTNAME.rules"
RC_LOCAL="$WURZEL/data/rc.local"
RC_LOCAL_ZEILE="sh /data/apps/$DIENSTNAME/venus/einschalten.sh > /var/log/$DIENSTNAME-start.log 2>&1 &"

adapter_neu_erkennen() {
    udevadm control --reload
    udevadm trigger --action=add --subsystem-match=tty --property-match=ID_MODEL_ID=7523
    udevadm settle --timeout=10
}

namen_der_anschluesse() {
    for anschluss in $ANSCHLUESSE; do
        [ -e "$WURZEL$anschluss" ] && basename "$(realpath "$WURZEL$anschluss")"
    done
}

dienst_beenden() {
    [ -e "$DIENST" ] || return 0
    svc -dx "$DIENST" "$DIENST/log"
    rm "$DIENST"
    sleep 2
    rm -rf "$DIENSTORDNER"
}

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
