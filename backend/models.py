from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class DeviceCategory(str, Enum):
    DESKTOP_PC = "desktop_pc"
    LAPTOP = "laptop"
    SMARTPHONE = "smartphone"
    TABLET = "tablet"


class GestureType(str, Enum):
    NONE = "none"
    OPEN_PALM = "open_palm"
    CLOSED_FIST = "closed_fist"
    HAND_MOVE = "hand_move"


class InteractionMode(str, Enum):
    SENDER_CAPTURE = "sender_capture"
    POPUP_ACTIVE = "popup_active"
    SPATIAL_3D = "spatial_3d"
    RECEIVER_IDLE = "receiver_idle"


class GestureEventType(str, Enum):
    TRACKING_ACTIVE = "tracking_active"
    TRACKING_LOST = "tracking_lost"
    CAPTURE_TRIGGERED = "capture_triggered"
    CURSOR_MOVED = "cursor_moved"
    CONFIRM_TARGET_TRANSFER = "confirm_target_transfer"
    RECEIVER_PULL_PENDING = "receiver_pull_pending"


class TransferStatus(str, Enum):
    PENDING = "pending"
    TRANSFERRING = "transferring"
    DELIVERED = "delivered"
    FAILED = "failed"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class DeviceInfo(BaseModel):
    device_id: str
    device_name: str
    device_category: DeviceCategory
    host: str
    port: int
    online: bool = True
    is_self: bool = False
    can_receive_workflow_b: bool = True
    last_seen: float
    latency_ms: Optional[float] = None
    capabilities: list[str] = Field(default_factory=lambda: ["ws_transfer", "webrtc_signaling"])


class PendingScreenshotMeta(BaseModel):
    transfer_id: str
    capture_index: int
    session_id: str
    source_device_id: str
    source_device_name: str
    source_host: str
    source_port: int
    filename: str
    mime_type: str = "image/png"
    size_bytes: int
    width: int
    height: int
    sha256: str
    thumbnail_b64: str
    created_at: float
    expires_at: float
    status: TransferStatus = TransferStatus.PENDING
    delivered_to: list[str] = Field(default_factory=list)
    acked_by: list[str] = Field(default_factory=list)
    in_flight_to: dict[str, float] = Field(default_factory=dict)
    last_error: Optional[str] = None


class PopupState(BaseModel):
    visible: bool = False
    transfer_id: Optional[str] = None
    capture_index: Optional[int] = None
    thumbnail_b64: Optional[str] = None
    started_at: Optional[float] = None
    expires_at: Optional[float] = None
    remaining_seconds: float = 0.0
    duration_seconds: float = 10.0
    activated_by_cursor: bool = False


class TransferProgressEvent(BaseModel):
    transfer_id: str
    capture_index: int = 0
    filename: str
    source_device_id: str
    source_device_name: str
    target_device_id: str
    target_device_name: str
    workflow: Literal["workflow_a", "workflow_b"]
    status: TransferStatus
    bytes_transferred: int
    total_bytes: int
    progress_pct: float
    sha256: str
    verified: bool = False
    error: Optional[str] = None
    saved_path: Optional[str] = None
    preview_b64: Optional[str] = None
    timestamp: float


class HandLandmarkPoint(BaseModel):
    x: float
    y: float
    z: float = 0.0


class VisionFrameState(BaseModel):
    camera_available: bool = False
    camera_error: Optional[str] = None
    permission_denied: bool = False
    lighting_quality: Literal["good", "low", "overexposed", "unknown"] = "unknown"
    brightness: float = 0.0
    fps: float = 0.0
    hand_detected: bool = False
    gesture: GestureType = GestureType.NONE
    palm_score: float = 0.0
    fist_score: float = 0.0
    cursor_x: float = 0.5
    cursor_y: float = 0.5
    trail: list[tuple[float, float]] = Field(default_factory=list)
    landmarks: list[HandLandmarkPoint] = Field(default_factory=list)
    mode: InteractionMode = InteractionMode.SENDER_CAPTURE
    event: Optional[GestureEventType] = None
    event_detail: Optional[dict[str, Any]] = None
    hold_progress: float = 0.0
    timestamp: float = 0.0


class LogEntry(BaseModel):
    timestamp: float
    level: Literal["info", "warning", "error"]
    source: str
    message: str
