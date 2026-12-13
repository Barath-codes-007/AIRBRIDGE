# Contributing to AIRBRIDGE

Thank you for your interest in contributing to **AIRBRIDGE**.

## Development Setup

1. Clone the repository and create a Python 3.12+ virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   ```
2. Download the MediaPipe `hand_landmarker.task` model into `data/models/hand_landmarker.task`:
   ```powershell
   .\.venv\Scripts\python.exe -c "import pathlib, httpx; p = pathlib.Path('data/models/hand_landmarker.task'); p.parent.mkdir(parents=True, exist_ok=True); r = httpx.get('https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task', follow_redirects=True, timeout=60.0); r.raise_for_status(); p.write_bytes(r.content)"
   ```
3. Install frontend dependencies:
   ```powershell
   cd frontend
   npm install
   cd ..
   ```

## Coding Standards

- **Backend**: Follow modular separation (`vision`, `capture`, `transfers`, `pairing`, `network`, `desktop`, `api`). Never hardcode secrets or personal file paths.
- **Frontend**: Use strict TypeScript (`tsc -b`) and keep UI interactions accessible and responsive.
- **Tests**: Add or update automated tests in `tests/` (`pytest`) and `frontend/tests/` (`vitest`) for any behavior change.

## Verification Checklist Before Opening a Pull Request

```powershell
# 1. Backend unit & multi-device integration tests
.\.venv\Scripts\python.exe -m pytest -v

# 2. Frontend tests
cd frontend
npm test

# 3. TypeScript check & production Vite build
npm run build
```

Please ensure `.env`, `.venv/`, `node_modules/`, `data/`, and `received_screenshots/` are never committed.
