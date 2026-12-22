import { useEffect, useState } from "react";
import {
  API_BASE_URL,
  PassportResponse,
  SourceType,
  fetchWaterPassport,
} from "../api";

function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString();
}

function formatHour(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function WaterPassport() {
  const [source, setSource] = useState<SourceType>("esp32");
  const [passport, setPassport] = useState<PassportResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);

    fetchWaterPassport(source)
      .then((data) => {
        if (active) setPassport(data);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(
          err instanceof Error
            ? `Could not reach backend (${API_BASE_URL}): ${err.message}`
            : "Could not load WaterPassport."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [source]);

  const change = passport?.largest_tds_change ?? null;

  return (
    <section className="page">
      <div className="page-top">
        <div>
          <h1>WaterPassport</h1>
          <p className="muted">
            Water Source &rarr; Tanker &rarr; Underground Sump &rarr; Overhead Tank &rarr; Building Outlet
          </p>
        </div>
        {source !== "esp32" && (
          <span className="badge badge-test">Test data ({source})</span>
        )}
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
      </div>

      {error && <div className="error-banner">{error}</div>}

      {loading ? (
        <div className="empty-card">
          <p className="muted">Loading WaterPassport...</p>
        </div>
      ) : (
        <>
          <section className="panel variation-card">
            <h2>Largest TDS Change (Consecutive Checkpoints)</h2>
            {!change ? (
              <p className="muted">
                Waiting for readings at two consecutive checkpoints before comparing TDS values.
              </p>
            ) : (
              <>
                <p className="variation-message">{change.message}</p>
                <div className="variation-meta">
                  <span>
                    <strong>{change.from_label}:</strong> {change.from_tds_ppm.toFixed(1)} ppm
                    <br />
                    <span className="muted">Taken: {formatDateTime(change.from_recorded_at)}</span>
                  </span>
                  <span>
                    <strong>{change.to_label}:</strong> {change.to_tds_ppm.toFixed(1)} ppm
                    <br />
                    <span className="muted">Taken: {formatDateTime(change.to_recorded_at)}</span>
                  </span>
                  <span>
                    <strong>Change:</strong>{" "}
                    {change.delta_tds_ppm > 0 ? "+" : ""}
                    {change.delta_tds_ppm.toFixed(1)} ppm
                  </span>
                </div>
                <p className="muted">
                  One probe moves between checkpoints, so these readings were not taken at the same time.
                </p>
              </>
            )}
          </section>

          <div className="journey-list">
            {(passport?.journey ?? []).map((step, index) => (
              <article key={step.checkpoint} className="panel journey-card">
                <div className="journey-head">
                  <h2>
                    <span className="step-num">{index + 1}</span>
                    {step.label}
                  </h2>
                  {step.latest ? (
                    <span className="muted">
                      Taken: {formatDateTime(step.latest.recorded_at)}
                    </span>
                  ) : (
                    <span className="badge badge-waiting">No reading yet</span>
                  )}
                </div>

                {step.latest && (
                  <div className="journey-metrics">
                    <div>
                      <span className="metric-label">TDS</span>
                      <strong>{step.latest.tds_ppm.toFixed(1)} ppm</strong>
                    </div>
                    <div>
                      <span className="metric-label">
                        Turbidity <span className="tag-uncalibrated">uncalibrated</span>
                      </span>
                      <strong>{step.latest.turbidity_v.toFixed(2)} V</strong>
                    </div>
                    <div>
                      <span className="metric-label">Temperature</span>
                      <strong>{step.latest.temperature_c.toFixed(1)} &deg;C</strong>
                    </div>
                  </div>
                )}

                <div className="hourly-section">
                  <h3>Hourly averages (last 24 hours)</h3>
                  {step.hourly_averages.length === 0 ? (
                    <p className="muted">No readings recorded in the last 24 hours.</p>
                  ) : (
                    <div className="table-wrap">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Hour</th>
                            <th>Avg TDS (ppm)</th>
                            <th>Avg Turbidity (V)</th>
                            <th>Avg Temp (&deg;C)</th>
                            <th>Count</th>
                          </tr>
                        </thead>
                        <tbody>
                          {step.hourly_averages.map((row) => (
                            <tr key={row.hour_start}>
                              <td>{formatHour(row.hour_start)}</td>
                              <td>{row.tds_ppm.toFixed(1)}</td>
                              <td>{row.turbidity_v.toFixed(2)}</td>
                              <td>{row.temperature_c.toFixed(1)}</td>
                              <td>{row.count}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              </article>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
