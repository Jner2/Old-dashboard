#!/usr/bin/env bash
set -euo pipefail
WIFI_DEV="${WIFI_DEV:-wlan0}"
AP_CON="RiverLevel_AP"
ROUTER_CON="RiverLevel_Router"
ACTION="${1:-status}"

active_wifi_name() {
  nmcli -t -f NAME,TYPE connection show --active | awk -F: '$2 ~ /wifi|802-11-wireless/ {print $1; exit}'
}

current_ip() {
  ip -4 -brief addr show "$WIFI_DEV" 2>/dev/null | awk '{print $3}' | cut -d/ -f1 | head -n1
}

case "$ACTION" in
  ap)
    nmcli radio wifi on
    nmcli connection down "$ROUTER_CON" >/dev/null 2>&1 || true
    nmcli connection up "$AP_CON"
    ;;
  router)
    nmcli radio wifi on
    if ! nmcli -t -f NAME connection show | grep -Fxq "$ROUTER_CON"; then
      echo "Router Wi-Fi profile not configured." >&2
      exit 2
    fi
    nmcli connection down "$AP_CON" >/dev/null 2>&1 || true
    if ! nmcli connection up "$ROUTER_CON"; then
      nmcli connection up "$AP_CON" >/dev/null 2>&1 || true
      echo "Failed to connect to router Wi-Fi. Returned to AP mode." >&2
      exit 3
    fi
    ;;
  status)
    ACTIVE="$(active_wifi_name || true)"
    MODE="DISCONNECTED"
    if [[ "$ACTIVE" == "$AP_CON" ]]; then
      MODE="AP"
    elif [[ -n "$ACTIVE" ]]; then
      MODE="ROUTER"
    fi
    IP_ADDR="$(current_ip || true)"
    MSG=""
    if [[ "$MODE" == "AP" ]]; then
      MSG="AP mode active. Connect to RiverLevel_AP and open http://192.168.50.1:8000"
    elif [[ "$MODE" == "ROUTER" ]]; then
      MSG="Router Wi-Fi mode active. Use the IP shown below."
    else
      MSG="No active Wi-Fi connection detected."
    fi
    printf '{"ok":true,"mode":"%s","active_connection":"%s","ip":"%s","message":"%s"}
' "$MODE" "$ACTIVE" "$IP_ADDR" "$MSG"
    ;;
  *)
    echo "Usage: $0 {ap|router|status}" >&2
    exit 1
    ;;
esac
