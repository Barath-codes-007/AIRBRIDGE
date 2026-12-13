import {
  Activity,
  Box,
  Camera,
  Hand,
  Laptop,
  Link2,
  Send,
  Settings,
  Sparkles,
  Wifi,
} from "lucide-react";
import { FloatingPopup } from "./components/FloatingPopup";
import { HandCursorOverlay } from "./components/HandCursorOverlay";
import { IncomingBanner } from "./components/IncomingBanner";
import { SpatialScene } from "./components/spatial/SpatialScene";
import { useAirbridgeState } from "./hooks/useAirbridgeState";
import { CalibrationScreen } from "./screens/CalibrationScreen";
import { DevicesScreen } from "./screens/DevicesScreen";
import { MobileReceiver } from "./screens/MobileReceiver";
import { PairingScreen } from "./screens/PairingScreen";
import { SettingsScreen } from "./screens/SettingsScreen";
import { TrackingScreen } from "./screens/TrackingScreen";
import { TransfersScreen } from "./screens/TransfersScreen";
import { WelcomeScreen } from "./screens/WelcomeScreen";
import { api } from "./services/api";
import type { AppScreen } from "./types/airbridge";

const NAV_ITEMS: Array<{ id: AppScreen; label: string; icon: React.ReactNode }> = [
  { id: "welcome", label: "Dashboard", icon: <Sparkles size={14} /> },
  { id: "pairing", label: "Pairing", icon: <Link2 size={14} /> },
  { id: "devices", label: "Devices", icon: <Laptop size={14} /> },
  { id: "calibration", label: "Webcam", icon: <Camera size={14} /> },
  { id: "tracking", label: "Gestures", icon: <Hand size={14} /> },
  { id: "spatial", label: "3D Space", icon: <Box size={14} /> },
  { id: "transfers", label: "Transfers", icon: <Send size={14} /> },
  { id: "settings", label: "Settings", icon: <Settings size={14} /> },
];

export function App() {
  const path = window.location.pathname;
  if (path.startsWith("/pair") || path.startsWith("/mobile")) {
    return <MobileReceiver />;
  }

  return <DesktopShell />;
}

function DesktopShell() {
  const {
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
    selectedDeviceId,
    hoverDeviceIn3D,
    activeTransferId,
    setActiveTransferId,
    popupDwellMs,
    setPopupDwellMs,
    enterSpatialWithTransfer,
    toast,
    showToast,
  } = useAirbridgeState();

  const onlineCount = devices.filter((d) => d.online).length;

  const handleCaptureNow = async () => {
    try {
      await api.captureScreenshot();
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Screenshot capture failed");
    }
  };

  const handlePullWorkflowB = async () => {
    try {
      await api.triggerWorkflowB();
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Workflow B pull failed");
    }
  };

  const handleActivatePopup = async () => {
    try {
      const res = await api.activatePopup();
      if (res.transfer_id) setActiveTransferId(res.transfer_id);
      setScreen("spatial");
    } catch {
      setScreen("spatial");
    }
  };

  const handleDismissPopup = async () => {
    try {
      await api.dismissPopup();
    } catch {
      // ignore
    }
  };

  const handleSendQuick = async (transferId: string, targetDeviceId: string) => {
    try {
      await api.triggerWorkflowA(transferId, targetDeviceId);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Transfer failed");
    }
  };

  return (
    <div className="app-shell">
      {/* Top Navigation HUD */}
      <header className="top-hud">
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <div
            style={{
              width: 28,
              height: 28,
              borderRadius: 8,
              background: "linear-gradient(135deg, #0284c7, #2563eb)",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              border: "1px solid rgba(125, 211, 252, 0.35)",
            }}
          >
            <Activity size={15} color="#fff" />
          </div>
          <span className="display-title" style={{ fontSize: 15, fontWeight: 700, letterSpacing: "0.04em" }}>
            AIRBRIDGE
          </span>
        </div>

        <nav className="nav-pills" aria-label="Primary navigation">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-pill ${screen === item.id ? "active" : ""}`}
              onClick={() => setScreen(item.id)}
            >
              {item.icon}
              <span>{item.label}</span>
              {item.id === "transfers" && localPending.length + remotePending.length > 0 && (
                <span
                  className="mono"
                  style={{
                    fontSize: 10.5,
                    padding: "1px 6px",
                    borderRadius: 999,
                    background: "rgba(56, 189, 248, 0.18)",
                    color: "#7dd3fc",
                  }}
                >
                  {localPending.length + remotePending.length}
                </span>
              )}
            </button>
          ))}
        </nav>

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <span className={`badge ${vision.camera_available ? "badge-online" : "badge-amber"}`}>
            <Camera size={12} />
            {vision.camera_available ? (vision.hand_detected ? "Hand Active" : "Cam Ready") : "No Cam"}
          </span>
          <span className="badge badge-cyan">
            <Wifi size={12} />
            {onlineCount}
          </span>
        </div>
      </header>

      {/* Active Screen */}
      <main style={{ flex: 1, display: "flex", flexDirection: "column" }}>
        {screen === "welcome" && (
          <WelcomeScreen
            pairingInfo={pairingInfo}
            devices={devices}
            localPending={localPending}
            remotePending={remotePending}
            history={history}
            vision={vision}
            onNavigate={setScreen}
            onCaptureNow={handleCaptureNow}
            onPullWorkflowB={handlePullWorkflowB}
            onToast={showToast}
          />
        )}
        {screen === "pairing" && (
          <PairingScreen
            pairingInfo={pairingInfo}
            devices={devices}
            onRefresh={refreshPairing}
            onToast={showToast}
          />
        )}
        {screen === "devices" && (
          <DevicesScreen
            devices={devices}
            localPending={localPending}
            remotePending={remotePending}
            onNavigate={setScreen}
            onEnterSpatial={() => setScreen("spatial")}
            onSendQuick={handleSendQuick}
            onPullWorkflowB={handlePullWorkflowB}
          />
        )}
        {screen === "calibration" && (
          <CalibrationScreen vision={vision} onToast={showToast} />
        )}
        {screen === "tracking" && (
          <TrackingScreen
            vision={vision}
            remotePendingCount={remotePending.length}
            onCaptureNow={handleCaptureNow}
            onPullWorkflowB={handlePullWorkflowB}
            onToast={showToast}
          />
        )}
        {screen === "spatial" && (
          <SpatialScene
            devices={devices}
            localPending={localPending}
            activeTransferId={activeTransferId}
            onSelectTransferId={setActiveTransferId}
            selectedDeviceId={selectedDeviceId}
            onHoverDevice={hoverDeviceIn3D}
            vision={vision}
            outgoingBanner={outgoingBanner}
            onExit3D={() => setScreen("devices")}
            onGoToPairing={() => setScreen("pairing")}
            onToast={showToast}
          />
        )}
        {screen === "transfers" && (
          <TransfersScreen
            localPending={localPending}
            remotePending={remotePending}
            history={history}
            receivedFiles={receivedFiles}
            onEnterSpatialWith={enterSpatialWithTransfer}
            onPullWorkflowB={handlePullWorkflowB}
            onToast={showToast}
          />
        )}
        {screen === "settings" && (
          <SettingsScreen
            onToast={showToast}
            onRefreshPairing={refreshPairing}
            onDwellChanged={setPopupDwellMs}
          />
        )}
      </main>

      {/* Floating 10-Second Screenshot Notification */}
      <FloatingPopup
        popup={popup}
        vision={vision}
        dwellMs={popupDwellMs}
        onActivateTo3D={handleActivatePopup}
        onDismiss={handleDismissPopup}
      />

      {/* Top Non-Overlapping Incoming Transfer Stack */}
      <IncomingBanner
        notifications={incomingNotifications}
        onDismiss={dismissIncomingNotification}
        onClearAll={clearIncomingNotifications}
        onError={(msg) => showToast("error", msg)}
      />

      {/* Hand-controlled virtual air cursor + trail */}
      <HandCursorOverlay vision={vision} />

      {/* Toast Notification */}
      {toast && (
        <div
          className="glass-panel-glow"
          style={{
            position: "fixed",
            left: 20,
            bottom: 20,
            zIndex: 92,
            padding: "10px 15px",
            fontSize: 12.5,
            borderColor:
              toast.kind === "error"
                ? "rgba(244, 63, 94, 0.55)"
                : toast.kind === "success"
                  ? "rgba(16, 185, 129, 0.55)"
                  : toast.kind === "warning"
                    ? "rgba(245, 158, 11, 0.55)"
                    : "rgba(56, 189, 248, 0.55)",
          }}
        >
          {toast.text}
        </div>
      )}
    </div>
  );
}

export default App;
