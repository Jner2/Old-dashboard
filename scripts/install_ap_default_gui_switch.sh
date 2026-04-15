#!/usr/bin/env bash
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run this installer with sudo." >&2
  exit 1
fi

APP_USER="${SUDO_USER:-${USER:-raspberrypi}}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

if ! command -v nmcli >/dev/null 2>&1; then
  echo "nmcli / NetworkManager is required." >&2
  exit 1
fi

install -m 0755 "$SCRIPT_DIR/riverlevel_nm_mode.sh" /usr/local/bin/riverlevel_nm_mode.sh
install -m 0755 "$SCRIPT_DIR/riverlevel_nm_save_router.sh" /usr/local/bin/riverlevel_nm_save_router.sh

if ! nmcli -t -f NAME connection show | grep -Fxq 'RiverLevel_AP'; then
  nmcli connection add type wifi ifname wlan0 con-name RiverLevel_AP autoconnect yes ssid RiverLevel_AP >/dev/null
fi

nmcli connection modify RiverLevel_AP   802-11-wireless.mode ap   connection.interface-name wlan0   connection.autoconnect yes   ipv4.method shared   ipv4.addresses 192.168.50.1/24   ipv6.method ignore   wifi-sec.key-mgmt wpa-psk   wifi-sec.psk riverlevel123 >/dev/null

if nmcli -t -f NAME connection show | grep -Fxq 'RiverLevel_Router'; then
  nmcli connection modify RiverLevel_Router connection.autoconnect no connection.interface-name wlan0 >/dev/null || true
fi

cat >/etc/sudoers.d/riverlevel-network <<EOF
${APP_USER} ALL=(root) NOPASSWD: /usr/local/bin/riverlevel_nm_mode.sh, /usr/local/bin/riverlevel_nm_save_router.sh
EOF
chmod 440 /etc/sudoers.d/riverlevel-network

install -m 0644 "$SCRIPT_DIR/../systemd/riverlevel-network-default-ap.service" /etc/systemd/system/riverlevel-network-default-ap.service
systemctl daemon-reload
systemctl enable riverlevel-network-default-ap.service >/dev/null

echo "Installed. AP mode will be forced on next boot by default."
echo "Hotspot SSID: RiverLevel_AP"
echo "Hotspot password: riverlevel123"
echo "Hotspot URL: http://192.168.50.1:8000"
echo
echo "If you want to switch to AP right now, run:"
echo "  sudo /usr/local/bin/riverlevel_nm_mode.sh ap"
