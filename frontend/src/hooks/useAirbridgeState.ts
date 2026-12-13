import { useCallback, useEffect, useState } from "react";
import { api } from "../services/api";
import { localWs } from "../services/wsClient";
import type {
  AppScreen,
  DeviceInfo,
  InteractionMode,
  PairingInfo,
  PendingScreenshotMeta,
  PopupState,
  ReceivedFileRecord,
  TransferProgressEvent,
  VisionFrameState,
} from "../types/airbridge";

const DEFAULT_VISION: VisionFrameState = {
  camera_available: false,
  permission_denied: false,
  lighting_quality: "unknown",
  brightness: 0,
  fps: 0,
  hand_detected: false,
  gesture: "none",
  palm_score: 0,
  fist_score: 0,
  cursor_x: 0.5,
  cursor_y: 0.5,
  trail: [],
  landmarks: [],
  mode: "sender_capture",
  hold_progress: 0,
  timestamp: 0,
};

const DEFAULT_POPUP: PopupState = {
  visible: false,
  remaining_seconds: 0,
  duration_seconds: 10,
  activated_by_cursor: false,
};

function upsertIncomingQueue(
  prev: TransferProgressEvent[],
  ev: TransferProgressEvent
): TransferProgressEvent[] {
  const idx = prev.findIndex((item) => item.transfer_id === ev.transfer_id);
  if (idx >= 0) {
    const next = [...prev];
    // Preserve thumbnail preview if chunk updates omit it
    next[idx] = { ...ev, preview_b64: ev.preview_b64 ?? prev[idx].preview_b64 };
    return next;
  }
  return [ev, ...prev].slice(0, 12);
}

export function useAirbridgeState() {
  const [screen, setScreen] = useState<AppScreen>("welcome");
  const [pairingInfo, setPairingInfo] = useState<PairingInfo | null>(null);
  const [devices, setDevices] = useState<DeviceInfo[]>([]);
  const [localPending, setLocalPending] = useState<PendingScreenshotMeta[]>([]);
  const [remotePending, setRemotePending] = useState<PendingScreenshotMeta[]>([]);
  const [popup, setPopup] = useState<PopupState>(DEFAULT_POPUP);
  const [vision, setVision] = useState<VisionFrameState>(DEFAULT_VISION);
  const [history, setHistory] = useState<TransferProgressEvent[]>([]);
  const [receivedFiles, setReceivedFiles] = useState<ReceivedFileRecord[]>([]);
  const [incomingNotifications, setIncomingNotifications] = useState<TransferProgressEvent[]>([]);
  const [outgoingBanner, setOutgoingBanner] = useState<TransferProgressEvent | null>(null);
  const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(null);
  const [activeTransferId, setActiveTransferId] = useState<string | null>(null);
  const [popupDwellMs, setPopupDwellMs] = useState<number>(450);
  const [toast, setToast] = useState<{ kind: "info" | "success" | "warning" | "error"; text: string } | null>(
    null
  );

  const showToast = useCallback(
    (kind: "info" | "success" | "warning" | "error", text: string) => {
      setToast({ kind, text });
    },
    []
  );

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(null), 4200);
    return () => clearTimeout(t);
  }, [toast]);

  const dismissIncomingNotification = useCallback((transferId: string) => {
    setIncomingNotifications((prev) => prev.filter((item) => item.transfer_id !== transferId));
  }, []);

  const clearIncomingNotifications = useCallback(() => {
    setIncomingNotifications([]);
  }, []);

  const refreshPairing = useCallback(async () => {
    try {
      const info = await api.getPairingInfo();
      setPairingInfo(info);
    } catch {
      // backend might still be booting
    }
  }, []);

  useEffect(() => {
    refreshPairing();
    api
      .getSettings()
      .then((s) => {
        if (s.popup_dwell_ms) setPopupDwellMs(s.popup_dwell_ms);
      })
      .catch(() => {});

    const reportVisibility = () => {
      localWs.send({ action: "window_visibility", hidden: document.hidden });
    };
    document.addEventListener("visibilitychange", reportVisibility);
    window.addEventListener("blur", () => localWs.send({ action: "window_visibility", hidden: document.hidden }));

    localWs.connect();
    const unsub = localWs.subscribe((msg) => {
      const { type, data } = msg;
      if (type === "vision_state") {
        setVision(data as VisionFrameState);
      } else if (type === "ecosystem_state") {
        const snap = data as {
          devices?: DeviceInfo[];
          local_pending?: PendingScreenshotMeta[];
          remote_pending?: PendingScreenshotMeta[];
          popup?: PopupState;
          history?: TransferProgressEvent[];
          received_files?: ReceivedFileRecord[];
        };
        if (snap.devices) setDevices(snap.devices);
        if (snap.local_pending) setLocalPending(snap.local_pending);
        if (snap.remote_pending) setRemotePending(snap.remote_pending);
        if (snap.popup) setPopup(snap.popup);
        if (snap.history) setHistory(snap.history);
        if (snap.received_files) setReceivedFiles(snap.received_files);
      } else if (type === "popup_tick") {
        setPopup(data as PopupState);
      } else if (type === "popup_expired") {
        setPopup(data as PopupState);
        showToast("info", "10s popup dismissed — screenshot preserved in pending queue.");
      } else if (type === "screenshot_captured") {
        const payload = data as { meta: PendingScreenshotMeta; popup: PopupState };
        setPopup(payload.popup);
        setActiveTransferId(payload.meta.transfer_id);
        showToast("success", `Captured ${payload.meta.filename} — pending transfer ready.`);
      } else if (type === "enter_spatial_3d") {
        const payload = data as { transfer_id: string | null };
        if (payload.transfer_id) setActiveTransferId(payload.transfer_id);
        setScreen("spatial");
      } else if (type === "incoming_transfer") {
        const ev = data as TransferProgressEvent;
        setIncomingNotifications((prev) => upsertIncomingQueue(prev, ev));
        if (ev.status === "delivered") {
          showToast("success", `Received ${ev.filename} from ${ev.source_device_name}`);
        } else if (ev.status === "failed") {
          showToast("error", ev.error || "Incoming transfer failed");
        }
      } else if (type === "outgoing_transfer") {
        const ev = data as TransferProgressEvent;
        setOutgoingBanner(ev);
        if (ev.status === "delivered") {
          showToast("success", `Delivered ${ev.filename} to ${ev.target_device_name}`);
        } else if (ev.status === "failed") {
          showToast("error", ev.error || "Transfer failed — retained for retry");
        }
      } else if (type === "workflow_b_status") {
        const st = data as { status: string; message: string };
        if (st.status === "empty") {
          showToast("info", st.message);
        } else if (st.status === "completed") {
          showToast("success", st.message);
        } else if (st.status === "partial" || st.status === "failed") {
          showToast("warning", st.message);
        }
      } else if (type === "capture_error") {
        const err = data as { error: string };
        showToast("error", err.error);
      }
    });
    return () => {
      document.removeEventListener("visibilitychange", reportVisibility);
      unsub();
    };
  }, [refreshPairing, showToast]);

  // Synchronize backend interaction mode when switching screens
  useEffect(() => {
    let mode: InteractionMode = "sender_capture";
    if (screen === "spatial") {
      mode = "spatial_3d";
    } else if (popup.visible) {
      mode = "popup_active";
    }
    api
      .setVisionMode(mode, selectedDeviceId, activeTransferId)
      .catch(() => {});
  }, [screen, popup.visible, selectedDeviceId, activeTransferId]);

  const hoverDeviceIn3D = useCallback((deviceId: string | null) => {
    setSelectedDeviceId(deviceId);
    localWs.send({ action: "hover_device", device_id: deviceId });
  }, []);

  const enterSpatialWithTransfer = useCallback((transferId?: string) => {
    if (transferId) setActiveTransferId(transferId);
    setScreen("spatial");
  }, []);

  return {
    screen,
    setScreen,
    pairingInfo,
    refreshPairing,
    devices,
    localPending,
    remotePending,
    popup,
    vision,
    history,
    receivedFiles,
    incomingNotifications,
    dismissIncomingNotification,
    clearIncomingNotifications,
    outgoingBanner,
    setOutgoingBanner,
    selectedDeviceId,
    hoverDeviceIn3D,
    activeTransferId,
    setActiveTransferId,
    popupDwellMs,
    setPopupDwellMs,
    enterSpatialWithTransfer,
    toast,
    showToast,
  };
}
