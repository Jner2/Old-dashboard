from flask import Flask
from pathlib import Path
import secrets

from .db import init_db
from .auth import auth_bp, login_manager
from .main import main_bp
from .video import video_bp
from .ai_routes import ai_bp
from .history_routes import history_bp
from .ptz_routes import ptz_bp
from .network_routes import network_bp
from .gsm_routes import gsm_bp
from .detection_engine import start_detection_engine
from .gsm_service import get_gsm_service
from .usb_routes import usb_bp
from .usb_camera_service import start_usb_scanner
from .usb_detection_engine import start_usb_detection

def _load_or_create_secret(secret_path: Path) -> str:
    secret_path.parent.mkdir(parents=True, exist_ok=True)
    if secret_path.exists():
        return secret_path.read_text(encoding='utf-8').strip()
    key = secrets.token_hex(32)
    secret_path.write_text(key, encoding='utf-8')
    return key

def create_app() -> Flask:
    root_dir = Path(__file__).resolve().parents[1]
    data_dir = root_dir / 'data'
    db_path = data_dir / 'river.db'
    secret_path = data_dir / 'secret_key'
    app = Flask(__name__, template_folder=str(root_dir / 'templates'), static_folder=str(root_dir / 'static'), static_url_path='/static')
    app.config['SECRET_KEY'] = _load_or_create_secret(secret_path)
    app.config['DB_PATH'] = str(db_path)
    init_db(app)
    login_manager.init_app(app)
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(video_bp)
    app.register_blueprint(ai_bp)
    app.register_blueprint(history_bp)
    app.register_blueprint(ptz_bp)
    app.register_blueprint(network_bp)
    app.register_blueprint(gsm_bp)
    app.register_blueprint(usb_bp)
    get_gsm_service().start()
    start_detection_engine()
    start_usb_scanner()
    start_usb_detection()
    return app
