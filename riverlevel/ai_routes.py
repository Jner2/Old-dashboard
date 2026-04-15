from pathlib import Path
import json

import cv2
import numpy as np
from PIL import Image
from flask import Blueprint, render_template, request, jsonify, send_file, abort
from flask_login import login_required

from .ai_detector import RiverLevelDetector
from .pool_detector import PoolLevelDetector
from .detection_engine import get_latest_result, reset_detection_runtime
from .roi_service import get_roi, save_roi, clear_roi
from .settings_store import get_settings, update_settings
from .db import connect

ai_bp = Blueprint('ai', __name__)
BASE_DIR = Path(__file__).resolve().parents[1]
DB_PATH = str(BASE_DIR / 'data' / 'river.db')
DEBUG_DIR = BASE_DIR / 'data' / 'debug'
_detector = None


def get_detector() -> RiverLevelDetector:
    global _detector
    if _detector is None:
        _detector = RiverLevelDetector()
    return _detector

_pool_det_cam1 = None
_pool_det_cam2 = None


def _get_pool_detector(camera: str) -> PoolLevelDetector:
    global _pool_det_cam1, _pool_det_cam2
    if camera == 'cam2':
        if _pool_det_cam2 is None:
            _pool_det_cam2 = PoolLevelDetector(
                model_path=str(BASE_DIR / 'pool_model_cam2.tflite'))
        return _pool_det_cam2
    if _pool_det_cam1 is None:
        _pool_det_cam1 = PoolLevelDetector(
            model_path=str(BASE_DIR / 'pool_model_cam1.tflite'))
    return _pool_det_cam1


def _load_calibration_preview_and_bbox():
    """Load the exact preview image the user clicks on and detect the board bbox there.
    This avoids mismatches between original ROI size and downscaled preview size.
    """
    detector = get_detector()
    candidates = [
        DEBUG_DIR / 'latest_ai_roi_raw.jpg',
        DEBUG_DIR / 'latest_ai_roi.jpg',
    ]
    for path in candidates:
        if not path.exists():
            continue
        img = cv2.imread(str(path))
        if img is None or img.size == 0:
            continue
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        bbox = detector._detect_board_bbox(gray)
        if bbox is not None:
            return img, bbox, path
    return None, None, None


def _compute_state(level_m: float, settings) -> str:
    overflow = float(settings.get('overflow_level_m') or (float(settings['critical_level_m']) + 1.0))
    critical = float(settings['critical_level_m'])
    warning = float(settings['warning_level_m'])
    if level_m >= overflow:
        return 'OVERFLOW'
    if level_m >= critical:
        return 'CRITICAL'
    if level_m >= warning:
        return 'WARNING'
    return 'NORMAL'


@ai_bp.route('/image-processing')
@login_required
def image_processing_page():
    return render_template('image_processing.html', settings=get_settings())


@ai_bp.route('/ai/current')
@login_required
def ai_current():
    data = get_latest_result()
    settings = get_settings()
    # Keep detector-provided state when available (pool mode can return
    # label-based state that should not be overwritten by threshold fallback).
    display_state = str(data.get('display_state') or '').strip().upper()
    if display_state not in {'NORMAL', 'WARNING', 'CRITICAL', 'OVERFLOW'}:
        state = str(data.get('state') or '').strip().upper()
        if state in {'NORMAL', 'WARNING', 'CRITICAL', 'OVERFLOW'}:
            display_state = state
        elif data.get('river_level_m') is not None:
            display_state = _compute_state(float(data['river_level_m']), settings)
        else:
            display_state = 'NORMAL'
    data['display_state'] = display_state
    data['live_ai_enabled'] = bool(int(settings.get('live_ai_enabled', 1)))
    return jsonify(data)


@ai_bp.route('/ai/roi/get')
@login_required
def ai_roi_get():
    return jsonify(get_roi())


@ai_bp.route('/ai/roi/save', methods=['POST'])
@login_required
def ai_roi_save():
    data = request.get_json(force=True)
    x = int(data.get('x', 0))
    y = int(data.get('y', 0))
    w = int(data.get('w', 0))
    h = int(data.get('h', 0))
    ref_w = int(data.get('frame_w', 0) or 0)
    ref_h = int(data.get('frame_h', 0) or 0)
    if w < 10 or h < 10:
        return jsonify({'success': False, 'error': 'ROI too small'}), 400
    save_roi(x, y, w, h, enabled=True, ref_w=ref_w, ref_h=ref_h)
    reset_detection_runtime()
    return jsonify({'success': True})


@ai_bp.route('/ai/roi/clear', methods=['POST'])
@login_required
def ai_roi_clear():
    clear_roi()
    reset_detection_runtime()
    return jsonify({'success': True})


@ai_bp.route('/ai/live/start', methods=['POST'])
@login_required
def ai_live_start():
    update_settings({'live_ai_enabled': 1})
    reset_detection_runtime()
    return jsonify({'success': True})


@ai_bp.route('/ai/live/stop', methods=['POST'])
@login_required
def ai_live_stop():
    update_settings({'live_ai_enabled': 0})
    reset_detection_runtime()
    return jsonify({'success': True})


@ai_bp.route('/ai/debug/latest/<kind>')
@login_required
def ai_debug_latest(kind: str):
    file_map = {
        'roi': DEBUG_DIR / 'latest_ai_roi.jpg',
        'raw': DEBUG_DIR / 'latest_ai_roi_raw.jpg',
        'model': DEBUG_DIR / 'latest_ai_model_input.jpg',
    }
    path = file_map.get(kind)
    if not path or not path.exists():
        abort(404)
    return send_file(path, mimetype='image/jpeg', max_age=0)


@ai_bp.route('/ai/debug/meta')
@login_required
def ai_debug_meta():
    meta_path = DEBUG_DIR / 'latest_ai_meta.json'
    if not meta_path.exists():
        return jsonify({'available': False})
    try:
        import json
        return jsonify({'available': True, **json.loads(meta_path.read_text(encoding='utf-8'))})
    except Exception as exc:
        return jsonify({'available': False, 'error': str(exc)})




@ai_bp.route('/ai/calibration/get')
@login_required
def ai_calibration_get():
    s = get_settings()
    return jsonify({
        'enabled': bool(int(s.get('calibration_enabled', 0) or 0)),
        'marks': s.get('calibration_marks', {}),
    })


@ai_bp.route('/ai/calibration/clear', methods=['POST'])
@login_required
def ai_calibration_clear():
    update_settings({'calibration_enabled': 0, 'calibration_marks_json': ''})
    reset_detection_runtime()
    return jsonify({'success': True})


@ai_bp.route('/ai/calibration/save', methods=['POST'])
@login_required
def ai_calibration_save():
    payload = request.get_json(force=True) or {}
    points = payload.get('points') or {}

    preview_img, preview_bbox, preview_path = _load_calibration_preview_and_bbox()
    if preview_img is None or preview_bbox is None:
        return jsonify({'success': False, 'error': 'Board was not detected in the latest calibration preview. Wait for the preview to refresh, then try again.'}), 400

    preview_h, preview_w = preview_img.shape[:2]
    bx = int(preview_bbox.get('x') or 0)
    by = int(preview_bbox.get('y') or 0)
    bw = int(preview_bbox.get('w') or 0)
    bh = int(preview_bbox.get('h') or 0)
    if preview_h <= 0 or preview_w <= 0 or bh <= 0 or bw <= 0:
        return jsonify({'success': False, 'error': 'Board detection in the latest preview is invalid. Please try again.'}), 400

    parsed = {}
    rejected = {}
    for level_key, item in points.items():
        try:
            level = float(level_key)
            x_norm = float((item or {}).get('x_norm'))
            y_norm = float((item or {}).get('y_norm'))
        except Exception:
            continue
        x_img = x_norm * float(preview_w)
        y_img = y_norm * float(preview_h)
        rel_y = (y_img - float(by)) / float(max(1, bh))
        rel_x = (x_img - float(bx)) / float(max(1, bw))
        inside_x = (bx - max(6, int(bw * 0.25))) <= x_img <= (bx + bw + max(6, int(bw * 0.25)))
        if inside_x and -0.35 <= rel_y <= 1.65:
            level_txt = str(int(level)) if float(level).is_integer() else str(level)
            parsed[level_txt] = {
                'y_rel': round(float(rel_y), 6),
                'x_rel': round(float(rel_x), 6),
            }
        else:
            rejected[str(level_key)] = {
                'x': round(float(x_img), 1),
                'y': round(float(y_img), 1),
                'y_rel': round(float(rel_y), 4),
                'x_rel': round(float(rel_x), 4),
            }

    s = get_settings()
    merged = {}
    existing = s.get('calibration_marks', {}) or {}
    if isinstance(existing, dict):
        for k, v in existing.items():
            try:
                kk = str(int(float(k))) if float(k).is_integer() else str(float(k))
            except Exception:
                continue
            if isinstance(v, dict):
                try:
                    item = {'y_rel': round(float(v.get('y_rel')), 6)}
                except Exception:
                    continue
                try:
                    if v.get('x_rel') is not None:
                        item['x_rel'] = round(float(v.get('x_rel')), 6)
                except Exception:
                    pass
                merged[kk] = item
            else:
                try:
                    merged[kk] = {'y_rel': round(float(v), 6)}
                except Exception:
                    continue
    merged.update(parsed)

    if len(merged) < 2:
        return jsonify({
            'success': False,
            'error': 'At least two valid calibration points are required. Click directly on the major tick line inside the board, then save again.',
            'preview_path': str(preview_path.name if preview_path else ''),
            'board_bbox': {'x': bx, 'y': by, 'w': bw, 'h': bh},
            'rejected': rejected,
        }), 400

    ordered = [float(item.get('y_rel')) for _, item in sorted(((float(k), v) for k, v in merged.items()), reverse=True)]
    if any(ordered[i] >= ordered[i + 1] for i in range(len(ordered) - 1)):
        return jsonify({'success': False, 'error': 'Calibration points must go downward as the meter values decrease.'}), 400

    update_settings({'calibration_enabled': 1, 'calibration_marks_json': json.dumps(merged, separators=(',', ':'))})
    reset_detection_runtime()
    return jsonify({'success': True, 'marks': merged, 'board_bbox': {'x': bx, 'y': by, 'w': bw, 'h': bh}, 'rejected': rejected})


@ai_bp.route('/ai/upload', methods=['POST'])
@login_required
def ai_upload():
    try:
        file = request.files.get('file')
        if not file:
            return jsonify({'success': False, 'error': 'No file uploaded'}), 400
        img = Image.open(file.stream).convert('RGB')
        img_bgr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
        s = get_settings()
        camera = request.form.get('camera', 'cam1')
        pool_det = _get_pool_detector(camera)
        result = pool_det.infer(img_bgr)
        detector_meta = pool_det.get_last_inference_meta()

        label = result.get('label', 'EMPTY')
        confidence_pct = float(result.get('confidence_pct', 0.0))
        state = result.get('state', 'NORMAL')
        display_text = result.get('display_text', label)
        river_level_m = float(result.get('river_level_m', 0.0))
        is_low_confidence = result.get('is_low_confidence', True)

        db_conn = connect(DB_PATH)
        try:
            db_conn.execute(
                """
                INSERT INTO detections (
                    detected_at, river_level_m, confidence_pct, state,
                    is_low_confidence, source, image_path, raw_label
                ) VALUES (datetime('now'), ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    river_level_m,
                    confidence_pct,
                    state,
                    1 if is_low_confidence else 0,
                    'upload',
                    None,
                    label,
                ),
            )
            db_conn.commit()
        finally:
            db_conn.close()

        all_scores = detector_meta.get('all_scores', {})

        return jsonify(
            {
                'success': True,
                'display_text': display_text,
                'river_level_m': river_level_m,
                'confidence_pct': confidence_pct,
                'state': state,
                'display_state': state,
                'detection_mode': 'pool_tflite',
                'all_scores': all_scores,
                'detector_backend': detector_meta.get('backend'),
                'detector_meta': detector_meta,
            }
        )
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
