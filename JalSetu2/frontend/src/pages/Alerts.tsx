import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  API_BASE_URL,
  AiStatusResponse,
  AlertItem,
  AlertType,
  acknowledgeAlert,
  checkpointLabel,
  fetchAiStatus,
  fetchAlerts,
  parseUtcDate,
  trainAiModels,
} from "../api";

const TYPE_FILTERS: Array<{ value: AlertType | "ALL"; label: string }> = [
  { value: "ALL", label: "All" },
  { value: "RULE", label: "RULE" },
  { value: "STATISTICAL", label: "STATISTICAL" },
  { value: "AI", label: "AI" },
];

function alertTypeClass(type: AlertType): string {
  if (type === "RULE") return "badge badge-disconnected";
  if (type === "STATISTICAL") return "badge badge-test";
  return "badge badge-ai";
}

export function Alerts() {
  const navigate = useNavigate();
  const [filter, setFilter] = useState<AlertType | "ALL">("ALL");
  const [unackOnly, setUnackOnly] = useState<boolean>(false);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [aiStatus, setAiStatus] = useState<AiStatusResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [training, setTraining] = useState<boolean>(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [alertList, status] = await Promise.all([
        fetchAlerts(filter, unackOnly),
        fetchAiStatus(),
      ]);
      setAlerts(alertList);
      setAiStatus(status);
      setError(null);
    } catch (err) {
      setError(
        err instanceof Error
          ? `Could not reach backend (${API_BASE_URL}): ${err.message}`
          : "Could not load alerts."
      );
    } finally {
      setLoading(false);
    }
  }, [filter, unackOnly]);

  useEffect(() => {
    setLoading(true);
    void loadAll();
  }, [loadAll]);

  async function handleAcknowledge(alertId: number) {
    try {
      const updated = await acknowledgeAlert(alertId);
      setAlerts((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not acknowledge alert.");
    }
  }

  async function handleTrainAi() {
    setTraining(true);
    setMessage(null);
    setError(null);
    try {
      await trainAiModels();
      const status = await fetchAiStatus();
      setAiStatus(status);
      setMessage("AI training check finished. See per-checkpoint status below.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not train AI models.");
    } finally {
      setTraining(false);
    }
  }

  return (
    <section className="page">
      <div className="page-top">
        <div>
          <h1>Alerts</h1>
          <p className="muted">
            Three alert types: RULE (thresholds), STATISTICAL (rolling Z-score), and AI (Isolation Forest).
          </p>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {message && <p className="save-message">{message}</p>}

      <section className="panel">
        <div className="journey-head">
          <h2>AI Anomaly Model Status</h2>
          <button
            type="button"
            className="btn-secondary"
            onClick={handleTrainAi}
            disabled={training}
          >
            {training ? "Checking..." : "Train AI models"}
          </button>
        </div>
        <p className="muted">
          Trained only on real <code>esp32</code> readings. Needs at least{" "}
          {aiStatus?.min_readings ?? 200} real readings per checkpoint.
        </p>

        {aiStatus && (
          <div className="table-wrap" style={{ marginTop: 10 }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Checkpoint</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {aiStatus.checkpoints.map((cp) => (
                  <tr key={cp.checkpoint}>
                    <td>{checkpointLabel(cp.checkpoint)}</td>
                    <td>
                      <span className={cp.trained ? "badge badge-connected" : "badge badge-waiting"}>
                        {cp.message}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className="toolbar">
        <div className="range-group" role="group" aria-label="Filter alerts by type">
          {TYPE_FILTERS.map((opt) => (
            <button
              key={opt.value}
              type="button"
              className={filter === opt.value ? "range-btn active" : "range-btn"}
              onClick={() => setFilter(opt.value)}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <label className="toggle-label">
          <input
            type="checkbox"
            checked={unackOnly}
            onChange={(e) => setUnackOnly(e.target.checked)}
          />
          <span>Unacknowledged only</span>
        </label>

        <button type="button" className="btn-secondary" onClick={() => void loadAll()}>
          Refresh
        </button>
      </div>

      {loading ? (
        <div className="empty-card">
          <p className="muted">Loading alerts...</p>
        </div>
      ) : alerts.length === 0 ? (
        <div className="empty-card">
          <p className="empty-title">No alerts recorded</p>
          <p className="muted">
            Alerts are generated from real <code>esp32</code> readings with a 10-minute cooldown.
          </p>
        </div>
      ) : (
        <div className="alerts-list">
          {alerts.map((alert) => (
            <article
              key={alert.id}
              className={alert.acknowledged ? "panel alert-card acked" : "panel alert-card"}
            >
              <div className="alert-top">
                <div className="status-group">
                  <span className={alertTypeClass(alert.type)}>{alert.type}</span>
                  <span
                    className={
                      alert.severity === "inspect"
                        ? "badge badge-disconnected"
                        : "badge badge-test"
                    }
                  >
                    {alert.severity}
                  </span>
                  <strong>{checkpointLabel(alert.checkpoint)}</strong>
                </div>
                <span className="muted">
                  {parseUtcDate(alert.created_at)?.toLocaleString() ?? "—"}
                </span>
              </div>

              <p className="alert-message">{alert.message}</p>
              {alert.reading_id !== null && (
                <p className="muted">Triggered by reading #{alert.reading_id}</p>
              )}

              <div className="alert-foot">
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    const params = new URLSearchParams({
                      alertId: String(alert.id),
                      checkpoint: alert.checkpoint,
                      title: `${alert.type} alert at ${checkpointLabel(alert.checkpoint)}`,
                    });
                    navigate(`/complaints?${params.toString()}`);
                  }}
                >
                  Create complaint
                </button>
                {alert.acknowledged ? (
                  <span className="muted">Acknowledged</span>
                ) : (
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => handleAcknowledge(alert.id)}
                  >
                    Acknowledge
                  </button>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
