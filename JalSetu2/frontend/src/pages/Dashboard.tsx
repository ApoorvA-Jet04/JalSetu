import { useCallback, useEffect, useState } from "react";
import {
  API_BASE_URL,
  AiInsightsResponse,
  CHECKPOINTS,
  CheckpointId,
  FirebaseSyncStatus,
  HealthResponse,
  LatestResponse,
  LimitStatus,
  ParameterKey,
  Reading,
  SourceType,
  Threshold,
  checkpointLabel,
  evaluateParameterStatus,
  fetchAiInsights,
  fetchFirebaseSyncStatus,
  fetchHealth,
  fetchLatestReadings,
  fetchThresholds,
  parseUtcDate,
  triggerFirebaseSync,
  updateDeviceCheckpoint,
} from "../api";

const POLL_MS = 5000;
const CONNECTED_WINDOW_MS = 30000;

type ConnectionState = "Connected" | "Waiting for data" | "Disconnected";

function pickLatestReading(data: LatestResponse | null): Reading | null {
  if (!data) return null;
  let newest: Reading | null = null;
  let newestMs = -Infinity;
  for (const reading of Object.values(data.checkpoints)) {
    if (!reading) continue;
    const ms = parseUtcDate(reading.recorded_at)?.getTime() ?? -Infinity;
    if (!newest || ms > newestMs) {
      newest = reading;
      newestMs = ms;
    }
  }
  return newest;
}

function getConnectionState(realData: LatestResponse | null, nowMs: number): ConnectionState {
  const latestReal = pickLatestReading(realData);
  const deviceTimes = (realData?.devices ?? [])
    .map((d) => parseUtcDate(d.last_seen_at)?.getTime() ?? null)
    .filter((t): t is number => t !== null);

  const candidateTimes: number[] = [...deviceTimes];
  const latestMs = parseUtcDate(latestReal?.recorded_at)?.getTime() ?? null;
  if (latestMs !== null) {
    candidateTimes.push(latestMs);
  }

  if (candidateTimes.length === 0) {
    return "Waiting for data";
  }

  const mostRecent = Math.max(...candidateTimes);
  return nowMs - mostRecent < CONNECTED_WINDOW_MS ? "Connected" : "Disconnected";
}

function formatTime(iso: string | null | undefined): string {
  const date = parseUtcDate(iso);
  if (!date) return "—";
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
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [insights, setInsights] = useState<AiInsightsResponse | null>(null);
  const [firebaseStatus, setFirebaseStatus] = useState<FirebaseSyncStatus | null>(null);
  const [syncingFirebase, setSyncingFirebase] = useState<boolean>(false);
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
      const [esp32Latest, healthInfo, insightsInfo, fbStatus] = await Promise.all([
        fetchLatestReadings("esp32"),
        fetchHealth().catch(() => null),
        fetchAiInsights().catch(() => null),
        fetchFirebaseSyncStatus().catch(() => null),
      ]);
      setRealData(esp32Latest);
      if (healthInfo) {
        setHealth(healthInfo);
      }
      if (insightsInfo) {
        setInsights(insightsInfo);
      }
      if (fbStatus) {
        setFirebaseStatus(fbStatus);
      }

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

        <button type="button" className="btn-secondary" onClick={() => void loadData()}>
          Refresh now
        </button>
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
            {health && (
              <span>
                <strong>API:</strong> {health.status} &middot; {health.reading_count} stored readings
              </span>
            )}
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
              <div className="metric-foot">
                {latestReading.turbidity_ntu !== null
                  ? `Raw voltage · ${latestReading.turbidity_ntu.toFixed(2)} NTU`
                  : "Raw sensor voltage · NTU unavailable"}
              </div>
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
        <div className="journey-head">
          <h2>AI Water Quality Insights</h2>
          {insights && (
            <span
              className={
                insights.overall_status === "Inspect"
                  ? "badge badge-disconnected"
                  : insights.overall_status === "Watch"
                    ? "badge badge-test"
                    : insights.overall_status === "Normal"
                      ? "badge badge-connected"
                      : "badge badge-waiting"
              }
            >
              {insights.overall_status}
            </span>
          )}
        </div>

        {!insights ? (
          <p className="muted">AI insights unavailable while backend is unreachable.</p>
        ) : (
          <>
            <p className="muted">{insights.summary}</p>
            <div className="evidence-box" style={{ marginTop: 10 }}>
              <div className="status-group">
                <strong>
                  Risk Score:{" "}
                  {insights.overall_risk_score !== null
                    ? `${insights.overall_risk_score} / 100`
                    : "—"}
                </strong>
                <span
                  className={
                    insights.overall_risk_category === "Critical" ||
                    insights.overall_risk_category === "High"
                      ? "badge badge-disconnected"
                      : insights.overall_risk_category === "Moderate"
                        ? "badge badge-test"
                        : insights.overall_risk_category === "Low"
                          ? "badge badge-connected"
                          : "badge badge-waiting"
                  }
                >
                  {insights.overall_risk_category}
                </span>
              </div>
              <p className="muted" style={{ marginTop: 4 }}>
                {insights.overall_risk_explanation}
              </p>
              <p className="muted" style={{ marginTop: 4, fontSize: "0.82rem" }}>
                <strong>Methodology:</strong> {insights.scoring_methodology}
              </p>
            </div>
            <div className="meta-bar" style={{ marginTop: 10 }}>
              <span>
                <strong>AI models trained:</strong> {insights.ai_models_trained} /{" "}
                {CHECKPOINTS.length}
              </span>
              <span>
                <strong>Open alerts:</strong> {insights.unacknowledged_alert_count}
              </span>
              <span>
                <strong>Updated:</strong> {formatTime(insights.generated_at)}
              </span>
            </div>

            <div className="table-wrap" style={{ marginTop: 12 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Checkpoint</th>
                    <th>Risk Score</th>
                    <th>Category</th>
                    <th>Real readings</th>
                    <th>AI model</th>
                    <th>Recommended action</th>
                  </tr>
                </thead>
                <tbody>
                  {insights.checkpoints.map((cp) => (
                    <tr key={cp.checkpoint}>
                      <td><strong>{cp.label}</strong></td>
                      <td>{cp.risk_score !== null ? `${cp.risk_score}/100` : "—"}</td>
                      <td>
                        <span
                          className={
                            cp.risk_category === "Critical" || cp.risk_category === "High"
                              ? "badge badge-disconnected"
                              : cp.risk_category === "Moderate"
                                ? "badge badge-test"
                                : cp.risk_category === "Low"
                                  ? "badge badge-connected"
                                  : "badge badge-waiting"
                          }
                        >
                          {cp.risk_category}
                        </span>
                      </td>
                      <td>{cp.reading_count}</td>
                      <td>{cp.ai_trained ? "Trained" : `Needs ${insights.ai_min_readings}`}</td>
                      <td>{cp.recommended_action}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {insights.deterioration.length > 0 && (
              <div style={{ marginTop: 12 }}>
                <h3>Cross-Checkpoint Deterioration Indicators</h3>
                <div className="alerts-list" style={{ marginTop: 8 }}>
                  {insights.deterioration.map((item, idx) => (
                    <article key={idx} className="evidence-box">
                      <div className="status-group">
                        <span
                          className={
                            item.severity === "inspect"
                              ? "badge badge-disconnected"
                              : "badge badge-test"
                          }
                        >
                          {item.severity}
                        </span>
                        <strong>
                          {item.from_label} &rarr; {item.to_label}
                        </strong>
                      </div>
                      <p style={{ margin: "6px 0 4px" }}>{item.explanation}</p>
                      <p className="muted">
                        <strong>Possible causes (unconfirmed):</strong>{" "}
                        {item.possible_causes.join("; ")}
                      </p>
                      <p className="muted">
                        <strong>Action:</strong> {item.recommended_action}
                      </p>
                    </article>
                  ))}
                </div>
              </div>
            )}

            {insights.detected_issues.length > 0 && (
              <div style={{ marginTop: 12 }}>
                <h3>Detected Anomalies &amp; Explanations</h3>
                <div className="alerts-list" style={{ marginTop: 8 }}>
                  {insights.detected_issues.map((issue, idx) => (
                    <article key={idx} className="evidence-box">
                      <div className="status-group">
                        <span
                          className={
                            issue.severity === "inspect"
                              ? "badge badge-disconnected"
                              : "badge badge-test"
                          }
                        >
                          {issue.severity}
                        </span>
                        <span className="badge badge-waiting">{issue.source_type}</span>
                        <strong>{issue.checkpoint_label}</strong>
                      </div>
                      <p style={{ margin: "6px 0 4px" }}>{issue.what_happened}</p>
                      <p className="muted">
                        <strong>Possible causes (unconfirmed):</strong>{" "}
                        {issue.possible_causes.join("; ")}
                      </p>
                      <p className="muted">
                        <strong>Recommended action:</strong> {issue.recommended_action}
                      </p>
                    </article>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </section>

      <section className="panel">
        <h2>Checkpoint Monitoring</h2>
        <p className="muted">
          Latest {source} reading recorded at each stage of the water journey.
        </p>
        <div className="table-wrap" style={{ marginTop: 10 }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Checkpoint</th>
                <th>TDS (ppm)</th>
                <th>Turbidity (V)</th>
                <th>NTU</th>
                <th>Temp (&deg;C)</th>
                <th>Updated</th>
              </tr>
            </thead>
            <tbody>
              {CHECKPOINTS.map((cp) => {
                const cpReading = viewData?.checkpoints[cp.id] ?? null;
                return (
                  <tr key={cp.id}>
                    <td><strong>{cp.label}</strong></td>
                    <td>{cpReading ? cpReading.tds_ppm.toFixed(1) : "—"}</td>
                    <td>{cpReading ? cpReading.turbidity_v.toFixed(2) : "—"}</td>
                    <td>
                      {cpReading && cpReading.turbidity_ntu !== null
                        ? cpReading.turbidity_ntu.toFixed(2)
                        : "—"}
                    </td>
                    <td>{cpReading ? cpReading.temperature_c.toFixed(1) : "—"}</td>
                    <td>{cpReading ? formatTime(cpReading.recorded_at) : "No reading yet"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel">
        <div className="journey-head">
          <h2>Firebase Synchronization Status</h2>
          <div className="status-group">
            {firebaseStatus && (
              <span
                className={
                  firebaseStatus.status === "ok"
                    ? "badge badge-connected"
                    : firebaseStatus.status === "degraded"
                      ? "badge badge-disconnected"
                      : "badge badge-waiting"
                }
              >
                {firebaseStatus.status === "ok"
                  ? "Synced"
                  : firebaseStatus.status === "degraded"
                    ? "Degraded / Retrying"
                    : "Idle"}
              </span>
            )}
            <button
              type="button"
              className="btn-secondary"
              disabled={syncingFirebase}
              onClick={async () => {
                setSyncingFirebase(true);
                try {
                  await triggerFirebaseSync();
                  await loadData();
                } catch (err) {
                  setError(
                    err instanceof Error ? `Firebase sync error: ${err.message}` : "Firebase sync failed."
                  );
                } finally {
                  setSyncingFirebase(false);
                }
              }}
            >
              {syncingFirebase ? "Syncing..." : "Sync / Retry"}
            </button>
          </div>
        </div>
        {!firebaseStatus ? (
          <p className="muted">Firebase status unavailable.</p>
        ) : (
          <>
            <div className="meta-bar" style={{ marginTop: 10 }}>
              <span>
                <strong>Synced records:</strong> {firebaseStatus.synced_count}
              </span>
              <span>
                <strong>Pending retry:</strong> {firebaseStatus.pending_count}
              </span>
              <span>
                <strong>Last success:</strong> {formatTime(firebaseStatus.last_success_at)}
              </span>
            </div>
            {firebaseStatus.last_error && (
              <p className="muted" style={{ marginTop: 8 }}>
                <strong>Last error:</strong> {firebaseStatus.last_error}
              </p>
            )}
          </>
        )}
      </section>

      <section className="panel">
        <h2>Connected ESP32 Devices</h2>
        <p className="muted">
          Only real <code>esp32</code> devices appear here. Test and simulated readings never update last-seen status.
        </p>
        {!realData || realData.devices.length === 0 ? (
          <p className="muted" style={{ marginTop: 10 }}>
            No ESP32 devices registered yet.
          </p>
        ) : (
          <div className="table-wrap" style={{ marginTop: 10 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Device ID</th>
                  <th>Active Checkpoint</th>
                  <th>Last Seen</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {realData.devices.map((dev) => {
                  const seenMs = parseUtcDate(dev.last_seen_at)?.getTime() ?? null;
                  const isOnline =
                    seenMs !== null &&
                    nowMs - seenMs < CONNECTED_WINDOW_MS;
                  const statusLabel =
                    dev.last_seen_at === null
                      ? "Waiting for data"
                      : isOnline
                        ? "Connected"
                        : "Disconnected";
                  const statusClass =
                    dev.last_seen_at === null
                      ? "badge badge-waiting"
                      : isOnline
                        ? "badge badge-connected"
                        : "badge badge-disconnected";
                  return (
                    <tr key={dev.device_id}>
                      <td><code>{dev.device_id}</code></td>
                      <td>{checkpointLabel(dev.active_checkpoint)}</td>
                      <td>{formatTime(dev.last_seen_at)}</td>
                      <td><span className={statusClass}>{statusLabel}</span></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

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
