from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from typing import Optional

from backend.models import DeviceCategory


def get_lan_ip() -> str:
    """Determine the primary local LAN IPv4 address via routing table lookup."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.2)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    ips = get_local_ipv4_addresses()
    for ip in ips:
        if not ip.startswith("127."):
            return ip
    return "127.0.0.1"


def get_local_ipv4_addresses() -> list[str]:
    ips: list[str] = []
    try:
        hostname = socket.gethostname()
        _, _, addr_list = socket.gethostbyname_ex(hostname)
        for ip in addr_list:
            if ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    if "127.0.0.1" not in ips:
        ips.append("127.0.0.1")
    return ips


class LocalDiscoveryService:
    """
    Discovers nearby AIRBRIDGE nodes via UDP broadcast + optional mDNS/Zeroconf.
    Also tracks manually entered peers for cross-subnet or multicast-blocked LANs.
    """

    def __init__(
        self,
        device_id: str,
        device_name: str,
        device_category: DeviceCategory,
        http_port: int,
        discovery_port: int = 47655,
        enabled: bool = True,
    ) -> None:
        self.device_id = device_id
        self.device_name = device_name
        self.device_category = device_category
        self.http_port = http_port
        self.discovery_port = discovery_port
        self.enabled = enabled

        self.lan_ip = get_lan_ip()
        self._lock = threading.RLock()
        self._discovered: dict[str, dict] = {}
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._sock: Optional[socket.socket] = None
        self._zc = None
        self._zc_info = None
        self.discovery_status: str = "idle"
        self.last_error: Optional[str] = None

    async def start(self) -> None:
        if not self.enabled or self._running:
            self.discovery_status = "disabled" if not self.enabled else "running"
            return
        self._running = True
        self.lan_ip = get_lan_ip()
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.setblocking(False)
            try:
                sock.bind(("", self.discovery_port))
            except OSError:
                # Port already bound by another local instance (e.g. multi-instance test on same host)
                sock.bind(("", 0))
            self._sock = sock
            self.discovery_status = "running"
        except Exception as exc:
            self.last_error = f"UDP discovery bind failed: {exc}"
            self.discovery_status = "degraded"

        self._start_zeroconf()
        self._task = asyncio.create_task(self._beacon_loop())

    def _start_zeroconf(self) -> None:
        try:
            from zeroconf import ServiceInfo, Zeroconf

            self._zc = Zeroconf()
            props = {
                "device_id": self.device_id.encode("utf-8"),
                "device_name": self.device_name.encode("utf-8"),
                "category": self.device_category.value.encode("utf-8"),
            }
            self._zc_info = ServiceInfo(
                "_airbridge._tcp.local.",
                f"{self.device_id}._airbridge._tcp.local.",
                addresses=[socket.inet_aton(self.lan_ip)],
                port=self.http_port,
                properties=props,
            )
            self._zc.register_service(self._zc_info)
        except Exception:
            self._zc = None
            self._zc_info = None

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        if self._zc and self._zc_info:
            try:
                self._zc.unregister_service(self._zc_info)
                self._zc.close()
            except Exception:
                pass
            self._zc = None
            self._zc_info = None
        self.discovery_status = "stopped"

    async def _beacon_loop(self) -> None:
        loop = asyncio.get_running_loop()
        while self._running:
            if self._sock is not None:
                payload = json.dumps(
                    {
                        "type": "AIRBRIDGE_DISCOVERY",
                        "device_id": self.device_id,
                        "device_name": self.device_name,
                        "device_category": self.device_category.value,
                        "host": self.lan_ip,
                        "port": self.http_port,
                        "ts": time.time(),
                    }
                ).encode("utf-8")
                try:
                    self._sock.sendto(payload, ("255.255.255.255", self.discovery_port))
                except Exception:
                    pass

                # Drain incoming packets
                for _ in range(16):
                    try:
                        data, addr = await asyncio.wait_for(
                            loop.sock_recvfrom(self._sock, 4096), timeout=0.05
                        )
                        self._handle_beacon(data, addr[0])
                    except asyncio.TimeoutError:
                        break
                    except Exception:
                        break
            await asyncio.sleep(2.5)

    def _handle_beacon(self, data: bytes, sender_ip: str) -> None:
        try:
            msg = json.loads(data.decode("utf-8"))
        except Exception:
            return
        if msg.get("type") != "AIRBRIDGE_DISCOVERY":
            return
        remote_id = msg.get("device_id")
        if not remote_id or remote_id == self.device_id:
            return
        with self._lock:
            self._discovered[remote_id] = {
                "device_id": remote_id,
                "device_name": msg.get("device_name", "AIRBRIDGE Node"),
                "device_category": msg.get("device_category", DeviceCategory.DESKTOP_PC.value),
                "host": msg.get("host") or sender_ip,
                "port": int(msg.get("port", 8765)),
                "last_seen": time.time(),
            }

    def list_discovered_peers(self, max_age_seconds: float = 20.0) -> list[dict]:
        now = time.time()
        with self._lock:
            stale = [
                k for k, v in self._discovered.items() if (now - v["last_seen"]) > max_age_seconds
            ]
            for k in stale:
                self._discovered.pop(k, None)
            return list(self._discovered.values())

    def inject_discovered_peer(self, peer: dict) -> None:
        """Helper for deterministic tests or manual LAN probing."""
        with self._lock:
            self._discovered[peer["device_id"]] = {
                **peer,
                "last_seen": time.time(),
            }
