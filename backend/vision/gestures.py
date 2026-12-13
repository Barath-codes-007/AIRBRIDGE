from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Optional

from backend.models import (
    GestureEventType,
    GestureType,
    HandLandmarkPoint,
    InteractionMode,
)


def _dist(a: HandLandmarkPoint, b: HandLandmarkPoint) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


@dataclass
class GestureConfig:
    palm_threshold: float = 0.72
    fist_threshold: float = 0.55
    cursor_smoothing: float = 0.52
    cursor_deadzone: float = 0.003
    gesture_cooldown_ms: int = 1100
    receiver_palm_hold_ms: int = 550
    spatial_confirm_hold_ms: int = 420
    open_to_fist_window_ms: int = 2500
    trail_length: int = 14


@dataclass
class GestureEvaluation:
    gesture: GestureType
    palm_score: float
    fist_score: float
    cursor_x: float
    cursor_y: float
    trail: list[tuple[float, float]]
    event: Optional[GestureEventType] = None
    event_detail: Optional[dict] = None
    hold_progress: float = 0.0


class CursorSmoother:
    """Adaptive exponential + deadzone smoother for index-fingertip cursor."""

    def __init__(self, alpha: float = 0.35, deadzone: float = 0.004, trail_len: int = 16) -> None:
        self.alpha = max(0.05, min(0.95, alpha))
        self.deadzone = deadzone
        self.trail_len = trail_len
        self.x = 0.5
        self.y = 0.5
        self._initialized = False
        self.trail: list[tuple[float, float]] = []

    def update_params(self, alpha: float, deadzone: float) -> None:
        self.alpha = max(0.05, min(0.95, alpha))
        self.deadzone = max(0.0, deadzone)

    def reset(self) -> None:
        self._initialized = False
        self.trail.clear()

    def update(self, raw_x: float, raw_y: float) -> tuple[float, float, list[tuple[float, float]]]:
        cx = max(0.0, min(1.0, raw_x))
        cy = max(0.0, min(1.0, raw_y))
        if not self._initialized:
            self.x, self.y = cx, cy
            self._initialized = True
        else:
            dx = cx - self.x
            dy = cy - self.y
            dist = math.hypot(dx, dy)
            if dist >= self.deadzone:
                # Responsive on deliberate moves while keeping micro-jitter damped
                adaptive_alpha = min(0.92, self.alpha + min(0.38, dist * 2.2))
                self.x += adaptive_alpha * dx
                self.y += adaptive_alpha * dy

        self.trail.append((round(self.x, 4), round(self.y, 4)))
        if len(self.trail) > self.trail_len:
            self.trail = self.trail[-self.trail_len :]
        return self.x, self.y, list(self.trail)


class GestureRecognizer:
    """
    Unified, deterministic, context-aware gesture recognition engine shared
    across all AIRBRIDGE desktop installations.
    """

    def __init__(self, config: Optional[GestureConfig] = None) -> None:
        self.config = config or GestureConfig()
        self.smoother = CursorSmoother(
            alpha=self.config.cursor_smoothing,
            deadzone=self.config.cursor_deadzone,
            trail_len=self.config.trail_length,
        )
        self.mode: InteractionMode = InteractionMode.SENDER_CAPTURE

        # State machine tracking
        self._last_open_palm_at: Optional[float] = None
        self._capture_armed: bool = False
        self._last_capture_at: float = 0.0
        self._sustained_fist_locked: bool = False

        self._palm_hold_start: Optional[float] = None
        self._palm_action_fired: bool = False
        self._last_palm_action_at: float = 0.0
        self._tracking_was_active: bool = False

    def update_config(
        self,
        palm_threshold: Optional[float] = None,
        fist_threshold: Optional[float] = None,
        cursor_smoothing: Optional[float] = None,
        cursor_deadzone: Optional[float] = None,
        gesture_cooldown_ms: Optional[int] = None,
        receiver_palm_hold_ms: Optional[int] = None,
    ) -> None:
        if palm_threshold is not None:
            self.config.palm_threshold = palm_threshold
        if fist_threshold is not None:
            self.config.fist_threshold = fist_threshold
        if cursor_smoothing is not None:
            self.config.cursor_smoothing = cursor_smoothing
        if cursor_deadzone is not None:
            self.config.cursor_deadzone = cursor_deadzone
        if gesture_cooldown_ms is not None:
            self.config.gesture_cooldown_ms = gesture_cooldown_ms
        if receiver_palm_hold_ms is not None:
            self.config.receiver_palm_hold_ms = receiver_palm_hold_ms
        self.smoother.update_params(self.config.cursor_smoothing, self.config.cursor_deadzone)

    def set_mode(self, mode: InteractionMode) -> None:
        if self.mode != mode:
            self.mode = mode
            self._palm_hold_start = None
            self._palm_action_fired = False

    @staticmethod
    def compute_finger_scores(landmarks: list[HandLandmarkPoint]) -> tuple[float, float]:
        """
        Compute scale-invariant (palm_score, fist_score) in [0.0, 1.0] from 21 landmarks.
        """
        if len(landmarks) < 21:
            return 0.0, 0.0

        wrist = landmarks[0]
        middle_mcp = landmarks[9]
        palm_size = max(_dist(wrist, middle_mcp), 1e-4)

        finger_triplets = [
            (5, 6, 8),    # Index
            (9, 10, 12),  # Middle
            (13, 14, 16), # Ring
            (17, 18, 20), # Pinky
        ]

        extended_points = 0.0
        curled_points = 0.0

        for mcp_idx, pip_idx, tip_idx in finger_triplets:
            mcp = landmarks[mcp_idx]
            pip = landmarks[pip_idx]
            tip = landmarks[tip_idx]

            wrist_to_tip = _dist(wrist, tip)
            wrist_to_pip = max(_dist(wrist, pip), 1e-4)
            mcp_to_tip = _dist(mcp, tip) / palm_size
            ratio = wrist_to_tip / wrist_to_pip

            if ratio >= 1.15 and mcp_to_tip >= 0.52:
                extended_points += 1.0
            elif ratio >= 1.06 and mcp_to_tip >= 0.42:
                extended_points += 0.5

            if ratio <= 1.04 or mcp_to_tip <= 0.46:
                curled_points += 1.0
            elif ratio <= 1.10 and mcp_to_tip <= 0.55:
                curled_points += 0.5

        # Thumb evaluation
        thumb_tip = landmarks[4]
        pinky_mcp = landmarks[17]
        index_mcp = landmarks[5]
        thumb_spread = _dist(thumb_tip, pinky_mcp) / palm_size
        thumb_index = _dist(thumb_tip, index_mcp) / palm_size

        if thumb_spread >= 0.72 and thumb_index >= 0.36:
            extended_points += 1.0
        elif thumb_spread >= 0.58:
            extended_points += 0.5

        if thumb_spread <= 0.62 or thumb_index <= 0.32:
            curled_points += 1.0
        elif thumb_spread <= 0.70:
            curled_points += 0.5

        palm_score = min(1.0, extended_points / 5.0)
        fist_score = min(1.0, curled_points / 5.0)
        return round(palm_score, 3), round(fist_score, 3)

    def classify_gesture(
        self,
        palm_score: float,
        fist_score: float,
        landmarks: Optional[list[HandLandmarkPoint]] = None,
    ) -> GestureType:
        if palm_score >= self.config.palm_threshold and fist_score < 0.40:
            return GestureType.OPEN_PALM
        if fist_score >= self.config.fist_threshold and palm_score < 0.40:
            # Do not classify an extended index-finger pointing pose as a closed fist
            if landmarks and len(landmarks) >= 21:
                wrist = landmarks[0]
                palm_size = max(_dist(wrist, landmarks[9]), 1e-4)
                idx_ratio = _dist(wrist, landmarks[8]) / max(_dist(wrist, landmarks[6]), 1e-4)
                idx_reach = _dist(landmarks[5], landmarks[8]) / palm_size
                if idx_ratio >= 1.15 and idx_reach >= 0.52:
                    return GestureType.HAND_MOVE
            return GestureType.CLOSED_FIST
        return GestureType.HAND_MOVE

    def process_landmarks(
        self,
        landmarks: Optional[list[HandLandmarkPoint]],
        timestamp: Optional[float] = None,
        has_selected_target: bool = False,
        has_remote_pending: bool = False,
    ) -> GestureEvaluation:
        now = timestamp if timestamp is not None else time.time()

        if not landmarks or len(landmarks) < 21:
            self._palm_hold_start = None
            self._palm_action_fired = False
            self._sustained_fist_locked = False
            event = None
            if self._tracking_was_active:
                self._tracking_was_active = False
                event = GestureEventType.TRACKING_LOST
            return GestureEvaluation(
                gesture=GestureType.NONE,
                palm_score=0.0,
                fist_score=0.0,
                cursor_x=self.smoother.x,
                cursor_y=self.smoother.y,
                trail=list(self.smoother.trail),
                event=event,
                hold_progress=0.0,
            )

        palm_score, fist_score = self.compute_finger_scores(landmarks)
        gesture = self.classify_gesture(palm_score, fist_score, landmarks)

        # Index fingertip = landmark 8; fall back to middle mcp if fist tightly curled
        index_tip = landmarks[8]
        cx, cy, trail = self.smoother.update(index_tip.x, index_tip.y)

        event: Optional[GestureEventType] = None
        event_detail: Optional[dict] = None
        hold_progress = 0.0

        if not self._tracking_was_active:
            self._tracking_was_active = True
            event = GestureEventType.TRACKING_ACTIVE

        if gesture == GestureType.OPEN_PALM:
            self._last_open_palm_at = now
            self._capture_armed = True
            self._sustained_fist_locked = False

            if self._palm_hold_start is None:
                self._palm_hold_start = now
                self._palm_action_fired = False

            held_ms = (now - self._palm_hold_start) * 1000.0
            cooldown_ok = (now - self._last_palm_action_at) * 1000.0 >= self.config.gesture_cooldown_ms

            if self.mode == InteractionMode.SPATIAL_3D and has_selected_target:
                hold_progress = min(1.0, held_ms / max(1, self.config.spatial_confirm_hold_ms))
                if (
                    not self._palm_action_fired
                    and cooldown_ok
                    and held_ms >= self.config.spatial_confirm_hold_ms
                ):
                    self._palm_action_fired = True
                    self._last_palm_action_at = now
                    event = GestureEventType.CONFIRM_TARGET_TRANSFER
            elif (
                self.mode == InteractionMode.RECEIVER_IDLE
                or (
                    self.mode == InteractionMode.SENDER_CAPTURE
                    and has_remote_pending
                )
            ):
                hold_progress = min(1.0, held_ms / max(1, self.config.receiver_palm_hold_ms))
                if (
                    not self._palm_action_fired
                    and cooldown_ok
                    and held_ms >= self.config.receiver_palm_hold_ms
                ):
                    self._palm_action_fired = True
                    self._last_palm_action_at = now
                    event = GestureEventType.RECEIVER_PULL_PENDING
            elif self.mode == InteractionMode.SENDER_CAPTURE and not has_remote_pending:
                # Allow deliberate sustained palm hold in receiver check too if held > 1.3s
                hold_window = self.config.receiver_palm_hold_ms + 750
                hold_progress = min(1.0, held_ms / max(1, hold_window))
                if (
                    not self._palm_action_fired
                    and cooldown_ok
                    and held_ms >= hold_window
                ):
                    self._palm_action_fired = True
                    self._last_palm_action_at = now
                    event = GestureEventType.RECEIVER_PULL_PENDING

        elif gesture == GestureType.CLOSED_FIST:
            self._palm_hold_start = None
            self._palm_action_fired = False

            # Capture ONLY in SENDER_CAPTURE or POPUP_ACTIVE mode, and NEVER on sustained fist
            can_capture_mode = self.mode in {
                InteractionMode.SENDER_CAPTURE,
                InteractionMode.POPUP_ACTIVE,
            }
            within_window = (
                self._last_open_palm_at is not None
                and (now - self._last_open_palm_at) * 1000.0 <= self.config.open_to_fist_window_ms
            )
            cooldown_ok = (now - self._last_capture_at) * 1000.0 >= self.config.gesture_cooldown_ms

            if (
                can_capture_mode
                and self._capture_armed
                and not self._sustained_fist_locked
                and within_window
                and cooldown_ok
            ):
                self._capture_armed = False
                self._sustained_fist_locked = True
                self._last_capture_at = now
                event = GestureEventType.CAPTURE_TRIGGERED
            else:
                # Ensure sustained fist remains locked until released
                self._sustained_fist_locked = True

        else:
            # HAND_MOVE (neutral/pointing)
            self._palm_hold_start = None
            self._palm_action_fired = False
            self._sustained_fist_locked = False
            if event is None:
                event = GestureEventType.CURSOR_MOVED

        return GestureEvaluation(
            gesture=gesture,
            palm_score=palm_score,
            fist_score=fist_score,
            cursor_x=cx,
            cursor_y=cy,
            trail=trail,
            event=event,
            event_detail=event_detail,
            hold_progress=round(hold_progress, 3),
        )
