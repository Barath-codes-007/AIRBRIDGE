from __future__ import annotations

import uvicorn

from backend.app import create_app
from backend.config import AirbridgeConfig


def main() -> None:
    cfg = AirbridgeConfig()
    app = create_app(config=cfg)
    uvicorn.run(
        app,
        host=cfg.host,
        port=cfg.port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
