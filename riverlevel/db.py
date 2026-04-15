import sqlite3
from flask import Flask

BASE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  warning_level_m REAL NOT NULL DEFAULT 16.50,
  critical_level_m REAL NOT NULL DEFAULT 17.50,
  hysteresis_m REAL NOT NULL DEFAULT 0.10,

  phone_number TEXT NOT NULL DEFAULT '09XXXXXXXXX',
  warning_sms_template TEXT NOT NULL DEFAULT 'WARNING: River level {level} m at {time} ({state})',
  critical_sms_template TEXT NOT NULL DEFAULT 'CRITICAL: River level {level} m at {time} ({state})',

  warn_send_count INTEGER NOT NULL DEFAULT 3,
  warn_send_interval_s INTEGER NOT NULL DEFAULT 60,
  crit_send_count INTEGER NOT NULL DEFAULT 10,
  crit_send_interval_s INTEGER NOT NULL DEFAULT 30,

  camera_ip TEXT NOT NULL DEFAULT '',
  rtsp_port INTEGER NOT NULL DEFAULT 554,
  camera_username TEXT NOT NULL DEFAULT '',
  camera_password TEXT NOT NULL DEFAULT '',
  rtsp_main_path TEXT NOT NULL DEFAULT '/media/video1',
  rtsp_sub_path TEXT NOT NULL DEFAULT '/media/video2',
  onvif_port INTEGER NOT NULL DEFAULT 80,
  ptz_speed REAL NOT NULL DEFAULT 0.6,

  detection_interval_s REAL NOT NULL DEFAULT 1.0,
  data_save_interval_s REAL NOT NULL DEFAULT 5.0,
  min_confidence_pct REAL NOT NULL DEFAULT 70.0,

  roi_enabled INTEGER NOT NULL DEFAULT 0,
  roi_x INTEGER NOT NULL DEFAULT 0,
  roi_y INTEGER NOT NULL DEFAULT 0,
  roi_w INTEGER NOT NULL DEFAULT 0,
  roi_h INTEGER NOT NULL DEFAULT 0,
  roi_ref_w INTEGER NOT NULL DEFAULT 0,
  roi_ref_h INTEGER NOT NULL DEFAULT 0,

  capture_dir TEXT NOT NULL DEFAULT 'captures',
  capture_prefix TEXT NOT NULL DEFAULT 'riverlevel',
  capture_shots INTEGER NOT NULL DEFAULT 1,
  capture_interval_ms INTEGER NOT NULL DEFAULT 500,
  capture_format TEXT NOT NULL DEFAULT 'jpg',
  capture_use_roi INTEGER NOT NULL DEFAULT 0,

  live_ai_enabled INTEGER NOT NULL DEFAULT 1,
  last_known_state TEXT NOT NULL DEFAULT 'NORMAL',
  last_sms_state TEXT NOT NULL DEFAULT 'NORMAL',

  router_ssid TEXT NOT NULL DEFAULT '',
  router_password TEXT NOT NULL DEFAULT '',
  gsm_preferred_port TEXT NOT NULL DEFAULT '',
  gsm_baud_rate INTEGER NOT NULL DEFAULT 9600,
  calibration_enabled INTEGER NOT NULL DEFAULT 0,
  calibration_marks_json TEXT NOT NULL DEFAULT '',
  camera1_detection_mode TEXT NOT NULL DEFAULT 'pool',
  camera2_detection_mode TEXT NOT NULL DEFAULT 'pool',

  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS detections (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  detected_at TEXT NOT NULL,
  river_level_m REAL NOT NULL,
  confidence_pct REAL NOT NULL,
  state TEXT NOT NULL,
  is_low_confidence INTEGER NOT NULL DEFAULT 0,
  source TEXT NOT NULL,
  image_path TEXT,
  raw_label TEXT
);

CREATE TABLE IF NOT EXISTS alert_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL,
  state TEXT NOT NULL,
  message TEXT NOT NULL,
  phone_number TEXT NOT NULL,
  status TEXT NOT NULL
);
'''

SETTINGS_COLUMNS = {
    'warning_level_m': "REAL NOT NULL DEFAULT 16.50",
    'critical_level_m': "REAL NOT NULL DEFAULT 17.50",
    'hysteresis_m': "REAL NOT NULL DEFAULT 0.10",
    'phone_number': "TEXT NOT NULL DEFAULT '09XXXXXXXXX'",
    'warning_sms_template': "TEXT NOT NULL DEFAULT 'WARNING: River level {level} m at {time} ({state})'",
    'critical_sms_template': "TEXT NOT NULL DEFAULT 'CRITICAL: River level {level} m at {time} ({state})'",
    'warn_send_count': "INTEGER NOT NULL DEFAULT 3",
    'warn_send_interval_s': "INTEGER NOT NULL DEFAULT 60",
    'crit_send_count': "INTEGER NOT NULL DEFAULT 10",
    'crit_send_interval_s': "INTEGER NOT NULL DEFAULT 30",
    'camera_ip': "TEXT NOT NULL DEFAULT ''",
    'rtsp_port': "INTEGER NOT NULL DEFAULT 554",
    'camera_username': "TEXT NOT NULL DEFAULT ''",
    'camera_password': "TEXT NOT NULL DEFAULT ''",
    'rtsp_main_path': "TEXT NOT NULL DEFAULT '/media/video1'",
    'rtsp_sub_path': "TEXT NOT NULL DEFAULT '/media/video2'",
    'onvif_port': "INTEGER NOT NULL DEFAULT 80",
    'ptz_speed': "REAL NOT NULL DEFAULT 0.6",
    'detection_interval_s': "REAL NOT NULL DEFAULT 1.0",
    'data_save_interval_s': "REAL NOT NULL DEFAULT 5.0",
    'min_confidence_pct': "REAL NOT NULL DEFAULT 70.0",
    'roi_enabled': "INTEGER NOT NULL DEFAULT 0",
    'roi_x': "INTEGER NOT NULL DEFAULT 0",
    'roi_y': "INTEGER NOT NULL DEFAULT 0",
    'roi_w': "INTEGER NOT NULL DEFAULT 0",
    'roi_h': "INTEGER NOT NULL DEFAULT 0",
    'roi_ref_w': "INTEGER NOT NULL DEFAULT 0",
    'roi_ref_h': "INTEGER NOT NULL DEFAULT 0",
    'capture_dir': "TEXT NOT NULL DEFAULT 'captures'",
    'capture_prefix': "TEXT NOT NULL DEFAULT 'riverlevel'",
    'capture_shots': "INTEGER NOT NULL DEFAULT 1",
    'capture_interval_ms': "INTEGER NOT NULL DEFAULT 500",
    'capture_format': "TEXT NOT NULL DEFAULT 'jpg'",
    'capture_use_roi': "INTEGER NOT NULL DEFAULT 0",
    'live_ai_enabled': "INTEGER NOT NULL DEFAULT 1",
    'last_known_state': "TEXT NOT NULL DEFAULT 'NORMAL'",
    'last_sms_state': "TEXT NOT NULL DEFAULT 'NORMAL'",
    'router_ssid': "TEXT NOT NULL DEFAULT ''",
    'router_password': "TEXT NOT NULL DEFAULT ''",
    'gsm_preferred_port': "TEXT NOT NULL DEFAULT ''",
    'gsm_baud_rate': "INTEGER NOT NULL DEFAULT 9600",
    'calibration_enabled': "INTEGER NOT NULL DEFAULT 0",
    'calibration_marks_json': "TEXT NOT NULL DEFAULT ''",
    'camera1_detection_mode': "TEXT NOT NULL DEFAULT 'pool'",
    'camera2_detection_mode': "TEXT NOT NULL DEFAULT 'pool'",
    'updated_at': "TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP",
}

def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    rows = conn.execute(f'PRAGMA table_info({table_name})').fetchall()
    return {row['name'] for row in rows}

def _ensure_settings_row(conn: sqlite3.Connection) -> None:
    row = conn.execute('SELECT id FROM settings WHERE id=1').fetchone()
    if row:
        return
    conn.execute('''
        INSERT INTO settings (
            id,
            warning_level_m, critical_level_m, hysteresis_m,
            phone_number, warning_sms_template, critical_sms_template,
            warn_send_count, warn_send_interval_s,
            crit_send_count, crit_send_interval_s,
            camera_ip, rtsp_port, camera_username, camera_password,
            rtsp_main_path, rtsp_sub_path, onvif_port, ptz_speed,
            detection_interval_s, data_save_interval_s, min_confidence_pct,
            roi_enabled, roi_x, roi_y, roi_w, roi_h, roi_ref_w, roi_ref_h,
            capture_dir, capture_prefix, capture_shots,
            capture_interval_ms, capture_format, capture_use_roi,
            live_ai_enabled, last_known_state, last_sms_state,
            calibration_enabled, calibration_marks_json, updated_at
        ) VALUES (
            1,
            16.50, 17.50, 0.10,
            '09XXXXXXXXX',
            'WARNING: River level {level} m at {time} ({state})',
            'CRITICAL: River level {level} m at {time} ({state})',
            3, 60,
            10, 30,
            '', 554, '', '',
            '/media/video1', '/media/video2', 80, 0.6,
            1.0, 5.0, 70.0,
            0, 0, 0, 0, 0, 0, 0,
            'captures', 'riverlevel', 1,
            500, 'jpg', 0,
            1, 'NORMAL', 'NORMAL', 0, '', datetime('now')
        )
    ''')

def _split_host_port(value: str):
    value = (value or '').strip()
    if ':' in value:
        host, port = value.rsplit(':', 1)
        if port.isdigit():
            return host.strip(), int(port)
    return value, None

def _migrate_settings(conn: sqlite3.Connection) -> None:
    cols = _table_columns(conn, 'settings')
    for col_name, ddl in SETTINGS_COLUMNS.items():
        if col_name not in cols:
            conn.execute(f'ALTER TABLE settings ADD COLUMN {col_name} {ddl}')

    cols = _table_columns(conn, 'settings')
    if 'rtsp_url' in cols:
        row = conn.execute('SELECT rtsp_url, camera_ip FROM settings WHERE id=1').fetchone()
        if row and row['rtsp_url'] and not row['camera_ip']:
            try:
                from urllib.parse import urlparse, unquote
                u = urlparse(row['rtsp_url'])
                camera_ip = u.hostname or ''
                rtsp_port = int(u.port or 554)
                username = unquote(u.username or '')
                password = unquote(u.password or '')
                path = u.path or '/media/video1'
                conn.execute(
                    '''
                    UPDATE settings
                    SET camera_ip=?,
                        rtsp_port=?,
                        camera_username=?,
                        camera_password=?,
                        rtsp_main_path=?,
                        updated_at=datetime('now')
                    WHERE id=1
                    ''',
                    (camera_ip, rtsp_port, username, password, path),
                )
            except Exception:
                pass

    try:
        row = conn.execute('SELECT camera_ip, rtsp_port FROM settings WHERE id=1').fetchone()
        if row:
            host, port = _split_host_port(row['camera_ip'])
            if port is not None and host:
                conn.execute(
                    '''UPDATE settings SET camera_ip=?, rtsp_port=?, updated_at=datetime('now') WHERE id=1''',
                    (host, port),
                )
    except Exception:
        pass

    try:
        row = conn.execute('SELECT camera1_detection_mode FROM settings WHERE id=1').fetchone()
        if row and row['camera1_detection_mode'] == 'gauge':
            conn.execute(
                "UPDATE settings SET camera1_detection_mode='pool', updated_at=datetime('now') WHERE id=1"
            )
    except Exception:
        pass

def init_db(app: Flask) -> None:
    db_path = app.config['DB_PATH']
    conn = connect(db_path)
    try:
        conn.executescript(BASE_SCHEMA)
        _ensure_settings_row(conn)
        _migrate_settings(conn)
        conn.commit()
    finally:
        conn.close()
