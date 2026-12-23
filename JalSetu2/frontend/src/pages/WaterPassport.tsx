import { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  API_BASE_URL,
  PassportComparisonResponse,
  PassportResponse,
  SourceType,
  fetchPassportComparison,
  fetchWaterPassport,
  parseUtcDate,
} from "../api";

function formatDateTime(iso: string | null | undefined): string {
  const d = parseUtcDate(iso);
  if (!d) return "—";
  return d.toLocaleString();
}

function formatHour(iso: string): string {
  const d = parseUtcDate(iso);
  if (!d) return "";
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function statusBadgeClass(status: string): string {
  if (status === "Inspect" || status === "deterioration") return "badge badge-disconnected";
  if (status === "Watch") return "badge badge-test";
  if (status === "Normal" || status === "improvement") return "badge badge-connected";
  return "badge badge-waiting";
}

export function WaterPassport() {
  const [source, setSource] = useState<SourceType>("simulated");
  const [passport, setPassport] = useState<PassportResponse | null>(null);
  const [comparison, setComparison] = useState<PassportComparisonResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const loadPassport = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [data, compData] = await Promise.all([
        fetchWaterPassport(source),
        fetchPassportComparison(source),
      ]);
      setPassport(data);
      setComparison(compData);
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? `Could not reach backend (${API_BASE_URL}): ${err.message}`
          : "Could not load WaterPassport."
      );
    } finally {
      setLoading(false);
    }
  }, [source]);

  useEffect(() => {
    void loadPassport();
  }, [loadPassport]);

  const change = passport?.largest_tds_change ?? null;
  const chartData = (comparison?.checkpoints ?? [])
    .filter((cp) => cp.latest !== null)
    .map((cp) => ({
      name: cp.label,
      tds_ppm: cp.latest!.tds_ppm,
      turbidity_v: cp.latest!.turbidity_v,
      temperature_c: cp.latest!.temperature_c,
    }));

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
          <span className="badge badge-test">
            DEMO MODE &middot; SIMULATED DATA ({source})
          </span>
        )}
      </div>

      {source === "simulated" && (
        <div className="notice-banner">
          <strong>DEMO MODE (SIMULATED DATA):</strong> Showing the 24-hour 5-checkpoint
          synthetic dataset (<code>source=&quot;simulated&quot;</code>) so all five stages
          can be explored with a single ESP32. Switch Source to{" "}
          <code>esp32 (real sensor)</code> to view live hardware readings.
        </div>
      )}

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

        <button type="button" className="btn-secondary" onClick={() => void loadPassport()}>
          Refresh
        </button>
      </div>

      {error && <div className="error-banner">{error}</div>}

      {loading ? (
        <div className="empty-card">
          <p className="muted">Loading WaterPassport...</p>
        </div>
      ) : (
        <>
          {comparison && (
            <section className="panel">
              <h2>Five-Checkpoint Water Quality Journey</h2>
              <div className="meta-bar" style={{ marginTop: 10 }}>
                {comparison.checkpoints.map((cp, idx) => (
                  <span key={cp.checkpoint} className="status-group">
                    <span className="step-num">{idx + 1}</span>
                    <strong>{cp.label}</strong>
                    <span className={statusBadgeClass(cp.status)}>{cp.status}</span>
                    {cp.is_outdated && <span className="badge badge-test">Outdated (&gt;24h)</span>}
                    {idx < comparison.checkpoints.length - 1 && (
                      <span className="muted">&rarr;</span>
                    )}
                  </span>
                ))}
              </div>
            </section>
          )}

          {comparison?.earliest_concern && (
            <section className="panel variation-card">
              <h2>Earliest Checkpoint With Concerning Change</h2>
              <p className="variation-message">
                <strong>{comparison.earliest_concern.label}:</strong>{" "}
                {comparison.earliest_concern.reason}
              </p>
              <p className="muted">{comparison.earliest_concern.disclaimer}</p>
            </section>
          )}

          {chartData.length > 0 && (
            <section className="panel chart-card">
              <div className="chart-head">
                <h2>TDS Comparison Across Monitored Checkpoints</h2>
                <span className="muted">Only checkpoints with real readings are plotted</span>
              </div>
              <div className="chart-wrap">
                <ResponsiveContainer width="100%" height={240}>
                  <BarChart data={chartData} margin={{ top: 10, right: 16, left: 8, bottom: 20 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#dce4eb" />
                    <XAxis dataKey="name" />
                    <YAxis
                      width={64}
                      label={{ value: "ppm", angle: -90, position: "insideLeft" }}
                    />
                    <Tooltip formatter={(value: number) => [`${value} ppm`, "TDS"]} />
                    <Bar dataKey="tds_ppm" fill="#0d6e8a" isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
          )}

          {comparison && (
            <section className="panel">
              <h2>Consecutive Checkpoint Comparison</h2>
              <p className="muted">
                Time gaps are shown honestly; readings taken at different times are not treated as simultaneous.
              </p>
              <div className="table-wrap" style={{ marginTop: 10 }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Transition</th>
                      <th>Assessment</th>
                      <th>TDS &Delta;</th>
                      <th>Turbidity &Delta;</th>
                      <th>Temp &Delta;</th>
                      <th>Time gap</th>
                    </tr>
                  </thead>
                  <tbody>
                    {comparison.transitions.map((tr) => (
                      <tr key={`${tr.from_checkpoint}-${tr.to_checkpoint}`}>
                        <td>
                          <strong>
                            {tr.from_label} &rarr; {tr.to_label}
                          </strong>
                        </td>
                        <td>
                          <span className={statusBadgeClass(tr.assessment)}>
                            {tr.assessment.replace("_", " ")}
                          </span>
                        </td>
                        <td>
                          {tr.tds_delta !== null ? `${tr.tds_delta > 0 ? "+" : ""}${tr.tds_delta.toFixed(1)} ppm` : "—"}
                        </td>
                        <td>
                          {tr.turbidity_v_delta !== null
                            ? `${tr.turbidity_v_delta > 0 ? "+" : ""}${tr.turbidity_v_delta.toFixed(2)} V`
                            : "—"}
                        </td>
                        <td>
                          {tr.temperature_delta !== null
                            ? `${tr.temperature_delta > 0 ? "+" : ""}${tr.temperature_delta.toFixed(1)} °C`
                            : "—"}
                        </td>
                        <td>
                          {tr.time_gap_minutes !== null ? `${tr.time_gap_minutes.toFixed(1)} min` : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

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
            {(passport?.journey ?? []).map((step, index) => {
              const compStep = comparison?.checkpoints.find(
                (c) => c.checkpoint === step.checkpoint
              );
              return (
                <article key={step.checkpoint} className="panel journey-card">
                  <div className="journey-head">
                    <h2>
                      <span className="step-num">{index + 1}</span>
                      {step.label}
                    </h2>
                    <div className="status-group">
                      {compStep && (
                        <span className={statusBadgeClass(compStep.status)}>
                          {compStep.status}
                        </span>
                      )}
                      {compStep?.is_outdated && (
                        <span className="badge badge-test">Outdated (&gt;24h)</span>
                      )}
                      {step.latest ? (
                        <span className="muted">
                          Device: <code>{step.latest.device_id}</code> &middot; Taken:{" "}
                          {formatDateTime(step.latest.recorded_at)}
                        </span>
                      ) : (
                        <span className="badge badge-waiting">No reading yet</span>
                      )}
                    </div>
                  </div>

                  {step.latest && (
                    <div className="journey-metrics">
                      <div>
                        <span className="metric-label">Latest TDS</span>
                        <strong>{step.latest.tds_ppm.toFixed(1)} ppm</strong>
                      </div>
                      <div>
                        <span className="metric-label">
                          Latest Turbidity <span className="tag-uncalibrated">uncalibrated</span>
                        </span>
                        <strong>
                          {step.latest.turbidity_v.toFixed(2)} V
                          {step.latest.turbidity_ntu !== null
                            ? ` (${step.latest.turbidity_ntu.toFixed(2)} NTU)`
                            : ""}
                        </strong>
                      </div>
                      <div>
                        <span className="metric-label">Latest Temperature</span>
                        <strong>{step.latest.temperature_c.toFixed(1)} &deg;C</strong>
                      </div>
                    </div>
                  )}

                  {compStep?.previous && (
                    <p className="muted" style={{ marginTop: 8 }}>
                      <strong>Previous reading:</strong> TDS {compStep.previous.tds_ppm.toFixed(1)} ppm
                      &middot; Turbidity {compStep.previous.turbidity_v.toFixed(2)} V &middot; Temp{" "}
                      {compStep.previous.temperature_c.toFixed(1)} &deg;C (
                      {formatDateTime(compStep.previous.recorded_at)})
                    </p>
                  )}

                  {compStep && compStep.daily_averages.length > 0 && (
                    <div className="hourly-section">
                      <h3>Daily averages (last 7 days)</h3>
                      <div className="table-wrap">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>Date (UTC)</th>
                              <th>Avg TDS (ppm)</th>
                              <th>Avg Turbidity (V)</th>
                              <th>Avg Temp (&deg;C)</th>
                              <th>Count</th>
                            </tr>
                          </thead>
                          <tbody>
                            {compStep.daily_averages.map((row) => (
                              <tr key={row.date}>
                                <td>{row.date}</td>
                                <td>{row.tds_ppm.toFixed(1)}</td>
                                <td>{row.turbidity_v.toFixed(2)}</td>
                                <td>{row.temperature_c.toFixed(1)}</td>
                                <td>{row.count}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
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
              );
            })}
          </div>
        </>
      )}
    </section>
  );
}
