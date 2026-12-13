export type DeviceCategory = "desktop_pc" | "laptop" | "smartphone" | "tablet";

export type GestureType = "none" | "open_palm" | "closed_fist" | "hand_move";

export type InteractionMode =
  | "sender_capture"
  | "popup_active"
  | "spatial_3d"
  | "receiver_idle";

export type GestureEventType =
  | "tracking_active"
  | "tracking_lost"
  | "capture_triggered"
  | "cursor_moved"
  | "confirm_target_transfer"
  | "receiver_pull_pending";

export type TransferStatus =
  | "pending"
  | "transferring"
  | "delivered"
  | "failed"
  | "expired"
  | "cancelled";

export type AppScreen =
  | "welcome"
  | "pairing"
  | "devices"
  | "calibration"
  | "tracking"
  | "spatial"
  | "transfers"
  | "settings";

export interface DeviceInfo {
  device_id: string;
  device_name: string;
  device_category: DeviceCategory;
  host: string;
  port: number;
  online: boolean;
  is_self: boolean;
  can_receive_workflow_b: boolean;
  last_seen: number;
  latency_ms?: number | null;
  capabilities: string[];
}

export interface PendingScreenshotMeta {
  transfer_id: string;
  capture_index: number;
  session_id: string;
  source_device_id: string;
  source_device_name: string;
  source_host: string;
  source_port: number;
  filename: string;
  mime_type: string;
  size_bytes: number;
  width: number;
  height: number;
  sha256: string;
  thumbnail_b64: string;
  created_at: number;
  expires_at: number;
  status: TransferStatus;
  delivered_to: string[];
  acked_by: string[];
  last_error?: string | null;
}

export interface PopupState {
  visible: boolean;
  transfer_id?: string | null;
  capture_index?: number | null;
  thumbnail_b64?: string | null;
  started_at?: number | null;
  expires_at?: number | null;
  remaining_seconds: number;
  duration_seconds: number;
  activated_by_cursor: boolean;
}

export interface TransferProgressEvent {
  transfer_id: string;
  capture_index: number;
  filename: string;
  source_device_id: string;
  source_device_name: string;
  target_device_id: string;
  target_device_name: string;
  workflow: "workflow_a" | "workflow_b";
  status: TransferStatus;
  bytes_transferred: number;
  total_bytes: number;
  progress_pct: number;
  sha256: string;
  verified: boolean;
  error?: string | null;
  saved_path?: string | null;
  preview_b64?: string | null;
  timestamp: number;
}

export interface HandLandmarkPoint {
  x: number;
  y: number;
  z: number;
}

export interface VisionFrameState {
  camera_available: boolean;
  camera_error?: string | null;
  permission_denied: boolean;
  lighting_quality: "good" | "low" | "overexposed" | "unknown";
  brightness: number;
  fps: number;
  hand_detected: boolean;
  gesture: GestureType;
  palm_score: number;
  fist_score: number;
  cursor_x: number;
  cursor_y: number;
  trail: [number, number][];
  landmarks: HandLandmarkPoint[];
  mode: InteractionMode;
  event?: GestureEventType | null;
  hold_progress: number;
  timestamp: number;
}

export interface PairingInfo {
  device_id: string;
  device_name: string;
  device_category: DeviceCategory;
  session_id: string;
  lan_ip: string;
  port: number;
  pairing_code: string;
  pairing_expires_at: number;
  join_url: string;
  qr_data_url: string;
  discovered_peers?: Array<{
    device_id: string;
    device_name: string;
    device_category: DeviceCategory;
    host: string;
    port: number;
    last_seen: number;
  }>;
  paired_devices?: Array<{
    device_id: string;
    device_name: string;
    device_category: DeviceCategory;
    host: string;
    port: number;
    paired_at: number;
  }>;
}

export interface ReceivedFileRecord {
  transfer_id: string;
  filename: string;
  saved_path: string;
  source_device_id: string;
  source_device_name: string;
  size_bytes: number;
  sha256: string;
  received_at: number;
  preview_b64?: string | null;
}

export interface AirbridgeSettings {
  device_name: string;
  device_category: string;
  popup_duration_seconds: number;
  popup_dwell_ms: number;
  run_in_background: boolean;
  enable_native_overlay: boolean;
  session_ttl_seconds: number;
  mirror_camera: boolean;
  cursor_smoothing: number;
  cursor_deadzone: number;
  hover_dwell_ms: number;
  fist_threshold: number;
  palm_threshold: number;
  receiver_palm_hold_ms: number;
  gesture_cooldown_ms: number;
  camera_index: number;
}

export interface DiagnosticsData {
  device: {
    device_id: string;
    device_name: string;
    device_category: DeviceCategory;
    session_id: string;
  };
  camera: {
    available: boolean;
    error?: string | null;
    permission_denied: boolean;
    lighting_quality: string;
    brightness: number;
    fps: number;
    tracker_backend: string;
    tracker_error?: string | null;
  };
  network: {
    lan_ip: string;
    port: number;
    discovery_status: string;
    discovery_error?: string | null;
    connected_devices: number;
    total_devices: number;
  };
  transfers: {
    local_pending_count: number;
    remote_pending_count: number;
    received_count: number;
  };
  logs: Array<{
    timestamp: number;
    level: "info" | "warning" | "error";
    source: string;
    message: string;
  }>;
}
