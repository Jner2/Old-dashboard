from pathlib import Path
from typing import Dict, Any
from riverlevel.db import connect

DB_PATH = str(Path(__file__).resolve().parents[1] / 'data' / 'river.db')

DEFAULT_SETTINGS: Dict[str, Any] = {
    'warning_level_m': 16.50,
    'critical_level_m': 17.50,
    'hysteresis_m': 0.10,
    'phone_number': '09XXXXXXXXX',
    'warning_sms_template': 'WARNING: River level {level} m at {time} ({state})',
    'critical_sms_template': 'CRITICAL: River level {level} m at {time} ({state})',
    'warn_send_count': 3,
    'warn_send_interval_s': 60,
    'crit_send_count': 10,
    'crit_send_interval_s': 30,
    'camera_ip': '',
    'rtsp_port': 554,
    'camera_username': '',
    'camera_password': '',
    'rtsp_main_path': '/media/video1',
    'rtsp_sub_path': '/media/video2',
    'onvif_port': 80,
    'ptz_speed': 0.6,
    'detection_interval_s': 1.0,
    'data_save_interval_s': 5.0,
    'min_confidence_pct': 70.0,
    'roi_enabled': 0,
    'roi_x': 0,
    'roi_y': 0,
    'roi_w': 0,
    'roi_h': 0,
    'roi_ref_w': 0,
    'roi_ref_h': 0,
    'capture_dir': 'captures',
    'capture_prefix': 'riverlevel',
    'capture_shots': 1,
    'capture_interval_ms': 500,
    'capture_format': 'jpg',
    'capture_use_roi': 0,
    'live_ai_enabled': 1,
    'last_known_state': 'NORMAL',
    'last_sms_state': 'NORMAL',
    'router_ssid': '',
    'router_password': '',
    'gsm_preferred_port': '',
    'gsm_baud_rate': 9600,
    'calibration_enabled': 0,
    'calibration_marks_json': '',
    'camera1_detection_mode': 'pool',
    'camera2_detection_mode': 'pool',
}

def _split_host_port(value: str):
    value = (value or '').strip()
    if ':' in value:
        host, port = value.rsplit(':', 1)
        if port.isdigit():
            return host.strip(), int(port)
    return value, None

def normalize_camera_fields(camera_ip: str, rtsp_port: Any):
    host, embedded_port = _split_host_port(camera_ip)
    try:
        port = int(rtsp_port)
    except Exception:
        port = 554
    if embedded_port is not None:
        port = embedded_port
    return host, port

def build_rtsp_url(ip: str, port: Any, username: str, password: str, path: str) -> str:
    from urllib.parse import quote
    ip, port = normalize_camera_fields(ip, port)
    username = (username or '').strip()
    password = password or ''
    path = (path or '').strip()
    if not ip:
        return ''
    if not path.startswith('/'):
        path = '/' + path
    auth = ''
    if username and password:
        auth = f"{quote(username, safe='')}:{quote(password, safe='')}@"
    elif username:
        auth = f"{quote(username, safe='')}@"
    port_part = f':{int(port)}' if port else ''
    return f'rtsp://{auth}{ip}{port_part}{path}'



def _parse_calibration_marks(value: Any):
    import json
    if isinstance(value, dict):
        return value
    txt = (value or '').strip() if isinstance(value, str) else ''
    if not txt:
        return {}
    try:
        data = json.loads(txt)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def get_settings() -> Dict[str, Any]:
    conn = connect(DB_PATH)
    try:
        row = conn.execute('SELECT * FROM settings WHERE id=1').fetchone()
        if not row:
            raise RuntimeError('Settings row id=1 not found.')
        data = {**DEFAULT_SETTINGS, **dict(row)}
        host, port = normalize_camera_fields(data.get('camera_ip', ''), data.get('rtsp_port', 554))
        data['camera_ip'] = host
        data['rtsp_port'] = port
        data['rtsp_main_url'] = build_rtsp_url(host, port, data.get('camera_username', ''), data.get('camera_password', ''), data.get('rtsp_main_path', '/media/video1'))
        data['rtsp_sub_url'] = build_rtsp_url(host, port, data.get('camera_username', ''), data.get('camera_password', ''), data.get('rtsp_sub_path', '/media/video2'))
        # Accuracy fix: live AI now uses the same stream as the displayed video so ROI
        # coordinates and image quality match what the user actually sees.
        data['effective_ai_path'] = data.get('rtsp_main_path', '/media/video1')
        data['effective_ai_url'] = data['rtsp_main_url']
        data['ai_matches_display_stream'] = True
        data['rtsp_url'] = data['rtsp_main_url']
        data['calibration_enabled'] = int(data.get('calibration_enabled', 0) or 0)
        data['calibration_marks'] = _parse_calibration_marks(data.get('calibration_marks_json', ''))
        return data
    finally:
        conn.close()

def update_settings(new_values: Dict[str, Any]) -> None:
    values = dict(new_values)
    if 'camera_ip' in values or 'rtsp_port' in values:
        host, port = normalize_camera_fields(values.get('camera_ip', ''), values.get('rtsp_port', 554))
        values['camera_ip'] = host
        values['rtsp_port'] = port
    allowed = set(DEFAULT_SETTINGS.keys())
    fields = []
    params = []
    for k, v in values.items():
        if k in allowed:
            fields.append(f'{k}=?')
            params.append(v)
    if not fields:
        return
    fields.append("updated_at=datetime('now')")
    params.append(1)
    conn = connect(DB_PATH)
    try:
        sql = f"UPDATE settings SET {', '.join(fields)} WHERE id=?"
        conn.execute(sql, tuple(params))
        conn.commit()
    finally:
        conn.close()
