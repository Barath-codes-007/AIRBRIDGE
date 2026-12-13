from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api.routes import create_api_router
from backend.config import AirbridgeConfig
from backend.runtime import AirbridgeRuntime


def create_app(
    config: Optional[AirbridgeConfig] = None,
    runtime: Optional[AirbridgeRuntime] = None,
) -> FastAPI:
    rt = runtime or AirbridgeRuntime(config=config)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.runtime = rt
        await rt.start()
        try:
            yield
        finally:
            await rt.stop()

    app = FastAPI(title="AIRBRIDGE", version="1.0.0", lifespan=lifespan)
    app.state.runtime = rt

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(create_api_router(rt))

    # Serve built React frontend (and SPA fallback for /pair, /mobile, /spatial, etc.)
    frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    if frontend_dist.exists() and (frontend_dist / "index.html").exists():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            candidate = frontend_dist / full_path
            if full_path and candidate.exists() and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(frontend_dist / "index.html")

    return app
