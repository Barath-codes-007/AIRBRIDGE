from __future__ import annotations

import base64
import ctypes
import io
import json
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

from PIL import Image, ImageTk


@dataclass
class OverlayRect:
    x: int
    y: int
    width: int
    height: int
    margin: int = 22

    def contains(self, px: float, py: float) -> bool:
        return (
            (self.x - self.margin) <= px <= (self.x + self.width + self.margin)
            and (self.y - self.margin) <= py <= (self.y + self.height + self.margin)
        )


class OverlayInteractionTracker:
    """
    Maps normalized webcam cursor coordinates [0..1] to desktop screen pixels,
    manages hover dwell confirmation over the popup rectangle, cancels dwell if
    the hand exits early, and debounces repeated activations.
    """

    def __init__(self, dwell_ms: int = 450) -> None:
        self.dwell_ms = max(120, dwell_ms)
        self.rect: Optional[OverlayRect] = None
        self.active_transfer_id: Optional[str] = None
        self.hovering: bool = False
        self.dwell_progress: float = 0.0
        self.last_screen_x: int = 0
        self.last_screen_y: int = 0
        self._dwell_start: Optional[float] = None
        self._activated_transfer_ids: set[str] = set()

    def set_dwell_ms(self, dwell_ms: int) -> None:
        self.dwell_ms = max(120, int(dwell_ms))

    def start_popup(self, transfer_id: str, rect: OverlayRect) -> None:
        self.active_transfer_id = transfer_id
        self.rect = rect
        self.hovering = False
        self.dwell_progress = 0.0
        self._dwell_start = None

    def clear_popup(self) -> None:
        self.active_transfer_id = None
        self.rect = None
        self.hovering = False
        self.dwell_progress = 0.0
        self._dwell_start = None

    @staticmethod
    def map_to_screen(
        cursor_x: float, cursor_y: float, screen_width: int, screen_height: int
    ) -> tuple[int, int]:
        nx = max(0.0, min(1.0, float(cursor_x)))
        ny = max(0.0, min(1.0, float(cursor_y)))
        sx = int(round(nx * max(1, screen_width - 1)))
        sy = int(round(ny * max(1, screen_height - 1)))
        return sx, sy

    def update(
        self,
        hand_detected: bool,
        cursor_x: float,
        cursor_y: float,
        screen_width: int,
        screen_height: int,
        now: Optional[float] = None,
    ) -> tuple[bool, float, bool]:
        """Returns (hovering, dwell_progress [0..1], should_activate_now)."""
        ts = now if now is not None else time.time()
        sx, sy = self.map_to_screen(cursor_x, cursor_y, screen_width, screen_height)
        self.last_screen_x = sx
        self.last_screen_y = sy

        if not self.active_transfer_id or self.rect is None or not hand_detected:
            self.hovering = False
            self.dwell_progress = 0.0
            self._dwell_start = None
            return False, 0.0, False

        if self.active_transfer_id in self._activated_transfer_ids:
            self.hovering = self.rect.contains(sx, sy)
            self.dwell_progress = 1.0 if self.hovering else 0.0
            return self.hovering, self.dwell_progress, False

        inside = self.rect.contains(sx, sy)
        if not inside:
            self.hovering = False
            self.dwell_progress = 0.0
            self._dwell_start = None
            return False, 0.0, False

        self.hovering = True
        if self._dwell_start is None:
            self._dwell_start = ts
            self.dwell_progress = 0.0
            return True, 0.0, False

        elapsed_ms = (ts - self._dwell_start) * 1000.0
        self.dwell_progress = min(1.0, elapsed_ms / float(self.dwell_ms))
        if elapsed_ms >= self.dwell_ms:
            self._activated_transfer_ids.add(self.active_transfer_id)
            return True, 1.0, True
        return True, self.dwell_progress, False

    def mark_activated(self, transfer_id: str) -> bool:
        if transfer_id in self._activated_transfer_ids:
            return False
        self._activated_transfer_ids.add(transfer_id)
        return True


def _apply_win32_overlay_styles(hwnd: int, click_through: bool = False) -> None:
    if os.name != "nt" or not hwnd:
        return
    try:
        user32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_TOPMOST = 0x00000008
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_LAYERED = 0x00080000
        WS_EX_NOACTIVATE = 0x08000000

        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        new_style = ex_style | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        if click_through:
            new_style |= WS_EX_TRANSPARENT | WS_EX_LAYERED
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)

        HWND_TOPMOST = -1
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_NOACTIVATE = 0x0010
        SWP_SHOWWINDOW = 0x0040
        user32.SetWindowPos(
            hwnd,
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
        )
    except Exception:
        pass


class NativeDesktopOverlay:
    """
    Controls a dedicated Windows 11 always-on-top, non-focus-stealing Tkinter
    overlay process + click-through desktop hand-cursor reticle.
    Running Tkinter in its own child process guarantees Tcl runs strictly on its
    own main thread with zero cross-thread garbage-collection conflicts.
    """

    CARD_WIDTH = 392
    CARD_HEIGHT = 318

    def __init__(
        self,
        dwell_ms: int = 450,
        enabled: bool = True,
        on_activate: Optional[Callable[[str], None]] = None,
        on_dismiss: Optional[Callable[[], None]] = None,
    ) -> None:
        self.enabled = enabled and os.name == "nt"
        self.on_activate = on_activate
        self.on_dismiss = on_dismiss
        self.tracker = OverlayInteractionTracker(dwell_ms=dwell_ms)

        self._proc: Optional[subprocess.Popen[str]] = None
        self._reader_thread: Optional[threading.Thread] = None
        self._write_lock = threading.Lock()
        self._running = False
        self._visible = False
        self._screen_w = 1920
        self._screen_h = 1080

    @property
    def is_visible(self) -> bool:
        return self._visible

    def set_dwell_ms(self, dwell_ms: int) -> None:
        self.tracker.set_dwell_ms(dwell_ms)

    def start(self) -> None:
        if not self.enabled or self._running:
            return
        self._running = True
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._proc = subprocess.Popen(
            [sys.executable, "-m", "backend.desktop.native_overlay"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
            creationflags=creationflags,
        )
        self._reader_thread = threading.Thread(target=self._read_events_loop, daemon=True)
        self._reader_thread.start()

    def stop(self) -> None:
        self._running = False
        self._visible = False
        self.tracker.clear_popup()
        self._send_cmd({"cmd": "quit"})
        if self._proc is not None:
            try:
                self._proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                self._proc.kill()
            self._proc = None
        if self._reader_thread and self._reader_thread.is_alive():
            self._reader_thread.join(timeout=1.0)
        self._reader_thread = None

    def _send_cmd(self, payload: dict) -> None:
        if not self.enabled or self._proc is None or self._proc.stdin is None:
            return
        with self._write_lock:
            try:
                if self._proc.poll() is not None:
                    return
                self._proc.stdin.write(json.dumps(payload) + "\n")
                self._proc.stdin.flush()
            except Exception:
                pass

    def _read_events_loop(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        for raw_line in proc.stdout:
            if not self._running:
                break
            line = raw_line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception:
                continue
            ev = msg.get("event")
            if ev == "activate":
                tid = msg.get("transfer_id")
                if tid and self.tracker.mark_activated(tid):
                    self._visible = False
                    self.tracker.clear_popup()
                    if self.on_activate:
                        self.on_activate(tid)
            elif ev == "dismiss":
                self._visible = False
                self.tracker.clear_popup()
                if self.on_dismiss:
                    self.on_dismiss()

    def show_popup(
        self,
        transfer_id: str,
        capture_index: int,
        thumbnail_b64: Optional[str],
        duration_seconds: float,
        screen_w: int,
        screen_h: int,
    ) -> None:
        self._screen_w = max(640, screen_w)
        self._screen_h = max(480, screen_h)
        x = max(16, self._screen_w - self.CARD_WIDTH - 26)
        y = max(16, self._screen_h - self.CARD_HEIGHT - 64)
        rect = OverlayRect(x=x, y=y, width=self.CARD_WIDTH, height=self.CARD_HEIGHT, margin=24)
        self.tracker.start_popup(transfer_id, rect)
        self._visible = True
        self._send_cmd(
            {
                "cmd": "show",
                "transfer_id": transfer_id,
                "capture_index": capture_index,
                "thumbnail_b64": thumbnail_b64 or "",
                "duration_seconds": float(duration_seconds),
                "x": x,
                "y": y,
            }
        )

    def update_countdown(self, remaining_seconds: float, duration_seconds: float) -> None:
        if not self._visible:
            return
        self._send_cmd(
            {
                "cmd": "tick",
                "remaining_seconds": float(remaining_seconds),
                "duration_seconds": float(duration_seconds),
            }
        )

    def update_cursor(
        self,
        hand_detected: bool,
        cursor_x: float,
        cursor_y: float,
        screen_w: int,
        screen_h: int,
        now: Optional[float] = None,
    ) -> None:
        if not self._visible:
            return
        self._screen_w = max(640, screen_w)
        self._screen_h = max(480, screen_h)
        hovering, dwell_pct, should_activate = self.tracker.update(
            hand_detected=hand_detected,
            cursor_x=cursor_x,
            cursor_y=cursor_y,
            screen_width=self._screen_w,
            screen_height=self._screen_h,
            now=now,
        )
        self._send_cmd(
            {
                "cmd": "cursor",
                "hand_detected": hand_detected,
                "sx": self.tracker.last_screen_x,
                "sy": self.tracker.last_screen_y,
                "hovering": hovering,
                "dwell_pct": dwell_pct,
            }
        )
        if should_activate and self.tracker.active_transfer_id:
            tid = self.tracker.active_transfer_id
            self.hide_popup()
            if self.on_activate:
                self.on_activate(tid)

    def hide_popup(self) -> None:
        self._visible = False
        self.tracker.clear_popup()
        self._send_cmd({"cmd": "hide"})


def _run_overlay_ui_process() -> None:
    import tkinter as tk

    card_width = NativeDesktopOverlay.CARD_WIDTH
    card_height = NativeDesktopOverlay.CARD_HEIGHT
    cmd_queue: queue.Queue[dict] = queue.Queue()

    def stdin_reader() -> None:
        for line in sys.stdin:
            raw = line.strip()
            if not raw:
                continue
            try:
                cmd_queue.put(json.loads(raw))
            except Exception:
                pass
        cmd_queue.put({"cmd": "quit"})

    threading.Thread(target=stdin_reader, daemon=True).start()

    root = tk.Tk()
    root.withdraw()

    card = tk.Toplevel(root)
    card.title("AIRBRIDGE Notification")
    card.overrideredirect(True)
    card.configure(bg="#1e293b")
    card.withdraw()

    inner = tk.Frame(card, bg="#070d1b", bd=0, highlightthickness=0)
    inner.pack(fill="both", expand=True, padx=2, pady=2)

    header = tk.Frame(inner, bg="#070d1b")
    header.pack(fill="x", padx=14, pady=(12, 8))

    title_lbl = tk.Label(
        header,
        text="Screenshot Captured #001",
        fg="#f1f5f9",
        bg="#070d1b",
        font=("Segoe UI", 10, "bold"),
        anchor="w",
    )
    title_lbl.pack(side="left")

    close_lbl = tk.Label(
        header,
        text=" × ",
        fg="#94a3b8",
        bg="#111a2e",
        font=("Segoe UI", 10, "bold"),
        cursor="hand2",
    )
    close_lbl.pack(side="right", padx=(6, 0))

    timer_lbl = tk.Label(
        header,
        text="10.0s",
        fg="#7dd3fc",
        bg="#070d1b",
        font=("Consolas", 10, "bold"),
    )
    timer_lbl.pack(side="right")

    img_lbl = tk.Label(inner, bg="#020617", bd=0)
    img_lbl.pack(fill="both", expand=True, padx=14, pady=(0, 8))

    status_lbl = tk.Label(
        inner,
        text="Move hand anywhere over this card to open 3D Space",
        fg="#94a3b8",
        bg="#070d1b",
        font=("Segoe UI", 9),
        anchor="w",
    )
    status_lbl.pack(fill="x", padx=14, pady=(0, 6))

    dwell_canvas = tk.Canvas(inner, height=5, bg="#0f172a", highlightthickness=0)
    dwell_canvas.pack(fill="x", padx=14, pady=(0, 6))
    dwell_bar = dwell_canvas.create_rectangle(0, 0, 0, 5, fill="#10b981", width=0)

    cd_canvas = tk.Canvas(inner, height=4, bg="#0f172a", highlightthickness=0)
    cd_canvas.pack(fill="x", padx=14, pady=(0, 10))
    cd_bar = cd_canvas.create_rectangle(0, 0, card_width - 32, 4, fill="#38bdf8", width=0)

    cursor_win = tk.Toplevel(root)
    cursor_win.title("AIRBRIDGE Air Cursor")
    cursor_win.overrideredirect(True)
    cursor_win.configure(bg="#010101")
    try:
        cursor_win.attributes("-transparentcolor", "#010101")
    except Exception:
        pass
    cursor_win.withdraw()

    c_canvas = tk.Canvas(cursor_win, width=52, height=52, bg="#010101", highlightthickness=0)
    c_canvas.pack()
    c_outer = c_canvas.create_oval(6, 6, 46, 46, outline="#38bdf8", width=2.5)
    c_arc = c_canvas.create_arc(
        6, 6, 46, 46, start=90, extent=0, outline="#10b981", style="arc", width=3.5
    )
    c_dot = c_canvas.create_oval(21, 21, 31, 31, fill="#38bdf8", outline="")

    state: dict = {
        "photo": None,
        "transfer_id": None,
        "alpha": 0.0,
        "fading_in": False,
        "fading_out": False,
    }

    def emit_event(payload: dict) -> None:
        try:
            sys.stdout.write(json.dumps(payload) + "\n")
            sys.stdout.flush()
        except Exception:
            pass

    def trigger_activate(_event=None):
        tid = state.get("transfer_id")
        if tid:
            state["fading_in"] = False
            state["fading_out"] = True
            cursor_win.withdraw()
            emit_event({"event": "activate", "transfer_id": tid})

    def trigger_dismiss(_event=None):
        state["fading_in"] = False
        state["fading_out"] = True
        cursor_win.withdraw()
        emit_event({"event": "dismiss"})
        return "break"

    for widget in (
        card,
        inner,
        header,
        title_lbl,
        timer_lbl,
        img_lbl,
        status_lbl,
        dwell_canvas,
        cd_canvas,
    ):
        widget.bind("<Button-1>", trigger_activate)
    close_lbl.bind("<Button-1>", trigger_dismiss)

    def poll():
        try:
            while True:
                msg = cmd_queue.get_nowait()
                kind = msg.get("cmd")
                if kind == "quit":
                    root.quit()
                    root.destroy()
                    return
                if kind == "show":
                    tid = msg["transfer_id"]
                    cidx = int(msg["capture_index"])
                    thumb_b64 = msg.get("thumbnail_b64", "")
                    dur = float(msg["duration_seconds"])
                    x = int(msg["x"])
                    y = int(msg["y"])

                    state["transfer_id"] = tid
                    title_lbl.config(text=f"Screenshot Captured #{cidx:03d}")
                    timer_lbl.config(text=f"{dur:.1f}s")
                    status_lbl.config(
                        text="Move hand anywhere over this card to open 3D Space",
                        fg="#94a3b8",
                    )
                    card.config(bg="#1e293b")
                    dwell_canvas.coords(dwell_bar, 0, 0, 0, 5)
                    cd_canvas.coords(cd_bar, 0, 0, card_width - 32, 4)

                    if thumb_b64 and "," in thumb_b64:
                        try:
                            raw = base64.b64decode(thumb_b64.split(",", 1)[1])
                            pil_img = Image.open(io.BytesIO(raw)).convert("RGB")
                            pil_img.thumbnail((card_width - 32, 178), Image.Resampling.LANCZOS)
                            photo = ImageTk.PhotoImage(pil_img)
                            state["photo"] = photo
                            img_lbl.config(image=photo, text="")
                        except Exception:
                            img_lbl.config(image="", text="Preview Ready", fg="#64748b")
                    else:
                        img_lbl.config(image="", text="Preview Ready", fg="#64748b")

                    card.geometry(f"{card_width}x{card_height}+{x}+{y}")
                    state["alpha"] = 0.05
                    state["fading_in"] = True
                    state["fading_out"] = False
                    try:
                        card.attributes("-alpha", 0.05)
                    except Exception:
                        pass
                    card.deiconify()
                    card.update_idletasks()
                    _apply_win32_overlay_styles(card.winfo_id(), click_through=False)

                elif kind == "tick":
                    rem = float(msg["remaining_seconds"])
                    dur = float(msg["duration_seconds"])
                    timer_lbl.config(text=f"{max(0.0, rem):.1f}s")
                    ratio = max(0.0, min(1.0, rem / max(0.1, dur)))
                    cd_canvas.coords(cd_bar, 0, 0, int((card_width - 32) * ratio), 4)

                elif kind == "cursor":
                    hand_ok = bool(msg["hand_detected"])
                    sx = int(msg["sx"])
                    sy = int(msg["sy"])
                    hovering = bool(msg["hovering"])
                    dwell_pct = float(msg["dwell_pct"])

                    if hand_ok:
                        cursor_win.geometry(f"52x52+{sx - 26}+{sy - 26}")
                        if cursor_win.state() == "withdrawn":
                            cursor_win.deiconify()
                            cursor_win.update_idletasks()
                            _apply_win32_overlay_styles(cursor_win.winfo_id(), click_through=True)
                        col = "#10b981" if hovering else "#38bdf8"
                        c_canvas.itemconfig(c_outer, outline=col)
                        c_canvas.itemconfig(c_dot, fill=col)
                        c_canvas.itemconfig(c_arc, extent=-360 * dwell_pct)
                    else:
                        cursor_win.withdraw()

                    if hovering:
                        card.config(bg="#38bdf8")
                        status_lbl.config(
                            text=f"Opening 3D Space... {int(dwell_pct * 100)}%",
                            fg="#7dd3fc",
                        )
                        dwell_canvas.coords(
                            dwell_bar, 0, 0, int((card_width - 32) * dwell_pct), 5
                        )
                    else:
                        card.config(bg="#1e293b")
                        status_lbl.config(
                            text="Move hand anywhere over this card to open 3D Space",
                            fg="#94a3b8",
                        )
                        dwell_canvas.coords(dwell_bar, 0, 0, 0, 5)

                elif kind == "hide":
                    state["fading_in"] = False
                    state["fading_out"] = True
                    cursor_win.withdraw()
        except queue.Empty:
            pass

        if state["fading_in"]:
            state["alpha"] = min(0.97, state["alpha"] + 0.16)
            try:
                card.attributes("-alpha", state["alpha"])
            except Exception:
                pass
            if state["alpha"] >= 0.97:
                state["fading_in"] = False
        elif state["fading_out"]:
            state["alpha"] = max(0.0, state["alpha"] - 0.18)
            try:
                card.attributes("-alpha", state["alpha"])
            except Exception:
                pass
            if state["alpha"] <= 0.0:
                state["fading_out"] = False
                card.withdraw()

        root.after(25, poll)

    root.after(25, poll)
    root.mainloop()


if __name__ == "__main__":
    _run_overlay_ui_process()
