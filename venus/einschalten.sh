#!/bin/sh
# Übergibt die drei Adapter an diesen Treiber. Läuft auch bei jedem Start von Venus und darf mehrfach laufen.
# Am abgelösten Treiber ändert sich nichts, ausschalten.sh stellt ihn wieder her.
. "$(dirname "$(realpath "$0")")/gemeinsam.sh"

abgeloesten_treiber_fernhalten() {
    mkdir -p "$(dirname "$UDEV_REGEL")"
    echo 'ACTION=="add", SUBSYSTEM=="tty", ENV{ID_VENDOR_ID}=="1a86", ENV{ID_MODEL_ID}=="7523", ENV{VE_SERVICE}="ignore"' \
        > "$UDEV_REGEL"
    adapter_neu_erkennen
}

anschluesse_freigeben() {
    # shellcheck disable=SC2046
    sh "$SERIAL_STARTER/stop-tty.sh" $(namen_der_anschluesse)
}

dienst_starten() {
    mkdir -p "$DIENSTORDNER"
    cp -R "$QUELLE/dienst/." "$DIENSTORDNER"
    chmod +x "$DIENSTORDNER/run" "$DIENSTORDNER/log/run"
    ln -s "$DIENSTORDNER" "$DIENST"
}

bei_jedem_start_einschalten() {
    grep -qxF "$RC_LOCAL_ZEILE" "$RC_LOCAL" || echo "$RC_LOCAL_ZEILE" >> "$RC_LOCAL"
}

dienst_beenden
abgeloesten_treiber_fernhalten
anschluesse_freigeben
dienst_starten
bei_jedem_start_einschalten
