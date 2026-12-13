from __future__ import annotations

import os
import threading
import time
from typing import Optional

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None  # type: ignore[assignment]


class CameraManager:
    """
    Manages OpenCV webcam capture on Windows 11 with graceful error reporting,
    lighting diagnostics, mirror toggle, and synthetic test injection.
    """

    def __init__(
        self,
        camera_index: int = 0,
        width: int = 640,
        height: int = 480,
        mirror: bool = True,
        enabled: bool = True,
    ) -> None:
        self.camera_index = camera_index
        self.width = width
        self.height = height
        self.mirror = mirror
        self.enabled = enabled

        self._lock = threading.Lock()
        self._cap = None
        self.camera_available = False
        self.permission_denied = False
        self.camera_error: Optional[str] = None
        self.lighting_quality: str = "unknown"
        self.brightness: float = 0.0
        self._last_frame: Optional[np.ndarray] = None
        self._last_frame_ts: float = 0.0
        self._synthetic_frame: Optional[np.ndarray] = None

    def open(self) -> bool:
        if not self.enabled:
            self.camera_available = False
            self.camera_error = "Webcam disabled by configuration"
            return False
        if cv2 is None:
            self.camera_available = False
            self.camera_error = "OpenCV (cv2) is not installed"
            return False

        with self._lock:
            self.close()
            try:
                backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
                cap = cv2.VideoCapture(self.camera_index, backend)
                if not cap or not cap.isOpened():
                    if cap:
                        cap.release()
                    cap = cv2.VideoCapture(self.camera_index)
                if not cap or not cap.isOpened():
                    self.camera_available = False
                    self.camera_error = (
                        f"No webcam detected at index {self.camera_index} or camera is in use."
                    )
                    return False

                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
                cap.set(cv2.CAP_PROP_FPS, 30)

                ok, frame = cap.read()
                if not ok or frame is None:
                    cap.release()
                    self.camera_available = False
                    self.permission_denied = True
                    self.camera_error = (
                        "Webcam opened but returned no frames. Check Windows camera privacy permissions."
                    )
                    return False

                self._cap = cap
                self.camera_available = True
                self.permission_denied = False
                self.camera_error = None
                self._update_lighting(frame)
                self._last_frame = frame
                self._last_frame_ts = time.time()
                return True
            except Exception as exc:
                self.camera_available = False
                self.camera_error = f"Webcam initialization error: {exc}"
                return False

    def close(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None
        self.camera_available = False

    def set_synthetic_frame(self, frame_bgr: Optional[np.ndarray]) -> None:
        with self._lock:
            self._synthetic_frame = frame_bgr
            if frame_bgr is not None:
                self.camera_available = True
                self.camera_error = None

    def read_frame(self) -> Optional[np.ndarray]:
        with self._lock:
            if self._synthetic_frame is not None:
                frame = self._synthetic_frame.copy()
                if self.mirror and cv2 is not None:
                    frame = cv2.flip(frame, 1)
                self._update_lighting(frame)
                self._last_frame = frame
                self._last_frame_ts = time.time()
                return frame

            if self._cap is None or not self._cap.isOpened():
                return None

            ok, frame = self._cap.read()
            if not ok or frame is None:
                self.camera_available = False
                self.camera_error = "Webcam stream interrupted or disconnected."
                return None

            if self.mirror and cv2 is not None:
                frame = cv2.flip(frame, 1)

            self._update_lighting(frame)
            self._last_frame = frame
            self._last_frame_ts = time.time()
            return frame

    def _update_lighting(self, frame_bgr: np.ndarray) -> None:
        try:
            if cv2 is not None:
                gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
            else:
                gray = frame_bgr.mean(axis=2)
            mean_val = float(gray.mean())
            self.brightness = round(mean_val, 1)
            if mean_val < 42.0:
                self.lighting_quality = "low"
            elif mean_val > 228.0:
                self.lighting_quality = "overexposed"
            else:
                self.lighting_quality = "good"
        except Exception:
            self.lighting_quality = "unknown"

    def encode_preview_jpeg(self, frame_bgr: np.ndarray, quality: int = 70) -> Optional[bytes]:
        if cv2 is None:
            return None
        ok, buf = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not ok:
            return None
        return buf.tobytes()
