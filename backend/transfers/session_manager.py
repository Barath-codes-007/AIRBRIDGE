from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from backend.models import (
    PendingScreenshotMeta,
    PopupState,
    TransferProgressEvent,
    TransferStatus,
)


class TransferSessionManager:
    """
    Manages the pending-transfer queue, popup lifecycle, acknowledgements,
    duplicate prevention, and transfer history.

    Critically: Popup visibility (default 5s) is completely decoupled from
    pending-transfer session lifetime (default 1800s).
    """

    def __init__(
        self,
        data_dir: Path,
        session_id: str,
        source_device_id: str,
        source_device_name: str,
        source_host: str,
        source_port: int,
        popup_duration_seconds: float = 10.0,
        session_ttl_seconds: float = 1800.0,
        max_pending: int = 50,
    ) -> None:
        self.data_dir = data_dir
        self.pending_dir = self.data_dir / "pending"
        self.pending_dir.mkdir(parents=True, exist_ok=True)
        self.registry_file = self.pending_dir / "registry.json"

        self.session_id = session_id
        self.source_device_id = source_device_id
        self.source_device_name = source_device_name
        self.source_host = source_host
        self.source_port = source_port

        self.popup_duration_seconds = popup_duration_seconds
        self.session_ttl_seconds = session_ttl_seconds
        self.max_pending = max_pending

        self._lock = threading.RLock()
        self._capture_counter = 0
        self._pending: dict[str, PendingScreenshotMeta] = {}
        self._remote_pending: dict[str, PendingScreenshotMeta] = {}
        self._history: list[TransferProgressEvent] = []
        self._acked_pairs: set[tuple[str, str]] = set()
        self._popup = PopupState(duration_seconds=popup_duration_seconds)

        self._load_persisted()

    def _load_persisted(self) -> None:
        if not self.registry_file.exists():
            return
        try:
            raw = json.loads(self.registry_file.read_text(encoding="utf-8"))
            self._capture_counter = int(raw.get("capture_counter", 0))
            for item in raw.get("pending", []):
                meta = PendingScreenshotMeta(**item)
                img_path = self._payload_path(meta.transfer_id)
                if img_path.exists() and meta.expires_at > time.time():
                    self._pending[meta.transfer_id] = meta
            for pair in raw.get("acked_pairs", []):
                if isinstance(pair, list) and len(pair) == 2:
                    self._acked_pairs.add((pair[0], pair[1]))
        except Exception:
            pass

    def _persist(self) -> None:
        payload = {
            "capture_counter": self._capture_counter,
            "pending": [m.model_dump() for m in self._pending.values()],
            "acked_pairs": [list(p) for p in list(self._acked_pairs)[-500:]],
        }
        self.registry_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def _payload_path(self, transfer_id: str) -> Path:
        return self.pending_dir / f"{transfer_id}.png"

    def update_identity(
        self, session_id: str, source_host: str, source_port: int, source_device_name: str
    ) -> None:
        with self._lock:
            self.session_id = session_id
            self.source_host = source_host
            self.source_port = source_port
            self.source_device_name = source_device_name

    def add_captured_screenshot(
        self,
        image_bytes: bytes,
        thumbnail_b64: str,
        width: int,
        height: int,
        sha256: str,
        mime_type: str = "image/png",
        now: Optional[float] = None,
    ) -> PendingScreenshotMeta:
        with self._lock:
            ts = now if now is not None else time.time()
            self._purge_expired_locked(ts)
            self._capture_counter += 1
            transfer_id = f"tr-{uuid.uuid4().hex[:12]}"
            filename = f"airbridge_{self._capture_counter:03d}_{int(ts)}.png"
            self._payload_path(transfer_id).write_bytes(image_bytes)

            meta = PendingScreenshotMeta(
                transfer_id=transfer_id,
                capture_index=self._capture_counter,
                session_id=self.session_id,
                source_device_id=self.source_device_id,
                source_device_name=self.source_device_name,
                source_host=self.source_host,
                source_port=self.source_port,
                filename=filename,
                mime_type=mime_type,
                size_bytes=len(image_bytes),
                width=width,
                height=height,
                sha256=sha256,
                thumbnail_b64=thumbnail_b64,
                created_at=ts,
                expires_at=ts + self.session_ttl_seconds,
                status=TransferStatus.PENDING,
            )
            self._pending[transfer_id] = meta

            # Enforce queue cap by dropping oldest only if exceeding max_pending
            if len(self._pending) > self.max_pending:
                ordered = sorted(self._pending.values(), key=lambda m: m.capture_index)
                for old in ordered[: len(self._pending) - self.max_pending]:
                    self._remove_pending_locked(old.transfer_id)

            # Popup state is strictly decoupled from pending queue lifetime
            self._popup = PopupState(
                visible=True,
                transfer_id=transfer_id,
                capture_index=self._capture_counter,
                thumbnail_b64=thumbnail_b64,
                started_at=ts,
                expires_at=ts + self.popup_duration_seconds,
                remaining_seconds=self.popup_duration_seconds,
                duration_seconds=self.popup_duration_seconds,
                activated_by_cursor=False,
            )
            self._persist()
            return meta

    def get_popup_state(self, now: Optional[float] = None) -> PopupState:
        with self._lock:
            ts = now if now is not None else time.time()
            if self._popup.visible and self._popup.expires_at is not None:
                rem = self._popup.expires_at - ts
                if rem <= 0.0:
                    # Dismiss popup ONLY; pending screenshots remain intact!
                    self._popup.visible = False
                    self._popup.remaining_seconds = 0.0
                else:
                    self._popup.remaining_seconds = round(rem, 3)
            return self._popup.model_copy()

    def activate_popup(self) -> Optional[str]:
        with self._lock:
            popup = self.get_popup_state()
            if not popup.visible:
                return None
            self._popup.activated_by_cursor = True
            self._popup.visible = False
            self._popup.remaining_seconds = 0.0
            return self._popup.transfer_id

    def dismiss_popup(self) -> None:
        with self._lock:
            self._popup.visible = False
            self._popup.remaining_seconds = 0.0

    def _purge_expired_locked(self, now: float) -> None:
        expired_ids = [
            tid for tid, meta in self._pending.items() if meta.expires_at <= now
        ]
        for tid in expired_ids:
            self._remove_pending_locked(tid)
        remote_expired = [
            tid for tid, meta in self._remote_pending.items() if meta.expires_at <= now
        ]
        for tid in remote_expired:
            self._remote_pending.pop(tid, None)

    def _remove_pending_locked(self, transfer_id: str) -> None:
        self._pending.pop(transfer_id, None)
        path = self._payload_path(transfer_id)
        if path.exists():
            try:
                path.unlink()
            except Exception:
                pass

    def list_local_pending(
        self,
        for_device_id: Optional[str] = None,
        now: Optional[float] = None,
    ) -> list[PendingScreenshotMeta]:
        with self._lock:
            ts = now if now is not None else time.time()
            self._purge_expired_locked(ts)
            items = sorted(self._pending.values(), key=lambda m: m.capture_index)
            if for_device_id is None:
                return [m.model_copy() for m in items]
            result = []
            for m in items:
                if (m.transfer_id, for_device_id) in self._acked_pairs:
                    continue
                if for_device_id in m.acked_by:
                    continue
                result.append(m.model_copy())
            return result

    def upsert_remote_pending(self, items: list[PendingScreenshotMeta]) -> None:
        with self._lock:
            now = time.time()
            for item in items:
                if item.source_device_id == self.source_device_id:
                    continue
                if (item.transfer_id, self.source_device_id) in self._acked_pairs:
                    continue
                if item.expires_at > now and item.status not in {
                    TransferStatus.CANCELLED,
                    TransferStatus.EXPIRED,
                    TransferStatus.DELIVERED,
                }:
                    self._remote_pending[item.transfer_id] = item
            self._purge_expired_locked(now)

    def reconcile_remote_pending(
        self, origin_device_id: str, items: list[PendingScreenshotMeta]
    ) -> None:
        """Replace remote pending cache for origin_device_id with its authoritative queue."""
        if not origin_device_id or origin_device_id == self.source_device_id:
            return
        with self._lock:
            now = time.time()
            incoming_ids = {item.transfer_id for item in items}
            stale_for_origin = [
                tid
                for tid, meta in self._remote_pending.items()
                if meta.source_device_id == origin_device_id and tid not in incoming_ids
            ]
            for tid in stale_for_origin:
                self._remote_pending.pop(tid, None)
            for item in items:
                if item.source_device_id == self.source_device_id:
                    continue
                if (item.transfer_id, self.source_device_id) in self._acked_pairs:
                    continue
                if item.expires_at > now and item.status not in {
                    TransferStatus.CANCELLED,
                    TransferStatus.EXPIRED,
                    TransferStatus.DELIVERED,
                }:
                    self._remote_pending[item.transfer_id] = item
            self._purge_expired_locked(now)

    def remove_remote_pending(self, transfer_id: str) -> None:
        with self._lock:
            self._remote_pending.pop(transfer_id, None)

    def list_remote_pending(self) -> list[PendingScreenshotMeta]:
        with self._lock:
            now = time.time()
            self._purge_expired_locked(now)
            items = [
                m.model_copy()
                for m in self._remote_pending.values()
                if (m.transfer_id, self.source_device_id) not in self._acked_pairs
            ]
            items.sort(key=lambda m: (m.created_at, m.capture_index))
            return items

    def get_local_payload(self, transfer_id: str) -> Optional[tuple[PendingScreenshotMeta, bytes]]:
        with self._lock:
            self._purge_expired_locked(time.time())
            meta = self._pending.get(transfer_id)
            if meta is None:
                return None
            path = self._payload_path(transfer_id)
            if not path.exists():
                return None
            return meta.model_copy(), path.read_bytes()

    def begin_transfer(
        self, transfer_id: str, target_device_id: str, lock_ttl: float = 20.0
    ) -> Optional[PendingScreenshotMeta]:
        with self._lock:
            now = time.time()
            self._purge_expired_locked(now)
            meta = self._pending.get(transfer_id)
            if meta is None:
                return None
            if (transfer_id, target_device_id) in self._acked_pairs:
                return None
            if target_device_id in meta.acked_by:
                return None
            active_at = meta.in_flight_to.get(target_device_id)
            if active_at is not None and (now - active_at) < lock_ttl:
                return None
            meta.in_flight_to[target_device_id] = now
            meta.status = TransferStatus.TRANSFERRING
            meta.last_error = None
            self._persist()
            return meta.model_copy()

    def mark_transfer_failed(
        self, transfer_id: str, target_device_id: str, error: str
    ) -> Optional[PendingScreenshotMeta]:
        with self._lock:
            meta = self._pending.get(transfer_id)
            if meta is None:
                return None
            meta.in_flight_to.pop(target_device_id, None)
            meta.status = TransferStatus.FAILED
            meta.last_error = error
            self._persist()
            return meta.model_copy()

    def acknowledge_transfer(
        self,
        transfer_id: str,
        target_device_id: str,
        received_sha256: str,
        remove_from_pending: bool = True,
    ) -> tuple[bool, str]:
        with self._lock:
            meta = self._pending.get(transfer_id)
            if meta is None:
                if (transfer_id, target_device_id) in self._acked_pairs:
                    return True, "Already acknowledged"
                return False, "Pending transfer not found or expired"
            if received_sha256 != meta.sha256:
                meta.in_flight_to.pop(target_device_id, None)
                meta.status = TransferStatus.FAILED
                meta.last_error = "SHA-256 integrity mismatch"
                self._persist()
                return False, "SHA-256 integrity mismatch"

            meta.in_flight_to.pop(target_device_id, None)
            if target_device_id not in meta.delivered_to:
                meta.delivered_to.append(target_device_id)
            if target_device_id not in meta.acked_by:
                meta.acked_by.append(target_device_id)
            self._acked_pairs.add((transfer_id, target_device_id))
            meta.status = TransferStatus.DELIVERED
            if remove_from_pending:
                self._remove_pending_locked(transfer_id)
            self._persist()
            return True, "Acknowledged"

    def mark_local_received_ack(self, transfer_id: str) -> None:
        with self._lock:
            self._acked_pairs.add((transfer_id, self.source_device_id))
            self._remote_pending.pop(transfer_id, None)
            self._persist()

    def is_already_received(self, transfer_id: str) -> bool:
        with self._lock:
            return (transfer_id, self.source_device_id) in self._acked_pairs

    def cancel_pending(self, transfer_id: str) -> bool:
        with self._lock:
            if transfer_id not in self._pending:
                return False
            self._remove_pending_locked(transfer_id)
            self._persist()
            return True

    def record_history(self, event: TransferProgressEvent) -> None:
        with self._lock:
            # Replace latest progress entry for same (transfer_id, target_device_id)
            for idx, existing in enumerate(self._history):
                if (
                    existing.transfer_id == event.transfer_id
                    and existing.target_device_id == event.target_device_id
                ):
                    self._history[idx] = event
                    return
            self._history.insert(0, event)
            if len(self._history) > 100:
                self._history = self._history[:100]

    def get_history(self) -> list[TransferProgressEvent]:
        with self._lock:
            return [e.model_copy() for e in self._history]
