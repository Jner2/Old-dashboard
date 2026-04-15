import logging
import threading
import time
from datetime import datetime
from typing import Any, Dict, Optional

from .ai_detector import RiverLevelDetector
from .db import connect
from .pool_detector import PoolLevelDetector
from .roi_service import get_usb_roi, apply_roi
from .settings_store import get_settings
from .usb_camera_service import get_usb_cameras

logger = logging.getLogger(__name__)

_BASE_DIR_str: Optional[str] = None

def _db_path() -> str:
    from pathlib import Path
    return str(Path(__file__).resolve().parents[1] / 'data' / 'river.db')


_detector: Optional[RiverLevelDetector] = None
_pool_detector: Optional[PoolLevelDetector] = None
_lock = threading.Lock()
_latest: Dict[int, Dict[str, Any]] = {}
_threads: Dict[int, threading.Thread] = {}
_stop = threading.Event()
_manager_thread: Optional[threading.Thread] = None


def _get_detector() -> RiverLevelDetector:
    global _detector
    if _detector is None:
        _detector = RiverLevelDetector()
    return _detector


def _get_pool_detector() -> PoolLevelDetector:
    global _pool_detector
    if _pool_detector is None:
        from pathlib import Path
        base = Path(__file__).resolve().parents[1]
        model_path = str(base / 'pool_model_cam2.tflite')
        _pool_detector = PoolLevelDetector(model_path=model_path)
    return _pool_detector


def _compute_state(level_m: float, settings: Dict[str, Any]) -> str:
    critical = float(settings['critical_level_m'])
    warning = float(settings['warning_level_m'])
    if level_m >= critical:
        return 'CRITICAL'
    if level_m >= warning:
        return 'WARNING'
    return 'NORMAL'


def _save_detection(level_m, conf, state, low_conf, source, raw_label):
    db_path = _db_path()
    conn = connect(db_path)
    try:
        conn.execute(
            '''INSERT INTO detections (
                detected_at, river_level_m, confidence_pct, state,
                is_low_confidence, source, image_path, raw_label
            ) VALUES (datetime('now'), ?, ?, ?, ?, ?, ?, ?)''',
            (float(level_m), float(conf), state, 1 if low_conf else 0, source, None, raw_label),
        )
        conn.commit()
    finally:
        conn.close()


def _default_result() -> Dict[str, Any]:
    return {
        'display_text': 'No detected',
        'river_level_m': None,
        'confidence_pct': 0.0,
        'state': 'WAITING',
        'is_low_confidence': True,
        'updated_at': None,
    }


def _detection_loop(device_index: int) -> None:
    """Per-camera detection loop. Runs until _stop is set or the camera disappears."""
    last_save_mono = 0.0

    while not _stop.is_set():
        cameras = get_usb_cameras()
        cam = cameras.get(device_index)
        if cam is None:
            with _lock:
                _latest.pop(device_index, None)
            return

        s = get_settings()
        if not int(s.get('live_ai_enabled', 1)):
            time.sleep(0.5)
            continue

        interval_s = max(0.5, float(s.get('detection_interval_s', 1.0)))
        save_interval_s = max(1.0, float(s.get('data_save_interval_s', 5.0)))
        min_conf = float(s.get('min_confidence_pct', 70.0))
        detection_mode = str(s.get('camera2_detection_mode') or 'pool').strip().lower()

        frame = cam.get_frame_bgr()
        if frame is None:
            with _lock:
                _latest[device_index] = {
                    'display_text': 'No detected',
                    'river_level_m': None,
                    'confidence_pct': 0.0,
                    'state': 'NO_FRAME',
                    'is_low_confidence': True,
                    'updated_at': datetime.now().isoformat(),
                    'device_index': device_index,
                }
            time.sleep(interval_s)
            continue

        usb_roi = get_usb_roi()
        roi_frame = apply_roi(frame, usb_roi)

        try:
            if detection_mode == 'pool':
                pool_det = _get_pool_detector()
                pool_result = pool_det.infer(roi_frame)
                state = pool_result['state']

                payload = {
                    'display_text': pool_result['display_text'],
                    'river_level_m': pool_result['river_level_m'],
                    'confidence_pct': pool_result['confidence_pct'],
                    'raw_label': pool_result['raw_label'],
                    'is_low_confidence': pool_result['is_low_confidence'],
                    'state': state,
                    'display_state': pool_result.get('display_state', state),
                    'updated_at': datetime.now().isoformat(),
                    'device_index': device_index,
                }
            else:
                detector = _get_detector()
                cal_marks = s.get('calibration_marks') or {}
                raw_label, raw_conf = detector.infer_top_class(roi_frame, calibration_marks=cal_marks)
                result = detector.build_result(raw_label, raw_conf, min_conf)
                state = _compute_state(float(result['river_level_m']), s)

                payload = {
                    'display_text': result['display_text'],
                    'river_level_m': result['river_level_m'],
                    'confidence_pct': result['confidence_pct'],
                    'raw_label': result['raw_label'],
                    'is_low_confidence': result['is_low_confidence'],
                    'state': state,
                    'display_state': state,
                    'updated_at': datetime.now().isoformat(),
                    'device_index': device_index,
                }

            with _lock:
                _latest[device_index] = payload

            now = time.monotonic()
            if (now - last_save_mono) >= save_interval_s:
                last_save_mono = now
                _save_detection(
                    level_m=float(payload['river_level_m']),
                    conf=float(payload['confidence_pct']),
                    state=state,
                    low_conf=bool(payload['is_low_confidence']),
                    source=f'usb-{device_index}',
                    raw_label=str(payload['raw_label']),
                )
        except Exception as exc:
            logger.warning('USB detection error on /dev/video%d: %s', device_index, exc)
            with _lock:
                _latest[device_index] = {
                    'display_text': 'Error',
                    'river_level_m': None,
                    'confidence_pct': 0.0,
                    'state': 'ERROR',
                    'is_low_confidence': True,
                    'error': str(exc),
                    'updated_at': datetime.now().isoformat(),
                    'device_index': device_index,
                }

        time.sleep(interval_s)


def _manager_loop() -> None:
    """Watches for new/removed USB cameras and spawns/stops detection threads."""
    while not _stop.is_set():
        cameras = get_usb_cameras()
        camera_indices = set(cameras.keys())

        with _lock:
            running_indices = set(_threads.keys())

        for idx in camera_indices - running_indices:
            logger.info('Starting USB AI detection for /dev/video%d', idx)
            t = threading.Thread(target=_detection_loop, args=(idx,), daemon=True)
            t.start()
            with _lock:
                _threads[idx] = t

        with _lock:
            for idx in list(_threads.keys()):
                if idx not in camera_indices:
                    logger.info('Stopping USB AI detection for /dev/video%d', idx)
                    _latest.pop(idx, None)
                    _threads.pop(idx, None)

        _stop.wait(5)


def start_usb_detection() -> None:
    global _manager_thread
    if _manager_thread and _manager_thread.is_alive():
        return
    _stop.clear()
    _manager_thread = threading.Thread(target=_manager_loop, daemon=True)
    _manager_thread.start()


def stop_usb_detection() -> None:
    _stop.set()
    with _lock:
        _threads.clear()
        _latest.clear()


def get_usb_latest(device_index: int) -> Dict[str, Any]:
    with _lock:
        return dict(_latest.get(device_index, _default_result()))


def get_all_usb_latest() -> Dict[int, Dict[str, Any]]:
    with _lock:
        return {idx: dict(v) for idx, v in _latest.items()}
