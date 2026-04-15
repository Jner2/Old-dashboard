from flask import Blueprint, jsonify, request
from flask_login import login_required

from .gsm_service import get_gsm_service
from .settings_store import update_settings


gsm_bp = Blueprint('gsm', __name__)


@gsm_bp.route('/gsm/ports')
@login_required
def gsm_ports():
    svc = get_gsm_service()
    return jsonify({
        'ok': True,
        'ports': svc.list_ports(),
        'auto_detect': svc.auto_detect_port(),
    })


@gsm_bp.route('/gsm/status')
@login_required
def gsm_status():
    svc = get_gsm_service()
    return jsonify({'ok': True, 'status': svc.get_status(), 'logs': svc.get_logs()[-100:]})


@gsm_bp.route('/gsm/status/refresh', methods=['POST'])
@login_required
def gsm_status_refresh():
    svc = get_gsm_service()
    try:
        status = svc.refresh_status()
        return jsonify({'ok': True, 'status': status, 'logs': svc.get_logs()[-100:]})
    except Exception as exc:
        return jsonify({'ok': False, 'message': str(exc), 'status': svc.get_status(), 'logs': svc.get_logs()[-100:]})


@gsm_bp.route('/gsm/connect', methods=['POST'])
@login_required
def gsm_connect():
    svc = get_gsm_service()
    data = request.get_json(silent=True) or {}
    port = (data.get('port') or '').strip()
    try:
        baud = int(data.get('baud', 9600) or 9600)
    except Exception:
        baud = 9600
    save_preference = bool(data.get('save_preference', False))
    result = svc.connect(port=port, baud=baud, save_preference=save_preference)
    return jsonify({**result, 'status': svc.get_status(), 'logs': svc.get_logs()[-100:]})


@gsm_bp.route('/gsm/disconnect', methods=['POST'])
@login_required
def gsm_disconnect():
    svc = get_gsm_service()
    result = svc.disconnect()
    return jsonify({**result, 'status': svc.get_status(), 'logs': svc.get_logs()[-100:]})


@gsm_bp.route('/gsm/logs/clear', methods=['POST'])
@login_required
def gsm_logs_clear():
    svc = get_gsm_service()
    svc.clear_logs()
    return jsonify({'ok': True, 'message': 'GSM logs cleared', 'logs': svc.get_logs()[-100:]})


@gsm_bp.route('/gsm/sms/send', methods=['POST'])
@login_required
def gsm_sms_send():
    svc = get_gsm_service()
    data = request.get_json(silent=True) or {}
    number = data.get('number', '')
    message = data.get('message', '')
    result = svc.send_sms(number, message)
    return jsonify({**result, 'logs': svc.get_logs()[-100:]})


@gsm_bp.route('/gsm/sms/inbox')
@login_required
def gsm_sms_inbox():
    svc = get_gsm_service()
    result = svc.read_sms()
    result['logs'] = svc.get_logs()[-100:]
    return jsonify(result)


@gsm_bp.route('/gsm/sms/delete', methods=['POST'])
@login_required
def gsm_sms_delete():
    svc = get_gsm_service()
    data = request.get_json(silent=True) or {}
    delete_all = bool(data.get('delete_all', False))
    if delete_all:
        result = svc.delete_all_sms()
        return jsonify({**result, 'logs': svc.get_logs()[-100:]})
    index = data.get('index')
    if index is None or str(index).strip() == '':
        return jsonify({'ok': False, 'message': 'SMS index is required', 'logs': svc.get_logs()[-100:]})
    try:
        idx = int(index)
    except Exception:
        return jsonify({'ok': False, 'message': 'SMS index must be numeric', 'logs': svc.get_logs()[-100:]})
    result = svc.delete_sms(idx)
    return jsonify({**result, 'logs': svc.get_logs()[-100:]})


@gsm_bp.route('/gsm/preferences', methods=['POST'])
@login_required
def gsm_preferences():
    data = request.get_json(silent=True) or {}
    port = (data.get('port') or '').strip()
    try:
        baud = int(data.get('baud', 9600) or 9600)
    except Exception:
        baud = 9600
    update_settings({'gsm_preferred_port': port, 'gsm_baud_rate': baud})
    return jsonify({'ok': True, 'message': 'GSM preference saved'})
