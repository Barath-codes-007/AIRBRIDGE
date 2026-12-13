from __future__ import annotations

import base64
import hashlib
import io
import time
from dataclasses import dataclass
from typing import Callable, Optional

import mss
from PIL import Image


class ScreenshotCaptureError(RuntimeError):
    """Raised when screen capture fails."""


@dataclass
class CapturedScreenshot:
    image_bytes: bytes
    thumbnail_b64: str
    width: int
    height: int
    sha256: str
    mime_type: str
    captured_at: float


class ScreenshotCapturer:
    """Captures the desktop screen via MSS and produces PNG + thumbnail + SHA-256."""

    def __init__(
        self,
        monitor_index: int = 1,
        thumbnail_max_width: int = 420,
        custom_grabber: Optional[Callable[[], tuple[bytes, int, int]]] = None,
    ) -> None:
        self.monitor_index = monitor_index
        self.thumbnail_max_width = thumbnail_max_width
        self._custom_grabber = custom_grabber

    def capture(self) -> CapturedScreenshot:
        captured_at = time.time()
        try:
            if self._custom_grabber is not None:
                png_bytes, width, height = self._custom_grabber()
                image = Image.open(io.BytesIO(png_bytes))
            else:
                mss_factory = getattr(mss, "MSS", mss.mss)
                with mss_factory() as sct:
                    monitors = sct.monitors
                    if not monitors:
                        raise ScreenshotCaptureError("No display monitors detected.")
                    idx = self.monitor_index if self.monitor_index < len(monitors) else 0
                    monitor = monitors[idx]
                    raw = sct.grab(monitor)
                    image = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                    width, height = image.size
                    buf = io.BytesIO()
                    image.save(buf, format="PNG", optimize=True)
                    png_bytes = buf.getvalue()
        except ScreenshotCaptureError:
            raise
        except Exception as exc:
            raise ScreenshotCaptureError(f"Failed to capture desktop screen: {exc}") from exc

        sha256 = hashlib.sha256(png_bytes).hexdigest()
        thumb_b64 = self._make_thumbnail_b64(image)
        return CapturedScreenshot(
            image_bytes=png_bytes,
            thumbnail_b64=thumb_b64,
            width=width,
            height=height,
            sha256=sha256,
            mime_type="image/png",
            captured_at=captured_at,
        )

    def _make_thumbnail_b64(self, image: Image.Image) -> str:
        thumb = image.copy()
        if thumb.width > self.thumbnail_max_width:
            ratio = self.thumbnail_max_width / float(thumb.width)
            new_h = max(1, int(thumb.height * ratio))
            thumb = thumb.resize((self.thumbnail_max_width, new_h), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        thumb.convert("RGB").save(buf, format="JPEG", quality=82, optimize=True)
        encoded = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{encoded}"

    @staticmethod
    def make_thumbnail_from_bytes(image_bytes: bytes, max_width: int = 420) -> str:
        image = Image.open(io.BytesIO(image_bytes))
        thumb = image.copy()
        if thumb.width > max_width:
            ratio = max_width / float(thumb.width)
            new_h = max(1, int(thumb.height * ratio))
            thumb = thumb.resize((max_width, new_h), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        thumb.convert("RGB").save(buf, format="JPEG", quality=82, optimize=True)
        encoded = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{encoded}"
