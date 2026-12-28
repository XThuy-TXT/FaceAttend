"""Đọc webcam bằng OpenCV trong luồng nền (Windows dùng DirectShow để mở nhanh)."""
from __future__ import annotations

import sys
import threading
import time

import cv2


class Camera:
    def __init__(self, index: int = 0):
        self.index = index
        self._cap = None
        self._frame = None
        self._lock = threading.Lock()
        self._run = False
        self._thread = None

    def start(self) -> bool:
        if self._thread is not None:
            self._thread.join(3.0)  # lần tắt trước có thể đang nhả webcam
        api = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        self._cap = cv2.VideoCapture(self.index, api)
        if not self._cap.isOpened():
            return False
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        self._run = True
        self._thread = threading.Thread(target=self._loop, args=(self._cap,), daemon=True)
        self._thread.start()
        return True

    def _loop(self, cap):
        # Chỉ luồng này được đọc và nhả webcam: nhả từ luồng giao diện khi read() đang chạy
        # có thể làm treo ứng dụng trên Windows (DirectShow).
        try:
            while self._run:
                ok, f = cap.read()
                if not ok:
                    time.sleep(0.05)
                    continue
                with self._lock:
                    if self._run:
                        self._frame = f
        finally:
            cap.release()

    @property
    def running(self) -> bool:
        return self._run

    def frame(self):
        with self._lock:
            return None if self._frame is None else self._frame.copy()

    def jpeg(self, quality: int = 85) -> bytes | None:
        f = self.frame()
        if f is None:
            return None
        return cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()

    def stop(self):
        """Tắt camera, không chờ; luồng nền tự nhả webcam sau khung hình đang đọc."""
        with self._lock:
            self._run = False
            self._frame = None
