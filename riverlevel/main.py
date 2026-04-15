from flask import Blueprint, redirect, render_template, url_for, request, flash
from flask_login import login_required

from .settings_store import get_settings, update_settings
from .camera_service import refresh_all_cameras

main_bp = Blueprint('main', __name__)

@main_bp.route('/')
def root():
    return redirect(url_for('main.dashboard'))

@main_bp.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html', settings=get_settings())

def _to_float(val: str, name: str) -> float:
    try:
        return float(val)
    except Exception:
        raise ValueError(f'{name} must be a number')

def _to_int(val: str, name: str) -> int:
    try:
        return int(val)
    except Exception:
        raise ValueError(f'{name} must be an integer')

@main_bp.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    s = get_settings()
    if request.method == 'POST':
        try:
            warning = _to_float(request.form.get('warning_level_m', ''), 'Warning level (m)')
            critical = _to_float(request.form.get('critical_level_m', ''), 'Critical level (m)')
            hyst = _to_float(request.form.get('hysteresis_m', ''), 'Hysteresis (m)')
            min_conf = _to_float(request.form.get('min_confidence_pct', ''), 'Minimum confidence (%)')
            detect_interval = _to_float(request.form.get('detection_interval_s', ''), 'Detection interval (s)')
            data_save_interval = _to_float(request.form.get('data_save_interval_s', ''), 'Data save interval (s)')
            rtsp_port = _to_int(request.form.get('rtsp_port', ''), 'RTSP port')
            onvif_port = _to_int(request.form.get('onvif_port', ''), 'ONVIF port')
            ptz_speed = _to_float(request.form.get('ptz_speed', ''), 'PTZ speed')
            phone = (request.form.get('phone_number') or '').strip()
            warn_tpl = (request.form.get('warning_sms_template') or '').strip()
            crit_tpl = (request.form.get('critical_sms_template') or '').strip()
            camera_ip = (request.form.get('camera_ip') or '').strip()
            camera_username = (request.form.get('camera_username') or '').strip()
            camera_password = request.form.get('camera_password') or ''
            rtsp_main_path = (request.form.get('rtsp_main_path') or '').strip()
            rtsp_sub_path = (request.form.get('rtsp_sub_path') or '').strip()
            router_ssid = (request.form.get('router_ssid') or '').strip()
            router_password = request.form.get('router_password') or ''
            gsm_preferred_port = (request.form.get('gsm_preferred_port') or '').strip()
            gsm_baud_rate = _to_int(request.form.get('gsm_baud_rate', '9600'), 'GSM baud rate')
            camera1_detection_mode = (request.form.get('camera1_detection_mode') or 'gauge').strip().lower()
            camera2_detection_mode = (request.form.get('camera2_detection_mode') or 'pool').strip().lower()
            warn_n = _to_int(request.form.get('warn_send_count', ''), 'WARNING send count')
            warn_i = _to_int(request.form.get('warn_send_interval_s', ''), 'WARNING interval (s)')
            crit_n = _to_int(request.form.get('crit_send_count', ''), 'CRITICAL send count')
            crit_i = _to_int(request.form.get('crit_send_interval_s', ''), 'CRITICAL interval (s)')
            if warning <= 0 or critical <= 0:
                raise ValueError('Warning/Critical levels must be > 0')
            if critical <= warning:
                raise ValueError('Critical level must be greater than warning level')
            if hyst < 0:
                raise ValueError('Hysteresis must be >= 0')
            if min_conf < 0 or min_conf > 100:
                raise ValueError('Minimum confidence must be from 0 to 100')
            if detect_interval < 0.2:
                raise ValueError('Detection interval must be at least 0.2 second')
            if data_save_interval < 1.0:
                raise ValueError('Data save interval must be at least 1.0 second')
            if not 1 <= rtsp_port <= 65535:
                raise ValueError('RTSP port must be from 1 to 65535')
            if not 1 <= onvif_port <= 65535:
                raise ValueError('ONVIF port must be from 1 to 65535')
            if ptz_speed < 0.1 or ptz_speed > 1.0:
                raise ValueError('PTZ speed must be from 0.1 to 1.0')
            if not phone:
                raise ValueError('Phone number is required')
            if not warn_tpl or not crit_tpl:
                raise ValueError('SMS templates are required')
            if not camera_ip:
                raise ValueError('Camera host / IP is required')
            if not rtsp_main_path or not rtsp_sub_path:
                raise ValueError('RTSP main/sub path are required')
            if warn_n < 0 or crit_n < 0:
                raise ValueError('Send count must be >= 0 (0 disables)')
            if gsm_baud_rate <= 0:
                raise ValueError('GSM baud rate must be > 0')
            if warn_i <= 0 or crit_i <= 0:
                raise ValueError('Intervals must be > 0 seconds')
            update_settings({
                'warning_level_m': warning,
                'critical_level_m': critical,
                'hysteresis_m': hyst,
                'phone_number': phone,
                'warning_sms_template': warn_tpl,
                'critical_sms_template': crit_tpl,
                'warn_send_count': warn_n,
                'warn_send_interval_s': warn_i,
                'crit_send_count': crit_n,
                'crit_send_interval_s': crit_i,
                'camera_ip': camera_ip,
                'rtsp_port': rtsp_port,
                'camera_username': camera_username,
                'camera_password': camera_password,
                'rtsp_main_path': rtsp_main_path,
                'rtsp_sub_path': rtsp_sub_path,
                'onvif_port': onvif_port,
                'ptz_speed': ptz_speed,
                'detection_interval_s': detect_interval,
                'data_save_interval_s': data_save_interval,
                'min_confidence_pct': min_conf,
                'router_ssid': router_ssid,
                'router_password': router_password,
                'gsm_preferred_port': gsm_preferred_port,
                'gsm_baud_rate': gsm_baud_rate,
                'camera1_detection_mode': camera1_detection_mode,
                'camera2_detection_mode': camera2_detection_mode,
            })
            refresh_all_cameras()
            flash('Settings saved successfully.', 'ok')
            s = get_settings()
        except Exception as e:
            flash(str(e), 'error')
    return render_template('settings.html', settings=s)
