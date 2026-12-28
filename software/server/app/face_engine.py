"""Phân hệ AI nhận diện khuôn mặt.

Dựa trên mã nguồn mở OpenCV Zoo (github.com/opencv/opencv_zoo):
  - YuNet  (models/face_detection_yunet, giấy phép MIT)   : phát hiện khuôn mặt
  - SFace  (models/face_recognition_sface, Apache-2.0)    : trích vector đặc trưng 128 chiều
Phần phát triển thêm: FaceMatcher (tìm người gần nhất trong CSDL), chọn mặt lớn nhất,
kiểm tra chất lượng ảnh (độ sáng, kích thước mặt), giải mã ảnh JPEG từ ESP32-CAM.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

YUNET_FILE = "face_detection_yunet_2023mar.onnx"
SFACE_FILE = "face_recognition_sface_2021dec.onnx"


@dataclass
class Detection:
    box: tuple[int, int, int, int]  # x, y, w, h
    score: float
    raw: np.ndarray                 # hàng 15 giá trị của YuNet (box + 5 landmark + score)


@dataclass
class MatchResult:
    employee_id: int | None
    score: float
    accepted: bool
    duplicate_ids: tuple[int, ...] = ()  # các nhân viên đang trùng gương mặt nên không biết chấm cho ai


def decode_image(data: bytes) -> np.ndarray | None:
    arr = np.frombuffer(data, dtype=np.uint8)
    if arr.size == 0:
        return None
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


def image_quality(img: np.ndarray, det: Detection | None = None) -> dict:
    """Đánh giá nhanh chất lượng: độ sáng trung bình và kích thước mặt."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    brightness = float(gray.mean())
    face_px = min(det.box[2], det.box[3]) if det else 0
    ok = 40 <= brightness <= 230 and (det is None or face_px >= 60)
    return {"brightness": round(brightness, 1), "face_px": int(face_px), "ok": bool(ok),
            "low_light": brightness < 40}


def face_photo(img: np.ndarray, det: Detection, max_side: int = 320) -> bytes:
    """Ảnh JPEG cắt quanh khuôn mặt, lưu lại để quản trị viên xem ảnh đã đăng ký."""
    ih, iw = img.shape[:2]
    x, y, w, h = det.box
    px, py = int(w * 0.35), int(h * 0.35)
    crop = img[max(0, y - py):min(ih, y + h + py), max(0, x - px):min(iw, x + w + px)]
    if crop.size == 0:
        crop = img
    scale = max_side / max(crop.shape[:2])
    if scale < 1:
        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()


class FaceMatcher:
    """So khớp vector đặc trưng bằng cosine similarity (thuần numpy, dễ unit test)."""

    def __init__(self, threshold: float = 0.40):
        self.threshold = threshold
        self._ids = np.zeros((0,), dtype=np.int64)
        self._mat = np.zeros((0, 128), dtype=np.float32)
        self._conflicts: dict[tuple[int, int], float] = {}

    @staticmethod
    def normalize(v: np.ndarray) -> np.ndarray:
        v = np.asarray(v, dtype=np.float32).reshape(-1)
        n = float(np.linalg.norm(v))
        return v / n if n > 0 else v

    def load(self, items: list[tuple[int, np.ndarray]]) -> None:
        self._conflicts = {}
        if not items:
            self._ids = np.zeros((0,), dtype=np.int64)
            self._mat = np.zeros((0, 128), dtype=np.float32)
            return
        self._ids = np.array([i for i, _ in items], dtype=np.int64)
        self._mat = np.stack([self.normalize(v) for _, v in items])
        sims = self._mat @ self._mat.T
        for i, j in np.argwhere((sims >= self.threshold) & (self._ids[:, None] < self._ids[None, :])):
            pair = (int(self._ids[i]), int(self._ids[j]))
            self._conflicts[pair] = max(self._conflicts.get(pair, 0.0), round(float(sims[i, j]), 4))

    @property
    def size(self) -> int:
        return int(self._ids.shape[0])

    @property
    def conflicts(self) -> dict[tuple[int, int], float]:
        """Các cặp nhân viên có ảnh mặt giống nhau từ ngưỡng nhận diện trở lên -> điểm giống cao nhất."""
        return dict(self._conflicts)

    def nearest(self, vec: np.ndarray) -> tuple[int | None, float]:
        """Người giống nhất và điểm giống, không xét ngưỡng."""
        if self.size == 0:
            return None, 0.0
        sims = self._mat @ self.normalize(vec)
        idx = int(np.argmax(sims))
        return int(self._ids[idx]), float(sims[idx])

    def match(self, vec: np.ndarray) -> MatchResult:
        if self.size == 0:
            return MatchResult(None, 0.0, False)
        sims = self._mat @ self.normalize(vec)
        # Mẫu có điểm cao nhất thuộc về người có điểm cao nhất (max theo từng người)
        idx = int(np.argmax(sims))
        best_id, best = int(self._ids[idx]), float(sims[idx])
        accepted = best >= self.threshold
        if accepted and self._conflicts:
            hits = {int(i) for i in self._ids[sims >= self.threshold]}
            dup = {o for o in hits if (min(o, best_id), max(o, best_id)) in self._conflicts}
            if dup:  # một gương mặt thuộc nhiều nhân viên: từ chối thay vì chọn bừa một người
                return MatchResult(None, round(best, 4), False, tuple(sorted(dup | {best_id})))
        return MatchResult(best_id, round(best, 4), accepted)


class FaceEngine:
    def __init__(self, model_dir: str, score_threshold: float = 0.8):
        md = Path(model_dir)
        det_p, rec_p = md / YUNET_FILE, md / SFACE_FILE
        if not det_p.exists() or not rec_p.exists():
            raise FileNotFoundError(f"Thiếu model trong {md}. Chạy: python scripts/download_models.py")
        self._det = cv2.FaceDetectorYN.create(str(det_p), "", (320, 320), score_threshold, 0.3, 5000)
        self._rec = cv2.FaceRecognizerSF.create(str(rec_p), "")

    def detect(self, img: np.ndarray) -> list[Detection]:
        h, w = img.shape[:2]
        self._det.setInputSize((w, h))
        _, faces = self._det.detect(img)
        if faces is None:
            return []
        out = [Detection(tuple(int(x) for x in f[:4]), float(f[-1]), f) for f in faces]
        return sorted(out, key=lambda d: d.box[2] * d.box[3], reverse=True)

    def embed(self, img: np.ndarray, det: Detection) -> np.ndarray:
        aligned = self._rec.alignCrop(img, det.raw)
        return self._rec.feature(aligned).reshape(-1).astype(np.float32)

    def largest_face_embedding(self, img: np.ndarray):
        dets = self.detect(img)
        if not dets:
            return None, None
        return dets[0], self.embed(img, dets[0])
