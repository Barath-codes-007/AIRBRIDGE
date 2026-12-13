import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import "@testing-library/jest-dom/vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { FloatingPopup } from "../src/components/FloatingPopup";
import { HandCursorOverlay } from "../src/components/HandCursorOverlay";
import { IncomingBanner } from "../src/components/IncomingBanner";
import { WelcomeScreen } from "../src/screens/WelcomeScreen";
import { sha256Hex } from "../src/utils/sha256";
import type {
  DeviceInfo,
  PairingInfo,
  PendingScreenshotMeta,
  PopupState,
  TransferProgressEvent,
  VisionFrameState,
} from "../src/types/airbridge";

const BASE_VISION: VisionFrameState = {
  camera_available: true,
  permission_denied: false,
  lighting_quality: "good",
  brightness: 128,
  fps: 30,
  hand_detected: false,
  gesture: "none",
  palm_score: 0.1,
  fist_score: 0.1,
  cursor_x: 0.5,
  cursor_y: 0.5,
  trail: [],
  landmarks: [],
  mode: "sender_capture",
  hold_progress: 0,
  timestamp: 100,
};

describe("FloatingPopup (10-second countdown & air-cursor activation)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("makes entire popup card interactive (no small button), requires dwell, and cancels if hand leaves early", () => {
    const onActivate = vi.fn();
    const onDismiss = vi.fn();
    const popup: PopupState = {
      visible: true,
      transfer_id: "tr-101",
      capture_index: 1,
      thumbnail_b64: "data:image/jpeg;base64,abc",
      remaining_seconds: 9.8,
      duration_seconds: 10,
      activated_by_cursor: false,
    };

    const { rerender } = render(
      <FloatingPopup
        popup={popup}
        vision={BASE_VISION}
        dwellMs={450}
        onActivateTo3D={onActivate}
        onDismiss={onDismiss}
      />
    );

    expect(screen.getByText(/Screenshot Captured #001/i)).toBeInTheDocument();
    expect(screen.getByText("9.8s")).toBeInTheDocument();
    expect(screen.getByText(/Stays pending after 10s/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Enter 3D Space$/i })).not.toBeInTheDocument();

    // Mock popup bounding rect
    const dialog = screen.getByRole("button", { name: /Captured screenshot notification/i });
    vi.spyOn(dialog, "getBoundingClientRect").mockReturnValue({
      left: 700,
      right: 1092,
      top: 500,
      bottom: 800,
      width: 392,
      height: 300,
      x: 700,
      y: 500,
      toJSON: () => ({}),
    });

    Object.defineProperty(window, "innerWidth", { value: 1280, configurable: true });
    Object.defineProperty(window, "innerHeight", { value: 900, configurable: true });

    // Enter popup and dwell only 200ms (< 450ms) -> must NOT activate yet
    rerender(
      <FloatingPopup
        popup={popup}
        vision={{
          ...BASE_VISION,
          hand_detected: true,
          cursor_x: 0.7, // 896px -> inside [700, 1092]
          cursor_y: 0.7, // 630px -> inside [500, 800]
        }}
        dwellMs={450}
        onActivateTo3D={onActivate}
        onDismiss={onDismiss}
      />
    );
    act(() => {
      vi.advanceTimersByTime(200);
    });
    expect(onActivate).not.toHaveBeenCalled();

    // Move hand OUTSIDE popup before confirmation -> cancels dwell!
    rerender(
      <FloatingPopup
        popup={popup}
        vision={{
          ...BASE_VISION,
          hand_detected: true,
          cursor_x: 0.1,
          cursor_y: 0.1,
        }}
        dwellMs={450}
        onActivateTo3D={onActivate}
        onDismiss={onDismiss}
      />
    );
    act(() => {
      vi.advanceTimersByTime(600);
    });
    expect(onActivate).not.toHaveBeenCalled();

    // Re-enter popup and complete full 450ms dwell -> activates once!
    rerender(
      <FloatingPopup
        popup={popup}
        vision={{
          ...BASE_VISION,
          hand_detected: true,
          cursor_x: 0.72,
          cursor_y: 0.72,
        }}
        dwellMs={450}
        onActivateTo3D={onActivate}
        onDismiss={onDismiss}
      />
    );
    act(() => {
      vi.advanceTimersByTime(500);
    });
    expect(onActivate).toHaveBeenCalledTimes(1);
  });
});

describe("IncomingBanner (multi-screenshot non-overlapping stack)", () => {
  it("renders multiple incoming transfers concurrently with progress and actions", () => {
    const onDismiss = vi.fn();
    const onClearAll = vi.fn();
    const onError = vi.fn();

    const items: TransferProgressEvent[] = [
      {
        transfer_id: "tr-1",
        capture_index: 1,
        filename: "airbridge_001.png",
        source_device_id: "dev-a",
        source_device_name: "Studio PC",
        target_device_id: "dev-b",
        target_device_name: "Laptop",
        workflow: "workflow_b",
        status: "delivered",
        bytes_transferred: 20480,
        total_bytes: 20480,
        progress_pct: 100,
        sha256: "abc",
        verified: true,
        timestamp: 1000,
      },
      {
        transfer_id: "tr-2",
        capture_index: 2,
        filename: "airbridge_002.png",
        source_device_id: "dev-a",
        source_device_name: "Studio PC",
        target_device_id: "dev-b",
        target_device_name: "Laptop",
        workflow: "workflow_b",
        status: "transferring",
        bytes_transferred: 10240,
        total_bytes: 20480,
        progress_pct: 50,
        sha256: "def",
        verified: false,
        timestamp: 1001,
      },
    ];

    render(
      <IncomingBanner
        notifications={items}
        onDismiss={onDismiss}
        onClearAll={onClearAll}
        onError={onError}
      />
    );

    expect(screen.getByText(/2 incoming transfers/i)).toBeInTheDocument();
    expect(screen.getByText(/airbridge_001.png/)).toBeInTheDocument();
    expect(screen.getByText(/airbridge_002.png/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Open/i })).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText(/Dismiss airbridge_001.png/i));
    expect(onDismiss).toHaveBeenCalledWith("tr-1");
  });
});

describe("WelcomeScreen (Dashboard overview)", () => {
  it("displays connected devices, pairing code, webcam/gesture status, pending count, and history", () => {
    const devices: DeviceInfo[] = [
      {
        device_id: "dev-self",
        device_name: "Main Workstation",
        device_category: "desktop_pc",
        host: "192.168.1.10",
        port: 8765,
        online: true,
        is_self: true,
        can_receive_workflow_b: true,
        last_seen: 1000,
        capabilities: ["ws_transfer"],
      },
      {
        device_id: "dev-phone",
        device_name: "Pixel Phone",
        device_category: "smartphone",
        host: "192.168.1.25",
        port: 0,
        online: true,
        is_self: false,
        can_receive_workflow_b: false,
        last_seen: 1000,
        capabilities: ["browser_receiver"],
      },
    ];
    const pairingInfo: PairingInfo = {
      device_id: "dev-self",
      device_name: "Main Workstation",
      device_category: "desktop_pc",
      session_id: "sess-123",
      lan_ip: "192.168.1.10",
      port: 8765,
      pairing_code: "XY79AB",
      pairing_expires_at: 9999999999,
      join_url: "http://192.168.1.10:8765/pair?code=XY79AB",
      qr_data_url: "data:image/png;base64,AAA",
    };
    const pending: PendingScreenshotMeta[] = [
      {
        transfer_id: "tr-p1",
        capture_index: 1,
        session_id: "sess-123",
        source_device_id: "dev-self",
        source_device_name: "Main Workstation",
        source_host: "192.168.1.10",
        source_port: 8765,
        filename: "shot_001.png",
        mime_type: "image/png",
        size_bytes: 12000,
        width: 1920,
        height: 1080,
        sha256: "sha1",
        thumbnail_b64: "data:image/jpeg;base64,abc",
        created_at: 1000,
        expires_at: 2800,
        status: "pending",
        delivered_to: [],
        acked_by: [],
      },
    ];

    render(
      <WelcomeScreen
        pairingInfo={pairingInfo}
        devices={devices}
        localPending={pending}
        remotePending={[]}
        history={[]}
        vision={BASE_VISION}
        onNavigate={vi.fn()}
        onCaptureNow={vi.fn()}
        onPullWorkflowB={vi.fn()}
        onToast={vi.fn()}
      />
    );

    expect(screen.getByText("XY79AB")).toBeInTheDocument();
    expect(screen.getByText(/Main Workstation/i)).toBeInTheDocument();
    expect(screen.getByText(/Pixel Phone/i)).toBeInTheDocument();
    expect(screen.getByText(/30 FPS/i)).toBeInTheDocument();
    expect(screen.getByText(/1 local • 0 remote/i)).toBeInTheDocument();
  });
});

describe("sha256Hex utility", () => {
  it("computes standard SHA-256 hex digest", async () => {
    const bytes = new TextEncoder().encode("airbridge");
    expect(await sha256Hex(bytes)).toBe(
      "db1386667799618d974aa48b62c8b1b1197bdcbcc97300236d594ad05519d72e"
    );
    const abc = new TextEncoder().encode("abc");
    expect(await sha256Hex(abc)).toBe(
      "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    );
  });
});

describe("HandCursorOverlay (cursor visibility & gesture confirmation)", () => {
  it("renders cursor reticle and open-palm confirmation percentage when hand is detected", () => {
    const { rerender } = render(<HandCursorOverlay vision={BASE_VISION} />);
    expect(screen.queryByText(/CURSOR/i)).not.toBeInTheDocument();

    rerender(
      <HandCursorOverlay
        vision={{
          ...BASE_VISION,
          hand_detected: true,
          gesture: "open_palm",
          hold_progress: 0.65,
          trail: [
            [0.4, 0.4],
            [0.5, 0.5],
          ],
        }}
      />
    );
    expect(screen.getByText(/CONFIRM 65%/i)).toBeInTheDocument();
  });
});
