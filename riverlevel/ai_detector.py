import os
from pathlib import Path
from typing import List, Tuple, Dict, Any, Optional
from collections import Counter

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
MODEL_PATH = os.environ.get('TFLITE_MODEL', str(BASE_DIR / 'pool_model_cam1.tflite'))
LABELS_PATH = os.environ.get('TFLITE_LABELS', str(BASE_DIR / 'pool_labels.txt'))


def load_labels(path: str) -> List[str]:
    if not os.path.exists(path):
        return []
    with open(path, 'r', encoding='utf-8') as f:
        lines = [ln.strip() for ln in f if ln.strip()]
    parsed = []
    for ln in lines:
        parts = ln.split(maxsplit=1)
        parsed.append(parts[-1] if len(parts) == 2 and parts[0].isdigit() else ln)
    return parsed


class RiverLevelDetector:
    def __init__(self, model_path: str = MODEL_PATH, labels_path: str = LABELS_PATH):
        self.model_path = model_path
        self.labels = load_labels(labels_path)
        self.interpreter = None
        self.input_details = None
        self.output_details = None
        self.in_h = 224
        self.in_w = 224
        self.last_inference_meta: Dict[str, Any] = {'backend': 'none'}

    def _ensure_interpreter(self) -> bool:
        if self.interpreter is not None:
            return True
        if Interpreter is None:
            return False
        self.interpreter = Interpreter(model_path=self.model_path)
        self.interpreter.allocate_tensors()
        self.input_details = self.interpreter.get_input_details()
        self.output_details = self.interpreter.get_output_details()
        self.in_h = int(self.input_details[0]['shape'][1])
        self.in_w = int(self.input_details[0]['shape'][2])
        return True

    @staticmethod
    def _smooth_1d(values, kernel_size: int):
        kernel_size = max(3, int(kernel_size))
        if kernel_size % 2 == 0:
            kernel_size += 1
        kernel = np.ones(kernel_size, dtype=np.float32) / float(kernel_size)
        return np.convolve(np.asarray(values, dtype=np.float32), kernel, mode='same')

    @staticmethod
    def _format_level_label(level_m: float) -> str:
        rounded = round(float(level_m) * 4.0) / 4.0
        txt = f'{rounded:.2f}'.rstrip('0').rstrip('.')
        return f'M{txt}'

    @staticmethod
    def _longest_true_segment(mask) -> Optional[Tuple[int, int]]:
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

    def _detect_board_bbox(self, gray: np.ndarray) -> Optional[Dict[str, Any]]:
        h, w = gray.shape[:2]
        top_end = max(int(h * 0.52), int(h * 0.40))
        top = gray[:top_end]
        if top.size == 0:
            return None
        dark_thr = 80 if float(np.median(top)) > 100.0 else int(np.percentile(top, 30))
        dark_thr = max(50, min(110, dark_thr))
        dark_mask = (top < dark_thr).astype(np.uint8) * 255
        dark_mask = cv2.morphologyEx(dark_mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
        dark_mask = cv2.morphologyEx(dark_mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7)))

        count, _, stats, _ = cv2.connectedComponentsWithStats(dark_mask, 8)
        candidates = []
        for i in range(1, count):
            x, y, bw, bh, area = stats[i]
            if bw <= 0 or bh <= 0:
                continue
            fill = float(area) / float(max(1, bw * bh))
            ratio = float(bh) / float(max(1, bw))
            cx = x + (bw / 2.0)
            if area < max(250, int(w * h * 0.01)):
                continue
            if ratio < 0.9 or fill < 0.42:
                continue
            score = float(area) + (700.0 * ratio) + (90.0 * fill) - (1.1 * abs(cx - (w * 0.45)))
            candidates.append((score, x, y, bw, bh, fill, ratio))
        if not candidates:
            return None
        _, bx, by, bw, bh, fill, ratio = sorted(candidates, reverse=True)[0]
        if bh < max(80, int(h * 0.30)):
            return None
        return {'x': int(bx), 'y': int(by), 'w': int(bw), 'h': int(bh), 'fill': round(fill, 3), 'ratio': round(ratio, 3)}

    def _parse_calibration_marks(self, calibration_marks: Dict[str, Any]) -> Dict[float, float]:
        parsed: Dict[float, float] = {}
        if not isinstance(calibration_marks, dict):
            return parsed
        for k, v in calibration_marks.items():
            try:
                level = float(k)
                rel = float(v)
            except Exception:
                continue
            if not np.isfinite(level) or not np.isfinite(rel):
                continue
            if rel < -0.2 or rel > 1.4:
                continue
            parsed[level] = rel
        return parsed

    def _estimate_waterline_near_board(self, gray: np.ndarray, bx: int, by: int, bw: int, bh: int) -> Tuple[Optional[int], float, Dict[str, Any]]:
        h, w = gray.shape[:2]
        strips = []
        side_margin = max(3, int(bw * 0.04))
        side_w = max(8, int(bw * 0.22))
        left_x1 = max(0, bx - side_w)
        left_x2 = max(left_x1 + 1, bx - side_margin)
        right_x1 = min(w - 1, bx + bw + side_margin)
        right_x2 = min(w, right_x1 + side_w)
        if left_x2 - left_x1 >= 4:
            strips.append((left_x1, left_x2, 'left'))
        if right_x2 - right_x1 >= 4:
            strips.append((right_x1, right_x2, 'right'))
        if not strips:
            inner = max(2, int(w * 0.12))
            strips = [(0, inner, 'fallback_left'), (max(inner + 1, w - inner), w, 'fallback_right')]

        start = max(0, min(h - 2, int(max(by + (0.10 * bh), h * 0.12))))
        end = max(start + 5, min(h - 1, int(min(by + bh + (0.12 * bh), h * 0.97))))
        candidates = []
        debug = []
        for x1, x2, name in strips:
            usable = gray[:, x1:x2]
            row_mean = usable.mean(axis=1)
            sm_rows = self._smooth_1d(row_mean, max(7, int(h * 0.025)))
            der = np.diff(sm_rows)
            local_idx = int(np.argmin(der[start:end]))
            y = start + local_idx
            strength = float(-der[y]) if y < len(der) else 0.0
            candidates.append((y, strength, name))
            debug.append({'name': name, 'x1': int(x1), 'x2': int(x2), 'y': int(y), 'strength': round(strength, 3)})

        if not candidates:
            return None, 0.0, {'reason': 'no_candidate'}

        candidates = sorted(candidates, key=lambda item: item[1], reverse=True)
        water_y = int(candidates[0][0])
        water_strength = float(candidates[0][1])
        if len(candidates) >= 2 and abs(candidates[0][0] - candidates[1][0]) <= max(4, int(0.06 * bh)):
            w0 = max(1e-3, float(candidates[0][1]))
            w1 = max(1e-3, float(candidates[1][1]))
            water_y = int(round(((candidates[0][0] * w0) + (candidates[1][0] * w1)) / (w0 + w1)))
            water_strength = float((candidates[0][1] + candidates[1][1]) / 2.0)

        return water_y, water_strength, {'search_start': int(start), 'search_end': int(end), 'candidates': debug}

    def _infer_level_calibrated(self, img_bgr: np.ndarray, calibration_marks: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if img_bgr is None or img_bgr.size == 0:
            return None

        h, w = img_bgr.shape[:2]
        if h < 60 or w < 40:
            return None

        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        bbox = self._detect_board_bbox(gray)
        parsed = self._parse_calibration_marks(calibration_marks)
        if bbox is None or len(parsed) < 2:
            return None

        bx, by, bw, bh = bbox['x'], bbox['y'], bbox['w'], bbox['h']
        water_y, water_strength, water_debug = self._estimate_waterline_near_board(gray, bx, by, bw, bh)
        if water_y is None:
            return None

        water_rel = float(water_y - by) / float(max(1, bh))
        points = sorted((float(rel), float(level)) for level, rel in parsed.items())
        xp = np.asarray([p[0] for p in points], dtype=np.float32)
        fp = np.asarray([p[1] for p in points], dtype=np.float32)
        if len(xp) < 2 or np.any(np.diff(xp) <= 1e-6):
            return None

        if water_rel <= xp[0]:
            slope = (fp[1] - fp[0]) / max(1e-6, xp[1] - xp[0])
            level = float(fp[0] + ((water_rel - xp[0]) * slope))
        elif water_rel >= xp[-1]:
            slope = (fp[-1] - fp[-2]) / max(1e-6, xp[-1] - xp[-2])
            level = float(fp[-1] + ((water_rel - xp[-1]) * slope))
        else:
            level = float(np.interp(water_rel, xp, fp))

        level = max(min(float(max(fp) + 0.5), level), float(min(fp) - 0.5))
        rounded_level = round(level * 4.0) / 4.0
        out_of_range = 0.0
        if water_rel < xp[0]:
            out_of_range = float(xp[0] - water_rel)
        elif water_rel > xp[-1]:
            out_of_range = float(water_rel - xp[-1])

        conf = 88.0
        conf += min(6.0, max(0.0, water_strength / 8.0))
        conf -= min(22.0, out_of_range * 100.0)
        conf = max(60.0, min(98.0, conf))

        calib_lines = {str(int(level)) if float(level).is_integer() else str(level): int(round(by + (rel * bh))) for rel, level in points}
        return {
            'label': self._format_level_label(rounded_level),
            'confidence_pct': conf,
            'backend': 'cv_calibrated',
            'level_continuous_m': round(float(level), 3),
            'rounded_level_m': round(float(rounded_level), 2),
            'water_y': int(water_y),
            'water_rel': round(float(water_rel), 4),
            'board_bbox': {'x': int(bx), 'y': int(by), 'w': int(bw), 'h': int(bh)},
            'water_strength': round(float(water_strength), 3),
            'water_debug': water_debug,
            'calibration_marks': {str(k): round(float(v), 4) for k, v in sorted(parsed.items(), reverse=True)},
            'calibration_lines_y': calib_lines,
        }

    def _preprocess_variant(self, img_bgr: np.ndarray, mode: str) -> np.ndarray:
        if not self._ensure_interpreter():
            raise RuntimeError('No TFLite interpreter available')

        img = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
        img = cv2.resize(img, (self.in_w, self.in_h), interpolation=cv2.INTER_AREA)

        if mode.startswith('clahe_'):
            lab = cv2.cvtColor(img, cv2.COLOR_RGB2LAB)
            l, a, b = cv2.split(lab)
            l = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(l)
            img = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2RGB)
            mode = mode[len('clahe_'):]

        dtype = self.input_details[0]['dtype']
        if dtype == np.float32:
            img = img.astype(np.float32)
            if mode == 'float01':
                img = img / 255.0
            elif mode == 'floatm11':
                img = (img / 127.5) - 1.0
            elif mode == 'float255':
                pass
            else:
                img = img / 255.0
        else:
            img = img.astype(dtype)

        return np.expand_dims(img, axis=0)

    def preprocess_image(self, img_bgr: np.ndarray) -> np.ndarray:
        # Keep the original default behavior for debug preview/model input preview.
        return self._preprocess_variant(img_bgr, 'float01')

    def _run_model_variant(self, img_bgr: np.ndarray, mode: str) -> Dict[str, Any]:
        inp = self._preprocess_variant(img_bgr, mode)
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
        return {
            'label': label,
            'confidence_pct': confidence_pct,
            'mode': mode,
            'top_index': idx,
        }

    def _infer_top_class_tflite(self, img_bgr: np.ndarray) -> Optional[Dict[str, Any]]:
        if not self._ensure_interpreter():
            return None

        modes = ['float01', 'float255', 'floatm11', 'clahe_float01']
        candidates = []
        for mode in modes:
            try:
                candidates.append(self._run_model_variant(img_bgr, mode))
            except Exception:
                continue
        if not candidates:
            return None
        best = max(candidates, key=lambda item: float(item['confidence_pct']))
        return best

    def _infer_level_cv(self, img_bgr: np.ndarray) -> Optional[Dict[str, Any]]:
        if img_bgr is None or img_bgr.size == 0:
            return None

        h, w = img_bgr.shape[:2]
        if h < 60 or w < 40:
            return None

        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        bbox = self._detect_board_bbox(gray)
        if bbox is None:
            return None

        bx, by, bw, bh = bbox['x'], bbox['y'], bbox['w'], bbox['h']
        fill = bbox['fill']
        ratio = bbox['ratio']

        water_y, water_strength, water_debug = self._estimate_waterline_near_board(gray, bx, by, bw, bh)
        if water_y is None:
            return None

        board = img_bgr[by:by + bh, bx:bx + bw]
        if board.size == 0:
            return None

        g = cv2.cvtColor(board, cv2.COLOR_BGR2GRAY)
        g = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g)
        x1 = int(bw * 0.42)
        x2 = max(x1 + 5, int(bw * 0.96))
        right = g[:, x1:x2]
        if right.size == 0:
            return None

        bright = (right > 150).astype(np.uint8) * 255
        k = max(5, int(right.shape[1] * 0.10))
        hor = cv2.morphologyEx(bright, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1)))
        row_sum = hor.sum(axis=1).astype(np.float32) / 255.0
        sm_marks = self._smooth_1d(row_sum, 3)
        peak_thr = max(4.5, float(sm_marks.mean() + (0.8 * sm_marks.std())))

        raw_peaks = []
        for i in range(1, len(sm_marks) - 1):
            if sm_marks[i] >= sm_marks[i - 1] and sm_marks[i] > sm_marks[i + 1] and sm_marks[i] > peak_thr:
                raw_peaks.append(i)

        peaks = []
        min_sep = max(4, int(bh * 0.032))
        for p in raw_peaks:
            if not peaks or (p - peaks[-1]) > min_sep:
                peaks.append(p)
            elif row_sum[p] > row_sum[peaks[-1]]:
                peaks[-1] = p
        peaks = [p for p in peaks if p > max(2, int(bh * 0.04)) and p < int(bh * 0.98)]
        if len(peaks) < 6:
            return None

        lengths = []
        for p in peaks:
            best_len = 0
            for yy in range(max(0, p - 1), min(right.shape[0], p + 2)):
                seg = self._longest_true_segment(hor[yy] > 0)
                if seg is not None:
                    best_len = max(best_len, int(seg[1] - seg[0] + 1))
            lengths.append(best_len)

        diffs = [int(d) for d in np.diff(peaks) if int(d) >= 3]
        if not diffs:
            return None
        grouped = Counter(int(round(d / 2.0) * 2) for d in diffs)
        dominant = max(grouped.items(), key=lambda kv: kv[1])[0]
        step_candidates = [d for d in diffs if abs(d - dominant) <= 3]
        step_px = float(np.median(step_candidates or diffs))
        if step_px < 4.0:
            return None

        lengths_arr = np.asarray(lengths, dtype=np.float32)
        if len(lengths_arr) >= 4:
            major_thr = float((np.percentile(lengths_arr, 55) + np.percentile(lengths_arr, 85)) / 2.0)
        else:
            major_thr = float(lengths_arr.mean())
        major_peaks = [p for p, ln in zip(peaks, lengths) if ln >= major_thr]

        filtered_major = []
        major_min_sep = max(int(step_px * 2.8), int(bh * 0.09))
        for p in major_peaks:
            if not filtered_major or (p - filtered_major[-1]) >= major_min_sep:
                filtered_major.append(p)
            elif row_sum[p] > row_sum[filtered_major[-1]]:
                filtered_major[-1] = p
        major_peaks = filtered_major

        if len(major_peaks) >= 2:
            major_diffs = [float(d) / 4.0 for d in np.diff(major_peaks) if d >= max(10, int(step_px * 2.5))]
            if major_diffs:
                step_px = float(np.median(list(step_candidates or diffs) + major_diffs))

        top_major = int(major_peaks[0]) if major_peaks else int(peaks[0])
        water_rel = float(water_y - by)
        level = 19.0 - (((water_rel - top_major) / step_px) * 0.25)
        level = max(14.0, min(19.0, float(level)))
        rounded_level = round(level * 4.0) / 4.0

        spacing_std = float(np.std(step_candidates or diffs)) if len(diffs) >= 2 else 99.0
        conf = 74.0
        conf += min(12.0, float(len(peaks)) * 0.9)
        conf += min(6.0, float(len(major_peaks)) * 1.5)
        conf += max(0.0, 7.0 - min(7.0, spacing_std))
        conf += min(8.0, max(0.0, water_strength / 6.0))
        if not major_peaks:
            conf -= 12.0
        if len(major_peaks) < 3:
            conf -= 5.0
        if water_rel < (top_major - (1.8 * step_px)) or water_rel > (bh + (0.5 * step_px)):
            conf -= 10.0
        conf = max(55.0, min(98.0, conf))

        return {
            'label': self._format_level_label(rounded_level),
            'confidence_pct': conf,
            'backend': 'cv',
            'level_continuous_m': round(float(level), 3),
            'rounded_level_m': round(float(rounded_level), 2),
            'water_y': int(water_y),
            'board_bbox': {'x': int(bx), 'y': int(by), 'w': int(bw), 'h': int(bh)},
            'mark_count': int(len(peaks)),
            'major_mark_count': int(len(major_peaks)),
            'mark_step_px': round(float(step_px), 3),
            'top_mark_y': int(peaks[0]),
            'top_major_y': int(top_major),
            'water_strength': round(float(water_strength), 3),
            'spacing_std': round(float(spacing_std), 3),
            'peaks': [int(v) for v in peaks],
            'major_peaks': [int(v) for v in major_peaks],
            'peak_lengths': [int(v) for v in lengths],
            'major_threshold': round(float(major_thr), 3),
            'water_debug': water_debug,
        }

    def render_debug_overlay(self, img_bgr: np.ndarray) -> np.ndarray:
        if img_bgr is None:
            return img_bgr
        out = img_bgr.copy()
        meta = dict(self.last_inference_meta or {})
        if meta.get('backend') not in {'cv', 'cv_calibrated'}:
            return out
        h, w = out.shape[:2]
        bbox = meta.get('board_bbox') or {}
        bx = int(bbox.get('x', 0)); by = int(bbox.get('y', 0)); bw = int(bbox.get('w', 0)); bh = int(bbox.get('h', 0))
        if bw > 0 and bh > 0:
            cv2.rectangle(out, (bx, by), (bx + bw, by + bh), (0, 255, 255), 2)
        water_y = int(meta.get('water_y', -1) or -1)
        if 0 <= water_y < h:
            cv2.line(out, (0, water_y), (w - 1, water_y), (255, 200, 0), 2)
        for p in meta.get('peaks', []) or []:
            yy = by + int(p)
            if 0 <= yy < h:
                cv2.line(out, (bx, yy), (min(w - 1, bx + bw), yy), (0, 140, 255), 1)
        for p in meta.get('major_peaks', []) or []:
            yy = by + int(p)
            if 0 <= yy < h:
                cv2.line(out, (bx, yy), (min(w - 1, bx + bw), yy), (0, 255, 0), 2)
        top_major = meta.get('top_major_y', None)
        if top_major is not None:
            yy = by + int(top_major)
            if 0 <= yy < h:
                cv2.line(out, (bx, yy), (min(w - 1, bx + bw), yy), (255, 0, 255), 2)
        for level_txt, yy in (meta.get('calibration_lines_y') or {}).items():
            yy = int(yy)
            if 0 <= yy < h:
                cv2.line(out, (bx, yy), (min(w - 1, bx + bw), yy), (255, 255, 0), 1)
                cv2.putText(out, str(level_txt), (max(2, bx - 26), max(12, yy - 2)), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (255, 255, 0), 1, cv2.LINE_AA)
        txt = f"{meta.get('rounded_level_m', '--')} m  conf {meta.get('confidence_pct', 0):.0f}%"
        cv2.putText(out, txt, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (30, 255, 30), 2, cv2.LINE_AA)
        legend = 'cyan=water  green=major  orange=all peaks  magenta=19m anchor'
        if meta.get('backend') == 'cv_calibrated':
            legend = 'cyan=water  yellow=calibration marks  magenta=board top'
        cv2.putText(out, legend, (8, h - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (220, 220, 220), 1, cv2.LINE_AA)
        return out

    def infer_top_class(self, img_bgr: np.ndarray, calibration_marks: Optional[Dict[str, Any]] = None) -> Tuple[str, float]:
        if calibration_marks:
            cal_result = self._infer_level_calibrated(img_bgr, calibration_marks)
            if cal_result is not None:
                self.last_inference_meta = dict(cal_result)
                return cal_result['label'], float(cal_result['confidence_pct'])

        # First try deterministic gauge reading. This is now preferred because the
        # current TFLite model may collapse to a single class on deployment images.
        cv_result = self._infer_level_cv(img_bgr)
        if cv_result is not None:
            self.last_inference_meta = dict(cv_result)
            return cv_result['label'], float(cv_result['confidence_pct'])

        # Fallback to TFLite with multiple preprocessing variants.
        tflite_result = self._infer_top_class_tflite(img_bgr)
        if tflite_result is not None:
            self.last_inference_meta = {
                'backend': 'tflite',
                'mode': tflite_result.get('mode'),
                'top_index': tflite_result.get('top_index'),
                'label': tflite_result.get('label'),
                'confidence_pct': round(float(tflite_result.get('confidence_pct', 0.0)), 2),
            }
            return tflite_result['label'], float(tflite_result['confidence_pct'])

        self.last_inference_meta = {'backend': 'none', 'error': 'No detector backend succeeded'}
        return 'M14', 0.0

    def get_last_inference_meta(self) -> Dict[str, Any]:
        return dict(self.last_inference_meta)

    @staticmethod
    def format_river_level(label: str) -> float:
        txt = str(label).strip()
        if txt.upper().startswith('M'):
            txt = txt[1:]
        try:
            return float(txt)
        except ValueError:
            return 0.0

    def build_result(self, label: str, confidence_pct: float, min_confidence_pct: float) -> Dict[str, Any]:
        level_m = self.format_river_level(label)
        low_conf = confidence_pct < float(min_confidence_pct)
        return {
            'raw_label': label,
            'river_level_m': level_m,
            'confidence_pct': round(confidence_pct, 2),
            'display_text': f'{level_m:.2f} m',
            'is_low_confidence': low_conf,
        }
