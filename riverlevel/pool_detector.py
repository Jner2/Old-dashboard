"""
Pool water level detector using TFLite color marker classification.

Loads a per-camera TFLite model (pool_model_cam1.tflite or pool_model_cam2.tflite)
and classifies frames into: EMPTY, NORMAL, WARNING, CRITICAL, OVERFLOW.
"""

import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

Interpreter = None
try:
    from ai_edge_litert.interpreter import Interpreter as TFLiteInterpreter
    Interpreter = TFLiteInterpreter
except Exception:
    try:
        from tflite_runtime.interpreter import Interpreter as TFLiteInterpreter
        Interpreter = TFLiteInterpreter
    except Exception:
        try:
            from tensorflow.lite.python.interpreter import Interpreter as TFLiteInterpreter
            Interpreter = TFLiteInterpreter
        except Exception:
            Interpreter = None

BASE_DIR = Path(__file__).resolve().parents[1]

POOL_LABELS_PATH = os.environ.get(
    'POOL_LABELS', str(BASE_DIR / 'pool_labels.txt')
)

LEVEL_MAP = {
    'EMPTY': 0.0,
    'NORMAL': 1.0,
    'WARNING': 2.0,
    'CRITICAL': 3.0,
    'OVERFLOW': 4.0,
}

STATE_MAP = {
    'EMPTY': 'NORMAL',
    'NORMAL': 'NORMAL',
    'WARNING': 'WARNING',
    'CRITICAL': 'CRITICAL',
    'OVERFLOW': 'CRITICAL',
}


def load_labels(path: str) -> List[str]:
    if not os.path.exists(path):
        return list(LEVEL_MAP.keys())
    with open(path, 'r', encoding='utf-8') as f:
        lines = [ln.strip() for ln in f if ln.strip()]
    parsed = []
    for ln in lines:
        parts = ln.split(maxsplit=1)
        parsed.append(parts[-1] if len(parts) == 2 and parts[0].isdigit() else ln)
    return parsed


class PoolLevelDetector:
    """Classifies pool water level from color markers using a TFLite model."""

    def __init__(self, model_path: str, labels_path: str = POOL_LABELS_PATH,
                 roi_crop: bool = False):
        self.model_path = model_path
        self.labels = load_labels(labels_path)
        self.interpreter = None
        self.input_details = None
        self.output_details = None
        self.in_h = 224
        self.in_w = 224
        self.roi_crop = roi_crop
        self.last_inference_meta: Dict[str, Any] = {'backend': 'none'}

    def _ensure_interpreter(self) -> bool:
        if self.interpreter is not None:
            return True
        if Interpreter is None:
            return False
        if not os.path.exists(self.model_path):
            return False
        self.interpreter = Interpreter(model_path=self.model_path)
        self.interpreter.allocate_tensors()
        self.input_details = self.interpreter.get_input_details()
        self.output_details = self.interpreter.get_output_details()
        self.in_h = int(self.input_details[0]['shape'][1])
        self.in_w = int(self.input_details[0]['shape'][2])
        return True

    def _apply_roi_crop(self, img_bgr: np.ndarray) -> np.ndarray:
        """Crop to the marker + waterline area for better classification.

        Detects the pool via pink color, then crops the upper-center
        region where the water level indicator is most visible.
        """
        h, w = img_bgr.shape[:2]
        pool_cx = w // 2  # fallback

        hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, (140, 50, 80), (175, 255, 255))
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if contours:
            biggest = max(contours, key=cv2.contourArea)
            bx, by, bw, bh = cv2.boundingRect(biggest)
            pool_cx = bx + bw // 2

        crop_w = int(w * 0.50)
        crop_x1 = max(0, pool_cx - crop_w // 2)
        crop_x2 = min(w, crop_x1 + crop_w)
        crop_y1 = max(0, int(h * 0.05))
        crop_y2 = int(h * 0.55)

        return img_bgr[crop_y1:crop_y2, crop_x1:crop_x2]

    def preprocess_image(self, img_bgr: np.ndarray) -> np.ndarray:
        if self.roi_crop:
            img_bgr = self._apply_roi_crop(img_bgr)
        img = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        img = cv2.resize(img, (self.in_w, self.in_h), interpolation=cv2.INTER_AREA)

        dtype = np.float32
        if self.input_details is not None:
            dtype = self.input_details[0]['dtype']

        if dtype == np.uint8:
            img = img.astype(np.uint8)
        else:
            # Model already includes preprocess_input internally,
            # so feed raw [0, 255] float values — no extra scaling.
            img = img.astype(np.float32)

        return np.expand_dims(img, axis=0)

    def infer(self, img_bgr: np.ndarray) -> Dict[str, Any]:
        """Run inference and return structured result."""
        if not self._ensure_interpreter():
            self.last_inference_meta = {
                'backend': 'pool_tflite',
                'error': 'No interpreter or model not found',
            }
            return {
                'label': 'EMPTY',
                'confidence_pct': 0.0,
                'backend': 'pool_tflite',
                'state': 'NORMAL',
                'river_level_m': 0.0,
                'display_text': 'Model not loaded',
                'is_low_confidence': True,
                'raw_label': 'EMPTY',
            }

        inp = self.preprocess_image(img_bgr)
        self.interpreter.set_tensor(self.input_details[0]['index'], inp)
        self.interpreter.invoke()
        out = self.interpreter.get_tensor(self.output_details[0]['index'])
        out = np.squeeze(out).astype(np.float32)

        if out.ndim == 0:
            out = np.array([float(out)], dtype=np.float32)
        if (out.min() < 0.0) or (out.max() > 1.0):
            e = np.exp(out - out.max())
            out = e / max(1e-8, float(e.sum()))

        idx = int(np.argmax(out))
        label = self.labels[idx] if idx < len(self.labels) else f'class_{idx}'
        confidence_pct = float(out[idx] * 100.0)

        level_m = LEVEL_MAP.get(label, 0.0)
        state = STATE_MAP.get(label, 'NORMAL')

        self.last_inference_meta = {
            'backend': 'pool_tflite',
            'label': label,
            'confidence_pct': round(confidence_pct, 2),
            'top_index': idx,
            'all_scores': {
                self.labels[i]: round(float(out[i] * 100.0), 2)
                for i in range(min(len(self.labels), len(out)))
            },
        }

        return {
            'label': label,
            'confidence_pct': round(confidence_pct, 2),
            'backend': 'pool_tflite',
            'state': state,
            'display_state': label,
            'river_level_m': level_m,
            'display_text': label,
            'is_low_confidence': confidence_pct < 70.0,
            'raw_label': label,
        }

    def get_last_inference_meta(self) -> Dict[str, Any]:
        return dict(self.last_inference_meta)
