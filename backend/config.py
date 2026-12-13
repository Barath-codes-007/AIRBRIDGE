from __future__ import annotations

import json
import os
import socket
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

load_dotenv()

DeviceCategory = Literal["desktop_pc", "laptop", "smartphone", "tablet"]


def _env_bool(key: str, default: bool) -> bool:
    raw = os.getenv(key)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(key: str, default: float) -> float:
    raw = os.getenv(key)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


def _env_int(key: str, default: int) -> int:
    raw = os.getenv(key)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


class AirbridgeConfig(BaseModel):
    """Runtime configuration for an AIRBRIDGE node (env + persisted overrides)."""

    device_name: str = Field(
        default_factory=lambda: os.getenv("AIRBRIDGE_DEVICE_NAME") or socket.gethostname()
    )
    device_category: Literal["auto", "desktop_pc", "laptop", "smartphone", "tablet"] = Field(
        default_factory=lambda: os.getenv("AIRBRIDGE_DEVICE_CATEGORY", "auto")  # type: ignore[arg-type]
    )
    host: str = Field(default_factory=lambda: os.getenv("AIRBRIDGE_HOST", "0.0.0.0"))
    port: int = Field(default_factory=lambda: _env_int("AIRBRIDGE_PORT", 8765))
    discovery_port: int = Field(
        default_factory=lambda: _env_int("AIRBRIDGE_DISCOVERY_PORT", 47655)
    )
    enable_discovery: bool = Field(
        default_factory=lambda: _env_bool("AIRBRIDGE_ENABLE_DISCOVERY", True)
    )

    # Popup visibility vs pending-transfer lifetime (strictly decoupled!)
    popup_duration_seconds: float = Field(
        default_factory=lambda: _env_float("AIRBRIDGE_POPUP_DURATION_SECONDS", 10.0)
    )
    popup_dwell_ms: int = Field(
        default_factory=lambda: _env_int("AIRBRIDGE_POPUP_DWELL_MS", 450)
    )
    run_in_background: bool = Field(
        default_factory=lambda: _env_bool("AIRBRIDGE_RUN_IN_BACKGROUND", True)
    )
    enable_native_overlay: bool = Field(
        default_factory=lambda: _env_bool("AIRBRIDGE_ENABLE_NATIVE_OVERLAY", True)
    )
    session_ttl_seconds: float = Field(
        default_factory=lambda: _env_float("AIRBRIDGE_SESSION_TTL_SECONDS", 1800.0)
    )
    max_pending_screenshots: int = Field(
        default_factory=lambda: _env_int("AIRBRIDGE_MAX_PENDING_SCREENSHOTS", 50)
    )

    # Vision & gesture calibration
    camera_index: int = Field(default_factory=lambda: _env_int("AIRBRIDGE_CAMERA_INDEX", 0))
    camera_width: int = Field(default_factory=lambda: _env_int("AIRBRIDGE_CAMERA_WIDTH", 640))
    camera_height: int = Field(default_factory=lambda: _env_int("AIRBRIDGE_CAMERA_HEIGHT", 480))
    mirror_camera: bool = Field(
        default_factory=lambda: _env_bool("AIRBRIDGE_MIRROR_CAMERA", True)
    )
    cursor_smoothing: float = Field(
        default_factory=lambda: _env_float("AIRBRIDGE_CURSOR_SMOOTHING", 0.52)
    )
    cursor_deadzone: float = Field(
        default_factory=lambda: _env_float("AIRBRIDGE_CURSOR_DEADZONE", 0.003)
    )
    hover_dwell_ms: int = Field(default_factory=lambda: _env_int("AIRBRIDGE_HOVER_DWELL_MS", 650))
    fist_threshold: float = Field(
        default_factory=lambda: _env_float("AIRBRIDGE_FIST_THRESHOLD", 0.55)
    )
    palm_threshold: float = Field(
        default_factory=lambda: _env_float("AIRBRIDGE_PALM_THRESHOLD", 0.72)
    )
    receiver_palm_hold_ms: int = Field(
        default_factory=lambda: _env_int("AIRBRIDGE_RECEIVER_PALM_HOLD_MS", 550)
    )
    gesture_cooldown_ms: int = Field(
        default_factory=lambda: _env_int("AIRBRIDGE_GESTURE_COOLDOWN_MS", 1100)
    )
    enable_webcam: bool = Field(
        default_factory=lambda: _env_bool("AIRBRIDGE_ENABLE_WEBCAM", True)
    )

    # Storage paths
    data_dir: Path = Field(
        default_factory=lambda: Path(os.getenv("AIRBRIDGE_DATA_DIR", "./data")).resolve()
    )
    receive_dir: Path = Field(
        default_factory=lambda: Path(
            os.getenv("AIRBRIDGE_RECEIVE_DIR", "./received_screenshots")
        ).resolve()
    )
    chunk_size_bytes: int = Field(
        default_factory=lambda: _env_int("AIRBRIDGE_CHUNK_SIZE_BYTES", 65536)
    )

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.receive_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "pending").mkdir(parents=True, exist_ok=True)

    @property
    def settings_file(self) -> Path:
        return self.data_dir / "settings.json"

    def save_overrides(self) -> None:
        self.ensure_dirs()
        payload = {
            "device_name": self.device_name,
            "popup_duration_seconds": self.popup_duration_seconds,
            "popup_dwell_ms": self.popup_dwell_ms,
            "run_in_background": self.run_in_background,
            "enable_native_overlay": self.enable_native_overlay,
            "session_ttl_seconds": self.session_ttl_seconds,
            "mirror_camera": self.mirror_camera,
            "cursor_smoothing": self.cursor_smoothing,
            "cursor_deadzone": self.cursor_deadzone,
            "hover_dwell_ms": self.hover_dwell_ms,
            "fist_threshold": self.fist_threshold,
            "palm_threshold": self.palm_threshold,
            "receiver_palm_hold_ms": self.receiver_palm_hold_ms,
            "gesture_cooldown_ms": self.gesture_cooldown_ms,
            "camera_index": self.camera_index,
        }
        self.settings_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def load_overrides(self) -> None:
        if not self.settings_file.exists():
            return
        try:
            data = json.loads(self.settings_file.read_text(encoding="utf-8"))
            for key, val in data.items():
                if hasattr(self, key):
                    setattr(self, key, val)
        except Exception:
            pass
