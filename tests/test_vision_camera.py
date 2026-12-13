from __future__ import annotations

from pathlib import Path

import numpy as np

from backend.vision.camera import CameraManager
from backend.vision.hand_tracker import HandTracker


def test_camera_manager_unavailable_and_lighting_diagnostics():
    cam_disabled = CameraManager(enabled=False)
    assert cam_disabled.open() is False
    assert cam_disabled.camera_available is False
    assert cam_disabled.camera_error is not None

    cam_missing = CameraManager(camera_index=99, enabled=True)
    assert cam_missing.open() is False
    assert cam_missing.camera_available is False
    assert cam_missing.camera_error is not None

    # Synthetic frames verify low/good/overexposed lighting classification & JPEG encoding
    dark = np.full((120, 160, 3), 15, dtype=np.uint8)
    cam_missing.set_synthetic_frame(dark)
    f_dark = cam_missing.read_frame()
    assert f_dark is not None
    assert cam_missing.lighting_quality == "low"

    mid = np.full((120, 160, 3), 120, dtype=np.uint8)
    cam_missing.set_synthetic_frame(mid)
    f_mid = cam_missing.read_frame()
    assert f_mid is not None
    assert cam_missing.lighting_quality == "good"
    jpg = cam_missing.encode_preview_jpeg(f_mid)
    assert jpg is not None and len(jpg) > 100

    bright = np.full((120, 160, 3), 245, dtype=np.uint8)
    cam_missing.set_synthetic_frame(bright)
    assert cam_missing.read_frame() is not None
    assert cam_missing.lighting_quality == "overexposed"


def test_mediapipe_hand_tracker_initializes_and_runs():
    model_path = Path(__file__).resolve().parent.parent / "data" / "models" / "hand_landmarker.task"
    tracker = HandTracker(model_path=model_path, enabled=True)
    try:
        assert tracker.backend_name in {"solutions", "tasks"}
        assert tracker.error is None
        blank = np.zeros((240, 320, 3), dtype=np.uint8)
        assert tracker.detect(blank) == []
    finally:
        tracker.close()
