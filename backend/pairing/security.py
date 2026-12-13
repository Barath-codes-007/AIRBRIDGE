from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import secrets
import time
import uuid
from pathlib import Path
from typing import Optional

import psutil
import qrcode
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backend.models import DeviceCategory


def detect_local_device_category(override: str = "auto") -> DeviceCategory:
    if override != "auto":
        try:
            return DeviceCategory(override)
        except ValueError:
            pass
    try:
        battery = psutil.sensors_battery()
        if battery is not None:
            return DeviceCategory.LAPTOP
    except Exception:
        pass
    return DeviceCategory.DESKTOP_PC


def detect_category_from_user_agent(
    user_agent: str, screen_width: Optional[int] = None
) -> DeviceCategory:
    ua = (user_agent or "").lower()
    if "ipad" in ua or "tablet" in ua or ("android" in ua and "mobile" not in ua):
        return DeviceCategory.TABLET
    if "iphone" in ua or "mobile" in ua or "android" in ua:
        if screen_width is not None and screen_width >= 768:
            return DeviceCategory.TABLET
        return DeviceCategory.SMARTPHONE
    if "macintosh" in ua or "windows" in ua or "linux" in ua:
        if screen_width is not None and screen_width <= 600:
            return DeviceCategory.SMARTPHONE
        return DeviceCategory.LAPTOP
    return DeviceCategory.SMARTPHONE


class PairingSecurityManager:
    """Manages device identity, pairing codes, QR generation, signed tokens, and AES-GCM encryption."""

    PAIRING_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

    def __init__(self, data_dir: Path, device_name: str, category_override: str = "auto") -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.identity_path = self.data_dir / "device_identity.json"
        self.paired_path = self.data_dir / "paired_devices.json"
        self.session_path = self.data_dir / "session_state.json"

        self.device_id, self.device_secret = self._load_or_create_identity()
        self.device_name = device_name
        self.device_category = detect_local_device_category(category_override)

        # Ecosystem session state (persisted across restarts for reliable reconnection)
        self.session_id: str = f"sess-{uuid.uuid4().hex[:12]}"
        self.session_key: bytes = AESGCM.generate_key(bit_length=256)
        self.pairing_code: str = self._generate_pairing_code()
        self.pairing_expires_at: float = time.time() + 3600.0
        self.paired_devices: dict[str, dict] = self._load_paired_devices()
        # Tokens issued for this session (device_id -> token)
        self.issued_tokens: dict[str, str] = {}
        self.host_token: str = self.issue_device_token(self.device_id)
        self._load_or_save_session()

    def _load_or_create_identity(self) -> tuple[str, bytes]:
        if self.identity_path.exists():
            try:
                data = json.loads(self.identity_path.read_text(encoding="utf-8"))
                return data["device_id"], base64.b64decode(data["device_secret_b64"])
            except Exception:
                pass
        device_id = f"dev-{uuid.uuid4().hex[:12]}"
        secret_bytes = secrets.token_bytes(32)
        self.identity_path.write_text(
            json.dumps(
                {
                    "device_id": device_id,
                    "device_secret_b64": base64.b64encode(secret_bytes).decode("ascii"),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return device_id, secret_bytes

    def _load_paired_devices(self) -> dict[str, dict]:
        if not self.paired_path.exists():
            return {}
        try:
            data = json.loads(self.paired_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return {}

    def _save_paired_devices(self) -> None:
        self.paired_path.write_text(
            json.dumps(self.paired_devices, indent=2), encoding="utf-8"
        )

    def _load_or_save_session(self) -> None:
        if self.session_path.exists():
            try:
                data = json.loads(self.session_path.read_text(encoding="utf-8"))
                self.session_id = data["session_id"]
                self.session_key = base64.b64decode(data["session_key_b64"])
                self.host_token = data.get("host_token") or self.issue_device_token(self.device_id)
                self.issued_tokens[self.device_id] = self.host_token
                return
            except Exception:
                pass
        self._save_session()

    def _save_session(self) -> None:
        self.session_path.write_text(
            json.dumps(
                {
                    "session_id": self.session_id,
                    "session_key_b64": self.session_key_b64,
                    "host_token": self.host_token,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    def reset_session(self) -> None:
        self.session_id = f"sess-{uuid.uuid4().hex[:12]}"
        self.session_key = AESGCM.generate_key(bit_length=256)
        self.pairing_code = self._generate_pairing_code()
        self.pairing_expires_at = time.time() + 3600.0
        self.paired_devices.clear()
        self.issued_tokens.clear()
        self.host_token = self.issue_device_token(self.device_id)
        self._save_paired_devices()
        self._save_session()

    def _generate_pairing_code(self, length: int = 6) -> str:
        return "".join(secrets.choice(self.PAIRING_ALPHABET) for _ in range(length))

    def rotate_pairing_code(self, ttl_seconds: float = 3600.0) -> str:
        self.pairing_code = self._generate_pairing_code()
        self.pairing_expires_at = time.time() + ttl_seconds
        return self.pairing_code

    @property
    def session_key_b64(self) -> str:
        return base64.b64encode(self.session_key).decode("ascii")

    def adopt_session(self, session_id: str, session_key_b64: str, host_token: str) -> None:
        """Adopt an existing ecosystem session after pairing with a remote hub."""
        self.session_id = session_id
        self.session_key = base64.b64decode(session_key_b64)
        self.host_token = host_token
        self.issued_tokens[self.device_id] = host_token
        self._save_session()

    def issue_device_token(self, device_id: str) -> str:
        ts = str(int(time.time()))
        msg = f"{self.session_id}:{device_id}:{ts}".encode("utf-8")
        sig = hmac.new(self.session_key, msg, hashlib.sha256).hexdigest()
        token = base64.urlsafe_b64encode(
            f"{self.session_id}:{device_id}:{ts}:{sig}".encode("utf-8")
        ).decode("ascii")
        self.issued_tokens[device_id] = token
        return token

    def verify_device_token(self, token: Optional[str]) -> Optional[str]:
        """Verify HMAC-signed session token and return authenticated device_id or None."""
        if not token:
            return None
        try:
            decoded = base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8")
            session_id, device_id, ts, sig = decoded.split(":", 3)
            if session_id != self.session_id:
                return None
            msg = f"{session_id}:{device_id}:{ts}".encode("utf-8")
            expected = hmac.new(self.session_key, msg, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sig, expected):
                return None
            return device_id
        except Exception:
            return None

    def authorize_pairing_request(
        self,
        code: str,
        remote_device_id: str,
        remote_device_name: str,
        remote_category: DeviceCategory,
        remote_host: str,
        remote_port: int,
    ) -> Optional[dict]:
        """Validate pairing code and register device as paired in this session."""
        if time.time() > self.pairing_expires_at:
            return None
        clean_code = (code or "").strip().upper()
        if not hmac.compare_digest(clean_code, self.pairing_code):
            return None

        token = self.issue_device_token(remote_device_id)
        record = {
            "device_id": remote_device_id,
            "device_name": remote_device_name,
            "device_category": remote_category.value,
            "host": remote_host,
            "port": remote_port,
            "paired_at": time.time(),
            "session_id": self.session_id,
        }
        self.paired_devices[remote_device_id] = record
        self._save_paired_devices()
        return {
            "session_id": self.session_id,
            "session_key_b64": self.session_key_b64,
            "device_token": token,
            "host_device": {
                "device_id": self.device_id,
                "device_name": self.device_name,
                "device_category": self.device_category.value,
            },
        }

    def register_trusted_peer(
        self,
        device_id: str,
        device_name: str,
        device_category: DeviceCategory,
        host: str,
        port: int,
    ) -> None:
        self.paired_devices[device_id] = {
            "device_id": device_id,
            "device_name": device_name,
            "device_category": device_category.value,
            "host": host,
            "port": port,
            "paired_at": time.time(),
            "session_id": self.session_id,
        }
        self._save_paired_devices()

    def unpair_device(self, device_id: str) -> bool:
        removed = self.paired_devices.pop(device_id, None) is not None
        self.issued_tokens.pop(device_id, None)
        if removed:
            self._save_paired_devices()
        return removed

    def is_device_authorized(self, device_id: str, token: Optional[str]) -> bool:
        verified = self.verify_device_token(token)
        if verified is None or verified != device_id:
            return False
        return device_id == self.device_id or device_id in self.paired_devices

    def encrypt_bytes(self, plaintext: bytes, aad: bytes = b"") -> bytes:
        """Encrypt bytes using AES-256-GCM; output format = 12-byte nonce || ciphertext+tag."""
        aesgcm = AESGCM(self.session_key)
        nonce = os.urandom(12)
        ct = aesgcm.encrypt(nonce, plaintext, aad)
        return nonce + ct

    def decrypt_bytes(self, payload: bytes, aad: bytes = b"") -> bytes:
        if len(payload) < 13:
            raise ValueError("Encrypted payload too short")
        nonce = payload[:12]
        ct = payload[12:]
        aesgcm = AESGCM(self.session_key)
        return aesgcm.decrypt(nonce, ct, aad)

    @staticmethod
    def generate_qr_data_url(text: str) -> str:
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=8,
            border=2,
        )
        qr.add_data(text)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#e2e8f0", back_color="#070d1f")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/png;base64,{b64}"
