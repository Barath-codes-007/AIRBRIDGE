from __future__ import annotations

import hashlib
import time
import pytest

from backend.capture.screenshot import ScreenshotCaptureError, ScreenshotCapturer
from backend.transfers.session_manager import TransferSessionManager
from tests.conftest import make_noisy_png


def test_real_mss_screenshot_capture():
    capturer = ScreenshotCapturer()
    shot = capturer.capture()
    assert shot.width > 0
    assert shot.height > 0
    assert shot.image_bytes.startswith(b"\x89PNG")
    assert shot.sha256 == hashlib.sha256(shot.image_bytes).hexdigest()
    assert shot.thumbnail_b64.startswith("data:image/jpeg;base64,")


def test_screenshot_capture_error_handling():
    def broken():
        raise RuntimeError("Display surface locked")

    capturer = ScreenshotCapturer(custom_grabber=broken)
    with pytest.raises(ScreenshotCaptureError):
        capturer.capture()


def test_popup_timeout_preserves_pending_queue_and_multiple_captures(tmp_path):
    mgr = TransferSessionManager(
        data_dir=tmp_path,
        session_id="sess-test",
        source_device_id="dev-a",
        source_device_name="PC-A",
        source_host="127.0.0.1",
        source_port=8765,
        session_ttl_seconds=1800.0,
    )
    assert mgr.popup_duration_seconds == 10.0

    # Capture 4 screenshots sequentially
    metas = []
    for i in range(1, 5):
        png, w, h = make_noisy_png(160, 120, seed_byte=i)
        sha = hashlib.sha256(png).hexdigest()
        meta = mgr.add_captured_screenshot(
            image_bytes=png,
            thumbnail_b64="data:image/jpeg;base64,abc",
            width=w,
            height=h,
            sha256=sha,
            now=1000.0 + i,
        )
        metas.append(meta)

    # Latest capture (#4 at t=1004): popup is still visible at t=1013.5 (9.5s elapsed)
    popup_live = mgr.get_popup_state(now=1013.5)
    assert popup_live.visible is True
    assert popup_live.duration_seconds == 10.0
    assert popup_live.remaining_seconds == 0.5

    # After 10 seconds pass (t=1014.0), popup expires automatically
    popup_expired = mgr.get_popup_state(now=1014.0)
    assert popup_expired.visible is False
    assert popup_expired.remaining_seconds == 0.0

    # CRITICAL: All 4 screenshots MUST remain in pending queue in capture order!
    pending = mgr.list_local_pending(now=1014.0)
    assert [m.transfer_id for m in pending] == [m.transfer_id for m in metas]
    assert [m.capture_index for m in pending] == [1, 2, 3, 4]


def test_session_ttl_expiration_and_ack_duplicate_prevention(tmp_path):
    mgr = TransferSessionManager(
        data_dir=tmp_path,
        session_id="sess-test",
        source_device_id="dev-a",
        source_device_name="PC-A",
        source_host="127.0.0.1",
        source_port=8765,
        popup_duration_seconds=5.0,
        session_ttl_seconds=60.0,
    )
    base = time.time()
    png1, w, h = make_noisy_png(120, 90, seed_byte=11)
    sha1 = hashlib.sha256(png1).hexdigest()
    m1 = mgr.add_captured_screenshot(png1, "thumb", w, h, sha1, now=base)

    # Wrong SHA rejected
    ok_bad, _ = mgr.acknowledge_transfer(m1.transfer_id, "dev-b", "badsha")
    assert ok_bad is False
    assert len(mgr.list_local_pending(now=base + 5.0)) == 1

    # Valid ACK removes from pending and prevents duplicate transfer
    assert mgr.begin_transfer(m1.transfer_id, "dev-b") is not None
    ok_good, _ = mgr.acknowledge_transfer(m1.transfer_id, "dev-b", sha1, remove_from_pending=True)
    assert ok_good is True
    assert len(mgr.list_local_pending(now=base + 5.0)) == 0
    assert mgr.begin_transfer(m1.transfer_id, "dev-b") is None

    # Expired TTL purges unacknowledged screenshots
    m2 = mgr.add_captured_screenshot(png1, "thumb", w, h, sha1, now=base)
    assert len(mgr.list_local_pending(now=base + 20.0)) == 1
    assert len(mgr.list_local_pending(now=base + 61.0)) == 0
    assert mgr.get_local_payload(m2.transfer_id) is None
