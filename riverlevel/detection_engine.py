import json
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

import cv2
import numpy as np

from .ai_detector import RiverLevelDetector
from .camera_service import get_ai_camera
from .db import connect
from .gsm_service import get_gsm_service
from .pool_detector import PoolLevelDetector
from .roi_service import apply_roi, get_roi
from .settings_store import get_settings, update_settings

BASE_DIR = Path(__file__).resolve().parents[1]
DB_PATH = str(BASE_DIR / 'data' / 'river.db')
DEBUG_DIR = BASE_DIR / 'data' / 'debug'
SMOOTHING_WINDOW = 3
DEBUG_WRITE_INTERVAL_S = 8.0
DEBUG_PREVIEW_MAX_W = 260
DEBUG_PREVIEW_MAX_H = 320

_detector: Optional[RiverLevelDetector] = None
_pool_detector: Optional[PoolLevelDetector] = None
_thread: Optional[threading.Thread] = None
_stop = threading.Event()
_last_saved_monotonic: float = 0.0
_last_debug_saved_monotonic: float = 0.0
_latest: Dict[str, Any] = {
    'display_text': 'No detected',
    'river_level_m': None,
    'confidence_pct': 0.0,
    'state': 'WAITING',
    'is_low_confidence': True,
    'updated_at': None,
}
_alert_runtime: Dict[str, Any] = {
    'state': 'NORMAL',
    'sent_count': 0,
    'last_sent_monotonic': 0.0,
    'limit_logged': False,
    'disabled_logged': False,
}
_prediction_history = deque(maxlen=SMOOTHING_WINDOW)
_last_stable_result: Optional[Dict[str, Any]] = None
_low_conf_streak: int = 0


def get_latest_result() -> Dict[str, Any]:
    return dict(_latest)


def _compute_state(level_m: float, settings: Dict[str, Any]) -> str:
    critical = float(settings['critical_level_m'])
    warning = float(settings['warning_level_m'])
    if level_m >= critical:
        return 'CRITICAL'
    if level_m >= warning:
        return 'WARNING'
    return 'NORMAL'


def _compute_alert_state(level_m: float, settings: Dict[str, Any], previous_state: str) -> str:
    critical = float(settings['critical_level_m'])
    warning = float(settings['warning_level_m'])
    hyst = max(0.0, float(settings.get('hysteresis_m', 0.0)))
    prev = (previous_state or 'NORMAL').upper()

    if prev == 'CRITICAL':
        if level_m >= (critical - hyst):
            return 'CRITICAL'
        if level_m >= (warning - hyst):
            return 'WARNING'
        return 'NORMAL'

    if prev == 'WARNING':
        if level_m >= critical:
            return 'CRITICAL'
        if level_m >= (warning - hyst):
            return 'WARNING'
        return 'NORMAL'

    if level_m >= critical:
        return 'CRITICAL'
    if level_m >= warning:
        return 'WARNING'
    return 'NORMAL'


def _save_detection(level_m: float, conf: float, state: str, low_conf: bool, source: str, raw_label: str, image_path: str = None):
    conn = connect(DB_PATH)
    try:
        conn.execute(
            '''
            INSERT INTO detections (
                detected_at, river_level_m, confidence_pct, state,
                is_low_confidence, source, image_path, raw_label
            ) VALUES (datetime('now'), ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                float(level_m),
                float(conf),
                state,
                1 if low_conf else 0,
                source,
                image_path,
                raw_label,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _log_alert(state: str, message: str, phone_number: str, status: str) -> None:
    conn = connect(DB_PATH)
    try:
        conn.execute(
            '''
            INSERT INTO alert_logs (created_at, state, message, phone_number, status)
            VALUES (datetime('now'), ?, ?, ?, ?)
            ''',
            (state, message, phone_number, status),
        )
        conn.commit()
    finally:
        conn.close()


def _render_sms_message(template: str, level_m: float, state: str, conf: float) -> str:
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    mapping = {
        'level': f'{float(level_m):.2f}',
        'level_m': f'{float(level_m):.2f}',
        'state': state,
        'time': now_str,
        'confidence': f'{float(conf):.2f}',
    }
    try:
        return template.format(**mapping)
    except Exception:
        return template


def _reset_alert_runtime(new_state: str = 'NORMAL') -> None:
    _alert_runtime['state'] = new_state
    _alert_runtime['sent_count'] = 0
    _alert_runtime['last_sent_monotonic'] = 0.0
    _alert_runtime['limit_logged'] = False
    _alert_runtime['disabled_logged'] = False


def _reset_detection_runtime() -> None:
    global _last_stable_result, _last_debug_saved_monotonic, _low_conf_streak
    _prediction_history.clear()
    _last_stable_result = None
    _last_debug_saved_monotonic = 0.0
    _low_conf_streak = 0


def reset_detection_runtime() -> None:
    _reset_detection_runtime()


def _handle_sms_alert(result: Dict[str, Any], settings: Dict[str, Any]) -> None:
    raw_state = str(result.get('state') or 'NORMAL').upper()
    level_m = float(result['river_level_m'])
    conf = float(result.get('confidence_pct', 0.0))
    low_conf = bool(result.get('is_low_confidence', False))
    previous_alert_state = str(_alert_runtime.get('state') or 'NORMAL').upper()
    alert_state = _compute_alert_state(level_m, settings, previous_alert_state)

    if alert_state != previous_alert_state:
        _reset_alert_runtime(alert_state)
        update_settings({'last_sms_state': alert_state})

    if alert_state == 'NORMAL':
        return

    phone_number = (settings.get('phone_number') or '').strip()
    if alert_state == 'WARNING':
        send_limit = int(settings.get('warn_send_count', 0) or 0)
        interval_s = max(1, int(settings.get('warn_send_interval_s', 60) or 60))
        template = settings.get('warning_sms_template') or 'WARNING: River level {level} m at {time} ({state})'
    else:
        send_limit = int(settings.get('crit_send_count', 0) or 0)
        interval_s = max(1, int(settings.get('crit_send_interval_s', 30) or 30))
        template = settings.get('critical_sms_template') or 'CRITICAL: River level {level} m at {time} ({state})'

    message = _render_sms_message(template, level_m, raw_state, conf)

    if low_conf:
        pass

    if send_limit <= 0:
        if not _alert_runtime['disabled_logged']:
            _log_alert(alert_state, message, phone_number, 'SKIPPED_DISABLED')
            _alert_runtime['disabled_logged'] = True
        return

    if _alert_runtime['sent_count'] >= send_limit:
        if not _alert_runtime['limit_logged']:
            _log_alert(alert_state, message, phone_number, 'SKIPPED_COUNT_LIMIT')
            _alert_runtime['limit_logged'] = True
        return

    now = time.monotonic()
    last_sent = float(_alert_runtime.get('last_sent_monotonic', 0.0) or 0.0)
    if last_sent > 0 and (now - last_sent) < interval_s:
        return

    svc = get_gsm_service()
    status = svc.get_status()
    if not status.get('connected'):
        _log_alert(alert_state, message, phone_number, 'SKIPPED_GSM_DISCONNECTED')
        return

    try:
        send_result = svc.send_sms(phone_number, message)
    except Exception as exc:
        _log_alert(alert_state, message, phone_number, f'FAILED_SEND: {exc}')
        return

    if send_result.get('ok'):
        _alert_runtime['sent_count'] += 1
        _alert_runtime['last_sent_monotonic'] = now
        _alert_runtime['limit_logged'] = False
        _log_alert(alert_state, message, phone_number, 'SENT_OK')
    else:
        _alert_runtime['last_sent_monotonic'] = now
        err = (send_result.get('message') or 'SMS send failed').strip()
        _log_alert(alert_state, message, phone_number, f'FAILED_SEND: {err}')


def _get_detector() -> RiverLevelDetector:
    global _detector
    if _detector is None:
        _detector = RiverLevelDetector()
    return _detector


def _get_pool_detector() -> PoolLevelDetector:
    global _pool_detector
    if _pool_detector is None:
        model_path = str(BASE_DIR / 'pool_model_cam1.tflite')
        _pool_detector = PoolLevelDetector(model_path=model_path, roi_crop=True)
    return _pool_detector


def _should_save_now(save_interval_s: float) -> bool:
    global _last_saved_monotonic
    now = time.monotonic()
    if _last_saved_monotonic <= 0.0:
        _last_saved_monotonic = now
        return True
    if (now - _last_saved_monotonic) >= save_interval_s:
        _last_saved_monotonic = now
        return True
    return False


def _should_write_debug_now() -> bool:
    global _last_debug_saved_monotonic
    now = time.monotonic()
    if _last_debug_saved_monotonic <= 0.0 or (now - _last_debug_saved_monotonic) >= DEBUG_WRITE_INTERVAL_S:
        _last_debug_saved_monotonic = now
        return True
    return False


def _reset_save_timer() -> None:
    global _last_saved_monotonic
    _last_saved_monotonic = 0.0



def _smooth_1d(values, kernel_size: int):
    kernel_size = max(3, int(kernel_size))
    if kernel_size % 2 == 0:
        kernel_size += 1
    kernel = np.ones(kernel_size, dtype=np.float32) / float(kernel_size)
    return np.convolve(np.asarray(values, dtype=np.float32), kernel, mode='same')


def _longest_true_segment(mask):
    best = None
    start = None
    for idx, flag in enumerate(mask):
        if flag and start is None:
            start = idx
        elif (not flag) and start is not None:
            seg = (start, idx - 1)
            if best is None or (seg[1] - seg[0]) > (best[1] - best[0]):
                best = seg
            start = None
    if start is not None:
        seg = (start, len(mask) - 1)
        if best is None or (seg[1] - seg[0]) > (best[1] - best[0]):
            best = seg
    return best


def _auto_focus_gauge_crop(frame_bgr):
    if frame_bgr is None:
        return None, {'applied': False, 'reason': 'no_frame'}

    h, w = frame_bgr.shape[:2]
    if h < 60 or w < 40:
        return frame_bgr, {'applied': False, 'reason': 'too_small'}

    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)

    # Find the darkest tall vertical band in the upper part of the ROI.
    upper_h = max(30, int(h * 0.68))
    darkness_cols = 255.0 - gray[:upper_h].mean(axis=0)
    sm_cols = _smooth_1d(darkness_cols, max(9, int(w * 0.08)))
    col_threshold = float(sm_cols.mean() + (0.35 * sm_cols.std()))
    seg = _longest_true_segment(sm_cols > col_threshold)

    min_board_w = max(18, int(w * 0.14))
    if not seg or ((seg[1] - seg[0] + 1) < min_board_w):
        return frame_bgr, {'applied': False, 'reason': 'board_not_found'}

    x1, x2 = seg
    board_w = x2 - x1 + 1
    margin_x = max(4, int(board_w * 0.18))
    x1 = max(0, x1 - margin_x)
    x2 = min(w - 1, x2 + margin_x)

    # Estimate the waterline from the strongest downward brightness change.
    side = max(4, int(w * 0.06))
    water_y = int(h * 0.78)
    water_strength = 0.0
    if (w - (2 * side)) > 10:
        row_mean = gray[:, side:w - side].mean(axis=1)
        sm_rows = _smooth_1d(row_mean, max(9, int(h * 0.04)))
        der = np.diff(sm_rows)
        start = int(h * 0.18)
        end = max(start + 1, int(h * 0.88))
        local_idx = int(np.argmin(der[start:end]))
        water_y = start + local_idx
        water_strength = float(-der[water_y]) if water_y < len(der) else 0.0

    # Find where the dark board starts vertically inside the chosen x-band.
    band = gray[:, x1:x2 + 1]
    row_dark = 255.0 - band.mean(axis=1)
    sm_dark = _smooth_1d(row_dark, max(9, int(h * 0.03)))
    top_end = max(20, int(min(h * 0.50, max(30, water_y))))
    dark_stats = sm_dark[:top_end]
    top_threshold = float(dark_stats.mean() + (0.15 * dark_stats.std()))
    y_candidates = np.where(dark_stats > top_threshold)[0]
    y1 = max(0, int(y_candidates[0] - max(2, int(h * 0.02)))) if len(y_candidates) else 0

    # Keep a small area below the waterline so the model still sees the level cue.
    if water_strength < 1.0:
        y2 = min(h, int(h * 0.82))
    else:
        y2 = min(h, int(water_y + max(10, int(h * 0.10))))

    if (y2 - y1) < max(70, int(h * 0.35)):
        y2 = min(h, y1 + max(70, int(h * 0.35)))

    crop = frame_bgr[y1:y2, x1:x2 + 1]
    if crop.size == 0 or crop.shape[0] < 40 or crop.shape[1] < 24:
        return frame_bgr, {'applied': False, 'reason': 'invalid_crop'}

    return crop, {
        'applied': True,
        'x': int(x1),
        'y': int(y1),
        'w': int(x2 - x1 + 1),
        'h': int(y2 - y1),
        'water_y': int(water_y),
        'water_strength': round(float(water_strength), 3),
    }

def _select_stable_result(raw_result: Dict[str, Any]) -> Dict[str, Any]:
    global _last_stable_result, _low_conf_streak

    if not bool(raw_result.get('is_low_confidence', False)):
        _low_conf_streak = 0
        _prediction_history.append(
            {
                'raw_label': raw_result['raw_label'],
                'river_level_m': float(raw_result['river_level_m']),
                'confidence_pct': float(raw_result['confidence_pct']),
            }
        )

    stable_result: Optional[Dict[str, Any]] = None
    mode = 'direct'

    if _prediction_history:
        ordered_levels = sorted(float(item['river_level_m']) for item in _prediction_history)
        median_level = ordered_levels[len(ordered_levels) // 2]
        chosen = min(
            _prediction_history,
            key=lambda item: (
                abs(float(item['river_level_m']) - median_level),
                -float(item['confidence_pct']),
            ),
        )
        stable_result = {
            'raw_label': chosen['raw_label'],
            'river_level_m': float(chosen['river_level_m']),
            'confidence_pct': round(float(chosen['confidence_pct']), 2),
            'display_text': f"{float(chosen['river_level_m']):.2f} m",
            'is_low_confidence': bool(raw_result.get('is_low_confidence', False)),
            'raw_label_current': raw_result.get('raw_label'),
            'raw_river_level_m': raw_result.get('river_level_m'),
            'raw_confidence_pct': round(float(raw_result.get('confidence_pct', 0.0)), 2),
            'history_size': len(_prediction_history),
        }
        mode = 'smoothed' if len(_prediction_history) > 1 else 'direct'
        if bool(raw_result.get('is_low_confidence', False)):
            mode = 'held_last_stable'
        _last_stable_result = dict(stable_result)
    elif _last_stable_result is not None:
        _low_conf_streak += 1
        stable_result = dict(_last_stable_result)
        stable_result['is_low_confidence'] = True
        stable_result['raw_label_current'] = raw_result.get('raw_label')
        stable_result['raw_river_level_m'] = raw_result.get('river_level_m')
        stable_result['raw_confidence_pct'] = round(float(raw_result.get('confidence_pct', 0.0)), 2)
        stable_result['history_size'] = 0
        mode = 'held_last_stable' if _low_conf_streak <= 1 else 'raw_low_confidence'
        if _low_conf_streak > 3:
            stable_result = dict(raw_result)
            stable_result['raw_label_current'] = raw_result.get('raw_label')
            stable_result['raw_river_level_m'] = raw_result.get('river_level_m')
            stable_result['raw_confidence_pct'] = round(float(raw_result.get('confidence_pct', 0.0)), 2)
            stable_result['history_size'] = 0
    else:
        stable_result = dict(raw_result)
        stable_result['raw_label_current'] = raw_result.get('raw_label')
        stable_result['raw_river_level_m'] = raw_result.get('river_level_m')
        stable_result['raw_confidence_pct'] = round(float(raw_result.get('confidence_pct', 0.0)), 2)
        stable_result['history_size'] = 0

    stable_result['prediction_mode'] = mode
    return stable_result


def _resize_debug_preview(img_bgr):
    if img_bgr is None:
        return None
    h, w = img_bgr.shape[:2]
    scale = min(DEBUG_PREVIEW_MAX_W / float(w), DEBUG_PREVIEW_MAX_H / float(h), 1.0)
    if scale >= 0.999:
        return img_bgr
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    return cv2.resize(img_bgr, (new_w, new_h), interpolation=cv2.INTER_AREA)


def _save_debug_images(raw_roi_frame, frame_for_ai, detector: RiverLevelDetector, payload: Dict[str, Any], settings: Dict[str, Any], focus_meta: Dict[str, Any]) -> None:
    try:
        DEBUG_DIR.mkdir(parents=True, exist_ok=True)
        try:
            overlay_frame = detector.render_debug_overlay(frame_for_ai)
        except Exception:
            overlay_frame = frame_for_ai
        roi_preview = _resize_debug_preview(overlay_frame)
        if roi_preview is not None:
            cv2.imwrite(str(DEBUG_DIR / 'latest_ai_roi.jpg'), roi_preview, [int(cv2.IMWRITE_JPEG_QUALITY), 74])

        raw_preview = _resize_debug_preview(raw_roi_frame)
        if raw_preview is not None:
            cv2.imwrite(str(DEBUG_DIR / 'latest_ai_roi_raw.jpg'), raw_preview, [int(cv2.IMWRITE_JPEG_QUALITY), 70])

        model_input = detector.preprocess_image(frame_for_ai)
        preview = np.squeeze(model_input, axis=0)
        if preview.dtype == np.float32:
            preview = np.clip(preview * 255.0, 0, 255).astype(np.uint8)
        else:
            preview = preview.astype(np.uint8)
        preview_bgr = cv2.cvtColor(preview, cv2.COLOR_RGB2BGR)
        cv2.imwrite(str(DEBUG_DIR / 'latest_ai_model_input.jpg'), preview_bgr)

        detector_meta = {}
        try:
            detector_meta = detector.get_last_inference_meta()
        except Exception:
            detector_meta = {}

        meta = {
            'updated_at': datetime.now().isoformat(),
            'prediction_mode': payload.get('prediction_mode'),
            'river_level_m': payload.get('river_level_m'),
            'confidence_pct': payload.get('confidence_pct'),
            'raw_label': payload.get('raw_label_current') or payload.get('raw_label'),
            'history_size': payload.get('history_size', 0),
            'roi_size': {
                'w': int(frame_for_ai.shape[1]),
                'h': int(frame_for_ai.shape[0]),
            },
            'raw_roi_size': {
                'w': int(raw_roi_frame.shape[1]),
                'h': int(raw_roi_frame.shape[0]),
            },
            'autofocus': focus_meta or {},
            'detector_backend': detector_meta.get('backend'),
            'detector_meta': detector_meta,
            'effective_ai_path': settings.get('effective_ai_path', settings.get('rtsp_main_path', '/media/video1')),
            'ai_matches_display_stream': bool(settings.get('ai_matches_display_stream', True)),
            'calibration_enabled': bool(int(settings.get('calibration_enabled', 0) or 0)),
            'calibration_marks': settings.get('calibration_marks', {}),
        }
        (DEBUG_DIR / 'latest_ai_meta.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
    except Exception:
        pass


def _loop():
    global _latest
    while not _stop.is_set():
        s = get_settings()
        if not int(s.get('live_ai_enabled', 1)):
            _reset_save_timer()
            _reset_detection_runtime()
            time.sleep(0.5)
            continue

        interval_s = max(0.2, float(s.get('detection_interval_s', 1.0)))
        save_interval_s = max(1.0, float(s.get('data_save_interval_s', 5.0)))
        min_conf = float(s.get('min_confidence_pct', 70.0))

        cam = get_ai_camera()
        frame = cam.get_frame_bgr()
        if frame is None:
            _latest.update(
                {
                    'display_text': 'No detected',
                    'river_level_m': None,
                    'confidence_pct': 0.0,
                    'state': 'NO_FRAME',
                    'is_low_confidence': True,
                    'updated_at': datetime.now().isoformat(),
                }
            )
            time.sleep(interval_s)
            continue

        detection_mode = str(s.get('camera1_detection_mode') or 'pool').strip().lower()

        roi = get_roi()
        raw_roi_frame = apply_roi(frame, roi)
        auto_frame_for_ai, focus_meta = _auto_focus_gauge_crop(raw_roi_frame)
        cal_marks = s.get('calibration_marks') or {}
        use_calibrated_frame = bool(int(s.get('calibration_enabled', 0) or 0)) and isinstance(cal_marks, dict) and len(cal_marks) >= 2
        frame_for_ai = raw_roi_frame if use_calibrated_frame else auto_frame_for_ai
        try:
            if detection_mode == 'pool':
                pool_det = _get_pool_detector()
                pool_result = pool_det.infer(raw_roi_frame)
                state = pool_result['state']
                update_settings({'last_known_state': state})

                result_payload = {
                    'display_text': pool_result['display_text'],
                    'river_level_m': pool_result['river_level_m'],
                    'confidence_pct': pool_result['confidence_pct'],
                    'raw_label': pool_result['raw_label'],
                    'is_low_confidence': pool_result['is_low_confidence'],
                    'state': state,
                    'display_state': pool_result.get('display_state', state),
                    'updated_at': datetime.now().isoformat(),
                    'prediction_mode': 'pool_direct',
                }
                _latest.update(result_payload)

                if _should_save_now(save_interval_s):
                    _save_detection(
                        level_m=float(pool_result['river_level_m']),
                        conf=float(pool_result['confidence_pct']),
                        state=state,
                        low_conf=bool(pool_result['is_low_confidence']),
                        source='live',
                        raw_label=str(pool_result['raw_label']),
                    )

                _handle_sms_alert(result_payload, s)
            else:
                detector = _get_detector()
                raw_label, raw_conf = detector.infer_top_class(frame_for_ai, calibration_marks=cal_marks)
                raw_result = detector.build_result(raw_label, raw_conf, min_conf)
                result = _select_stable_result(raw_result)

                state = _compute_state(float(result['river_level_m']), s)
                update_settings({'last_known_state': state})

                result_payload = {
                    **result,
                    'state': state,
                    'updated_at': datetime.now().isoformat(),
                }
                _latest.update(result_payload)

                if _should_write_debug_now():
                    _save_debug_images(raw_roi_frame, frame_for_ai, detector, result_payload, s, focus_meta)

                if _should_save_now(save_interval_s):
                    _save_detection(
                        level_m=float(result['river_level_m']),
                        conf=float(result['confidence_pct']),
                        state=state,
                        low_conf=bool(result['is_low_confidence']),
                        source='live',
                        raw_label=str(result['raw_label']),
                        image_path=str(DEBUG_DIR / 'latest_ai_roi.jpg') if (DEBUG_DIR / 'latest_ai_roi.jpg').exists() else None,
                    )

                _handle_sms_alert(result_payload, s)
        except Exception as e:
            _latest.update(
                {
                    'display_text': 'Error',
                    'river_level_m': None,
                    'confidence_pct': 0.0,
                    'state': 'ERROR',
                    'is_low_confidence': True,
                    'error': str(e),
                    'updated_at': datetime.now().isoformat(),
                }
            )
        time.sleep(interval_s)


def start_detection_engine():
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, daemon=True)
    _thread.start()


def stop_detection_engine():
    _stop.set()
