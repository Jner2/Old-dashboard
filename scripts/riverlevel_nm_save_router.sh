#!/usr/bin/env bash
set -euo pipefail
WIFI_DEV="${WIFI_DEV:-wlan0}"
CON_NAME="RiverLevel_Router"
SSID="${1:-}"
PASSWORD="${2:-}"

if [[ -z "$SSID" ]]; then
  echo "SSID is required." >&2
  exit 2
fi

if ! nmcli -t -f NAME connection show | grep -Fxq "$CON_NAME"; then
  nmcli connection add type wifi ifname "$WIFI_DEV" con-name "$CON_NAME" ssid "$SSID" >/dev/null
fi

nmcli connection modify "$CON_NAME"   connection.interface-name "$WIFI_DEV"   connection.autoconnect no   802-11-wireless.mode infrastructure   802-11-wireless.ssid "$SSID"   ipv4.method auto   ipv6.method ignore >/dev/null

if [[ -n "$PASSWORD" ]]; then
  nmcli connection modify "$CON_NAME" wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$PASSWORD" >/dev/null
else
  nmcli connection modify "$CON_NAME" wifi-sec.key-mgmt '' wifi-sec.psk '' >/dev/null || true
fi

echo "Saved router profile: $SSID"
