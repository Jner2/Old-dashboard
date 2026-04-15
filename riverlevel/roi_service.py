from typing import Dict, Any
from .settings_store import get_settings, update_settings


def get_roi() -> Dict[str, Any]:
    s = get_settings()
    return {
        'enabled': bool(s.get('roi_enabled', 0)),
        'x': int(s.get('roi_x', 0)),
        'y': int(s.get('roi_y', 0)),
        'w': int(s.get('roi_w', 0)),
        'h': int(s.get('roi_h', 0)),
        'ref_w': int(s.get('roi_ref_w', 0) or 0),
        'ref_h': int(s.get('roi_ref_h', 0) or 0),
    }


def save_roi(x: int, y: int, w: int, h: int, enabled: bool = True, ref_w: int = 0, ref_h: int = 0) -> None:
    update_settings(
        {
            'roi_enabled': 1 if enabled else 0,
            'roi_x': int(x),
            'roi_y': int(y),
            'roi_w': int(w),
            'roi_h': int(h),
            'roi_ref_w': max(0, int(ref_w or 0)),
            'roi_ref_h': max(0, int(ref_h or 0)),
        }
    )


def clear_roi() -> None:
    update_settings(
        {
            'roi_enabled': 0,
            'roi_x': 0,
            'roi_y': 0,
            'roi_w': 0,
            'roi_h': 0,
            'roi_ref_w': 0,
            'roi_ref_h': 0,
        }
    )


def get_usb_roi() -> Dict[str, Any]:
    s = get_settings()
    return {
        'enabled': bool(s.get('usb_roi_enabled', 0)),
        'x': int(s.get('usb_roi_x', 0)),
        'y': int(s.get('usb_roi_y', 0)),
        'w': int(s.get('usb_roi_w', 0)),
        'h': int(s.get('usb_roi_h', 0)),
        'ref_w': int(s.get('usb_roi_ref_w', 0) or 0),
        'ref_h': int(s.get('usb_roi_ref_h', 0) or 0),
    }


def save_usb_roi(x: int, y: int, w: int, h: int, enabled: bool = True, ref_w: int = 0, ref_h: int = 0) -> None:
    update_settings(
        {
            'usb_roi_enabled': 1 if enabled else 0,
            'usb_roi_x': int(x),
            'usb_roi_y': int(y),
            'usb_roi_w': int(w),
            'usb_roi_h': int(h),
            'usb_roi_ref_w': max(0, int(ref_w or 0)),
            'usb_roi_ref_h': max(0, int(ref_h or 0)),
        }
    )


def clear_usb_roi() -> None:
    update_settings(
        {
            'usb_roi_enabled': 0,
            'usb_roi_x': 0,
            'usb_roi_y': 0,
            'usb_roi_w': 0,
            'usb_roi_h': 0,
            'usb_roi_ref_w': 0,
            'usb_roi_ref_h': 0,
        }
    )


def _scale_roi_to_frame(roi: Dict[str, Any], frame_w: int, frame_h: int) -> Dict[str, int]:
    x = int(roi.get('x', 0) or 0)
    y = int(roi.get('y', 0) or 0)
    w = int(roi.get('w', 0) or 0)
    h = int(roi.get('h', 0) or 0)
    ref_w = int(roi.get('ref_w', 0) or 0)
    ref_h = int(roi.get('ref_h', 0) or 0)

    if ref_w > 0 and ref_h > 0 and (ref_w != frame_w or ref_h != frame_h):
        sx = frame_w / float(ref_w)
        sy = frame_h / float(ref_h)
        x = round(x * sx)
        y = round(y * sy)
        w = round(w * sx)
        h = round(h * sy)

    return {'x': x, 'y': y, 'w': w, 'h': h}


def apply_roi(frame_bgr, roi: Dict[str, Any]):
    if frame_bgr is None:
        return None
    if not roi.get('enabled'):
        return frame_bgr

    frame_h, frame_w = frame_bgr.shape[:2]
    scaled = _scale_roi_to_frame(roi, frame_w, frame_h)

    x = max(0, min(frame_w - 1, int(scaled['x'])))
    y = max(0, min(frame_h - 1, int(scaled['y'])))
    rw = max(1, int(scaled['w']))
    rh = max(1, int(scaled['h']))
    x2 = max(0, min(frame_w, x + rw))
    y2 = max(0, min(frame_h, y + rh))
    if x2 <= x or y2 <= y:
        return frame_bgr
    return frame_bgr[y:y2, x:x2]
