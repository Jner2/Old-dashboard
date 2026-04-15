import time

from flask import Blueprint, Response, jsonify, request
from flask_login import login_required

from .roi_service import get_usb_roi, save_usb_roi, clear_usb_roi
from .usb_camera_service import get_usb_cameras, trigger_scan
from .usb_detection_engine import get_usb_latest, get_all_usb_latest

usb_bp = Blueprint('usb', __name__)


@usb_bp.route('/usb/status')
@login_required
def usb_status():
    cameras = get_usb_cameras()
    detection_results = get_all_usb_latest()
    camera_list = []
    for idx, cam in sorted(cameras.items()):
        det = detection_results.get(idx, {})
        camera_list.append({
            'device_index': idx,
            'device_path': f'/dev/video{idx}',
            'connected': cam.is_connected(),
            'display_text': det.get('display_text', 'No detected'),
            'state': det.get('state', 'WAITING'),
            'display_state': det.get('display_state', 'WAITING'),
            'river_level_m': det.get('river_level_m'),
            'confidence_pct': det.get('confidence_pct', 0.0),
            'updated_at': det.get('updated_at'),
        })
    return jsonify({'cameras': camera_list, 'count': len(camera_list)})


@usb_bp.route('/usb/<int:index>/current')
@login_required
def usb_current(index: int):
    result = get_usb_latest(index)
    return jsonify(result)


def _usb_mjpeg_generator(index: int):
    boundary = b'--frame'
    while True:
        cameras = get_usb_cameras()
        cam = cameras.get(index)
        if cam is None:
            time.sleep(1)
            continue
        jpg = cam.get_jpeg()
        if jpg is None:
            time.sleep(0.2)
            continue
        yield boundary + b'\r\n'
        yield b'Content-Type: image/jpeg\r\n'
        yield f'Content-Length: {len(jpg)}\r\n\r\n'.encode('utf-8')
        yield jpg + b'\r\n'
        time.sleep(0.12)


@usb_bp.route('/usb/<int:index>/feed')
@login_required
def usb_feed(index: int):
    return Response(
        _usb_mjpeg_generator(index),
        mimetype='multipart/x-mixed-replace; boundary=frame',
    )


@usb_bp.route('/usb/roi/get')
@login_required
def usb_roi_get():
    return jsonify(get_usb_roi())


@usb_bp.route('/usb/roi/save', methods=['POST'])
@login_required
def usb_roi_save():
    data = request.get_json(force=True)
    x = int(data.get('x', 0))
    y = int(data.get('y', 0))
    w = int(data.get('w', 0))
    h = int(data.get('h', 0))
    ref_w = int(data.get('frame_w', 0) or 0)
    ref_h = int(data.get('frame_h', 0) or 0)
    if w < 10 or h < 10:
        return jsonify({'success': False, 'error': 'ROI too small'}), 400
    save_usb_roi(x, y, w, h, enabled=True, ref_w=ref_w, ref_h=ref_h)
    return jsonify({'success': True})


@usb_bp.route('/usb/roi/clear', methods=['POST'])
@login_required
def usb_roi_clear():
    clear_usb_roi()
    return jsonify({'success': True})


@usb_bp.route('/usb/scan', methods=['POST'])
@login_required
def usb_scan():
    detected = trigger_scan()
    return jsonify({'success': True, 'detected': detected, 'count': len(detected)})
