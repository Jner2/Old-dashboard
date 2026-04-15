from typing import Optional
from .camera_rtsp import RtspCamera
from .settings_store import get_settings, build_rtsp_url

_display_camera: Optional[RtspCamera] = None
_ai_camera: Optional[RtspCamera] = None


def _get_display_url() -> str:
    s = get_settings()
    return build_rtsp_url(
        s['camera_ip'],
        s.get('rtsp_port', 554),
        s['camera_username'],
        s['camera_password'],
        s['rtsp_main_path'],
    )


def _get_effective_ai_url() -> str:
    s = get_settings()
    return s.get('effective_ai_url') or _get_display_url()


def get_display_camera() -> RtspCamera:
    global _display_camera
    url = _get_display_url()
    if _display_camera is None:
        _display_camera = RtspCamera(url)
    else:
        _display_camera.update_url(url)
    _display_camera.start()
    return _display_camera


def get_ai_camera() -> RtspCamera:
    global _ai_camera
    display_cam = get_display_camera()
    display_url = _get_display_url()
    ai_url = _get_effective_ai_url()

    # Performance fix: if AI uses the same stream as the live display,
    # reuse the same RTSP camera object so the Pi does not decode the
    # same stream twice.
    if ai_url == display_url:
        if _ai_camera is not None and _ai_camera is not display_cam:
            try:
                _ai_camera.stop()
            except Exception:
                pass
        _ai_camera = display_cam
        return _ai_camera

    if _ai_camera is None or _ai_camera is display_cam:
        _ai_camera = RtspCamera(ai_url)
    else:
        _ai_camera.update_url(ai_url)
    _ai_camera.start()
    return _ai_camera


def refresh_all_cameras() -> None:
    get_display_camera()
    get_ai_camera()
