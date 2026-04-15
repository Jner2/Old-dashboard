import time
from flask import Blueprint, Response, jsonify
from flask_login import login_required
from .camera_service import get_display_camera, get_ai_camera

video_bp = Blueprint('video', __name__)

@video_bp.route('/video_status')
@login_required
def video_status():
    display_cam = get_display_camera()
    ai_cam = get_ai_camera()
    return jsonify({
        'display_connected': display_cam.is_connected(),
        'ai_connected': ai_cam.is_connected(),
    })

def _mjpeg_generator():
    cam = get_display_camera()
    boundary = b'--frame'
    while True:
        jpg = cam.get_jpeg()
        if jpg is None:
            time.sleep(0.2)
            continue
        yield boundary + b'\r\n'
        yield b'Content-Type: image/jpeg\r\n'
        yield f'Content-Length: {len(jpg)}\r\n\r\n'.encode('utf-8')
        yield jpg + b'\r\n'
        time.sleep(0.12)

@video_bp.route('/video_feed')
@login_required
def video_feed():
    return Response(
        _mjpeg_generator(),
        mimetype='multipart/x-mixed-replace; boundary=frame',
    )
