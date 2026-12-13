import type {
  AirbridgeSettings,
  DeviceCategory,
  DiagnosticsData,
  InteractionMode,
  PairingInfo,
} from "../types/airbridge";

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options?.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      msg = body.detail || body.error || msg;
    } catch {
      // ignore parse failure
    }
    throw new Error(msg);
  }
  return res.json();
}

export const api = {
  getDevice: () => request<PairingInfo>("/api/device"),
  getPairingInfo: () => request<PairingInfo>("/api/pairing/info"),
  rotatePairingCode: () => request<PairingInfo>("/api/pairing/rotate", { method: "POST" }),
  joinEcosystem: (host: string, port: number, code: string) =>
    request<{ status: string; session_id: string }>("/api/pairing/join", {
      method: "POST",
      body: JSON.stringify({ host, port, code }),
    }),
  authorizeMobileDevice: (payload: {
    code: string;
    device_id?: string;
    device_name: string;
    device_category?: DeviceCategory;
    screen_width?: number;
  }) =>
    request<{
      session_id: string;
      session_key_b64: string;
      device_token: string;
      assigned_device_id: string;
      assigned_category: DeviceCategory;
      host_device: { device_id: string; device_name: string; device_category: DeviceCategory };
    }>("/api/pairing/authorize", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  unpairDevice: (deviceId: string) =>
    request<{ removed: boolean }>(`/api/pairing/devices/${encodeURIComponent(deviceId)}`, {
      method: "DELETE",
    }),
  captureScreenshot: () =>
    request<{ meta: unknown; popup: unknown }>("/api/screenshots/capture", { method: "POST" }),
  activatePopup: () =>
    request<{ transfer_id: string | null }>("/api/popup/activate", { method: "POST" }),
  dismissPopup: () =>
    request<{ dismissed: boolean }>("/api/popup/dismiss", { method: "POST" }),
  cancelPending: (transferId: string) =>
    request<{ cancelled: boolean }>(`/api/screenshots/pending/${encodeURIComponent(transferId)}`, {
      method: "DELETE",
    }),
  triggerWorkflowA: (transferId: string, targetDeviceId: string) =>
    request<{ ok: boolean; message: string }>("/api/transfers/workflow-a", {
      method: "POST",
      body: JSON.stringify({ transfer_id: transferId, target_device_id: targetDeviceId }),
    }),
  triggerWorkflowB: () =>
    request<{ status: string; received: string[]; failed: unknown[]; message: string }>(
      "/api/transfers/workflow-b",
      { method: "POST" }
    ),
  retryTransfer: (transferId: string, targetDeviceId?: string) =>
    request<{ ok?: boolean; message: string }>(
      `/api/transfers/retry/${encodeURIComponent(transferId)}${
        targetDeviceId ? `?target_device_id=${encodeURIComponent(targetDeviceId)}` : ""
      }`,
      { method: "POST" }
    ),
  openReceivedFile: (transferId: string) =>
    request<{ opened: boolean; path: string }>(
      `/api/transfers/received/${encodeURIComponent(transferId)}/open`,
      { method: "POST" }
    ),
  setVisionMode: (
    mode: InteractionMode,
    selectedTargetDeviceId?: string | null,
    activeTransferId?: string | null
  ) =>
    request("/api/vision/mode", {
      method: "POST",
      body: JSON.stringify({
        mode,
        selected_target_device_id: selectedTargetDeviceId ?? null,
        active_transfer_id: activeTransferId ?? null,
      }),
    }),
  retryCamera: () =>
    request<{ camera_available: boolean; camera_error?: string; permission_denied: boolean }>(
      "/api/vision/camera/retry",
      { method: "POST" }
    ),
  getVisionPreview: () =>
    request<{ preview_b64: string | null; vision_state: unknown }>("/api/vision/preview"),
  getSettings: () => request<AirbridgeSettings>("/api/settings"),
  updateSettings: (payload: Partial<AirbridgeSettings>) =>
    request<AirbridgeSettings>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  getDiagnostics: () => request<DiagnosticsData>("/api/diagnostics"),
};
