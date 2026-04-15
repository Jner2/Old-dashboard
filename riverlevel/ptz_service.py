from pathlib import Path
from typing import Optional

try:
    import onvif
    from onvif import ONVIFCamera
except Exception:
    onvif = None
    ONVIFCamera = None

from .settings_store import get_settings

_cam: Optional[object] = None
_ptz = None
_profile = None
_status = 'PTZ: not connected'
_last_error = ''

DIRECTIONS = {
    'up': (0.0, 1.0, 0.0),
    'down': (0.0, -1.0, 0.0),
    'left': (-1.0, 0.0, 0.0),
    'right': (1.0, 0.0, 0.0),
    'up_left': (-1.0, 1.0, 0.0),
    'up_right': (1.0, 1.0, 0.0),
    'down_left': (-1.0, -1.0, 0.0),
    'down_right': (1.0, -1.0, 0.0),
    'zoom_in': (0.0, 0.0, 1.0),
    'zoom_out': (0.0, 0.0, -1.0),
}

def find_wsdl_dir():
    candidates = [Path(__file__).resolve().parent / 'wsdl']
    if onvif is not None:
        candidates.append(Path(onvif.__file__).resolve().parent / 'wsdl')
    for d in candidates:
        flat = d / 'devicemgmt.wsdl'
        tree = d / 'ver10' / 'device' / 'wsdl' / 'devicemgmt.wsdl'
        if d.is_dir() and (flat.exists() or tree.exists()):
            return str(d), True
    return str(candidates[0]), False

def connect_ptz():
    global _cam, _ptz, _profile, _status, _last_error
    if ONVIFCamera is None:
      _status = 'PTZ: ONVIF library not installed'
      _last_error = _status
      return False, _status
    wsdl_dir, ok = find_wsdl_dir()
    if not ok:
      _status = 'PTZ: WSDL files not found'
      _last_error = _status
      return False, _status
    s = get_settings()
    host = (s.get('camera_ip') or '').strip()
    if not host:
      _status = 'PTZ: camera host is empty'
      _last_error = _status
      return False, _status
    user = s.get('camera_username', '') or ''
    password = s.get('camera_password', '') or ''
    port = int(s.get('onvif_port', 80) or 80)
    try:
      _cam = ONVIFCamera(host, port, user, password, wsdl_dir)
      media = _cam.create_media_service()
      profiles = media.GetProfiles()
      if not profiles:
          raise RuntimeError('No ONVIF profiles returned')
      _profile = profiles[0]
      _ptz = _cam.create_ptz_service()
      _status = 'PTZ: connected'
      _last_error = ''
      return True, _status
    except Exception as e:
      _cam = None
      _ptz = None
      _profile = None
      _last_error = str(e)
      _status = f'PTZ: failed - {e}'
      return False, _status

def is_connected() -> bool:
    return _ptz is not None and _profile is not None

def status_payload():
    return {'connected': is_connected(), 'status': _status, 'last_error': _last_error}

def stop_move():
    if not is_connected():
        return False, 'PTZ: not connected'
    try:
        req = _ptz.create_type('Stop')
        req.ProfileToken = _profile.token
        req.PanTilt = True
        req.Zoom = True
        _ptz.Stop(req)
        return True, 'PTZ stopped'
    except Exception as e:
        return False, str(e)

def move_direction(direction: str):
    if not is_connected():
        return False, 'PTZ: not connected'
    if direction not in DIRECTIONS:
        return False, 'Invalid PTZ direction'
    pan, tilt, zoom = DIRECTIONS[direction]
    s = get_settings()
    speed = float(s.get('ptz_speed', 0.6) or 0.6)
    try:
        req = _ptz.create_type('ContinuousMove')
        req.ProfileToken = _profile.token
        req.Velocity = {
            'PanTilt': {'x': float(pan) * speed, 'y': float(tilt) * speed},
            'Zoom': {'x': float(zoom) * speed},
        }
        _ptz.ContinuousMove(req)
        return True, 'Moving'
    except Exception as e:
        return False, str(e)
