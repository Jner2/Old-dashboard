from flask import Blueprint, jsonify, request
from flask_login import login_required
import subprocess, json, os

from .settings_store import get_settings, update_settings

network_bp = Blueprint('network', __name__)
MODE_SCRIPT = '/usr/local/bin/riverlevel_nm_mode.sh'
SAVE_SCRIPT = '/usr/local/bin/riverlevel_nm_save_router.sh'
SCAN_SCRIPT = '/usr/local/bin/riverlevel_nm_scan.py'


def _run_sudo(*args):
    return subprocess.run(
        ['sudo', '-n', *args],
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )


def _helper_present() -> bool:
    return all(os.path.exists(p) for p in (MODE_SCRIPT, SAVE_SCRIPT, SCAN_SCRIPT))


def _active_wifi_name() -> str:
    res = subprocess.run(
        ['nmcli', '-t', '-f', 'NAME,TYPE', 'connection', 'show', '--active'],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if res.returncode != 0:
        return ''
    for line in (res.stdout or '').splitlines():
        parts = line.split(':', 1)
        if len(parts) != 2:
            continue
        name, typ = parts
        if 'wifi' in typ or '802-11-wireless' in typ:
            return name.strip()
    return ''


def _current_ip() -> str:
    res = subprocess.run(
        ['bash', '-lc', "ip -4 -brief addr show wlan0 2>/dev/null | awk '{print $3}' | cut -d/ -f1 | head -n1"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    return (res.stdout or '').strip()


def _status_payload():
    settings = get_settings()
    active = _active_wifi_name()
    ip_addr = _current_ip()
    connected = bool(active and ip_addr)
    saved_ssid = settings.get('router_ssid', '') or ''
    return {
        'helper_installed': _helper_present(),
        'wifi_status': 'CONNECTED' if connected else 'DISCONNECTED',
        'connected': connected,
        'active_connection': active,
        'ip': ip_addr,
        'router_ssid_saved': bool(saved_ssid),
        'router_ssid': saved_ssid,
        'message': (
            f'Connected to {active}. Use the IP shown below.' if connected
            else 'Wi‑Fi is disconnected. Use Reconnect Wi‑Fi or connect locally using the Raspberry Pi terminal.'
        ),
    }


@network_bp.route('/network/status')
@login_required
def network_status():
    return jsonify(_status_payload())


@network_bp.route('/network/scan', methods=['POST'])
@login_required
def network_scan():
    if not _helper_present():
        return jsonify({'success': False, 'error': 'Wi‑Fi helper not installed. The previous network patch scripts are required.'}), 400
    res = _run_sudo(SCAN_SCRIPT)
    if res.returncode != 0:
        return jsonify({'success': False, 'error': (res.stderr or res.stdout or 'Wi‑Fi scan failed').strip()}), 500
    try:
        data = json.loads(res.stdout.strip() or '{}')
        networks = data.get('networks', [])
        return jsonify({'success': True, 'networks': networks, 'status': _status_payload()})
    except Exception:
        return jsonify({'success': False, 'error': 'Could not parse Wi‑Fi scan results.'}), 500


@network_bp.route('/network/connect', methods=['POST'])
@login_required
def network_connect():
    if not _helper_present():
        return jsonify({'success': False, 'error': 'Wi‑Fi helper not installed. The previous network patch scripts are required.'}), 400

    data = request.get_json(force=True, silent=True) or {}
    ssid = (data.get('ssid') or '').strip()
    password = data.get('password') or ''

    if not ssid:
        return jsonify({'success': False, 'error': 'Choose an SSID first.'}), 400

    save_res = _run_sudo(SAVE_SCRIPT, ssid, password)
    if save_res.returncode != 0:
        return jsonify({'success': False, 'error': (save_res.stderr or save_res.stdout or 'Failed to save Wi‑Fi profile').strip()}), 500

    update_settings({'router_ssid': ssid, 'router_password': ''})

    switch_res = _run_sudo(MODE_SCRIPT, 'router')
    if switch_res.returncode != 0:
        return jsonify({
            'success': False,
            'error': (switch_res.stderr or switch_res.stdout or 'Failed to connect to the saved router Wi‑Fi').strip(),
            'status': _status_payload(),
        }), 500

    return jsonify({'success': True, 'status': _status_payload(), 'saved_ssid': ssid})


@network_bp.route('/network/reconnect', methods=['POST'])
@login_required
def network_reconnect():
    if not _helper_present():
        return jsonify({'success': False, 'error': 'Wi‑Fi helper not installed. The previous network patch scripts are required.'}), 400

    settings = get_settings()
    ssid = (settings.get('router_ssid') or '').strip()
    if not ssid:
        return jsonify({'success': False, 'error': 'No saved Wi‑Fi SSID yet. Use Scan Wi‑Fi and Connect & Save first.'}), 400

    switch_res = _run_sudo(MODE_SCRIPT, 'router')
    if switch_res.returncode != 0:
        return jsonify({
            'success': False,
            'error': (switch_res.stderr or switch_res.stdout or 'Reconnect failed').strip(),
            'status': _status_payload(),
        }), 500

    return jsonify({'success': True, 'status': _status_payload()})
