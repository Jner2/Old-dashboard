from flask import Blueprint, jsonify, request
from flask_login import login_required
from .ptz_service import connect_ptz, move_direction, stop_move, status_payload

ptz_bp = Blueprint('ptz', __name__)

@ptz_bp.route('/ptz/status')
@login_required
def ptz_status():
    return jsonify(status_payload())

@ptz_bp.route('/ptz/connect', methods=['POST'])
@login_required
def ptz_connect():
    ok, msg = connect_ptz()
    return jsonify({'success': ok, 'message': msg, **status_payload()})

@ptz_bp.route('/ptz/move', methods=['POST'])
@login_required
def ptz_move():
    data = request.get_json(force=True, silent=True) or {}
    direction = (data.get('direction') or '').strip()
    ok, msg = move_direction(direction)
    return jsonify({'success': ok, 'message': msg})

@ptz_bp.route('/ptz/stop', methods=['POST'])
@login_required
def ptz_stop():
    ok, msg = stop_move()
    return jsonify({'success': ok, 'message': msg})
