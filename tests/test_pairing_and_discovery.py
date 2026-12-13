from __future__ import annotations

import pytest

from backend.models import DeviceCategory
from backend.network.discovery import LocalDiscoveryService
from backend.pairing.security import (
    PairingSecurityManager,
    detect_category_from_user_agent,
)


def test_device_category_detection():
    assert (
        detect_category_from_user_agent(
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Mobile/15E148", 390
        )
        == DeviceCategory.SMARTPHONE
    )
    assert (
        detect_category_from_user_agent(
            "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) AppleWebKit/605.1.15", 820
        )
        == DeviceCategory.TABLET
    )
    assert (
        detect_category_from_user_agent(
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Mobile", 412
        )
        == DeviceCategory.SMARTPHONE
    )
    assert (
        detect_category_from_user_agent(
            "Mozilla/5.0 (Linux; Android 14; Tab S9) AppleWebKit/537.36", 1024
        )
        == DeviceCategory.TABLET
    )


def test_pairing_authorization_tokens_and_aes_gcm_encryption(tmp_path):
    host_sec = PairingSecurityManager(tmp_path / "host", "Host-PC")
    peer_sec = PairingSecurityManager(tmp_path / "peer", "Peer-Laptop")

    # Wrong code rejected
    bad = host_sec.authorize_pairing_request(
        code="WRONG0",
        remote_device_id=peer_sec.device_id,
        remote_device_name="Peer-Laptop",
        remote_category=DeviceCategory.LAPTOP,
        remote_host="127.0.0.1",
        remote_port=8766,
    )
    assert bad is None
    assert host_sec.is_device_authorized(peer_sec.device_id, "forged-token") is False

    # Valid code issues signed token and shared session key
    auth = host_sec.authorize_pairing_request(
        code=host_sec.pairing_code,
        remote_device_id=peer_sec.device_id,
        remote_device_name="Peer-Laptop",
        remote_category=DeviceCategory.LAPTOP,
        remote_host="127.0.0.1",
        remote_port=8766,
    )
    assert auth is not None
    assert host_sec.is_device_authorized(peer_sec.device_id, auth["device_token"]) is True

    peer_sec.adopt_session(auth["session_id"], auth["session_key_b64"], auth["device_token"])

    # AES-256-GCM encryption/decryption roundtrip
    plaintext = b"AIRBRIDGE-ENCRYPTED-SCREENSHOT-PAYLOAD"
    aad = b"tr-001:0"
    ct = peer_sec.encrypt_bytes(plaintext, aad=aad)
    assert ct != plaintext
    assert host_sec.decrypt_bytes(ct, aad=aad) == plaintext

    # Tampered AAD fails authentication
    with pytest.raises(Exception):
        host_sec.decrypt_bytes(ct, aad=b"tr-001:1")

    # Unpairing revokes authorization
    assert host_sec.unpair_device(peer_sec.device_id) is True
    assert host_sec.is_device_authorized(peer_sec.device_id, auth["device_token"]) is False


def test_discovery_service_registration_and_expiry():
    disc = LocalDiscoveryService(
        device_id="dev-1",
        device_name="PC-1",
        device_category=DeviceCategory.DESKTOP_PC,
        http_port=8765,
        enabled=False,
    )
    disc.inject_discovered_peer(
        {
            "device_id": "dev-2",
            "device_name": "PC-2",
            "device_category": "laptop",
            "host": "192.168.1.50",
            "port": 8766,
        }
    )
    peers = disc.list_discovered_peers(max_age_seconds=20.0)
    assert len(peers) == 1
    assert peers[0]["device_name"] == "PC-2"
