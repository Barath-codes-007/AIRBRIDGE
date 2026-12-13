# AIRBRIDGE

**Gesture-Controlled Spatial Screenshot Sharing System**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg)](https://www.python.org/)
[![React 18 + TypeScript](https://img.shields.io/badge/Frontend-React%2018%20%2B%20Three.js-0ea5e9.svg)](https://react.dev/)

AIRBRIDGE is an open-source, multi-device spatial file-sharing application for Windows 11 and local-network mobile browsers. Using a webcam and MediaPipe hand tracking, you can capture desktop screenshots with an open-palm-to-fist gesture, interact with a 10-second floating notification (even when AIRBRIDGE is minimized), navigate an interactive 3D device environment with an air cursor, and deliver screenshots immediately or pull them later from any paired PC.

---

## Project Overview

AIRBRIDGE connects desktop PCs, laptops, smartphones, and tablets into a unified local-network ecosystem:

- **Capture anywhere**: Close an open palm into a fist to capture your desktop screen—even when the main AIRBRIDGE window is minimized.
- **Full-card 10-second popup**: An interactive floating notification appears for 10 seconds (via an in-app card when foregrounded, or a non-focus-stealing always-on-top Windows overlay when minimized). Hovering your hand cursor anywhere over the card for a short dwell period restores AIRBRIDGE and opens the 3D Virtual Space.
- **Interactive 3D Virtual Space**: Devices arrange themselves around your workstation in Three.js / React Three Fiber. Aim your index fingertip at any paired device and hold an open palm to beam the screenshot across.
- **Universal Workflow B Receiving**: If the 10-second popup expires, screenshots are **not** deleted. They stay in a persistent pending-transfer queue so you can walk to any other paired PC, show an open palm, and pull every pending screenshot automatically.

---

## Main Features

### Implemented & Verified
- **Unified Gesture Recognition**: Shared MediaPipe + OpenCV gesture state machine across all desktop nodes (`OPEN_PALM`, `CLOSED_FIST` capture with sustained-fist lock, smoothed `HAND_MOVE` air cursor with deadzone and trail, and context-aware `OPEN_PALM` confirmation/pull).
- **Real Desktop Screen Capture**: Full-monitor PNG capture, thumbnail generation, and SHA-256 checksums via `mss` and `Pillow`.
- **Background Tracking & Native Windows Overlay**: Win32 window detection/restoration (`backend/desktop/window_manager.py`) and an isolated always-on-top, non-focus-stealing Tkinter/Win32 desktop overlay + click-through air-cursor reticle (`backend/desktop/native_overlay.py`).
- **Two Independent Transfer Workflows**:
  - **Workflow A**: Capture → 10s full-card popup → dwell with hand cursor → restore/open 3D Space → hover target device → open palm to transfer.
  - **Workflow B**: Capture 1 or many screenshots (`#001`, `#002`, `#003`, `#004`...) → let popups expire → open palm on any paired PC → retrieve all unacknowledged pending screenshots in capture order.
- **Interactive 3D Device Space**: Realistic 3D workstation, laptop, smartphone, and tablet models (`DeviceModels.tsx`), floor connection links, smooth camera rig (`SpatialScene.tsx`), and transfer beam (`TransferBeam.tsx`).
- **Multi-Device Ecosystem & Mobile Web Receiver**: Authenticated pairing via 6-character code, scannable QR code, UDP/mDNS LAN discovery, and a responsive browser receiver at `/pair` (`MobileReceiver.tsx`) requiring no native mobile app.
- **Security & Reliability**: HMAC-signed session tokens, AES-256-GCM chunk encryption, SHA-256 integrity verification, duplicate prevention, multi-PC remote pending queue reconciliation, and chunk-level resume/retry after transfer interruption.
- **Non-Overlapping Incoming Notification Stack**: Top-of-screen stacked cards with live byte progress, thumbnails, SHA-256 verification badges, and Open/Save actions.

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Desktop Backend** | Python 3.12+, FastAPI, Uvicorn, Pydantic, WebSockets |
| **Computer Vision** | OpenCV (`opencv-python`), MediaPipe (`HandLandmarker`), NumPy |
| **Screen Capture** | MSS (`mss`), Pillow (`PIL`) |
| **Desktop Overlay (Windows 11)** | Win32 `ctypes` (`user32` / `kernel32`), Tkinter + `ImageTk` |
| **Frontend & 3D** | React 18, TypeScript, Vite, Three.js, React Three Fiber, `@react-three/drei`, Lucide Icons |
| **Security & Discovery** | `cryptography` (AES-256-GCM), HMAC-SHA256 tokens, `qrcode`, `zeroconf` + UDP beacon |
| **Testing** | `pytest`, `pytest-asyncio`, `httpx`, `websockets`, Vitest, React Testing Library, `jsdom` |

---

## System Architecture

```text
AIRBRIDGE/
├── backend/
│   ├── api/                 # FastAPI REST & WebSocket routes (/ws/local, /ws/peer)
│   ├── capture/             # MSS full-screen PNG capture & thumbnailing
│   ├── desktop/             # Win32 window manager & native always-on-top overlay subprocess
│   ├── network/             # UDP/mDNS discovery, AES-256-GCM chunk transfer, WS hub sync
│   ├── pairing/             # Device identity, QR codes, HMAC tokens, AES-GCM helpers
│   ├── transfers/           # Pending-transfer queue, decoupled 10s popup, ACKs, TTL
│   ├── vision/              # OpenCV webcam manager, MediaPipe HandTracker, GestureRecognizer
│   ├── app.py               # FastAPI factory & SPA static server
│   ├── config.py            # Environment + settings.json configuration
│   ├── desktop_launcher.py  # Starts Uvicorn and opens Edge --app desktop window
│   ├── main.py              # Headless server entrypoint
│   └── runtime.py           # Orchestrates all backend subsystems
├── frontend/
│   ├── src/
│   │   ├── components/      # FloatingPopup, IncomingBanner, HandCursorOverlay, spatial 3D scene
│   │   ├── hooks/           # useAirbridgeState (WebSocket sync & notification stack)
│   │   ├── screens/         # Dashboard, Pairing, Devices, Calibration, Tracking, Transfers, Settings, MobileReceiver
│   │   ├── services/        # REST API client & local WebSocket client
│   │   └── utils/           # SHA-256 helper (WebCrypto + pure-TS fallback)
│   └── tests/               # Vitest + React Testing Library UI tests
├── tests/                   # Backend unit & live multi-node integration tests
├── .env.example             # Configuration template (no secrets)
├── .gitignore
├── CONTRIBUTING.md
├── LICENSE                  # MIT License
└── README.md
```

---

## Installation & Windows 11 Setup

### Prerequisites
- **Windows 11** (for desktop launcher and native Win32 overlay; headless server/tests also work cross-platform)
- **Python 3.12+**
- **Node.js 20+** and **npm**
- A webcam (optional for testing/fallback UI, required for live hand tracking)

### 1. Clone the Repository
```powershell
git clone https://github.com/Barath-codes-007/AIRBRIDGE.git
cd AIRBRIDGE
```

### 2. Backend Setup
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Download the MediaPipe `hand_landmarker.task` model to `data/models/hand_landmarker.task` (required by MediaPipe 1.4+ Tasks API):
```powershell
.\.venv\Scripts\python.exe -c "import pathlib, httpx; p = pathlib.Path('data/models/hand_landmarker.task'); p.parent.mkdir(parents=True, exist_ok=True); r = httpx.get('https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task', follow_redirects=True, timeout=60.0); r.raise_for_status(); p.write_bytes(r.content)"
```

### 3. Frontend Setup & Production Build
```powershell
cd frontend
npm install
npm run build
cd ..
```

### 4. Configuration (Optional)
Copy `.env.example` to `.env` to customize settings (never commit `.env`):
```powershell
Copy-Item .env.example .env
```

---

## Startup Commands

### Desktop Application Mode (Recommended)
Serves the FastAPI backend and built React 3D UI on port `8765`, and opens Microsoft Edge in desktop `--app` mode:
```powershell
.\.venv\Scripts\python.exe -m backend.desktop_launcher
```

### Headless Backend Server Mode
```powershell
.\.venv\Scripts\python.exe -m backend.main
```

### Development Mode (Backend + Vite Hot-Reload)
Terminal 1 (Backend):
```powershell
.\.venv\Scripts\python.exe -m backend.main
```
Terminal 2 (Frontend Dev Server at `http://localhost:5173`):
```powershell
cd frontend
npm run dev
```

---

## Device Pairing Instructions

### Desktop-to-Desktop Pairing (PC A ↔ PC B / PC C)
1. Start AIRBRIDGE on **PC A** and open **Pairing** (or the Dashboard Quick Pairing card) to view the 6-character pairing code and LAN IP (`e.g., 192.168.1.42:8765`).
2. On **PC B** (and **PC C**), open **Pairing → Join Another PC's Ecosystem**.
3. Enter PC A's LAN IP, port, and pairing code (or click a LAN-discovered node), then select **Authenticate & Join Ecosystem**.

### Smartphone / Tablet Browser Pairing (No Native App Required)
1. Scan the QR code shown on PC A's **Pairing** screen from your phone or tablet camera/browser (`http://<LAN-IP>:8765/pair?code=...`).
2. Confirm or customize the device name and tap **Pair & Connect**.
3. The mobile device appears automatically in PC A's 3D Virtual Space and receives screenshots directly in the browser with SHA-256 verification and **Save Screenshot** / **Open** buttons.

---

## Gesture Controls & Workflows

| Gesture | Sender / Idle Mode | 3D Virtual Space Mode | Receiver Mode / Pending Available |
|---|---|---|---|
| **Open Palm** | Activates tracking & arms screenshot capture | Confirms transfer to hovered target device | Pulls all pending screenshots from ecosystem (Workflow B) |
| **Closed Fist** | Transition from Open Palm captures screenshot (locked against sustained fist repeats) | — | Never captures screenshots on receiving PC |
| **Hand Movement** | Moves smoothed air cursor + activates 10s popup on dwell | Aims raycasted cursor to hover & select devices | — |

### Workflow A — Transfer Within 10 Seconds
1. Present an **Open Palm**, then close into a **Closed Fist** to capture a screenshot.
2. A medium-sized floating notification appears for **10 seconds** (in-app when AIRBRIDGE is open, or as an always-on-top native Windows overlay when minimized/in background).
3. Move your hand cursor **anywhere over the popup card** and hold briefly (`450 ms` default dwell; moving away before completion cancels activation).
4. AIRBRIDGE restores automatically and opens the **3D Virtual Space**.
5. Aim at a connected device and hold an **Open Palm** to beam the encrypted screenshot across.

### Workflow B — Universal Receiving After 10-Second Popup Expires
1. Capture one or multiple screenshots (`#001`, `#002`, `#003`, `#004`) on PC A.
2. Let the 10-second popups expire (or dismiss them). **All screenshots remain in the pending-transfer queue.**
3. Move to **any** paired PC (PC B, PC C, etc.) without manually selecting it on PC A.
4. Show an **Open Palm** to that PC's webcam.
5. The receiving PC authenticates, pulls **all** unacknowledged pending screenshots in capture order, verifies SHA-256 integrity, displays stacked incoming notifications from the top of the screen, and acknowledges each file to clear it from PC A's pending queue.

### Multiple Pending Screenshots
- Every capture receives a unique `transfer_id` and sequential `capture_index` (`#001`, `#002`, ...), up to `AIRBRIDGE_MAX_PENDING_SCREENSHOTS` (default `50`).
- Earlier captures are never overwritten by newer captures or expired popups.
- Delivered files are removed from the sender's pending queue only after receiver SHA-256 acknowledgement.
- Failed or interrupted transfers retain received chunks and resume without duplicating already delivered files.

---

## Network & Security Information

- **Local Network Transport**: Uses UDP broadcast (`47655`) + mDNS (`_airbridge._tcp.local.`) for LAN discovery and WebSockets (`8765`) for real-time state sync and chunked file transfer. Internet-wide NAT traversal / TURN relaying is not implemented.
- **Authentication**: Unpaired devices cannot connect to `/ws/peer` (rejected with WebSocket close code `4001`) or retrieve pending screenshots. Each paired device receives an HMAC-SHA256 token scoped to the active `session_id`.
- **Encryption & Integrity**: Desktop-to-desktop transfers encrypt every chunk using **AES-256-GCM** with per-chunk nonces and authenticated associated data (`transfer_id:chunk_index`), verified end-to-end by **SHA-256**.
- **Mobile HTTP LAN Note**: Browsers restrict `window.crypto.subtle` on non-HTTPS LAN origins (`http://<LAN-IP>:8765`). Over `https://` or `localhost`, mobile browsers decrypt AES-256-GCM chunks natively; over plain `http://` LAN, mobile browser receivers use token-authenticated chunk delivery verified by a pure-TypeScript SHA-256 verifier.
- **Secret Hygiene**: Per-device secrets (`data/device_identity.json`), session keys (`data/session_state.json`), paired records (`data/paired_devices.json`), and `.env` are excluded from version control via `.gitignore`.

---

## Testing

### Run Backend Unit & Integration Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

### Run Frontend Tests
```powershell
cd frontend
npm test
```

### Run TypeScript Type Checking & Production Build
```powershell
cd frontend
npm run build
```

### Latest Observed Verification Results
- **Backend (`pytest -v`)**: **20 passed, 0 failed** (`tests/test_capture_and_sessions.py`, `tests/test_gestures.py`, `tests/test_multi_device_workflows.py`, `tests/test_native_overlay_and_background.py`, `tests/test_pairing_and_discovery.py`, `tests/test_vision_camera.py`).
- **Frontend (`vitest run`)**: **5 passed, 0 failed** (`frontend/tests/airbridge.test.tsx`).
- **Frontend Build (`tsc -b && vite build`)**: Passed cleanly.

---

## Known Limitations

- **Webcam Verification Scope**: During development and automated verification, no physical webcam was connected to the build host (`cv2.VideoCapture(0/1)` returned `False`). MediaPipe `HandLandmarker` initialization/inference, OpenCV camera error/lighting diagnostics, real MSS screen capture, and the real Win32 Tkinter overlay subprocess were verified directly; multi-node gesture workflows were driven through the gesture engine via `/api/vision/synthetic` and live localhost Uvicorn/WebSocket servers. Real physical camera hand-tracking and cross-machine Wi-Fi transfers should be verified on target hardware.
- **OS Scope**: The native always-on-top desktop overlay (`WS_EX_NOACTIVATE`) and window-restore manager are built for **Windows 11**. On non-Windows systems, the backend and browser UI run without the Win32 native overlay.
- **Network Scope**: Designed for local networks (LAN/Wi-Fi); internet-wide peer-to-peer relay is not implemented.

---

## Roadmap (Planned)

- **Multi-monitor selection**: Choose which display monitor MSS captures on multi-screen setups.
- **Optional HTTPS/TLS LAN provisioning**: Enable `window.crypto.subtle` AES-GCM decryption on mobile browsers over LAN IPs via a local trusted certificate.
- **WebRTC DataChannel media/binary transport**: Direct browser-to-browser binary transfer path alongside existing WebSocket signaling.
- **Physical multi-PC + live webcam validation suite**: Automated end-to-end hardware test checklist across separate Windows laptops and mobile devices.

---

## License

AIRBRIDGE is open-source software licensed under the [MIT License](LICENSE).  
Copyright (c) 2026 **Barath**.

## Author

**Barath** — GitHub: [@Barath-codes-007](https://github.com/Barath-codes-007)
