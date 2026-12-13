from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import socket
import time
from pathlib import Path
from typing import Optional

import httpx
import pytest
import uvicorn
import websockets

from backend.app import create_app
from backend.capture.screenshot import ScreenshotCapturer
from backend.config import AirbridgeConfig
from backend.models import InteractionMode
from backend.runtime import AirbridgeRuntime
from tests.conftest import (
    make_closed_fist_landmarks,
    make_noisy_png,
    make_open_palm_landmarks,
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class LiveNode:
    """Runs a full FastAPI + Uvicorn AIRBRIDGE desktop instance on a real localhost port."""

    def __init__(
        self,
        tmp_dir: Path,
        name: str,
        category: str = "desktop_pc",
        chunk_size: int = 8192,
        popup_duration: float = 0.25,
    ) -> None:
        self.port = _free_port()
        self.cfg = AirbridgeConfig(
            device_name=name,
            device_category=category,  # type: ignore[arg-type]
            host="127.0.0.1",
            port=self.port,
            enable_discovery=False,
            enable_webcam=False,
            enable_native_overlay=False,
            popup_duration_seconds=popup_duration,
            session_ttl_seconds=600.0,
            receiver_palm_hold_ms=200,
            gesture_cooldown_ms=100,
            data_dir=tmp_dir / f"{name}_data",
            receive_dir=tmp_dir / f"{name}_recv",
            chunk_size_bytes=chunk_size,
        )
        self.runtime = AirbridgeRuntime(config=self.cfg)
        self._capture_seq = 0

        def grabber():
            self._capture_seq += 1
            return make_noisy_png(220, 160, seed_byte=self._capture_seq * 7)

        self.runtime.capturer = ScreenshotCapturer(custom_grabber=grabber)
        self.runtime.gestures.config.spatial_confirm_hold_ms = 200
        self.runtime.gestures.config.receiver_palm_hold_ms = 200
        self.runtime.gestures.config.gesture_cooldown_ms = 100

        self.app = create_app(config=self.cfg, runtime=self.runtime)
        self._server: Optional[uvicorn.Server] = None
        self._task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        config = uvicorn.Config(
            self.app,
            host="127.0.0.1",
            port=self.port,
            log_level="warning",
            lifespan="on",
            timeout_graceful_shutdown=1,
        )
        self._server = uvicorn.Server(config)
        self._task = asyncio.create_task(self._server.serve())

        async with httpx.AsyncClient(timeout=1.0) as client:
            deadline = time.time() + 10.0
            while time.time() < deadline:
                try:
                    r = await client.get(f"http://127.0.0.1:{self.port}/api/health")
                    if r.status_code == 200:
                        return
                except Exception:
                    pass
                await asyncio.sleep(0.05)
        raise RuntimeError(f"Node {self.cfg.device_name} failed to boot")

    async def stop(self) -> None:
        if self._server:
            self._server.should_exit = True
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=3.0)
            except asyncio.TimeoutError:
                self._task.cancel()
                try:
                    await self._task
                except asyncio.CancelledError:
                    pass


async def _wait_until(cond, timeout: float = 8.0, step: float = 0.05) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cond():
            return
        await asyncio.sleep(step)
    raise AssertionError("Condition timed out")


@pytest.mark.asyncio
async def test_workflow_a_and_b_single_and_multi_screenshot_3_pcs_and_mobile(tmp_path):
    """
    Covers:
    - TEST A: Capture on PC A -> enter 3D space -> open palm transfers to PC B.
    - TEST B: Capture on PC A -> wait for popup expiry -> open palm on PC B receives it.
    - TEST C: Capture 4 screenshots on PC A -> all 4 popups expire -> open palm on PC B receives all 4.
    - TEST D: 3 PCs + mobile browser device-specific selection in 3D space.
    - TEST E: Capture on PC A -> receive on PC C without selecting PC C on PC A.
    - TEST G: Identical gesture recognizer across PC A, PC B, PC C.
    """
    pc_a = LiveNode(tmp_path, "PC-A", "desktop_pc", popup_duration=0.25)
    pc_b = LiveNode(tmp_path, "PC-B", "laptop", popup_duration=0.25)
    pc_c = LiveNode(tmp_path, "PC-C", "desktop_pc", popup_duration=0.25)
    await pc_a.start()
    await pc_b.start()
    await pc_c.start()

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            info_a = (await client.get(f"http://127.0.0.1:{pc_a.port}/api/device")).json()
            code = info_a["pairing_code"]

            r_b = await client.post(
                f"http://127.0.0.1:{pc_b.port}/api/pairing/join",
                json={"host": "127.0.0.1", "port": pc_a.port, "code": code},
            )
            assert r_b.status_code == 200

            r_c = await client.post(
                f"http://127.0.0.1:{pc_c.port}/api/pairing/join",
                json={"host": "127.0.0.1", "port": pc_a.port, "code": code},
            )
            assert r_c.status_code == 200

            await _wait_until(
                lambda: len([d for d in pc_a.runtime.ecosystem.list_devices() if d.online]) >= 3
            )
            await _wait_until(
                lambda: len([d for d in pc_c.runtime.ecosystem.list_devices() if d.online]) >= 3
            )

            # TEST G: Identical gesture recognizer across all 3 PCs
            assert type(pc_a.runtime.gestures) is type(pc_b.runtime.gestures) is type(pc_c.runtime.gestures)

            # --- TEST A: Capture on PC A via open palm -> fist, activate 3D space, open palm -> PC B ---
            await client.post(
                f"http://127.0.0.1:{pc_a.port}/api/vision/synthetic",
                json={"landmarks": [p.model_dump() for p in make_open_palm_landmarks()], "timestamp": 1.0},
            )
            await client.post(
                f"http://127.0.0.1:{pc_a.port}/api/vision/synthetic",
                json={"landmarks": [p.model_dump() for p in make_closed_fist_landmarks()], "timestamp": 1.2},
            )
            await _wait_until(lambda: len(pc_a.runtime.sessions.list_local_pending()) == 1)
            meta_a = pc_a.runtime.sessions.list_local_pending()[0]

            act = await client.post(f"http://127.0.0.1:{pc_a.port}/api/popup/activate")
            assert act.status_code == 200
            await client.post(
                f"http://127.0.0.1:{pc_a.port}/api/vision/mode",
                json={
                    "mode": InteractionMode.SPATIAL_3D.value,
                    "selected_target_device_id": pc_b.runtime.security.device_id,
                    "active_transfer_id": meta_a.transfer_id,
                },
            )
            await client.post(
                f"http://127.0.0.1:{pc_a.port}/api/vision/synthetic",
                json={"landmarks": [p.model_dump() for p in make_open_palm_landmarks()], "timestamp": 2.0},
            )
            await client.post(
                f"http://127.0.0.1:{pc_a.port}/api/vision/synthetic",
                json={"landmarks": [p.model_dump() for p in make_open_palm_landmarks()], "timestamp": 2.35},
            )
            await _wait_until(lambda: len(pc_b.runtime.transfer_engine.list_received_files()) == 1)
            await _wait_until(lambda: len(pc_a.runtime.sessions.list_local_pending()) == 0)

            recv_b1 = pc_b.runtime.transfer_engine.list_received_files()[0]
            assert recv_b1["sha256"] == meta_a.sha256
            assert Path(recv_b1["saved_path"]).read_bytes()

            await client.post(
                f"http://127.0.0.1:{pc_a.port}/api/vision/mode",
                json={"mode": InteractionMode.SENDER_CAPTURE.value},
            )

            # --- TEST B: Capture 1 on PC A, wait for 5s (0.25s in test) popup to expire, open palm on PC B ---
            await client.post(
                f"http://127.0.0.1:{pc_a.port}/api/vision/synthetic",
                json={"landmarks": [p.model_dump() for p in make_open_palm_landmarks()], "timestamp": 4.0},
            )
            await client.post(
                f"http://127.0.0.1:{pc_a.port}/api/vision/synthetic",
                json={"landmarks": [p.model_dump() for p in make_closed_fist_landmarks()], "timestamp": 4.2},
            )
            await _wait_until(lambda: len(pc_a.runtime.sessions.list_local_pending()) == 1)
            meta_b = pc_a.runtime.sessions.list_local_pending()[0]

            await asyncio.sleep(0.4)
            assert pc_a.runtime.sessions.get_popup_state().visible is False
            assert len(pc_a.runtime.sessions.list_local_pending()) == 1

            await client.post(
                f"http://127.0.0.1:{pc_b.port}/api/vision/synthetic",
                json={"landmarks": [p.model_dump() for p in make_open_palm_landmarks()], "timestamp": 5.0},
            )
            await client.post(
                f"http://127.0.0.1:{pc_b.port}/api/vision/synthetic",
                json={"landmarks": [p.model_dump() for p in make_open_palm_landmarks()], "timestamp": 5.35},
            )
            await _wait_until(lambda: len(pc_b.runtime.transfer_engine.list_received_files()) == 2)
            assert pc_b.runtime.transfer_engine.list_received_files()[0]["sha256"] == meta_b.sha256

            # User lowers hand before next gesture session
            await client.post(
                f"http://127.0.0.1:{pc_b.port}/api/vision/synthetic",
                json={"landmarks": None, "timestamp": 6.0},
            )

            # --- TEST C: Capture 4 screenshots on PC A, allow all 4 popups to expire, open palm on PC B -> ALL 4 arrive ---
            expected_shas: list[str] = []
            for _ in range(4):
                cap = (await client.post(f"http://127.0.0.1:{pc_a.port}/api/screenshots/capture")).json()
                expected_shas.append(cap["meta"]["sha256"])
            assert len(pc_a.runtime.sessions.list_local_pending()) == 4
            await asyncio.sleep(0.4)
            assert pc_a.runtime.sessions.get_popup_state().visible is False

            await client.post(
                f"http://127.0.0.1:{pc_b.port}/api/vision/synthetic",
                json={"landmarks": [p.model_dump() for p in make_open_palm_landmarks()], "timestamp": 7.0},
            )
            await client.post(
                f"http://127.0.0.1:{pc_b.port}/api/vision/synthetic",
                json={"landmarks": [p.model_dump() for p in make_open_palm_landmarks()], "timestamp": 7.35},
            )
            await _wait_until(lambda: len(pc_b.runtime.transfer_engine.list_received_files()) == 6)
            await _wait_until(lambda: len(pc_a.runtime.sessions.list_local_pending()) == 0)

            got_shas = [r["sha256"] for r in pc_b.runtime.transfer_engine.list_received_files()[:4]]
            assert set(got_shas) == set(expected_shas)

            # Edge case: Open palm on PC B when NO pending screenshots exist
            empty_res = (await client.post(f"http://127.0.0.1:{pc_b.port}/api/transfers/workflow-b")).json()
            assert empty_res["status"] == "empty"

            # --- TEST E: Capture on PC A, receive on PC C via open palm without selecting PC C on PC A ---
            cap_e = (await client.post(f"http://127.0.0.1:{pc_a.port}/api/screenshots/capture")).json()
            sha_e = cap_e["meta"]["sha256"]
            await asyncio.sleep(0.4)

            await client.post(
                f"http://127.0.0.1:{pc_c.port}/api/vision/synthetic",
                json={"landmarks": [p.model_dump() for p in make_open_palm_landmarks()], "timestamp": 9.0},
            )
            await client.post(
                f"http://127.0.0.1:{pc_c.port}/api/vision/synthetic",
                json={"landmarks": [p.model_dump() for p in make_open_palm_landmarks()], "timestamp": 9.35},
            )
            await _wait_until(lambda: len(pc_c.runtime.transfer_engine.list_received_files()) == 1)
            assert pc_c.runtime.transfer_engine.list_received_files()[0]["sha256"] == sha_e
            await _wait_until(lambda: len(pc_b.runtime.sessions.list_remote_pending()) == 0)

            # --- TEST D (Mobile Smartphone Browser Receiver): Pair simulated mobile & transfer via Workflow A ---
            mob_auth = (
                await client.post(
                    f"http://127.0.0.1:{pc_a.port}/api/pairing/authorize",
                    json={
                        "code": code,
                        "device_name": "Pixel 9 Mobile",
                        "device_category": "smartphone",
                        "screen_width": 412,
                    },
                )
            ).json()
            mob_id = mob_auth["assigned_device_id"]
            mob_token = mob_auth["device_token"]

            with pytest.raises(Exception):
                async with websockets.connect(
                    f"ws://127.0.0.1:{pc_a.port}/ws/peer?device_id={mob_id}&token=bad"
                ):
                    pass

            mob_ws_url = (
                f"ws://127.0.0.1:{pc_a.port}/ws/peer"
                f"?device_id={mob_id}&token={mob_token}"
                f"&device_name=Pixel+9+Mobile&device_category=smartphone"
                f"&capabilities=browser_receiver"
            )
            async with websockets.connect(mob_ws_url) as mob_ws:
                await _wait_until(
                    lambda: any(d.device_id == mob_id and d.online for d in pc_a.runtime.ecosystem.list_devices())
                )
                cap_mob = (await client.post(f"http://127.0.0.1:{pc_a.port}/api/screenshots/capture")).json()
                mob_tid = cap_mob["meta"]["transfer_id"]
                mob_sha = cap_mob["meta"]["sha256"]

                wf_a = await client.post(
                    f"http://127.0.0.1:{pc_a.port}/api/transfers/workflow-a",
                    json={"transfer_id": mob_tid, "target_device_id": mob_id},
                )
                assert wf_a.status_code == 200

                chunks: dict[int, bytes] = {}
                total_chunks = 0
                while True:
                    raw = await asyncio.wait_for(mob_ws.recv(), timeout=5.0)
                    msg = json.loads(raw)
                    if msg.get("type") == "TRANSFER_START" and msg.get("transfer_id") == mob_tid:
                        total_chunks = int(msg["total_chunks"])
                    elif msg.get("type") == "TRANSFER_CHUNK" and msg.get("transfer_id") == mob_tid:
                        chunks[int(msg["chunk_index"])] = base64.b64decode(msg["plain_b64"])
                    elif msg.get("type") == "TRANSFER_COMPLETE" and msg.get("transfer_id") == mob_tid:
                        assembled = b"".join(chunks[i] for i in range(total_chunks))
                        actual_sha = hashlib.sha256(assembled).hexdigest()
                        assert actual_sha == mob_sha
                        await mob_ws.send(
                            json.dumps(
                                {
                                    "type": "TRANSFER_ACK",
                                    "origin_device_id": mob_id,
                                    "target_device_id": pc_a.runtime.security.device_id,
                                    "transfer_id": mob_tid,
                                    "receiver_device_id": mob_id,
                                    "receiver_device_name": "Pixel 9 Mobile",
                                    "sha256": actual_sha,
                                    "ok": True,
                                    "workflow": "workflow_a",
                                }
                            )
                        )
                        break

                await _wait_until(lambda: len(pc_a.runtime.sessions.list_local_pending()) == 0)
    finally:
        await pc_c.stop()
        await pc_b.stop()
        await pc_a.stop()


@pytest.mark.asyncio
async def test_interrupted_multi_screenshot_transfer_and_resume_without_duplicates(tmp_path):
    """
    TEST F: Interrupt a multi-screenshot transfer mid-way and verify that incomplete
    files are retried & resumed without duplicating successfully received files.
    """
    pc_a = LiveNode(tmp_path, "PC-A", "desktop_pc", chunk_size=4096, popup_duration=0.2)
    pc_b = LiveNode(tmp_path, "PC-B", "laptop", chunk_size=4096, popup_duration=0.2)
    await pc_a.start()
    await pc_b.start()

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            info_a = (await client.get(f"http://127.0.0.1:{pc_a.port}/api/device")).json()
            await client.post(
                f"http://127.0.0.1:{pc_b.port}/api/pairing/join",
                json={"host": "127.0.0.1", "port": pc_a.port, "code": info_a["pairing_code"]},
            )
            await _wait_until(
                lambda: len([d for d in pc_b.runtime.ecosystem.list_devices() if d.online]) >= 2
            )

            shas: list[str] = []
            tids: list[str] = []
            for _ in range(3):
                cap = (await client.post(f"http://127.0.0.1:{pc_a.port}/api/screenshots/capture")).json()
                assert cap["meta"]["size_bytes"] > 20000
                shas.append(cap["meta"]["sha256"])
                tids.append(cap["meta"]["transfer_id"])

            await _wait_until(lambda: len(pc_b.runtime.sessions.list_remote_pending()) == 3)

            res_interrupted = await pc_b.runtime.ecosystem.trigger_workflow_b_pull_all(
                max_chunks_before_abort=2
            )
            assert res_interrupted["status"] == "failed"
            assert len(res_interrupted["failed"]) == 3
            assert len(pc_b.runtime.transfer_engine.list_received_files()) == 0
            for tid in tids:
                assert pc_b.runtime.transfer_engine.get_resume_chunk_index(tid) == 2

            res_retry = await pc_b.runtime.ecosystem.trigger_workflow_b_pull_all()
            assert res_retry["status"] == "completed"
            assert len(res_retry["received"]) == 3
            assert len(pc_b.runtime.transfer_engine.list_received_files()) == 3
            await _wait_until(lambda: len(pc_a.runtime.sessions.list_local_pending()) == 0)

            res_again = await pc_b.runtime.ecosystem.trigger_workflow_b_pull_all()
            assert res_again["status"] == "empty"
            assert len(pc_b.runtime.transfer_engine.list_received_files()) == 3

            # Partial-batch interruption: #4 succeeds, #5 interrupts mid-way, retry delivers ONLY #5
            cap4 = (await client.post(f"http://127.0.0.1:{pc_a.port}/api/screenshots/capture")).json()
            cap5 = (await client.post(f"http://127.0.0.1:{pc_a.port}/api/screenshots/capture")).json()
            tid4, tid5 = cap4["meta"]["transfer_id"], cap5["meta"]["transfer_id"]
            await _wait_until(lambda: len(pc_b.runtime.sessions.list_remote_pending()) == 2)

            ok4, _ = await pc_a.runtime.ecosystem.trigger_workflow_a_transfer(
                tid4, pc_b.runtime.security.device_id
            )
            assert ok4 is True
            await _wait_until(lambda: len(pc_b.runtime.transfer_engine.list_received_files()) == 4)

            # Interrupt #5 mid-transfer
            ok5, _ = await pc_a.runtime.transfer_engine.send_screenshot_to_target(
                transfer_id=tid5,
                target_device_id=pc_b.runtime.security.device_id,
                target_device_name="PC-B",
                workflow="workflow_b",
                max_chunks_before_abort=2,
            )
            assert ok5 is False
            await _wait_until(lambda: pc_b.runtime.transfer_engine.get_resume_chunk_index(tid5) == 2)

            # Retry via Workflow B -> resumes #5 only, does NOT duplicate #4
            res_partial_retry = await pc_b.runtime.ecosystem.trigger_workflow_b_pull_all()
            assert res_partial_retry["status"] == "completed"
            assert res_partial_retry["received"] == [tid5]
            assert len(pc_b.runtime.transfer_engine.list_received_files()) == 5
            await _wait_until(lambda: len(pc_a.runtime.sessions.list_local_pending()) == 0)
    finally:
        await pc_b.stop()
        await pc_a.stop()
