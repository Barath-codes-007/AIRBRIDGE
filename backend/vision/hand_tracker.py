from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import numpy as np

from backend.models import HandLandmarkPoint

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None  # type: ignore[assignment]

try:
    import mediapipe as mp
except ImportError:  # pragma: no cover
    mp = None  # type: ignore[assignment]

logger = logging.getLogger("airbridge.hand_tracker")


class HandTracker:
    """
    Wraps MediaPipe Hands landmark detection with graceful fallback across
    MediaPipe 0.10.x (`solutions.hands`) and Tasks API (`HandLandmarker`).
    """

    def __init__(
        self,
        max_num_hands: int = 1,
        min_detection_confidence: float = 0.65,
        min_tracking_confidence: float = 0.60,
        model_path: Optional[Path] = None,
        enabled: bool = True,
    ) -> None:
        self.max_num_hands = max_num_hands
        self.min_detection_confidence = min_detection_confidence
        self.min_tracking_confidence = min_tracking_confidence
        self.model_path = model_path
        self.enabled = enabled

        self._backend: str = "unavailable"
        self._hands = None
        self._landmarker = None
        self.error: Optional[str] = None
        if self.enabled:
            self._init_mediapipe()

    def _init_mediapipe(self) -> None:
        if mp is None:
            self.error = "MediaPipe is not installed"
            return

        # 1. Classic solutions.hands API
        if hasattr(mp, "solutions") and hasattr(mp.solutions, "hands"):
            try:
                self._hands = mp.solutions.hands.Hands(
                    static_image_mode=False,
                    max_num_hands=self.max_num_hands,
                    min_detection_confidence=self.min_detection_confidence,
                    min_tracking_confidence=self.min_tracking_confidence,
                )
                self._backend = "solutions"
                self.error = None
                return
            except Exception as exc:
                logger.warning("MediaPipe solutions.hands init failed: %s", exc)

        # 2. MediaPipe Tasks HandLandmarker API (requires .task bundle if available)
        candidate_paths = []
        if self.model_path:
            candidate_paths.append(self.model_path)
        default_model = (
            Path(__file__).resolve().parent.parent.parent
            / "data"
            / "models"
            / "hand_landmarker.task"
        )
        if default_model not in candidate_paths:
            candidate_paths.append(default_model)
        resolved_model = next((p for p in candidate_paths if p.exists()), None)

        if hasattr(mp, "tasks") and resolved_model is not None:
            try:
                from mediapipe.tasks import python as mp_python
                from mediapipe.tasks.python import vision as mp_vision

                base_options = mp_python.BaseOptions(model_asset_path=str(resolved_model))
                options = mp_vision.HandLandmarkerOptions(
                    base_options=base_options,
                    num_hands=self.max_num_hands,
                    min_hand_detection_confidence=self.min_detection_confidence,
                    min_hand_presence_confidence=self.min_tracking_confidence,
                    min_tracking_confidence=self.min_tracking_confidence,
                )
                self._landmarker = mp_vision.HandLandmarker.create_from_options(options)
                self._backend = "tasks"
                self.error = None
                return
            except Exception as exc:
                self.error = f"MediaPipe HandLandmarker init failed: {exc}"
                return

        self.error = "MediaPipe hand model unavailable"

    @property
    def backend_name(self) -> str:
        return self._backend

    def detect(self, frame_bgr: np.ndarray) -> list[HandLandmarkPoint]:
        if frame_bgr is None or cv2 is None:
            return []

        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        if self._backend == "solutions" and self._hands is not None:
            results = self._hands.process(rgb)
            if not results.multi_hand_landmarks:
                return []
            hand = results.multi_hand_landmarks[0]
            return [
                HandLandmarkPoint(x=float(lm.x), y=float(lm.y), z=float(lm.z))
                for lm in hand.landmark
            ]

        if self._backend == "tasks" and self._landmarker is not None and mp is not None:
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            res = self._landmarker.detect(mp_image)
            if not res.hand_landmarks:
                return []
            hand = res.hand_landmarks[0]
            return [
                HandLandmarkPoint(x=float(lm.x), y=float(lm.y), z=float(lm.z))
                for lm in hand
            ]

        return []

    def close(self) -> None:
        if self._hands is not None:
            try:
                self._hands.close()
            except Exception:
                pass
            self._hands = None
        if self._landmarker is not None:
            try:
                self._landmarker.close()
            except Exception:
                pass
            self._landmarker = None
