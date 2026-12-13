from __future__ import annotations

from backend.models import GestureEventType, GestureType, InteractionMode
from backend.vision.gestures import GestureConfig, GestureRecognizer
from tests.conftest import (
    make_closed_fist_landmarks,
    make_open_palm_landmarks,
    make_pointing_landmarks,
)


def test_open_palm_to_fist_capture_and_sustained_fist_lock():
    rec = GestureRecognizer(GestureConfig(gesture_cooldown_ms=500))

    # 1. Open palm activates tracking and arms capture
    r1 = rec.process_landmarks(make_open_palm_landmarks(), timestamp=10.0)
    assert r1.gesture == GestureType.OPEN_PALM
    assert r1.event == GestureEventType.TRACKING_ACTIVE

    # 2. Transition to closed fist captures once
    r2 = rec.process_landmarks(make_closed_fist_landmarks(), timestamp=10.3)
    assert r2.gesture == GestureType.CLOSED_FIST
    assert r2.event == GestureEventType.CAPTURE_TRIGGERED

    # 3. Sustained fist must NOT fire duplicate captures
    for dt in (0.4, 0.7, 1.2, 2.0):
        r_hold = rec.process_landmarks(make_closed_fist_landmarks(), timestamp=10.0 + dt)
        assert r_hold.gesture == GestureType.CLOSED_FIST
        assert r_hold.event != GestureEventType.CAPTURE_TRIGGERED

    # 4. Re-opening palm and closing fist again after cooldown triggers #2
    rec.process_landmarks(make_open_palm_landmarks(), timestamp=12.5)
    r3 = rec.process_landmarks(make_closed_fist_landmarks(), timestamp=12.8)
    assert r3.event == GestureEventType.CAPTURE_TRIGGERED


def test_cursor_smoothing_deadzone_and_trail():
    rec = GestureRecognizer(GestureConfig(cursor_smoothing=0.4, cursor_deadzone=0.01, trail_length=8))
    p1 = make_pointing_landmarks(0.2, 0.3)
    r1 = rec.process_landmarks(p1, timestamp=1.0)
    assert r1.gesture == GestureType.HAND_MOVE

    # Tiny jitter below deadzone should not move cursor
    p_jitter = make_pointing_landmarks(0.203, 0.303)
    r_jit = rec.process_landmarks(p_jitter, timestamp=1.03)
    assert abs(r_jit.cursor_x - r1.cursor_x) < 1e-6
    assert abs(r_jit.cursor_y - r1.cursor_y) < 1e-6

    # Deliberate movement moves smoothly toward target and builds trail
    p2 = make_pointing_landmarks(0.8, 0.7)
    r2 = rec.process_landmarks(p2, timestamp=1.06)
    assert r2.cursor_x > r1.cursor_x
    assert r2.cursor_y > r1.cursor_y
    assert len(r2.trail) == 3


def test_spatial_3d_open_palm_confirm_requires_selected_target():
    rec = GestureRecognizer(GestureConfig(spatial_confirm_hold_ms=400, gesture_cooldown_ms=500))
    rec.set_mode(InteractionMode.SPATIAL_3D)

    # Without selected target, open palm must NOT confirm transfer
    rec.process_landmarks(make_open_palm_landmarks(), timestamp=1.0, has_selected_target=False)
    r_no = rec.process_landmarks(make_open_palm_landmarks(), timestamp=1.6, has_selected_target=False)
    assert r_no.event != GestureEventType.CONFIRM_TARGET_TRANSFER

    # Reset and hold with target selected -> confirms transfer after hold
    rec.process_landmarks(make_pointing_landmarks(), timestamp=2.0, has_selected_target=True)
    r_start = rec.process_landmarks(make_open_palm_landmarks(), timestamp=2.1, has_selected_target=True)
    assert r_start.event != GestureEventType.CONFIRM_TARGET_TRANSFER
    r_confirm = rec.process_landmarks(make_open_palm_landmarks(), timestamp=2.6, has_selected_target=True)
    assert r_confirm.event == GestureEventType.CONFIRM_TARGET_TRANSFER


def test_receiver_open_palm_pulls_pending_and_never_captures():
    rec = GestureRecognizer(GestureConfig(receiver_palm_hold_ms=450, gesture_cooldown_ms=500))
    rec.set_mode(InteractionMode.RECEIVER_IDLE)

    rec.process_landmarks(make_open_palm_landmarks(), timestamp=1.0, has_remote_pending=True)
    r_pull = rec.process_landmarks(make_open_palm_landmarks(), timestamp=1.6, has_remote_pending=True)
    assert r_pull.event == GestureEventType.RECEIVER_PULL_PENDING

    # Even if user closes fist in RECEIVER_IDLE mode, receiver PC must NOT capture a screenshot
    r_fist = rec.process_landmarks(make_closed_fist_landmarks(), timestamp=1.9, has_remote_pending=True)
    assert r_fist.event != GestureEventType.CAPTURE_TRIGGERED


def test_hand_disappears_and_reacquires():
    rec = GestureRecognizer()
    r1 = rec.process_landmarks(make_open_palm_landmarks(), timestamp=1.0)
    assert r1.event == GestureEventType.TRACKING_ACTIVE
    r_lost = rec.process_landmarks(None, timestamp=1.2)
    assert r_lost.event == GestureEventType.TRACKING_LOST
    assert r_lost.gesture == GestureType.NONE
    r_back = rec.process_landmarks(make_open_palm_landmarks(), timestamp=1.5)
    assert r_back.event == GestureEventType.TRACKING_ACTIVE
