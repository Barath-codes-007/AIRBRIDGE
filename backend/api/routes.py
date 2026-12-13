from __future__ import annotations

import os
import subprocess
import time
import uuid
from typing import Optional

import httpx
from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend.models import DeviceCategory, HandLandmarkPoint, InteractionMode
from backend.pairing.security import detect_category_from_user_agent
from backend.runtime import AirbridgeRuntime


class PairingAuthorizeRequest(BaseModel):
    code: str
    device_id: Optional[str] = None
    device_name: str
    device_category: Optional[DeviceCategory] = None
    screen_width: Optional[int] = None
    host: Optional[str] = None
    port: Optional[int] = None


class PairingJoinRequest(BaseModel):
    host: str
    port: int = 8765
    code: str


class ModeUpdateRequest(BaseModel):
    mode: InteractionMode
    selected_target_device_id: Optional[str] = None
    active_transfer_id: Optional[str] = None


class WorkflowATransferRequest(BaseModel):
    transfer_id: str
    target_device_id: str


class SettingsUpdateRequest(BaseModel):
    device_name: Optional[str] = None
    popup_duration_seconds: Optional[float] = None
    popup_dwell_ms: Optional[int] = None
    run_in_background: Optional[bool] = None
    enable_native_overlay: Optional[bool] = None
    session_ttl_seconds: Optional[float] = None
    mirror_camera: Optional[bool] = None
    cursor_smoothing: Optional[float] = None
    cursor_deadzone: Optional[float] = None
    hover_dwell_ms: Optional[int] = None
    fist_threshold: Optional[float] = None
    palm_threshold: Optional[float] = None
    receiver_palm_hold_ms: Optional[int] = None
    gesture_cooldown_ms: Optional[int] = None
    camera_index: Optional[int] = None


class SyntheticLandmarksRequest(BaseModel):
    landmarks: Optional[list[HandLandmarkPoint]] = None
    timestamp: Optional[float] = None


def create_api_router(runtime: AirbridgeRuntime) -> APIRouter:
    router = APIRouter()

    @router.get("/api/health")
    async def health() -> dict:
        return {
            "status": "ok",
            "device_id": runtime.security.device_id,
            "device_name": runtime.security.device_name,
            "session_id": runtime.security.session_id,
            "camera_available": runtime.camera.camera_available,
            "timestamp": time.time(),
        }

    @router.get("/api/device")
    async def get_device_info() -> dict:
        lan_ip = runtime.discovery.lan_ip
        port = runtime.config.port
        join_url = (
            f"http://{lan_ip}:{port}/pair"
            f"?code={runtime.security.pairing_code}&host={lan_ip}&port={port}"
        )
        qr_data_url = runtime.security.generate_qr_data_url(join_url)
        return {
            "device_id": runtime.security.device_id,
            "device_name": runtime.security.device_name,
            "device_category": runtime.security.device_category.value,
            "session_id": runtime.security.session_id,
            "lan_ip": lan_ip,
            "port": port,
            "pairing_code": runtime.security.pairing_code,
            "pairing_expires_at": runtime.security.pairing_expires_at,
            "join_url": join_url,
            "qr_data_url": qr_data_url,
        }

    @router.get("/api/pairing/info")
    async def get_pairing_info() -> dict:
        info = await get_device_info()
        info["discovered_peers"] = runtime.discovery.list_discovered_peers()
        info["paired_devices"] = list(runtime.security.paired_devices.values())
        return info

    @router.post("/api/pairing/rotate")
    async def rotate_pairing_code() -> dict:
        code = runtime.security.rotate_pairing_code()
        runtime.add_log("info", "pairing", f"Pairing code rotated to {code}")
        return await get_device_info()

    @router.post("/api/pairing/reset")
    async def reset_pairing_session() -> dict:
        await runtime.ecosystem.disconnect_remote_hub()
        runtime.security.reset_session()
        runtime.sessions.update_identity(
            session_id=runtime.security.session_id,
            source_host=runtime.discovery.lan_ip,
            source_port=runtime.config.port,
            source_device_name=runtime.security.device_name,
        )
        runtime.ecosystem.devices.clear()
        await runtime.ecosystem.broadcast_state_snapshot()
        runtime.add_log("info", "pairing", "Started a fresh AIRBRIDGE session.")
        return await get_pairing_info()

    @router.post("/api/pairing/authorize")
    async def authorize_pairing(req: PairingAuthorizeRequest, request: Request) -> dict:
        client_host = req.host or (request.client.host if request.client else "unknown")
        ua = request.headers.get("user-agent", "")
        category = req.device_category or detect_category_from_user_agent(ua, req.screen_width)
        remote_id = req.device_id or f"dev-{uuid.uuid4().hex[:12]}"
        result = runtime.security.authorize_pairing_request(
            code=req.code,
            remote_device_id=remote_id,
            remote_device_name=req.device_name,
            remote_category=category,
            remote_host=client_host,
            remote_port=req.port or 0,
        )
        if result is None:
            runtime.add_log(
                "warning", "pairing", f"Rejected invalid pairing attempt from {req.device_name}"
            )
            raise HTTPException(status_code=403, detail="Invalid or expired pairing code")

        result["assigned_device_id"] = remote_id
        result["assigned_category"] = category.value
        runtime.add_log(
            "info", "pairing", f"Paired {req.device_name} ({category.value}) [{remote_id}]"
        )
        return result

    @router.post("/api/pairing/join")
    async def join_remote_ecosystem(req: PairingJoinRequest) -> dict:
        target_url = f"http://{req.host}:{req.port}/api/pairing/authorize"
        payload = {
            "code": req.code.strip().upper(),
            "device_id": runtime.security.device_id,
            "device_name": runtime.security.device_name,
            "device_category": runtime.security.device_category.value,
            "host": runtime.discovery.lan_ip,
            "port": runtime.config.port,
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(target_url, json=payload)
        except Exception as exc:
            raise HTTPException(
                status_code=502, detail=f"Could not reach AIRBRIDGE at {req.host}:{req.port}: {exc}"
            ) from exc

        if resp.status_code != 200:
            detail = resp.json().get("detail", "Pairing rejected")
            raise HTTPException(status_code=resp.status_code, detail=detail)

        data = resp.json()
        runtime.security.adopt_session(
            session_id=data["session_id"],
            session_key_b64=data["session_key_b64"],
            host_token=data["device_token"],
        )
        host_dev = data.get("host_device", {})
        if host_dev.get("device_id"):
            runtime.security.register_trusted_peer(
                device_id=host_dev["device_id"],
                device_name=host_dev.get("device_name", "Host PC"),
                device_category=DeviceCategory(host_dev.get("device_category", "desktop_pc")),
                host=req.host,
                port=req.port,
            )
        runtime.sessions.update_identity(
            session_id=data["session_id"],
            source_host=runtime.discovery.lan_ip,
            source_port=runtime.config.port,
            source_device_name=runtime.security.device_name,
        )
        await runtime.ecosystem.connect_to_remote_hub(req.host, req.port)
        runtime.add_log("info", "pairing", f"Joined ecosystem hosted by {req.host}:{req.port}")
        return {
            "status": "joined",
            "session_id": data["session_id"],
            "host_device": host_dev,
        }

    @router.delete("/api/pairing/devices/{device_id}")
    async def unpair_device(device_id: str) -> dict:
        if device_id == runtime.security.device_id:
            raise HTTPException(status_code=400, detail="Cannot unpair self")
        removed = runtime.security.unpair_device(device_id)
        await runtime.ecosystem.handle_peer_disconnect(device_id)
        runtime.ecosystem.devices.pop(device_id, None)
        await runtime.ecosystem.broadcast_state_snapshot()
        return {"removed": removed, "device_id": device_id}

    @router.get("/api/devices")
    async def list_devices() -> dict:
        return {"devices": [d.model_dump() for d in runtime.ecosystem.list_devices()]}

    @router.post("/api/screenshots/capture")
    async def capture_screenshot() -> dict:
        ok, res = await runtime.capture_screenshot_now()
        if not ok:
            raise HTTPException(status_code=500, detail=res.get("error", "Capture failed"))
        return res

    @router.get("/api/screenshots/pending")
    async def get_pending_screenshots() -> dict:
        return {
            "local_pending": [m.model_dump() for m in runtime.sessions.list_local_pending()],
            "remote_pending": [m.model_dump() for m in runtime.sessions.list_remote_pending()],
            "popup": runtime.sessions.get_popup_state().model_dump(),
        }

    @router.delete("/api/screenshots/pending/{transfer_id}")
    async def cancel_pending_screenshot(transfer_id: str) -> dict:
        removed = runtime.sessions.cancel_pending(transfer_id)
        if not removed:
            raise HTTPException(status_code=404, detail="Pending screenshot not found")
        await runtime.ecosystem.sync_pending_registry_to_ecosystem()
        return {"cancelled": True, "transfer_id": transfer_id}

    @router.post("/api/popup/activate")
    async def activate_popup() -> dict:
        res = await runtime.activate_popup_to_3d()
        return res

    @router.post("/api/popup/dismiss")
    async def dismiss_popup() -> dict:
        await runtime.dismiss_popup_now()
        return {"dismissed": True}

    @router.post("/api/transfers/workflow-a")
    async def workflow_a_transfer(req: WorkflowATransferRequest) -> dict:
        ok, msg = await runtime.ecosystem.trigger_workflow_a_transfer(
            transfer_id=req.transfer_id,
            target_device_id=req.target_device_id,
        )
        if not ok:
            raise HTTPException(status_code=400, detail=msg)
        return {"ok": True, "message": msg}

    @router.post("/api/transfers/workflow-b")
    async def workflow_b_pull_all() -> dict:
        return await runtime.ecosystem.trigger_workflow_b_pull_all()

    @router.post("/api/transfers/retry/{transfer_id}")
    async def retry_transfer(transfer_id: str, target_device_id: Optional[str] = None) -> dict:
        if target_device_id:
            ok, msg = await runtime.ecosystem.trigger_workflow_a_transfer(
                transfer_id=transfer_id,
                target_device_id=target_device_id,
            )
            if not ok:
                raise HTTPException(status_code=400, detail=msg)
            return {"ok": True, "message": msg}
        return await runtime.ecosystem.trigger_workflow_b_pull_all()

    @router.get("/api/transfers/history")
    async def transfer_history() -> dict:
        return {
            "history": [h.model_dump() for h in runtime.sessions.get_history()],
            "received_files": runtime.transfer_engine.list_received_files(),
        }

    @router.get("/api/transfers/received/{transfer_id}/file")
    async def download_received_file(transfer_id: str, download: bool = False):
        path = runtime.transfer_engine.get_received_file_path(transfer_id)
        if path is None:
            raise HTTPException(status_code=404, detail="Received file not found")
        headers = {}
        if download:
            headers["Content-Disposition"] = f'attachment; filename="{path.name}"'
        return FileResponse(path, media_type="image/png", headers=headers)

    @router.post("/api/transfers/received/{transfer_id}/open")
    async def open_received_file(transfer_id: str) -> dict:
        path = runtime.transfer_engine.get_received_file_path(transfer_id)
        if path is None:
            raise HTTPException(status_code=404, detail="Received file not found")
        try:
            if os.name == "nt":
                os.startfile(str(path))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(path)])
            return {"opened": True, "path": str(path)}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to open file: {exc}") from exc

    @router.post("/api/vision/mode")
    async def set_vision_mode(req: ModeUpdateRequest) -> dict:
        runtime.set_interaction_mode(
            mode=req.mode,
            selected_target_device_id=req.selected_target_device_id,
            active_transfer_id=req.active_transfer_id,
        )
        return {
            "mode": runtime.gestures.mode.value,
            "selected_target_device_id": runtime.selected_target_device_id,
            "active_transfer_id": runtime.active_spatial_transfer_id,
        }

    @router.post("/api/vision/camera/retry")
    async def retry_camera() -> dict:
        ok = runtime.camera.open()
        runtime.vision_state.camera_available = ok
        runtime.vision_state.camera_error = runtime.camera.camera_error
        runtime.vision_state.permission_denied = runtime.camera.permission_denied
        return {
            "camera_available": ok,
            "camera_error": runtime.camera.camera_error,
            "permission_denied": runtime.camera.permission_denied,
        }

    @router.get("/api/vision/preview")
    async def get_vision_preview() -> dict:
        return {
            "preview_b64": runtime.get_camera_preview_b64(),
            "vision_state": runtime.vision_state.model_dump(),
        }

    @router.post("/api/vision/synthetic")
    async def inject_synthetic_landmarks(req: SyntheticLandmarksRequest) -> dict:
        state = await runtime.process_synthetic_landmarks(req.landmarks, req.timestamp)
        return state.model_dump()

    @router.get("/api/settings")
    async def get_settings() -> dict:
        return runtime.config.model_dump(mode="json")

    @router.put("/api/settings")
    async def update_settings(req: SettingsUpdateRequest) -> dict:
        data = req.model_dump(exclude_none=True)
        for k, v in data.items():
            setattr(runtime.config, k, v)
        runtime.config.save_overrides()

        runtime.security.device_name = runtime.config.device_name
        runtime.sessions.popup_duration_seconds = runtime.config.popup_duration_seconds
        runtime.sessions.session_ttl_seconds = runtime.config.session_ttl_seconds
        runtime.native_overlay.set_dwell_ms(runtime.config.popup_dwell_ms)
        runtime.camera.mirror = runtime.config.mirror_camera
        if "camera_index" in data:
            runtime.camera.camera_index = runtime.config.camera_index
            runtime.camera.open()

        runtime.gestures.update_config(
            palm_threshold=runtime.config.palm_threshold,
            fist_threshold=runtime.config.fist_threshold,
            cursor_smoothing=runtime.config.cursor_smoothing,
            cursor_deadzone=runtime.config.cursor_deadzone,
            gesture_cooldown_ms=runtime.config.gesture_cooldown_ms,
            receiver_palm_hold_ms=runtime.config.receiver_palm_hold_ms,
        )
        runtime.add_log("info", "settings", "Configuration updated.")
        return runtime.config.model_dump(mode="json")

    @router.get("/api/diagnostics")
    async def get_diagnostics() -> dict:
        return {
            "device": {
                "device_id": runtime.security.device_id,
                "device_name": runtime.security.device_name,
                "device_category": runtime.security.device_category.value,
                "session_id": runtime.security.session_id,
            },
            "camera": {
                "available": runtime.camera.camera_available,
                "error": runtime.camera.camera_error,
                "permission_denied": runtime.camera.permission_denied,
                "lighting_quality": runtime.camera.lighting_quality,
                "brightness": runtime.camera.brightness,
                "fps": runtime.vision_state.fps,
                "tracker_backend": runtime.hand_tracker.backend_name,
                "tracker_error": runtime.hand_tracker.error,
            },
            "network": {
                "lan_ip": runtime.discovery.lan_ip,
                "port": runtime.config.port,
                "discovery_status": runtime.discovery.discovery_status,
                "discovery_error": runtime.discovery.last_error,
                "connected_devices": len(
                    [d for d in runtime.ecosystem.list_devices() if d.online]
                ),
                "total_devices": len(runtime.ecosystem.list_devices()),
            },
            "transfers": {
                "local_pending_count": len(runtime.sessions.list_local_pending()),
                "remote_pending_count": len(runtime.sessions.list_remote_pending()),
                "received_count": len(runtime.transfer_engine.list_received_files()),
            },
            "window": {
                "minimized": runtime.window_manager.is_main_window_minimized(),
                "foreground": runtime.window_manager.is_main_window_foreground(),
                "native_overlay_visible": runtime.native_overlay.is_visible,
                "run_in_background": runtime.config.run_in_background,
            },
            "logs": [entry.model_dump() for entry in runtime.get_logs()],
        }

    @router.websocket("/ws/local")
    async def local_ws(websocket: WebSocket) -> None:
        await runtime.ecosystem.register_local_client(websocket)
        await runtime.ecosystem.broadcast_state_snapshot()
        try:
            while True:
                msg = await websocket.receive_json()
                action = msg.get("action")
                if action == "set_mode":
                    mode = InteractionMode(msg["mode"])
                    runtime.set_interaction_mode(
                        mode=mode,
                        selected_target_device_id=msg.get("selected_target_device_id"),
                        active_transfer_id=msg.get("active_transfer_id"),
                    )
                elif action == "hover_device":
                    runtime.selected_target_device_id = msg.get("device_id")
                elif action == "window_visibility":
                    runtime.window_manager.set_frontend_visibility(bool(msg.get("hidden", False)))
                elif action == "webrtc_signal":
                    target_id = msg.get("target_device_id")
                    if target_id:
                        await runtime.ecosystem.send_to_peer(
                            target_id,
                            {
                                "type": "WEBRTC_SIGNAL",
                                "origin_device_id": runtime.security.device_id,
                                "target_device_id": target_id,
                                "signal": msg.get("signal"),
                            },
                        )
        except WebSocketDisconnect:
            runtime.ecosystem.unregister_local_client(websocket)
        except Exception:
            runtime.ecosystem.unregister_local_client(websocket)

    @router.websocket("/ws/peer")
    async def peer_ws(
        websocket: WebSocket,
        device_id: str = Query(...),
        token: str = Query(...),
        device_name: str = Query("AIRBRIDGE Peer"),
        device_category: str = Query("desktop_pc"),
        host: str = Query("unknown"),
        port: int = Query(0),
        capabilities: str = Query("ws_transfer,webrtc_signaling"),
    ) -> None:
        try:
            cat = DeviceCategory(device_category)
        except ValueError:
            cat = DeviceCategory.DESKTOP_PC
        cap_list = [c.strip() for c in capabilities.split(",") if c.strip()]
        await runtime.ecosystem.handle_inbound_peer_ws(
            ws=websocket,
            device_id=device_id,
            token=token,
            device_name=device_name,
            device_category=cat,
            host=host,
            port=port,
            capabilities=cap_list,
        )

    return router
