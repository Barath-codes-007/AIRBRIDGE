from __future__ import annotations

import asyncio
import base64
import time
from collections import deque
from pathlib import Path
from typing import Optional

from backend.capture.screenshot import ScreenshotCaptureError, ScreenshotCapturer
from backend.config import AirbridgeConfig
from backend.desktop.native_overlay import NativeDesktopOverlay
from backend.desktop.window_manager import DesktopWindowManager
from backend.models import (
    GestureEventType,
    HandLandmarkPoint,
    InteractionMode,
    LogEntry,
    VisionFrameState,
)
from backend.network.discovery import LocalDiscoveryService
from backend.network.transfer_engine import EncryptedTransferEngine
from backend.network.ws_hub import EcosystemCoordinator
from backend.pairing.security import PairingSecurityManager
from backend.transfers.session_manager import TransferSessionManager
from backend.vision.camera import CameraManager
from backend.vision.gestures import GestureConfig, GestureRecognizer
from backend.vision.hand_tracker import HandTracker


class AirbridgeRuntime:
    """Orchestrates all backend subsystems for an AIRBRIDGE desktop node."""

    def __init__(self, config: Optional[AirbridgeConfig] = None) -> None:
        self.config = config or AirbridgeConfig()
        self.config.ensure_dirs()
        self.config.load_overrides()

        self._logs: deque[LogEntry] = deque(maxlen=250)

        self.security = PairingSecurityManager(
            data_dir=self.config.data_dir,
            device_name=self.config.device_name,
            category_override=self.config.device_category,
        )
        self.discovery = LocalDiscoveryService(
            device_id=self.security.device_id,
            device_name=self.security.device_name,
            device_category=self.security.device_category,
            http_port=self.config.port,
            discovery_port=self.config.discovery_port,
            enabled=self.config.enable_discovery,
        )
        self.sessions = TransferSessionManager(
            data_dir=self.config.data_dir,
            session_id=self.security.session_id,
            source_device_id=self.security.device_id,
            source_device_name=self.security.device_name,
            source_host=self.discovery.lan_ip,
            source_port=self.config.port,
            popup_duration_seconds=self.config.popup_duration_seconds,
            session_ttl_seconds=self.config.session_ttl_seconds,
            max_pending=self.config.max_pending_screenshots,
        )
        self.capturer = ScreenshotCapturer()
        self.transfer_engine = EncryptedTransferEngine(
            security=self.security,
            sessions=self.sessions,
            receive_dir=self.config.receive_dir,
            chunk_size=self.config.chunk_size_bytes,
        )
        self.ecosystem = EcosystemCoordinator(
            security=self.security,
            sessions=self.sessions,
            discovery=self.discovery,
            transfer_engine=self.transfer_engine,
            http_port=self.config.port,
            log_cb=self.add_log,
        )

        self.camera = CameraManager(
            camera_index=self.config.camera_index,
            width=self.config.camera_width,
            height=self.config.camera_height,
            mirror=self.config.mirror_camera,
            enabled=self.config.enable_webcam,
        )
        model_path = self.config.data_dir / "models" / "hand_landmarker.task"
        self.hand_tracker = HandTracker(
            model_path=model_path, enabled=self.config.enable_webcam
        )
        self.gestures = GestureRecognizer(
            GestureConfig(
                palm_threshold=self.config.palm_threshold,
                fist_threshold=self.config.fist_threshold,
                cursor_smoothing=self.config.cursor_smoothing,
                cursor_deadzone=self.config.cursor_deadzone,
                gesture_cooldown_ms=self.config.gesture_cooldown_ms,
                receiver_palm_hold_ms=self.config.receiver_palm_hold_ms,
            )
        )

        self.vision_state = VisionFrameState(
            camera_available=False,
            camera_error=self.hand_tracker.error,
            mode=self.gestures.mode,
        )
        self.selected_target_device_id: Optional[str] = None
        self.active_spatial_transfer_id: Optional[str] = None
        self._last_camera_preview_b64: Optional[str] = None
        self._running = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._vision_task: Optional[asyncio.Task] = None
        self._popup_task: Optional[asyncio.Task] = None
        self._last_capture_error: Optional[str] = None
        self._activated_transfer_ids: set[str] = set()

        self.window_manager = DesktopWindowManager(port=self.config.port)
        self.native_overlay = NativeDesktopOverlay(
            dwell_ms=self.config.popup_dwell_ms,
            enabled=self.config.enable_native_overlay,
            on_activate=self._on_native_overlay_activate,
            on_dismiss=self._on_native_overlay_dismiss,
        )

    def add_log(self, level: str, source: str, message: str) -> None:
        entry = LogEntry(
            timestamp=time.time(),
            level=level,  # type: ignore[arg-type]
            source=source,
            message=message,
        )
        self._logs.appendleft(entry)

    def get_logs(self) -> list[LogEntry]:
        return list(self._logs)

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._loop = asyncio.get_running_loop()
        self.native_overlay.start()
        await self.discovery.start()
        self.sessions.update_identity(
            session_id=self.security.session_id,
            source_host=self.discovery.lan_ip,
            source_port=self.config.port,
            source_device_name=self.security.device_name,
        )
        if self.config.enable_webcam:
            opened = self.camera.open()
            if opened:
                self.add_log("info", "camera", "Webcam initialized successfully.")
            else:
                self.add_log(
                    "warning", "camera", self.camera.camera_error or "Webcam unavailable"
                )
        self._vision_task = asyncio.create_task(self._vision_loop())
        self._popup_task = asyncio.create_task(self._popup_loop())
        self.add_log(
            "info",
            "runtime",
            f"AIRBRIDGE started as {self.security.device_name} ({self.security.device_category.value})",
        )

    async def stop(self) -> None:
        self._running = False
        for task in (self._vision_task, self._popup_task):
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        await self.ecosystem.disconnect_remote_hub()
        await self.discovery.stop()
        self.native_overlay.stop()
        self.camera.close()
        self.hand_tracker.close()

    def set_interaction_mode(
        self,
        mode: InteractionMode,
        selected_target_device_id: Optional[str] = None,
        active_transfer_id: Optional[str] = None,
    ) -> None:
        self.gestures.set_mode(mode)
        self.vision_state.mode = mode
        if selected_target_device_id is not None:
            self.selected_target_device_id = selected_target_device_id
        elif mode != InteractionMode.SPATIAL_3D:
            self.selected_target_device_id = None
        if active_transfer_id is not None:
            self.active_spatial_transfer_id = active_transfer_id

    async def capture_screenshot_now(self) -> tuple[bool, dict]:
        try:
            shot = await asyncio.to_thread(self.capturer.capture)
        except ScreenshotCaptureError as exc:
            self._last_capture_error = str(exc)
            self.add_log("error", "capture", str(exc))
            await self.ecosystem.broadcast_local_event(
                "capture_error", {"error": str(exc), "timestamp": time.time()}
            )
            return False, {"error": str(exc)}

        meta = self.sessions.add_captured_screenshot(
            image_bytes=shot.image_bytes,
            thumbnail_b64=shot.thumbnail_b64,
            width=shot.width,
            height=shot.height,
            sha256=shot.sha256,
            mime_type=shot.mime_type,
            now=shot.captured_at,
        )
        self.active_spatial_transfer_id = meta.transfer_id
        self.set_interaction_mode(InteractionMode.POPUP_ACTIVE, active_transfer_id=meta.transfer_id)
        self.add_log("info", "capture", f"Captured {meta.filename} ({meta.size_bytes} bytes)")

        popup = self.sessions.get_popup_state()
        use_native = self.config.enable_native_overlay and (
            self.window_manager.is_minimized_or_background()
            or len(self.ecosystem.local_clients) == 0
        )
        if use_native and popup.visible:
            sw, sh = self.window_manager.get_primary_screen_size()
            self.native_overlay.show_popup(
                transfer_id=meta.transfer_id,
                capture_index=meta.capture_index,
                thumbnail_b64=meta.thumbnail_b64,
                duration_seconds=popup.duration_seconds,
                screen_w=sw,
                screen_h=sh,
            )

        await self.ecosystem.broadcast_local_event(
            "screenshot_captured",
            {
                "meta": meta.model_dump(),
                "popup": popup.model_dump(),
                "native_overlay_active": use_native,
            },
        )
        await self.ecosystem.sync_pending_registry_to_ecosystem()
        return True, {
            "meta": meta.model_dump(),
            "popup": popup.model_dump(),
            "native_overlay_active": use_native,
        }

    def _on_native_overlay_activate(self, transfer_id: str) -> None:
        if self._loop and self._running:
            asyncio.run_coroutine_threadsafe(
                self.activate_from_native_overlay(transfer_id), self._loop
            )

    def _on_native_overlay_dismiss(self) -> None:
        if self._loop and self._running:
            asyncio.run_coroutine_threadsafe(self.dismiss_popup_now(), self._loop)

    async def dismiss_popup_now(self) -> None:
        self.native_overlay.hide_popup()
        self.sessions.dismiss_popup()
        self.set_interaction_mode(InteractionMode.SENDER_CAPTURE)
        await self.ecosystem.broadcast_state_snapshot()

    async def activate_from_native_overlay(self, transfer_id: Optional[str] = None) -> dict:
        await asyncio.to_thread(self.window_manager.restore_main_window)
        return await self.activate_popup_to_3d(transfer_id=transfer_id)

    async def activate_popup_to_3d(self, transfer_id: Optional[str] = None) -> dict:
        tid = self.sessions.activate_popup() or transfer_id
        if tid and tid in self._activated_transfer_ids and self.gestures.mode == InteractionMode.SPATIAL_3D:
            return {"transfer_id": self.active_spatial_transfer_id}
        if tid:
            self._activated_transfer_ids.add(tid)
            self.active_spatial_transfer_id = tid
        elif not self.active_spatial_transfer_id:
            pending = self.sessions.list_local_pending()
            if pending:
                self.active_spatial_transfer_id = pending[-1].transfer_id
        self.native_overlay.hide_popup()
        self.set_interaction_mode(
            InteractionMode.SPATIAL_3D,
            active_transfer_id=self.active_spatial_transfer_id,
        )
        await self.ecosystem.broadcast_local_event(
            "enter_spatial_3d",
            {"transfer_id": self.active_spatial_transfer_id},
        )
        await self.ecosystem.broadcast_state_snapshot()
        return {"transfer_id": self.active_spatial_transfer_id}

    async def process_synthetic_landmarks(
        self, landmarks: Optional[list[HandLandmarkPoint]], timestamp: Optional[float] = None
    ) -> VisionFrameState:
        """Process landmarks directly (used for calibration tests and headless verification)."""
        has_remote = len(self.sessions.list_remote_pending()) > 0
        eval_res = self.gestures.process_landmarks(
            landmarks=landmarks,
            timestamp=timestamp,
            has_selected_target=self.selected_target_device_id is not None,
            has_remote_pending=has_remote,
        )
        self.vision_state = VisionFrameState(
            camera_available=self.camera.camera_available,
            camera_error=self.camera.camera_error,
            permission_denied=self.camera.permission_denied,
            lighting_quality=self.camera.lighting_quality,  # type: ignore[arg-type]
            brightness=self.camera.brightness,
            fps=30.0,
            hand_detected=bool(landmarks),
            gesture=eval_res.gesture,
            palm_score=eval_res.palm_score,
            fist_score=eval_res.fist_score,
            cursor_x=eval_res.cursor_x,
            cursor_y=eval_res.cursor_y,
            trail=eval_res.trail,
            landmarks=landmarks or [],
            mode=self.gestures.mode,
            event=eval_res.event,
            event_detail=eval_res.event_detail,
            hold_progress=eval_res.hold_progress,
            timestamp=timestamp or time.time(),
        )
        await self._handle_gesture_event(eval_res.event)
        if self.native_overlay.is_visible:
            sw, sh = self.window_manager.get_primary_screen_size()
            self.native_overlay.update_cursor(
                hand_detected=self.vision_state.hand_detected,
                cursor_x=self.vision_state.cursor_x,
                cursor_y=self.vision_state.cursor_y,
                screen_w=sw,
                screen_h=sh,
                now=timestamp,
            )
        await self.ecosystem.broadcast_local_event(
            "vision_state", self.vision_state.model_dump()
        )
        return self.vision_state

    async def _handle_gesture_event(self, event: Optional[GestureEventType]) -> None:
        if event == GestureEventType.CAPTURE_TRIGGERED:
            await self.capture_screenshot_now()
        elif event == GestureEventType.CONFIRM_TARGET_TRANSFER:
            target_id = self.selected_target_device_id
            transfer_id = self.active_spatial_transfer_id
            if target_id and transfer_id:
                await self.ecosystem.trigger_workflow_a_transfer(transfer_id, target_id)
        elif event == GestureEventType.RECEIVER_PULL_PENDING:
            await self.ecosystem.trigger_workflow_b_pull_all()

    async def _vision_loop(self) -> None:
        frame_times: deque[float] = deque(maxlen=20)
        while self._running:
            if not self.config.run_in_background and self.window_manager.is_minimized_or_background():
                await asyncio.sleep(0.35)
                continue
            if not self.camera.camera_available:
                self.vision_state.camera_available = False
                self.vision_state.camera_error = self.camera.camera_error
                self.vision_state.permission_denied = self.camera.permission_denied
                await asyncio.sleep(0.5)
                continue

            frame = await asyncio.to_thread(self.camera.read_frame)
            if frame is None:
                await asyncio.sleep(0.25)
                continue

            now = time.time()
            frame_times.append(now)
            fps = 0.0
            if len(frame_times) >= 2:
                span = frame_times[-1] - frame_times[0]
                if span > 0:
                    fps = round((len(frame_times) - 1) / span, 1)

            landmarks = await asyncio.to_thread(self.hand_tracker.detect, frame)

            # Encode compact preview frame every ~2nd tick for calibration UI
            jpeg = self.camera.encode_preview_jpeg(frame, quality=60)
            if jpeg:
                self._last_camera_preview_b64 = (
                    "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
                )

            has_remote = len(self.sessions.list_remote_pending()) > 0
            eval_res = self.gestures.process_landmarks(
                landmarks=landmarks if landmarks else None,
                timestamp=now,
                has_selected_target=self.selected_target_device_id is not None,
                has_remote_pending=has_remote,
            )

            self.vision_state = VisionFrameState(
                camera_available=self.camera.camera_available,
                camera_error=self.camera.camera_error or self.hand_tracker.error,
                permission_denied=self.camera.permission_denied,
                lighting_quality=self.camera.lighting_quality,  # type: ignore[arg-type]
                brightness=self.camera.brightness,
                fps=fps,
                hand_detected=len(landmarks) >= 21,
                gesture=eval_res.gesture,
                palm_score=eval_res.palm_score,
                fist_score=eval_res.fist_score,
                cursor_x=eval_res.cursor_x,
                cursor_y=eval_res.cursor_y,
                trail=eval_res.trail,
                landmarks=landmarks,
                mode=self.gestures.mode,
                event=eval_res.event,
                event_detail=eval_res.event_detail,
                hold_progress=eval_res.hold_progress,
                timestamp=now,
            )
            await self._handle_gesture_event(eval_res.event)
            if self.native_overlay.is_visible:
                sw, sh = self.window_manager.get_primary_screen_size()
                self.native_overlay.update_cursor(
                    hand_detected=self.vision_state.hand_detected,
                    cursor_x=self.vision_state.cursor_x,
                    cursor_y=self.vision_state.cursor_y,
                    screen_w=sw,
                    screen_h=sh,
                )
            await self.ecosystem.broadcast_local_event(
                "vision_state", self.vision_state.model_dump()
            )
            await asyncio.sleep(0.033)

    async def _popup_loop(self) -> None:
        was_visible = False
        while self._running:
            popup = self.sessions.get_popup_state()
            if popup.visible:
                was_visible = True
                if self.native_overlay.is_visible:
                    self.native_overlay.update_countdown(
                        popup.remaining_seconds, popup.duration_seconds
                    )
                await self.ecosystem.broadcast_local_event("popup_tick", popup.model_dump())
            elif was_visible:
                was_visible = False
                self.native_overlay.hide_popup()
                if self.gestures.mode == InteractionMode.POPUP_ACTIVE:
                    self.set_interaction_mode(InteractionMode.SENDER_CAPTURE)
                await self.ecosystem.broadcast_local_event("popup_expired", popup.model_dump())
                await self.ecosystem.broadcast_state_snapshot()
            await asyncio.sleep(0.1)

    def get_camera_preview_b64(self) -> Optional[str]:
        return self._last_camera_preview_b64
