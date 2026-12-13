from __future__ import annotations

import io
import os
from typing import Optional

from PIL import Image

from backend.models import HandLandmarkPoint


def make_open_palm_landmarks(cx: float = 0.5, cy: float = 0.5) -> list[HandLandmarkPoint]:
    """Generate 21 realistic MediaPipe landmarks for an open palm centered near (cx, cy)."""
    pts = [HandLandmarkPoint(x=cx, y=cy, z=0.0) for _ in range(21)]
    # Wrist
    pts[0] = HandLandmarkPoint(x=cx, y=cy + 0.22)
    # Thumb
    pts[1] = HandLandmarkPoint(x=cx - 0.06, y=cy + 0.16)
    pts[2] = HandLandmarkPoint(x=cx - 0.11, y=cy + 0.10)
    pts[3] = HandLandmarkPoint(x=cx - 0.15, y=cy + 0.05)
    pts[4] = HandLandmarkPoint(x=cx - 0.19, y=cy + 0.00)
    # Index
    pts[5] = HandLandmarkPoint(x=cx - 0.05, y=cy + 0.04)
    pts[6] = HandLandmarkPoint(x=cx - 0.06, y=cy - 0.04)
    pts[7] = HandLandmarkPoint(x=cx - 0.07, y=cy - 0.11)
    pts[8] = HandLandmarkPoint(x=cx - 0.08, y=cy - 0.18)
    # Middle
    pts[9] = HandLandmarkPoint(x=cx, y=cy + 0.03)
    pts[10] = HandLandmarkPoint(x=cx, y=cy - 0.06)
    pts[11] = HandLandmarkPoint(x=cx, y=cy - 0.14)
    pts[12] = HandLandmarkPoint(x=cx, y=cy - 0.21)
    # Ring
    pts[13] = HandLandmarkPoint(x=cx + 0.05, y=cy + 0.04)
    pts[14] = HandLandmarkPoint(x=cx + 0.06, y=cy - 0.04)
    pts[15] = HandLandmarkPoint(x=cx + 0.07, y=cy - 0.11)
    pts[16] = HandLandmarkPoint(x=cx + 0.08, y=cy - 0.18)
    # Pinky
    pts[17] = HandLandmarkPoint(x=cx + 0.09, y=cy + 0.07)
    pts[18] = HandLandmarkPoint(x=cx + 0.11, y=cy + 0.01)
    pts[19] = HandLandmarkPoint(x=cx + 0.13, y=cy - 0.05)
    pts[20] = HandLandmarkPoint(x=cx + 0.15, y=cy - 0.10)
    return pts


def make_closed_fist_landmarks(cx: float = 0.5, cy: float = 0.5) -> list[HandLandmarkPoint]:
    """Generate 21 realistic MediaPipe landmarks for a closed fist."""
    pts = [HandLandmarkPoint(x=cx, y=cy, z=0.0) for _ in range(21)]
    pts[0] = HandLandmarkPoint(x=cx, y=cy + 0.22)
    # Thumb tucked across palm
    pts[1] = HandLandmarkPoint(x=cx - 0.05, y=cy + 0.16)
    pts[2] = HandLandmarkPoint(x=cx - 0.06, y=cy + 0.11)
    pts[3] = HandLandmarkPoint(x=cx - 0.02, y=cy + 0.08)
    pts[4] = HandLandmarkPoint(x=cx + 0.02, y=cy + 0.07)
    # Index curled
    pts[5] = HandLandmarkPoint(x=cx - 0.05, y=cy + 0.04)
    pts[6] = HandLandmarkPoint(x=cx - 0.05, y=cy + 0.01)
    pts[7] = HandLandmarkPoint(x=cx - 0.04, y=cy + 0.06)
    pts[8] = HandLandmarkPoint(x=cx - 0.04, y=cy + 0.09)
    # Middle curled
    pts[9] = HandLandmarkPoint(x=cx, y=cy + 0.03)
    pts[10] = HandLandmarkPoint(x=cx, y=cy + 0.00)
    pts[11] = HandLandmarkPoint(x=cx, y=cy + 0.06)
    pts[12] = HandLandmarkPoint(x=cx, y=cy + 0.09)
    # Ring curled
    pts[13] = HandLandmarkPoint(x=cx + 0.04, y=cy + 0.04)
    pts[14] = HandLandmarkPoint(x=cx + 0.04, y=cy + 0.01)
    pts[15] = HandLandmarkPoint(x=cx + 0.04, y=cy + 0.07)
    pts[16] = HandLandmarkPoint(x=cx + 0.04, y=cy + 0.10)
    # Pinky curled
    pts[17] = HandLandmarkPoint(x=cx + 0.08, y=cy + 0.06)
    pts[18] = HandLandmarkPoint(x=cx + 0.08, y=cy + 0.03)
    pts[19] = HandLandmarkPoint(x=cx + 0.08, y=cy + 0.08)
    pts[20] = HandLandmarkPoint(x=cx + 0.08, y=cy + 0.11)
    return pts


def make_pointing_landmarks(cx: float = 0.5, cy: float = 0.5) -> list[HandLandmarkPoint]:
    """Generate 21 landmarks with index extended (neutral movement / aiming)."""
    pts = make_closed_fist_landmarks(cx, cy)
    pts[6] = HandLandmarkPoint(x=cx - 0.04, y=cy - 0.04)
    pts[7] = HandLandmarkPoint(x=cx - 0.02, y=cy - 0.11)
    pts[8] = HandLandmarkPoint(x=cx, y=cy - 0.18)
    return pts


def make_noisy_png(width: int = 320, height: int = 240, seed_byte: Optional[int] = None) -> tuple[bytes, int, int]:
    """Generate a valid PNG with enough entropy to span multiple chunks."""
    if seed_byte is None:
        raw = os.urandom(width * height * 3)
    else:
        state = (seed_byte + 1) * 0x9E3779B1
        buf_bytes = bytearray(width * height * 3)
        for i in range(len(buf_bytes)):
            state = (state * 1664525 + 1013904223) & 0xFFFFFFFF
            buf_bytes[i] = (state >> 24) & 0xFF
        raw = bytes(buf_bytes)
    img = Image.frombytes("RGB", (width, height), raw)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), width, height
