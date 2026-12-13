from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser

import httpx
import uvicorn

from backend.app import create_app
from backend.config import AirbridgeConfig


def _wait_until_ready(port: int, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/api/health"
    while time.time() < deadline:
        try:
            resp = httpx.get(url, timeout=1.0)
            if resp.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(0.25)
    return False


def _launch_desktop_window(url: str) -> None:
    if os.name == "nt":
        edge_candidates = [
            shutil.which("msedge"),
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ]
        for exe in edge_candidates:
            if exe and os.path.exists(exe):
                try:
                    subprocess.Popen([exe, f"--app={url}", "--window-size=1360,860"])
                    return
                except Exception:
                    pass
    webbrowser.open(url)


def launch() -> None:
    cfg = AirbridgeConfig()
    app = create_app(config=cfg)
    url = f"http://127.0.0.1:{cfg.port}"

    def opener() -> None:
        if _wait_until_ready(cfg.port):
            _launch_desktop_window(url)

    if os.getenv("AIRBRIDGE_NO_BROWSER", "").lower() not in {"1", "true"}:
        threading.Thread(target=opener, daemon=True).start()

    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level="info")


if __name__ == "__main__":
    launch()
