import { useCallback, useEffect, useState } from "react";
import {
  API_BASE_URL,
  CHECKPOINTS,
  CheckpointId,
  LatestResponse,
  LimitStatus,
  ParameterKey,
  Reading,
  SourceType,
  Threshold,
  checkpointLabel,
  evaluateParameterStatus,
  fetchLatestReadings,
  fetchThresholds,
  updateDeviceCheckpoint,
} from "../api";

const POLL_MS = 5000;
const CONNECTED_WINDOW_MS = 30000;

type ConnectionState = "Connected" | "Waiting for data" | "Disconnected";

function pickLatestReading(data: LatestResponse | null): Reading | null {
  if (!data) return null;
  let newest: Reading | null = null;
  for (const reading of Object.values(data.checkpoints)) {
    if (!reading) continue;
    if (!newest || new Date(reading.recorded_at) > new Date(newest.recorded_at)) {
      newest = reading;
    }
  }
  return newest;
}

function getConnectionState(realData: LatestResponse | null, nowMs: number): ConnectionState {
  const latestReal = pickLatestReading(realData);
  const deviceTimes = (realData?.devices ?? [])
    .map((d) => d.last_seen_at)
    .filter((t): t is string => Boolean(t))
    .map((t) => new Date(t).getTime());

  const candidateTimes: number[] = [...deviceTimes];
  if (latestReal) {
    candidateTimes.push(new Date(latestReal.recorded_at).getTime());
  }

  if (candidateTimes.length === 0) {
    return "Waiting for data";
  }

  const mostRecent = Math.max(...candidateTimes);
  return nowMs - mostRecent < CONNECTED_WINDOW_MS ? "Connected" : "Disconnected";
}

function formatTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString();
}

function statusChipClass(status: LimitStatus): string {
  if (status === "Outside configured limits; inspect") return "badge badge-disconnected";
  if (status === "Watch") return "badge badge-test";
  return "badge badge-connected";
}

export function Dashboard() {
  const [source, setSource] = useState<SourceType>("esp32");
  const [viewData, setViewData] = useState<LatestResponse | null>(null);
  const [realData, setRealData] = useState<LatestResponse | null>(null);
  const [thresholds, setThresholds] = useState<Partial<Record<ParameterKey, Threshold>>>({});
  const [loading, setLoading] = useState<boolean>(true);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [error, setError] = useState<string | null>(null);

  const [deviceId, setDeviceId] = useState<string>("esp32-1");
  const [selectedCheckpoint, setSelectedCheckpoint] = useState<CheckpointId>("water_source");
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [saving, setSaving] = useState<boolean>(false);

  const loadData = useCallback(async () => {
    try {
      const esp32Latest = await fetchLatestReadings("esp32");
      setRealData(esp32Latest);

      if (source === "esp32") {
        setViewData(esp32Latest);
      } else {
        const filteredLatest = await fetchLatestReadings(source);
        setViewData(filteredLatest);
      }

      const firstDevice = esp32Latest.devices[0];
      if (firstDevice) {
        setDeviceId((prev) => (prev === "esp32-1" ? firstDevice.device_id : prev));
        setSelectedCheckpoint((prev) => {
          const valid = CHECKPOINTS.some((cp) => cp.id === firstDevice.active_checkpoint);
          return valid && prev === "water_source"
            ? (firstDevice.active_checkpoint as CheckpointId)
            : prev;
        });
      }

      setNowMs(Date.now());
      setError(null);
    } catch (err) {
      setError(
        err instanceof Error
          ? `Could not reach backend (${API_BASE_URL}): ${err.message}`
          : "Could not reach backend."
      );
    } finally {
      setLoading(false);
    }
  }, [source]);

  useEffect(() => {
    void loadData();
    const intervalId = window.setInterval(() => {
      void loadData();
    }, POLL_MS);
    return () => window.clearInterval(intervalId);
  }, [loadData]);

  useEffect(() => {
    fetchThresholds()
      .then((list) => {
        const map: Partial<Record<ParameterKey, Threshold>> = {};
        for (const item of list) {
          map[item.parameter] = item;
        }
        setThresholds(map);
      })
      .catch(() => {
        // Backend error banner is already shown by loadData.
      });
  }, []);

  const latestReading = pickLatestReading(viewData);
  const connectionState = getConnectionState(realData, nowMs);
  const badgeClass =
    connectionState === "Connected"
      ? "badge badge-connected"
      : connectionState === "Disconnected"
        ? "badge badge-disconnected"
        : "badge badge-waiting";

  const isNonRealSource =
    latestReading !== null && latestReading.source !== "esp32";

  async function handleSaveCheckpoint(event: React.FormEvent) {
    event.preventDefault();
    const trimmedId = deviceId.trim();
    if (!trimmedId) {
      setSaveMessage("Please enter a device ID.");
      return;
    }

    setSaving(true);
    setSaveMessage(null);
    try {
      const updated = await updateDeviceCheckpoint(trimmedId, selectedCheckpoint);
      setSaveMessage(
        `Saved: ${updated.device_id} -> ${checkpointLabel(updated.active_checkpoint)}`
      );
      await loadData();
    } catch (err) {
      setSaveMessage(err instanceof Error ? err.message : "Failed to save checkpoint.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="page">
      <div className="page-top">
        <div>
          <h1>Dashboard</h1>
          <p className="muted">
            Polling every 5 seconds &middot; API: <code>{API_BASE_URL}</code>
          </p>
        </div>

        <div className="status-group">
          <span className={badgeClass}>{connectionState}</span>
          {isNonRealSource && (
            <span className="badge badge-test">Test data</span>
          )}
        </div>
      </div>

      <div className="toolbar">
        <label className="field-inline">
          <span>Source</span>
          <select
            value={source}
            onChange={(e) => setSource(e.target.value as SourceType)}
          >
            <option value="esp32">esp32 (real sensor)</option>
            <option value="test">test</option>
            <option value="simulated">simulated</option>
          </select>
        </label>

        {source !== "esp32" && (
          <span className="badge badge-test">Viewing {source} (Test data)</span>
        )}
      </div>

      {error && <div className="error-banner">{error}</div>}

      {loading ? (
        <div className="empty-card">
          <p className="muted">Loading latest readings...</p>
        </div>
      ) : !latestReading ? (
        <div className="empty-card">
          <p className="empty-title">
            {source === "esp32"
              ? "Waiting for the first reading from the ESP32"
              : `No readings found with source "${source}".`}
          </p>
          <p className="muted">
            Connection status above only tracks real <code>esp32</code> readings.
          </p>
        </div>
      ) : (
        <>
          <div className="meta-bar">
            <span>
              <strong>Checkpoint:</strong> {checkpointLabel(latestReading.checkpoint)}
            </span>
            <span>
              <strong>Last updated:</strong> {formatTime(latestReading.recorded_at)}
            </span>
            <span>
              <strong>Device:</strong> {latestReading.device_id}
            </span>
            {latestReading.source !== "esp32" && (
              <span className="badge badge-test">Test data ({latestReading.source})</span>
            )}
          </div>

          <div className="cards-grid">
            <article className="metric-card">
              <div className="metric-label">TDS</div>
              <div className="metric-value">
                {latestReading.tds_ppm.toFixed(1)} <span className="metric-unit">ppm</span>
              </div>
              <span className={statusChipClass(evaluateParameterStatus(latestReading.tds_ppm, thresholds.tds_ppm))}>
                {evaluateParameterStatus(latestReading.tds_ppm, thresholds.tds_ppm)}
              </span>
              <div className="metric-foot">Total dissolved solids</div>
            </article>

            <article className="metric-card">
              <div className="metric-label">
                Turbidity <span className="tag-uncalibrated">uncalibrated</span>
              </div>
              <div className="metric-value">
                {latestReading.turbidity_v.toFixed(2)} <span className="metric-unit">V</span>
              </div>
              <span className={statusChipClass(evaluateParameterStatus(latestReading.turbidity_v, thresholds.turbidity_v))}>
                {evaluateParameterStatus(latestReading.turbidity_v, thresholds.turbidity_v)}
              </span>
              <div className="metric-foot">Raw sensor voltage</div>
            </article>

            <article className="metric-card">
              <div className="metric-label">Temperature</div>
              <div className="metric-value">
                {latestReading.temperature_c.toFixed(1)} <span className="metric-unit">&deg;C</span>
              </div>
              <span className={statusChipClass(evaluateParameterStatus(latestReading.temperature_c, thresholds.temperature_c))}>
                {evaluateParameterStatus(latestReading.temperature_c, thresholds.temperature_c)}
              </span>
              <div className="metric-foot">DS18B20 probe</div>
            </article>
          </div>
        </>
      )}

      <section className="panel">
        <h2>Device Active Checkpoint</h2>
        <p className="muted">
          Choose which checkpoint the ESP32 is currently measuring.
        </p>
        <form className="checkpoint-form" onSubmit={handleSaveCheckpoint}>
          <label className="field">
            <span>Device ID</span>
            <input
              type="text"
              value={deviceId}
              onChange={(e) => setDeviceId(e.target.value)}
              placeholder="esp32-1"
            />
          </label>

          <label className="field">
            <span>Active checkpoint</span>
            <select
              value={selectedCheckpoint}
              onChange={(e) => setSelectedCheckpoint(e.target.value as CheckpointId)}
            >
              {CHECKPOINTS.map((cp) => (
                <option key={cp.id} value={cp.id}>
                  {cp.label}
                </option>
              ))}
            </select>
          </label>

          <button type="submit" className="btn-primary" disabled={saving}>
            {saving ? "Saving..." : "Save checkpoint"}
          </button>
        </form>
        {saveMessage && <p className="save-message">{saveMessage}</p>}
      </section>
    </section>
  );
}
