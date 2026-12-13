from __future__ import annotations

import asyncio
import base64
import json
import time
import uuid
from typing import Any, Callable, Optional

import websockets
from fastapi import WebSocket

from backend.models import (
    DeviceCategory,
    DeviceInfo,
    PendingScreenshotMeta,
    TransferProgressEvent,
    TransferStatus,
)
from backend.network.discovery import LocalDiscoveryService
from backend.network.transfer_engine import EncryptedTransferEngine
from backend.pairing.security import PairingSecurityManager
from backend.transfers.session_manager import TransferSessionManager


class EcosystemCoordinator:
    """
    Coordinates the multi-device AIRBRIDGE ecosystem over WebSockets:
    - Local UI WebSocket clients (/ws/local)
    - Authenticated Peer WebSockets (/ws/peer)
    - Outbound Hub WebSocket client (when joined to another PC's session)
    - Pending-transfer registry synchronization across all paired PCs
    - Workflow A (targeted 3D transfer) and Workflow B (universal pull-all)
    """

    def __init__(
        self,
        security: PairingSecurityManager,
        sessions: TransferSessionManager,
        discovery: LocalDiscoveryService,
        transfer_engine: EncryptedTransferEngine,
        http_port: int,
        log_cb: Optional[Callable[[str, str, str], None]] = None,
    ) -> None:
        self.security = security
        self.sessions = sessions
        self.discovery = discovery
        self.transfer_engine = transfer_engine
        self.http_port = http_port
        self._log_cb = log_cb

        self.local_clients: set[WebSocket] = set()
        self.inbound_peers: dict[str, WebSocket] = {}
        self.devices: dict[str, DeviceInfo] = {}
        self._peer_routes: dict[str, str] = {}

        self._outbound_ws: Any = None
        self._outbound_target: Optional[tuple[str, int]] = None
        self._outbound_task: Optional[asyncio.Task] = None
        self._seen_msg_ids: dict[str, float] = {}
        self._pending_list_waiters: list[asyncio.Event] = []
        self._pull_lock = asyncio.Lock()

        self.transfer_engine.set_callbacks(
            send_to_peer_cb=self.send_to_peer,
            broadcast_local_cb=self.broadcast_local_event,
            log_cb=self._log_cb,
        )

        # Register self in devices map
        self._refresh_self_device()

    def _log(self, level: str, msg: str) -> None:
        if self._log_cb:
            self._log_cb(level, "ecosystem", msg)

    def _refresh_self_device(self) -> None:
        self.devices[self.security.device_id] = DeviceInfo(
            device_id=self.security.device_id,
            device_name=self.security.device_name,
            device_category=self.security.device_category,
            host=self.discovery.lan_ip,
            port=self.http_port,
            online=True,
            is_self=True,
            can_receive_workflow_b=True,
            last_seen=time.time(),
            capabilities=["ws_transfer", "webrtc_signaling"],
        )

    def list_devices(self) -> list[DeviceInfo]:
        self._refresh_self_device()
        return sorted(
            self.devices.values(),
            key=lambda d: (not d.is_self, not d.online, d.device_name.lower()),
        )

    async def register_local_client(self, ws: WebSocket) -> None:
        await ws.accept()
        self.local_clients.add(ws)

    def unregister_local_client(self, ws: WebSocket) -> None:
        self.local_clients.discard(ws)

    async def broadcast_local_event(self, event_type: str, data: Any) -> None:
        if not self.local_clients:
            return
        payload = json.dumps({"type": event_type, "data": data})
        dead: list[WebSocket] = []
        for ws in list(self.local_clients):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.local_clients.discard(ws)

    async def broadcast_state_snapshot(self) -> None:
        await self.broadcast_local_event(
            "ecosystem_state",
            {
                "devices": [d.model_dump() for d in self.list_devices()],
                "local_pending": [m.model_dump() for m in self.sessions.list_local_pending()],
                "remote_pending": [m.model_dump() for m in self.sessions.list_remote_pending()],
                "popup": self.sessions.get_popup_state().model_dump(),
                "history": [h.model_dump() for h in self.sessions.get_history()[:30]],
                "received_files": self.transfer_engine.list_received_files()[:30],
            },
        )

    async def sync_pending_registry_to_ecosystem(self) -> None:
        msg = {
            "type": "PENDING_REGISTRY_SYNC",
            "msg_id": uuid.uuid4().hex,
            "origin_device_id": self.security.device_id,
            "session_id": self.security.session_id,
            "full_sync": True,
            "items": [m.model_dump() for m in self.sessions.list_local_pending()],
        }
        await self._broadcast_to_peers(msg)
        await self.broadcast_state_snapshot()

    async def _broadcast_devices_sync(self) -> None:
        msg = {
            "type": "ECOSYSTEM_DEVICES_SYNC",
            "msg_id": uuid.uuid4().hex,
            "origin_device_id": self.security.device_id,
            "session_id": self.security.session_id,
            "devices": [d.model_dump() for d in self.list_devices()],
        }
        await self._broadcast_to_peers(msg)
        await self.broadcast_state_snapshot()

    async def _broadcast_to_peers(self, msg: dict, exclude_device_id: Optional[str] = None) -> None:
        raw = json.dumps(msg)
        dead: list[str] = []
        for peer_id, ws in list(self.inbound_peers.items()):
            if peer_id == exclude_device_id:
                continue
            try:
                await ws.send_text(raw)
            except Exception:
                dead.append(peer_id)
        for peer_id in dead:
            await self.handle_peer_disconnect(peer_id)

        if self._outbound_ws is not None and exclude_device_id != "__hub__":
            try:
                await self._outbound_ws.send(raw)
            except Exception:
                pass

    async def send_to_peer(self, target_device_id: str, msg: dict) -> bool:
        if target_device_id == self.security.device_id:
            return False

        # For browser clients without SubtleCrypto (non-HTTPS LAN), send authenticated
        # JSON chunks when browser_plain_ws capability is declared.
        target_info = self.devices.get(target_device_id)
        if (
            msg.get("type") == "TRANSFER_CHUNK"
            and target_info is not None
            and "browser_receiver" in target_info.capabilities
            and "subtle_crypto" not in target_info.capabilities
        ):
            # Re-wrap encrypted chunk into authenticated plain b64 for HTTP-LAN mobile browser
            idx = int(msg["chunk_index"])
            aad = f"{msg['transfer_id']}:{idx}".encode("utf-8")
            plain = self.security.decrypt_bytes(base64.b64decode(msg["payload_b64"]), aad=aad)
            msg = {
                **msg,
                "plain_b64": base64.b64encode(plain).decode("ascii"),
            }
            msg.pop("payload_b64", None)

        raw = json.dumps(msg)
        direct_id = target_device_id
        if direct_id not in self.inbound_peers and direct_id in self._peer_routes:
            direct_id = self._peer_routes[direct_id]
        ws = self.inbound_peers.get(direct_id)
        if ws is not None:
            try:
                await ws.send_text(raw)
                return True
            except Exception:
                await self.handle_peer_disconnect(direct_id)
                return False

        if self._outbound_ws is not None:
            try:
                await self._outbound_ws.send(raw)
                return True
            except Exception:
                return False

        return False

    async def handle_inbound_peer_ws(
        self,
        ws: WebSocket,
        device_id: str,
        token: str,
        device_name: str,
        device_category: DeviceCategory,
        host: str,
        port: int,
        capabilities: list[str],
    ) -> None:
        if not self.security.is_device_authorized(device_id, token):
            await ws.close(code=4001, reason="Unauthorized device")
            return

        await ws.accept()
        self.inbound_peers[device_id] = ws
        self.devices[device_id] = DeviceInfo(
            device_id=device_id,
            device_name=device_name,
            device_category=device_category,
            host=host,
            port=port,
            online=True,
            is_self=False,
            can_receive_workflow_b="browser_receiver" not in capabilities,
            last_seen=time.time(),
            capabilities=capabilities,
        )
        self._log("info", f"Peer connected: {device_name} ({device_category.value})")
        await self._broadcast_devices_sync()
        await self.sync_pending_registry_to_ecosystem()

        try:
            while True:
                raw = await ws.receive_text()
                msg = json.loads(raw)
                await self._process_peer_message(msg, from_device_id=device_id)
        except Exception:
            await self.handle_peer_disconnect(device_id)

    async def handle_peer_disconnect(self, device_id: str) -> None:
        self.inbound_peers.pop(device_id, None)
        stale_routes = [k for k, via in self._peer_routes.items() if via == device_id]
        for k in stale_routes:
            self._peer_routes.pop(k, None)
        dev = self.devices.get(device_id)
        if dev is not None:
            dev.online = False
            dev.last_seen = time.time()
            self._log("warning", f"Peer disconnected: {dev.device_name}")
        await self._broadcast_devices_sync()

    async def connect_to_remote_hub(self, host: str, port: int) -> None:
        self._outbound_target = (host, port)
        if self._outbound_task and not self._outbound_task.done():
            self._outbound_task.cancel()
            try:
                await self._outbound_task
            except asyncio.CancelledError:
                pass
        self._outbound_task = asyncio.create_task(self._outbound_hub_loop(host, port))

    async def disconnect_remote_hub(self) -> None:
        self._outbound_target = None
        if self._outbound_task:
            self._outbound_task.cancel()
            try:
                await self._outbound_task
            except asyncio.CancelledError:
                pass
            self._outbound_task = None
        if self._outbound_ws:
            try:
                await self._outbound_ws.close()
            except Exception:
                pass
            self._outbound_ws = None

    async def _outbound_hub_loop(self, host: str, port: int) -> None:
        while self._outbound_target == (host, port):
            url = (
                f"ws://{host}:{port}/ws/peer"
                f"?device_id={self.security.device_id}"
                f"&token={self.security.host_token}"
                f"&device_name={self.security.device_name}"
                f"&device_category={self.security.device_category.value}"
                f"&host={self.discovery.lan_ip}"
                f"&port={self.http_port}"
            )
            try:
                async with websockets.connect(url, max_size=16 * 1024 * 1024) as ws:
                    self._outbound_ws = ws
                    self._log("info", f"Connected to AIRBRIDGE hub at {host}:{port}")
                    await self.sync_pending_registry_to_ecosystem()
                    await self._broadcast_devices_sync()
                    async for raw in ws:
                        msg = json.loads(raw)
                        await self._process_peer_message(msg, from_device_id="__hub__")
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._log("warning", f"Hub link to {host}:{port} interrupted: {exc}")
                self._outbound_ws = None
                await asyncio.sleep(2.0)

    def _dedupe_msg(self, msg: dict) -> bool:
        msg_id = msg.get("msg_id")
        if not msg_id:
            return True
        now = time.time()
        # Prune old ids
        stale = [k for k, t in self._seen_msg_ids.items() if (now - t) > 60.0]
        for k in stale:
            self._seen_msg_ids.pop(k, None)
        if msg_id in self._seen_msg_ids:
            return False
        self._seen_msg_ids[msg_id] = now
        return True

    async def _process_peer_message(self, msg: dict, from_device_id: str) -> None:
        mtype = msg.get("type")
        target_id = msg.get("target_device_id")

        # Relay point-to-point messages if addressed to another device
        if target_id and target_id != self.security.device_id:
            await self.send_to_peer(target_id, msg)
            return

        if mtype == "ECOSYSTEM_DEVICES_SYNC":
            if not self._dedupe_msg(msg):
                return
            for raw_dev in msg.get("devices", []):
                d = DeviceInfo(**raw_dev)
                if d.device_id == self.security.device_id:
                    continue
                d.is_self = False
                self.devices[d.device_id] = d
                if from_device_id != "__hub__" and d.device_id not in self.inbound_peers:
                    self._peer_routes[d.device_id] = from_device_id
            await self._broadcast_to_peers(msg, exclude_device_id=from_device_id)
            await self.broadcast_state_snapshot()
            return

        if mtype == "PENDING_REGISTRY_SYNC":
            if not self._dedupe_msg(msg):
                return
            items = [PendingScreenshotMeta(**i) for i in msg.get("items", [])]
            origin_id = msg.get("origin_device_id", "")
            if from_device_id != "__hub__" and origin_id and origin_id not in self.inbound_peers:
                self._peer_routes[origin_id] = from_device_id
            if msg.get("full_sync") and origin_id:
                self.sessions.reconcile_remote_pending(origin_id, items)
            else:
                self.sessions.upsert_remote_pending(items)
            for ev in self._pending_list_waiters:
                ev.set()
            await self._broadcast_to_peers(msg, exclude_device_id=from_device_id)
            await self.broadcast_state_snapshot()
            return

        if mtype == "LIST_PENDING_REQUEST":
            if not self._dedupe_msg(msg):
                return
            requester_id = msg.get("origin_device_id")
            if requester_id and requester_id != self.security.device_id:
                if from_device_id != "__hub__" and requester_id not in self.inbound_peers:
                    self._peer_routes[requester_id] = from_device_id
                items = [
                    m.model_dump()
                    for m in self.sessions.list_local_pending(for_device_id=requester_id)
                ]
                await self.send_to_peer(
                    requester_id,
                    {
                        "type": "PENDING_REGISTRY_SYNC",
                        "msg_id": uuid.uuid4().hex,
                        "origin_device_id": self.security.device_id,
                        "target_device_id": requester_id,
                        "session_id": self.security.session_id,
                        "full_sync": True,
                        "items": items,
                    },
                )
            await self._broadcast_to_peers(msg, exclude_device_id=from_device_id)
            return

        if mtype == "PULL_TRANSFER_REQUEST":
            transfer_id = msg["transfer_id"]
            requester_id = msg["requester_device_id"]
            requester_name = msg.get("requester_device_name", "Receiver PC")
            start_chunk = int(msg.get("resume_from_chunk", 0))
            max_chunks = msg.get("max_chunks_before_abort")
            asyncio.create_task(
                self._serve_pull_request(
                    transfer_id, requester_id, requester_name, start_chunk, max_chunks
                )
            )
            return

        if mtype == "WEBRTC_SIGNAL":
            # Forward to local UI so browser WebRTC PeerConnection completes handshake
            await self.broadcast_local_event("webrtc_signal", msg)
            return

        if mtype in {
            "TRANSFER_START",
            "TRANSFER_CHUNK",
            "TRANSFER_COMPLETE",
            "TRANSFER_INTERRUPTED",
            "TRANSFER_ACK",
        }:
            origin_id = msg.get("origin_device_id", "")
            sender_name = self.devices[origin_id].device_name if origin_id in self.devices else "Peer"
            await self.transfer_engine.handle_incoming_message(msg, sender_device_name=sender_name)
            if mtype == "TRANSFER_ACK":
                await self.sync_pending_registry_to_ecosystem()

    async def _serve_pull_request(
        self,
        transfer_id: str,
        requester_id: str,
        requester_name: str,
        start_chunk: int = 0,
        max_chunks_before_abort: Optional[int] = None,
    ) -> None:
        await self.transfer_engine.send_screenshot_to_target(
            transfer_id=transfer_id,
            target_device_id=requester_id,
            target_device_name=requester_name,
            workflow="workflow_b",
            start_chunk=start_chunk,
            max_chunks_before_abort=max_chunks_before_abort,
        )
        await self.sync_pending_registry_to_ecosystem()

    async def trigger_workflow_a_transfer(
        self, transfer_id: str, target_device_id: str
    ) -> tuple[bool, str]:
        dev = self.devices.get(target_device_id)
        if dev is None:
            return False, "Selected target device not found"
        if not dev.online:
            return False, f"{dev.device_name} is currently offline"
        ok, msg = await self.transfer_engine.send_screenshot_to_target(
            transfer_id=transfer_id,
            target_device_id=target_device_id,
            target_device_name=dev.device_name,
            workflow="workflow_a",
        )
        await self.sync_pending_registry_to_ecosystem()
        return ok, msg

    async def trigger_workflow_b_pull_all(
        self,
        timeout_per_file: float = 20.0,
        max_chunks_before_abort: Optional[int] = None,
    ) -> dict:
        """
        Universal Workflow B receiver activation:
        Discovers ALL pending screenshots across the authenticated ecosystem and
        pulls every unacknowledged screenshot in capture order.
        """
        async with self._pull_lock:
            waiter = asyncio.Event()
            self._pending_list_waiters.append(waiter)
            try:
                await self._broadcast_to_peers(
                    {
                        "type": "LIST_PENDING_REQUEST",
                        "msg_id": uuid.uuid4().hex,
                        "origin_device_id": self.security.device_id,
                    }
                )
                try:
                    await asyncio.wait_for(waiter.wait(), timeout=0.6)
                    # Give any additional online peers a brief window to reply too
                    if len([d for d in self.devices.values() if not d.is_self and d.online and d.can_receive_workflow_b]) > 1:
                        await asyncio.sleep(0.15)
                except asyncio.TimeoutError:
                    pass
            finally:
                if waiter in self._pending_list_waiters:
                    self._pending_list_waiters.remove(waiter)

            pending_items = self.sessions.list_remote_pending()
            if not pending_items:
                msg = "No pending screenshots available in the authenticated ecosystem."
                await self.broadcast_local_event(
                    "workflow_b_status",
                    {"status": "empty", "count": 0, "message": msg},
                )
                return {"status": "empty", "received": [], "failed": [], "message": msg}

            await self.broadcast_local_event(
                "workflow_b_status",
                {
                    "status": "receiving",
                    "count": len(pending_items),
                    "message": f"Retrieving {len(pending_items)} pending screenshot(s)...",
                },
            )

            received: list[str] = []
            failed: list[dict] = []

            for meta in pending_items:
                if self.sessions.is_already_received(meta.transfer_id):
                    continue
                fut = self.transfer_engine.create_pull_waiter(meta.transfer_id)
                resume_chunk = self.transfer_engine.get_resume_chunk_index(meta.transfer_id)
                req = {
                    "type": "PULL_TRANSFER_REQUEST",
                    "origin_device_id": self.security.device_id,
                    "target_device_id": meta.source_device_id,
                    "transfer_id": meta.transfer_id,
                    "requester_device_id": self.security.device_id,
                    "requester_device_name": self.security.device_name,
                    "resume_from_chunk": resume_chunk,
                    "max_chunks_before_abort": max_chunks_before_abort,
                }
                sent = await self.send_to_peer(meta.source_device_id, req)
                if not sent:
                    self.transfer_engine.clear_pull_waiter(meta.transfer_id)
                    failed.append(
                        {"transfer_id": meta.transfer_id, "error": "Source PC unreachable"}
                    )
                    continue
                try:
                    ok, detail = await asyncio.wait_for(fut, timeout=timeout_per_file)
                    if ok:
                        received.append(meta.transfer_id)
                    else:
                        failed.append({"transfer_id": meta.transfer_id, "error": detail})
                except asyncio.TimeoutError:
                    self.transfer_engine.clear_pull_waiter(meta.transfer_id)
                    failed.append({"transfer_id": meta.transfer_id, "error": "Transfer timed out"})

            status = "completed" if not failed else ("partial" if received else "failed")
            summary = f"Received {len(received)} screenshot(s)" + (
                f", {len(failed)} pending retry" if failed else ""
            )
            await self.broadcast_local_event(
                "workflow_b_status",
                {
                    "status": status,
                    "received_count": len(received),
                    "failed_count": len(failed),
                    "message": summary,
                },
            )
            await self.broadcast_state_snapshot()
            return {
                "status": status,
                "received": received,
                "failed": failed,
                "message": summary,
            }
