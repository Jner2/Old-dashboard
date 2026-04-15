import threading
import time
from typing import Optional
import os
import cv2

os.environ.setdefault('OPENCV_FFMPEG_CAPTURE_OPTIONS', 'rtsp_transport;tcp|stimeout;5000000|max_delay;500000')


class RtspCamera:
    def __init__(
        self,
        rtsp_url: str,
        reconnect_delay_s: int = 3,
        jpeg_quality: int = 72,
        jpeg_fps: float = 6.0,
        jpeg_max_width: int = 960,
    ):
        self.rtsp_url = rtsp_url
        self.reconnect_delay_s = reconnect_delay_s
        self.jpeg_quality = max(40, min(95, int(jpeg_quality)))
        self.jpeg_fps = max(1.0, float(jpeg_fps))
        self.jpeg_max_width = max(320, int(jpeg_max_width))
        self._lock = threading.Lock()
        self._frame_bgr: Optional[any] = None
        self._jpeg: Optional[bytes] = None
        self._connected: bool = False
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_jpeg_ts: float = 0.0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def update_url(self, rtsp_url: str) -> None:
        with self._lock:
            self.rtsp_url = rtsp_url

    def is_connected(self) -> bool:
        with self._lock:
            return self._connected

    def get_frame_bgr(self):
        with self._lock:
            return None if self._frame_bgr is None else self._frame_bgr.copy()

    def get_jpeg(self) -> Optional[bytes]:
        with self._lock:
            return self._jpeg

    def _encode_display_jpeg(self, frame):
        now = time.monotonic()
        if self._jpeg is not None and (now - self._last_jpeg_ts) < (1.0 / self.jpeg_fps):
            return self._jpeg

        out = frame
        h, w = frame.shape[:2]
        if w > self.jpeg_max_width:
            scale = self.jpeg_max_width / float(w)
            new_h = max(1, int(round(h * scale)))
            out = cv2.resize(frame, (self.jpeg_max_width, new_h), interpolation=cv2.INTER_AREA)

        ok, jpg = cv2.imencode('.jpg', out, [int(cv2.IMWRITE_JPEG_QUALITY), self.jpeg_quality])
        if not ok:
            return self._jpeg

        self._last_jpeg_ts = now
        return jpg.tobytes()

    def _run(self) -> None:
        cap = None
        while not self._stop.is_set():
            with self._lock:
                url = self.rtsp_url
            if not url:
                with self._lock:
                    self._connected = False
                    self._frame_bgr = None
                    self._jpeg = None
                time.sleep(self.reconnect_delay_s)
                continue
            try:
                cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
                try:
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                except Exception:
                    pass
                if not cap.isOpened():
                    with self._lock:
                        self._connected = False
                        self._frame_bgr = None
                        self._jpeg = None
                    time.sleep(self.reconnect_delay_s)
                    continue
                with self._lock:
                    self._connected = True
                while not self._stop.is_set():
                    ok, frame = cap.read()
                    if not ok or frame is None:
                        break

                    with self._lock:
                        self._frame_bgr = frame
                        self._jpeg = self._encode_display_jpeg(frame)
                        self._connected = True

                    # Lower UI load on the Pi by not chasing every camera frame.
                    time.sleep(0.04)
            except Exception:
                with self._lock:
                    self._connected = False
                    self._frame_bgr = None
                    self._jpeg = None
                time.sleep(self.reconnect_delay_s)
            finally:
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass
                with self._lock:
                    self._connected = False
                time.sleep(self.reconnect_delay_s)
