from __future__ import annotations

import asyncio
import base64
import hashlib
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable, Optional

from backend.capture.screenshot import ScreenshotCapturer
from backend.models import PendingScreenshotMeta, TransferProgressEvent, TransferStatus
from backend.pairing.security import PairingSecurityManager
from backend.transfers.session_manager import TransferSessionManager


@dataclass
class IncomingAssembly:
    transfer_id: str
    capture_index: int
    filename: str
    source_device_id: str
    source_device_name: str
    workflow: str
    total_bytes: int
    total_chunks: int
    expected_sha256: str
    chunks: dict[int, bytes] = field(default_factory=dict)
    bytes_received: int = 0
    started_at: float = field(default_factory=time.time)


class EncryptedTransferEngine:
    """
    Handles AES-256-GCM encrypted, chunked screenshot transfers (Workflow A push
    and Workflow B pull-all), SHA-256 integrity verification, duplicate
    prevention, and interrupted-transfer resume/retry.
    """

    def __init__(
        self,
        security: PairingSecurityManager,
        sessions: TransferSessionManager,
        receive_dir: Path,
        chunk_size: int = 65536,
        send_to_peer_cb: Optional[Callable[[str, dict], Awaitable[bool]]] = None,
        broadcast_local_cb: Optional[Callable[[str, dict], Awaitable[None]]] = None,
        log_cb: Optional[Callable[[str, str, str], None]] = None,
    ) -> None:
        self.security = security
        self.sessions = sessions
        self.receive_dir = receive_dir
        self.receive_dir.mkdir(parents=True, exist_ok=True)
        self.chunk_size = chunk_size
        self._send_to_peer = send_to_peer_cb
        self._broadcast_local = broadcast_local_cb
        self._log = log_cb

        self._incoming: dict[str, IncomingAssembly] = {}
        self._received_files: list[dict] = []
        self._active_pulls: dict[str, asyncio.Future] = {}
        self._active_workflows: dict[tuple[str, str], str] = {}
        self._chunk_delay_seconds: float = 0.0  # Optional throttle hook for testing interruption
        self._received_index_path = self.security.data_dir / "received_index.json"
        self._load_received_index()

    def _load_received_index(self) -> None:
        if not self._received_index_path.exists():
            return
        try:
            import json
            raw = json.loads(self._received_index_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                self._received_files = [
                    r for r in raw if isinstance(r, dict) and Path(r.get("saved_path", "")).exists()
                ][:100]
        except Exception:
            pass

    def _save_received_index(self) -> None:
        try:
            import json
            self._received_index_path.write_text(
                json.dumps(self._received_files[:100], indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    def set_callbacks(
        self,
        send_to_peer_cb: Callable[[str, dict], Awaitable[bool]],
        broadcast_local_cb: Callable[[str, dict], Awaitable[None]],
        log_cb: Optional[Callable[[str, str, str], None]] = None,
    ) -> None:
        self._send_to_peer = send_to_peer_cb
        self._broadcast_local = broadcast_local_cb
        self._log = log_cb

    def _emit_log(self, level: str, msg: str) -> None:
        if self._log:
            self._log(level, "transfer_engine", msg)

    async def _emit_progress(self, event: TransferProgressEvent, is_incoming: bool) -> None:
        self.sessions.record_history(event)
        if self._broadcast_local:
            event_name = "incoming_transfer" if is_incoming else "outgoing_transfer"
            await self._broadcast_local(event_name, event.model_dump())

    async def send_screenshot_to_target(
        self,
        transfer_id: str,
        target_device_id: str,
        target_device_name: str,
        workflow: str = "workflow_a",
        start_chunk: int = 0,
        max_chunks_before_abort: Optional[int] = None,
    ) -> tuple[bool, str]:
        """
        Stream an encrypted screenshot in chunks to target_device_id.
        Supports resuming from `start_chunk` after a network failure.
        """
        if self._send_to_peer is None:
            return False, "Transport callback not configured"

        payload_tuple = self.sessions.get_local_payload(transfer_id)
        if payload_tuple is None:
            return False, "Screenshot not found in pending queue or expired"

        meta, raw_bytes = payload_tuple
        locked_meta = self.sessions.begin_transfer(transfer_id, target_device_id)
        if locked_meta is None:
            return False, "Transfer already acknowledged or currently in flight"
        self._active_workflows[(transfer_id, target_device_id)] = workflow

        total_bytes = len(raw_bytes)
        total_chunks = max(1, (total_bytes + self.chunk_size - 1) // self.chunk_size)
        safe_start = max(0, min(start_chunk, total_chunks))

        start_msg = {
            "type": "TRANSFER_START",
            "origin_device_id": self.security.device_id,
            "target_device_id": target_device_id,
            "transfer_id": transfer_id,
            "capture_index": meta.capture_index,
            "filename": meta.filename,
            "source_device_id": self.security.device_id,
            "source_device_name": self.security.device_name,
            "workflow": workflow,
            "total_bytes": total_bytes,
            "total_chunks": total_chunks,
            "start_chunk": safe_start,
            "sha256": meta.sha256,
            "thumbnail_b64": meta.thumbnail_b64,
            "session_id": self.security.session_id,
        }
        if not await self._send_to_peer(target_device_id, start_msg):
            err = f"Target device {target_device_name} is unreachable"
            self.sessions.mark_transfer_failed(transfer_id, target_device_id, err)
            await self._emit_progress(
                TransferProgressEvent(
                    transfer_id=transfer_id,
                    capture_index=meta.capture_index,
                    filename=meta.filename,
                    source_device_id=self.security.device_id,
                    source_device_name=self.security.device_name,
                    target_device_id=target_device_id,
                    target_device_name=target_device_name,
                    workflow=workflow,  # type: ignore[arg-type]
                    status=TransferStatus.FAILED,
                    bytes_transferred=0,
                    total_bytes=total_bytes,
                    progress_pct=0.0,
                    sha256=meta.sha256,
                    error=err,
                    timestamp=time.time(),
                ),
                is_incoming=False,
            )
            return False, err

        sent_bytes = safe_start * self.chunk_size
        chunks_sent_this_call = 0
        for idx in range(safe_start, total_chunks):
            if max_chunks_before_abort is not None and chunks_sent_this_call >= max_chunks_before_abort:
                err = "Simulated or detected connection interruption mid-transfer"
                self.sessions.mark_transfer_failed(transfer_id, target_device_id, err)
                await self._send_to_peer(
                    target_device_id,
                    {
                        "type": "TRANSFER_INTERRUPTED",
                        "origin_device_id": self.security.device_id,
                        "target_device_id": target_device_id,
                        "transfer_id": transfer_id,
                        "error": err,
                    },
                )
                return False, err

            chunk = raw_bytes[idx * self.chunk_size : (idx + 1) * self.chunk_size]
            aad = f"{transfer_id}:{idx}".encode("utf-8")
            encrypted_chunk = self.security.encrypt_bytes(chunk, aad=aad)
            chunk_msg = {
                "type": "TRANSFER_CHUNK",
                "origin_device_id": self.security.device_id,
                "target_device_id": target_device_id,
                "transfer_id": transfer_id,
                "chunk_index": idx,
                "total_chunks": total_chunks,
                "raw_size": len(chunk),
                "payload_b64": base64.b64encode(encrypted_chunk).decode("ascii"),
            }
            ok = await self._send_to_peer(target_device_id, chunk_msg)
            if not ok:
                err = f"Connection lost to {target_device_name} during chunk {idx + 1}/{total_chunks}"
                self.sessions.mark_transfer_failed(transfer_id, target_device_id, err)
                await self._emit_progress(
                    TransferProgressEvent(
                        transfer_id=transfer_id,
                        capture_index=meta.capture_index,
                        filename=meta.filename,
                        source_device_id=self.security.device_id,
                        source_device_name=self.security.device_name,
                        target_device_id=target_device_id,
                        target_device_name=target_device_name,
                        workflow=workflow,  # type: ignore[arg-type]
                        status=TransferStatus.FAILED,
                        bytes_transferred=sent_bytes,
                        total_bytes=total_bytes,
                        progress_pct=round((sent_bytes / max(1, total_bytes)) * 100.0, 1),
                        sha256=meta.sha256,
                        error=err,
                        timestamp=time.time(),
                    ),
                    is_incoming=False,
                )
                return False, err

            chunks_sent_this_call += 1
            sent_bytes = min(total_bytes, sent_bytes + len(chunk))
            await self._emit_progress(
                TransferProgressEvent(
                    transfer_id=transfer_id,
                    capture_index=meta.capture_index,
                    filename=meta.filename,
                    source_device_id=self.security.device_id,
                    source_device_name=self.security.device_name,
                    target_device_id=target_device_id,
                    target_device_name=target_device_name,
                    workflow=workflow,  # type: ignore[arg-type]
                    status=TransferStatus.TRANSFERRING,
                    bytes_transferred=sent_bytes,
                    total_bytes=total_bytes,
                    progress_pct=round((sent_bytes / max(1, total_bytes)) * 100.0, 1),
                    sha256=meta.sha256,
                    timestamp=time.time(),
                ),
                is_incoming=False,
            )
            if self._chunk_delay_seconds > 0:
                await asyncio.sleep(self._chunk_delay_seconds)

        complete_msg = {
            "type": "TRANSFER_COMPLETE",
            "origin_device_id": self.security.device_id,
            "target_device_id": target_device_id,
            "transfer_id": transfer_id,
            "sha256": meta.sha256,
        }
        if not await self._send_to_peer(target_device_id, complete_msg):
            err = f"Failed to send completion frame to {target_device_name}"
            self.sessions.mark_transfer_failed(transfer_id, target_device_id, err)
            return False, err

        self._emit_log("info", f"Sent {meta.filename} ({total_bytes} bytes) to {target_device_name}")
        return True, "Transfer stream completed, awaiting receiver acknowledgement"

    async def handle_incoming_message(self, msg: dict, sender_device_name: str = "Remote Device") -> None:
        mtype = msg.get("type")
        if mtype == "TRANSFER_START":
            await self._on_transfer_start(msg)
        elif mtype == "TRANSFER_CHUNK":
            await self._on_transfer_chunk(msg)
        elif mtype == "TRANSFER_COMPLETE":
            await self._on_transfer_complete(msg)
        elif mtype == "TRANSFER_INTERRUPTED":
            await self._on_transfer_interrupted(msg)
        elif mtype == "TRANSFER_ACK":
            await self._on_transfer_ack(msg, sender_device_name)

    async def _on_transfer_start(self, msg: dict) -> None:
        transfer_id = msg["transfer_id"]
        if self.sessions.is_already_received(transfer_id):
            # Idempotent ACK so sender clears queue without duplicate save
            if self._send_to_peer:
                await self._send_to_peer(
                    msg["source_device_id"],
                    {
                        "type": "TRANSFER_ACK",
                        "origin_device_id": self.security.device_id,
                        "target_device_id": msg["source_device_id"],
                        "transfer_id": transfer_id,
                        "receiver_device_id": self.security.device_id,
                        "receiver_device_name": self.security.device_name,
                        "sha256": msg["sha256"],
                        "ok": True,
                    },
                )
            return

        existing = self._incoming.get(transfer_id)
        start_chunk = int(msg.get("start_chunk", 0))
        if existing and start_chunk > 0:
            assembly = existing
        else:
            assembly = IncomingAssembly(
                transfer_id=transfer_id,
                capture_index=int(msg.get("capture_index", 0)),
                filename=msg["filename"],
                source_device_id=msg["source_device_id"],
                source_device_name=msg.get("source_device_name", "Sender"),
                workflow=msg.get("workflow", "workflow_a"),
                total_bytes=int(msg["total_bytes"]),
                total_chunks=int(msg["total_chunks"]),
                expected_sha256=msg["sha256"],
            )
            self._incoming[transfer_id] = assembly

        await self._emit_progress(
            TransferProgressEvent(
                transfer_id=transfer_id,
                capture_index=assembly.capture_index,
                filename=assembly.filename,
                source_device_id=assembly.source_device_id,
                source_device_name=assembly.source_device_name,
                target_device_id=self.security.device_id,
                target_device_name=self.security.device_name,
                workflow=assembly.workflow,  # type: ignore[arg-type]
                status=TransferStatus.TRANSFERRING,
                bytes_transferred=assembly.bytes_received,
                total_bytes=assembly.total_bytes,
                progress_pct=round(
                    (assembly.bytes_received / max(1, assembly.total_bytes)) * 100.0, 1
                ),
                sha256=assembly.expected_sha256,
                preview_b64=msg.get("thumbnail_b64"),
                timestamp=time.time(),
            ),
            is_incoming=True,
        )

    async def _on_transfer_chunk(self, msg: dict) -> None:
        transfer_id = msg["transfer_id"]
        assembly = self._incoming.get(transfer_id)
        if assembly is None:
            return
        idx = int(msg["chunk_index"])
        aad = f"{transfer_id}:{idx}".encode("utf-8")
        try:
            encrypted = base64.b64decode(msg["payload_b64"])
            plaintext = self.security.decrypt_bytes(encrypted, aad=aad)
        except Exception as exc:
            self._emit_log("error", f"Decryption failed for {transfer_id} chunk {idx}: {exc}")
            return

        if idx not in assembly.chunks:
            assembly.chunks[idx] = plaintext
            assembly.bytes_received = sum(len(c) for c in assembly.chunks.values())

        await self._emit_progress(
            TransferProgressEvent(
                transfer_id=transfer_id,
                capture_index=assembly.capture_index,
                filename=assembly.filename,
                source_device_id=assembly.source_device_id,
                source_device_name=assembly.source_device_name,
                target_device_id=self.security.device_id,
                target_device_name=self.security.device_name,
                workflow=assembly.workflow,  # type: ignore[arg-type]
                status=TransferStatus.TRANSFERRING,
                bytes_transferred=assembly.bytes_received,
                total_bytes=assembly.total_bytes,
                progress_pct=round(
                    min(99.5, (assembly.bytes_received / max(1, assembly.total_bytes)) * 100.0),
                    1,
                ),
                sha256=assembly.expected_sha256,
                timestamp=time.time(),
            ),
            is_incoming=True,
        )

    async def _on_transfer_interrupted(self, msg: dict) -> None:
        transfer_id = msg["transfer_id"]
        assembly = self._incoming.get(transfer_id)
        err = msg.get("error", "Transfer interrupted")
        if assembly:
            await self._emit_progress(
                TransferProgressEvent(
                    transfer_id=transfer_id,
                    capture_index=assembly.capture_index,
                    filename=assembly.filename,
                    source_device_id=assembly.source_device_id,
                    source_device_name=assembly.source_device_name,
                    target_device_id=self.security.device_id,
                    target_device_name=self.security.device_name,
                    workflow=assembly.workflow,  # type: ignore[arg-type]
                    status=TransferStatus.FAILED,
                    bytes_transferred=assembly.bytes_received,
                    total_bytes=assembly.total_bytes,
                    progress_pct=round(
                        (assembly.bytes_received / max(1, assembly.total_bytes)) * 100.0, 1
                    ),
                    sha256=assembly.expected_sha256,
                    error=err,
                    timestamp=time.time(),
                ),
                is_incoming=True,
            )
        fut = self._active_pulls.get(transfer_id)
        if fut and not fut.done():
            fut.set_result((False, err))

    async def _on_transfer_complete(self, msg: dict) -> None:
        transfer_id = msg["transfer_id"]
        assembly = self._incoming.get(transfer_id)
        if assembly is None:
            return

        if len(assembly.chunks) != assembly.total_chunks:
            err = f"Incomplete chunks ({len(assembly.chunks)}/{assembly.total_chunks})"
            await self._notify_ack(assembly.source_device_id, transfer_id, "", False, err)
            fut = self._active_pulls.get(transfer_id)
            if fut and not fut.done():
                fut.set_result((False, err))
            return

        assembled = b"".join(assembly.chunks[i] for i in range(assembly.total_chunks))
        actual_sha256 = hashlib.sha256(assembled).hexdigest()
        if actual_sha256 != assembly.expected_sha256:
            err = "SHA-256 integrity check failed"
            self._incoming.pop(transfer_id, None)
            await self._notify_ack(assembly.source_device_id, transfer_id, actual_sha256, False, err)
            await self._emit_progress(
                TransferProgressEvent(
                    transfer_id=transfer_id,
                    capture_index=assembly.capture_index,
                    filename=assembly.filename,
                    source_device_id=assembly.source_device_id,
                    source_device_name=assembly.source_device_name,
                    target_device_id=self.security.device_id,
                    target_device_name=self.security.device_name,
                    workflow=assembly.workflow,  # type: ignore[arg-type]
                    status=TransferStatus.FAILED,
                    bytes_transferred=len(assembled),
                    total_bytes=assembly.total_bytes,
                    progress_pct=0.0,
                    sha256=assembly.expected_sha256,
                    verified=False,
                    error=err,
                    timestamp=time.time(),
                ),
                is_incoming=True,
            )
            fut = self._active_pulls.get(transfer_id)
            if fut and not fut.done():
                fut.set_result((False, err))
            return

        # Integrity verified: save actual received image bytes to receive_dir
        save_path = self.receive_dir / assembly.filename
        if save_path.exists():
            stem = save_path.stem
            suffix = save_path.suffix or ".png"
            save_path = self.receive_dir / f"{stem}_{transfer_id[:6]}{suffix}"
        save_path.write_bytes(assembled)
        self._incoming.pop(transfer_id, None)
        self.sessions.mark_local_received_ack(transfer_id)

        try:
            preview_b64 = ScreenshotCapturer.make_thumbnail_from_bytes(assembled, max_width=480)
        except Exception:
            preview_b64 = None

        record = {
            "transfer_id": transfer_id,
            "filename": save_path.name,
            "saved_path": str(save_path),
            "source_device_id": assembly.source_device_id,
            "source_device_name": assembly.source_device_name,
            "size_bytes": len(assembled),
            "sha256": actual_sha256,
            "received_at": time.time(),
            "preview_b64": preview_b64,
        }
        self._received_files.insert(0, record)
        self._received_files = self._received_files[:100]
        self._save_received_index()

        await self._notify_ack(
            assembly.source_device_id,
            transfer_id,
            actual_sha256,
            True,
            "Verified",
            workflow=assembly.workflow,
        )
        await self._emit_progress(
            TransferProgressEvent(
                transfer_id=transfer_id,
                capture_index=assembly.capture_index,
                filename=assembly.filename,
                source_device_id=assembly.source_device_id,
                source_device_name=assembly.source_device_name,
                target_device_id=self.security.device_id,
                target_device_name=self.security.device_name,
                workflow=assembly.workflow,  # type: ignore[arg-type]
                status=TransferStatus.DELIVERED,
                bytes_transferred=len(assembled),
                total_bytes=assembly.total_bytes,
                progress_pct=100.0,
                sha256=actual_sha256,
                verified=True,
                saved_path=str(save_path),
                preview_b64=preview_b64,
                timestamp=time.time(),
            ),
            is_incoming=True,
        )
        self._emit_log(
            "info",
            f"Received & verified {assembly.filename} from {assembly.source_device_name}",
        )
        fut = self._active_pulls.get(transfer_id)
        if fut and not fut.done():
            fut.set_result((True, str(save_path)))

    async def _notify_ack(
        self,
        source_device_id: str,
        transfer_id: str,
        sha256: str,
        ok: bool,
        message: str,
        workflow: str = "workflow_a",
    ) -> None:
        if self._send_to_peer:
            await self._send_to_peer(
                source_device_id,
                {
                    "type": "TRANSFER_ACK",
                    "origin_device_id": self.security.device_id,
                    "target_device_id": source_device_id,
                    "transfer_id": transfer_id,
                    "receiver_device_id": self.security.device_id,
                    "receiver_device_name": self.security.device_name,
                    "sha256": sha256,
                    "ok": ok,
                    "message": message,
                    "workflow": workflow,
                },
            )

    async def _on_transfer_ack(self, msg: dict, sender_device_name: str) -> None:
        transfer_id = msg["transfer_id"]
        receiver_id = msg.get("receiver_device_id") or msg.get("origin_device_id")
        receiver_name = msg.get("receiver_device_name", sender_device_name)
        ok = bool(msg.get("ok", False))
        sha256 = msg.get("sha256", "")
        workflow = (
            msg.get("workflow")
            or self._active_workflows.pop((transfer_id, receiver_id), None)
            or "workflow_a"
        )

        if ok:
            payload_tuple = self.sessions.get_local_payload(transfer_id)
            meta = payload_tuple[0] if payload_tuple else None
            ack_ok, ack_msg = self.sessions.acknowledge_transfer(
                transfer_id=transfer_id,
                target_device_id=receiver_id,
                received_sha256=sha256,
                remove_from_pending=True,
            )
            if ack_ok and meta:
                await self._emit_progress(
                    TransferProgressEvent(
                        transfer_id=transfer_id,
                        capture_index=meta.capture_index,
                        filename=meta.filename,
                        source_device_id=self.security.device_id,
                        source_device_name=self.security.device_name,
                        target_device_id=receiver_id,
                        target_device_name=receiver_name,
                        workflow=workflow,  # type: ignore[arg-type]
                        status=TransferStatus.DELIVERED,
                        bytes_transferred=meta.size_bytes,
                        total_bytes=meta.size_bytes,
                        progress_pct=100.0,
                        sha256=meta.sha256,
                        verified=True,
                        timestamp=time.time(),
                    ),
                    is_incoming=False,
                )
            elif not ack_ok:
                self._emit_log("warning", f"ACK rejected for {transfer_id}: {ack_msg}")
        else:
            err = msg.get("message", "Receiver reported transfer failure")
            self.sessions.mark_transfer_failed(transfer_id, receiver_id, err)

    def get_resume_chunk_index(self, transfer_id: str) -> int:
        assembly = self._incoming.get(transfer_id)
        if not assembly:
            return 0
        # Return contiguous prefix of received chunks
        idx = 0
        while idx in assembly.chunks:
            idx += 1
        return idx

    def create_pull_waiter(self, transfer_id: str) -> asyncio.Future:
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        self._active_pulls[transfer_id] = fut
        return fut

    def clear_pull_waiter(self, transfer_id: str) -> None:
        self._active_pulls.pop(transfer_id, None)

    def list_received_files(self) -> list[dict]:
        return list(self._received_files)

    def get_received_file_path(self, transfer_id: str) -> Optional[Path]:
        for item in self._received_files:
            if item["transfer_id"] == transfer_id:
                p = Path(item["saved_path"])
                if p.exists():
                    return p
        return None
