import threading
import time
from typing import Any, Dict, List

from .gsm_controller import GSMController
from .settings_store import get_settings, update_settings


class RiverLevelGSMService:
    def __init__(self) -> None:
        self.controller = GSMController()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._started = False
        self._lock = threading.RLock()
        self.retry_interval_s = 10.0
        self.refresh_interval_s = 5.0
        self._last_connect_attempt = 0.0

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
            self.controller._log('INFO', 'RiverLevel GSM auto-connect service started')

    def stop(self) -> None:
        self._stop.set()

    def _preferred_port_and_baud(self) -> tuple[str, int]:
        s = get_settings()
        port = (s.get('gsm_preferred_port') or '').strip()
        try:
            baud = int(s.get('gsm_baud_rate', 9600) or 9600)
        except Exception:
            baud = 9600
        if baud <= 0:
            baud = 9600
        return port, baud

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                if self.controller.is_connected():
                    self.controller.refresh_status()
                    time.sleep(self.refresh_interval_s)
                    continue

                now = time.monotonic()
                if (now - self._last_connect_attempt) < self.retry_interval_s:
                    time.sleep(0.5)
                    continue
                self._last_connect_attempt = now
                pref_port, pref_baud = self._preferred_port_and_baud()
                result = self.controller.connect(port=pref_port, baud=pref_baud)
                if result.get('ok'):
                    try:
                        self.controller.refresh_status()
                    except Exception:
                        pass
                else:
                    time.sleep(1.0)
            except Exception as exc:
                self.controller._log('ERROR', f'Background GSM service error: {exc}')
                time.sleep(1.0)

    def list_ports(self) -> List[Dict[str, Any]]:
        return self.controller.list_serial_ports()

    def auto_detect_port(self) -> str | None:
        return self.controller.auto_detect_port()

    def get_status(self) -> Dict[str, Any]:
        return self.controller.get_status()

    def refresh_status(self) -> Dict[str, Any]:
        return self.controller.refresh_status()

    def get_logs(self) -> List[Dict[str, str]]:
        return self.controller.get_logs()

    def clear_logs(self) -> None:
        self.controller.clear_logs()

    def connect(self, port: str = '', baud: int = 9600, save_preference: bool = False) -> Dict[str, Any]:
        result = self.controller.connect(port=port, baud=baud)
        if result.get('ok'):
            try:
                self.controller.refresh_status()
            except Exception:
                pass
            if save_preference:
                update_settings({
                    'gsm_preferred_port': port.strip(),
                    'gsm_baud_rate': int(baud or 9600),
                })
        return result

    def disconnect(self) -> Dict[str, Any]:
        return self.controller.disconnect()

    def send_sms(self, number: str, message: str) -> Dict[str, Any]:
        return self.controller.send_sms(number, message)

    def read_sms(self) -> Dict[str, Any]:
        return self.controller.read_sms()

    def delete_sms(self, index: int) -> Dict[str, Any]:
        return self.controller.delete_sms(index)

    def delete_all_sms(self) -> Dict[str, Any]:
        return self.controller.delete_all_sms()


_service = RiverLevelGSMService()


def get_gsm_service() -> RiverLevelGSMService:
    return _service
