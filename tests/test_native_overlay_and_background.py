from __future__ import annotations

import asyncio
import time
from unittest.mock import MagicMock

import pytest

from backend.capture.screenshot import ScreenshotCapturer
from backend.config import AirbridgeConfig
from backend.desktop.native_overlay import (
    NativeDesktopOverlay,
    OverlayInteractionTracker,
    OverlayRect,
)
from backend.models import InteractionMode
from backend.runtime import AirbridgeRuntime
from tests.conftest import (
    make_closed_fist_landmarks,
    make_noisy_png,
    make_open_palm_landmarks,
    make_pointing_landmarks,
)


def test_overlay_coordinate_mapping_dwell_and_cancel_on_exit():
    tracker = OverlayInteractionTracker(dwell_ms=400)
    rect = OverlayRect(x=1500, y=700, width=392, height=318, margin=20)
    tracker.start_popup("tr-1", rect)

    # 1. Hand outside popup -> no hover, no dwell
    hov, pct, act = tracker.update(True, 0.2, 0.2, 1920, 1080, now=10.0)
    assert hov is False and pct == 0.0 and act is False

    # 2. Hand enters popup (near top-left corner of card) -> starts dwell
    hov, pct, act = tracker.update(True, 0.85, 0.75, 1920, 1080, now=10.1)
    assert hov is True and pct == 0.0 and act is False

    # 3. Hand stays inside for 250ms (< 400ms) -> partial dwell
    hov, pct, act = tracker.update(True, 0.86, 0.76, 1920, 1080, now=10.35)
    assert hov is True and 0.5 < pct < 1.0 and act is False

    # 4. Hand moves outside BEFORE confirmation -> cancels dwell!
    hov, pct, act = tracker.update(True, 0.1, 0.1, 1920, 1080, now=10.4)
    assert hov is False and pct == 0.0 and act is False

    # 5. Hand re-enters and dwells full 400ms -> confirms once (debounced)
    tracker.update(True, 0.88, 0.80, 1920, 1080, now=11.0)
    hov, pct, act = tracker.update(True, 0.89, 0.81, 1920, 1080, now=11.45)
    assert hov is True and pct == 1.0 and act is True

    # Debounced on subsequent frames
    _, _, act2 = tracker.update(True, 0.89, 0.81, 1920, 1080, now=11.6)
    assert act2 is False


@pytest.mark.asyncio
async def test_minimized_background_capture_native_overlay_and_restore(tmp_path):
    cfg = AirbridgeConfig(
        device_name="BG-PC",
        enable_discovery=False,
        enable_webcam=False,
        enable_native_overlay=True,
        run_in_background=True,
        popup_duration_seconds=10.0,
        popup_dwell_ms=300,
        data_dir=tmp_path / "data",
        receive_dir=tmp_path / "recv",
    )
    rt = AirbridgeRuntime(config=cfg)
    rt.capturer = ScreenshotCapturer(custom_grabber=lambda: make_noisy_png(180, 120, seed_byte=3))
    # Avoid spinning real Tk window in headless assertion test while testing full overlay logic
    rt.native_overlay.enabled = False
    rt.window_manager.is_minimized_or_background = MagicMock(return_value=True)
    rt.window_manager.get_primary_screen_size = MagicMock(return_value=(1920, 1080))
    rt.window_manager.restore_main_window = MagicMock(return_value=True)

    await rt.start()
    try:
        # Open palm -> closed fist while window is minimized
        await rt.process_synthetic_landmarks(make_open_palm_landmarks(0.5, 0.5), timestamp=1.0)
        await rt.process_synthetic_landmarks(make_closed_fist_landmarks(0.5, 0.5), timestamp=1.2)

        pending = rt.sessions.list_local_pending()
        assert len(pending) == 1
        assert rt.native_overlay.is_visible is True

        # Hand moves outside popup (top-left) -> does not activate
        await rt.process_synthetic_landmarks(make_pointing_landmarks(0.1, 0.1), timestamp=1.5)
        assert rt.native_overlay.is_visible is True
        assert rt.gestures.mode != InteractionMode.SPATIAL_3D

        # Hand moves inside bottom-right native card and dwells >= 300ms -> restores window & enters 3D!
        await rt.process_synthetic_landmarks(make_pointing_landmarks(0.92, 0.96), timestamp=2.0)
        await rt.process_synthetic_landmarks(make_pointing_landmarks(0.92, 0.96), timestamp=2.1)
        await rt.process_synthetic_landmarks(make_pointing_landmarks(0.92, 0.96), timestamp=2.55)
        await asyncio.sleep(0.1)

        assert rt.window_manager.restore_main_window.called
        assert rt.native_overlay.is_visible is False
        assert rt.gestures.mode == InteractionMode.SPATIAL_3D
        assert rt.active_spatial_transfer_id == pending[0].transfer_id
    finally:
        await rt.stop()


@pytest.mark.asyncio
async def test_minimized_10s_expiry_hides_native_overlay_preserves_pending(tmp_path):
    cfg = AirbridgeConfig(
        device_name="BG-EXP-PC",
        enable_discovery=False,
        enable_webcam=False,
        enable_native_overlay=True,
        run_in_background=True,
        popup_duration_seconds=0.3,
        data_dir=tmp_path / "data",
        receive_dir=tmp_path / "recv",
    )
    rt = AirbridgeRuntime(config=cfg)
    rt.capturer = ScreenshotCapturer(custom_grabber=lambda: make_noisy_png(160, 120, seed_byte=9))
    rt.native_overlay.enabled = False
    rt.window_manager.is_minimized_or_background = MagicMock(return_value=True)
    rt.window_manager.get_primary_screen_size = MagicMock(return_value=(1920, 1080))

    await rt.start()
    try:
        await rt.process_synthetic_landmarks(make_open_palm_landmarks(0.5, 0.5), timestamp=1.0)
        await rt.process_synthetic_landmarks(make_closed_fist_landmarks(0.5, 0.5), timestamp=1.2)
        assert rt.native_overlay.is_visible is True
        assert len(rt.sessions.list_local_pending()) == 1

        # Wait for popup loop to detect expiry and dismiss native overlay
        await asyncio.sleep(0.5)
        assert rt.native_overlay.is_visible is False
        assert rt.sessions.get_popup_state().visible is False
        # Screenshot MUST remain pending for Workflow B
        assert len(rt.sessions.list_local_pending()) == 1
    finally:
        await rt.stop()


def test_real_win32_native_overlay_lifecycle():
    """Smoke-test real Tkinter + Win32 WS_EX_TOPMOST/WS_EX_NOACTIVATE overlay window."""
    overlay = NativeDesktopOverlay(dwell_ms=400, enabled=True)
    overlay.start()
    try:
        overlay.show_popup(
            transfer_id="tr-win32-smoke",
            capture_index=1,
            thumbnail_b64=None,
            duration_seconds=10.0,
            screen_w=1920,
            screen_h=1080,
        )
        time.sleep(0.15)
        assert overlay.is_visible is True
        overlay.update_countdown(9.5, 10.0)
        overlay.update_cursor(True, 0.88, 0.85, 1920, 1080)
        time.sleep(0.1)
        overlay.hide_popup()
        time.sleep(0.15)
        assert overlay.is_visible is False
    finally:
        overlay.stop()
