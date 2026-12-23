import { useCallback, useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  API_BASE_URL,
  CHECKPOINTS,
  CheckpointId,
  DemoAnalysisResponse,
  DemoComparisonResponse,
  DemoReading,
  DemoScenario,
  DemoSummaryResponse,
  checkpointLabel,
  fetchDemoAnalysis,
  fetchDemoComparison,
  fetchDemoReadings,
  fetchDemoSummary,
  parseUtcDate,
  resetDemoData,
} from "../api";

const SCENARIO_OPTIONS: Array<{ value: DemoScenario; label: string }> = [
  { value: "all", label: "All 30 days (all scenarios)" },
  { value: "normal", label: "A. Normal baseline (Days 0–9)" },
  { value: "gradual_deterioration", label: "B. Gradual deterioration (Days 10–16)" },
  { value: "sudden_deterioration", label: "C. Sudden deterioration (Days 17–19)" },
  { value: "recovery", label: "D. Recovery after maintenance (Days 20–23)" },
  { value: "sensor_failure", label: "E. Sensor failure / gaps (Days 24–25)" },
  { value: "checkpoint_comparison", label: "F. Checkpoint comparison (Days 26–29)" },
];

type ParamChoice = "tds_ppm" | "turbidity_v" | "temperature_c";

const PARAM_META: Record<ParamChoice, { label: string; unit: string; color: string }> = {
  tds_ppm: { label: "TDS", unit: "ppm", color: "#0d6e8a" },
  turbidity_v: { label: "Turbidity (uncalibrated)", unit: "V", color: "#b45309" },
  temperature_c: { label: "Temperature", unit: "°C", color: "#15803d" },
};

export function DemoAnalytics() {
  const [checkpoint, setCheckpoint] = useState<CheckpointId | "all">("all");
  const [scenario, setScenario] = useState<DemoScenario>("all");
  const [parameter, setParameter] = useState<ParamChoice>("tds_ppm");
  const [fromTs, setFromTs] = useState<string>("");
  const [toTs, setToTs] = useState<string>("");

  const [summary, setSummary] = useState<DemoSummaryResponse | null>(null);
  const [readings, setReadings] = useState<DemoReading[]>([]);
  const [totalMatched, setTotalMatched] = useState<number>(0);
  const [comparison, setComparison] = useState<DemoComparisonResponse | null>(null);
  const [analysis, setAnalysis] = useState<DemoAnalysisResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const loadDemo = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sumData, readData, compData, analData] = await Promise.all([
        fetchDemoSummary(),
        fetchDemoReadings({
          checkpoint,
          scenario,
          fromTs: fromTs || undefined,
          toTs: toTs || undefined,
          limit: 360,
        }),
        fetchDemoComparison(scenario, fromTs || undefined, toTs || undefined),
        fetchDemoAnalysis(checkpoint),
      ]);
      setSummary(sumData);
      setReadings(readData.readings);
      setTotalMatched(readData.total_matched);
      setComparison(compData);
      setAnalysis(analData);
    } catch (err) {
      setError(
        err instanceof Error
          ? `Could not load demo API (${API_BASE_URL}): ${err.message}`
          : "Could not load demo data."
      );
    } finally {
      setLoading(false);
    }
  }, [checkpoint, scenario, fromTs, toTs]);

  useEffect(() => {
    void loadDemo();
  }, [loadDemo]);

  async function handleReset() {
    setMessage(null);
    try {
      await resetDemoData();
      setCheckpoint("all");
      setScenario("all");
      setFromTs("");
      setToTs("");
      setMessage("Demo dataset reset to default 30-day synthetic records.");
      await loadDemo();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reset failed.");
    }
  }

  const compareChartData = (comparison?.checkpoints ?? [])
    .filter((c) => c.tds_avg !== null)
    .map((c) => ({
      name: c.label,
      tds_ppm: c.tds_avg,
      turbidity_v: c.turbidity_v_avg,
      temperature_c: c.temp_avg,
    }));

  const selectedMeta = PARAM_META[parameter];

  return (
    <section className="page">
      <div className="page-top">
        <div>
          <h1>Demo Mode &amp; Synthetic Analytics</h1>
          <p className="muted">
            Isolated 30-day synthetic dataset for 5-checkpoint comparison and chronological ML evaluation.
          </p>
        </div>
        <span className="badge badge-test">SIMULATED DATA / DEMO MODE</span>
      </div>

      <div className="notice-banner">
        <strong>SIMULATED DATA ONLY:</strong> Every record on this page has{" "}
        <code>source=&quot;simulated&quot;</code>. These values are NOT real ESP32 measurements,
        are never stored in live SQLite readings, and are never uploaded to Firebase.
      </div>

      <div className="panel controls-bar">
        <label className="field-inline">
          <span>Checkpoint</span>
          <select
            value={checkpoint}
            onChange={(e) => setCheckpoint(e.target.value as CheckpointId | "all")}
          >
            <option value="all">All 5 checkpoints</option>
            {CHECKPOINTS.map((cp) => (
              <option key={cp.id} value={cp.id}>
                {cp.label}
              </option>
            ))}
          </select>
        </label>

        <label className="field-inline">
          <span>Scenario</span>
          <select
            value={scenario}
            onChange={(e) => setScenario(e.target.value as DemoScenario)}
          >
            {SCENARIO_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>

        <label className="field-inline">
          <span>Parameter</span>
          <select
            value={parameter}
            onChange={(e) => setParameter(e.target.value as ParamChoice)}
          >
            <option value="tds_ppm">TDS (ppm)</option>
            <option value="turbidity_v">Turbidity (V)</option>
            <option value="temperature_c">Temperature (°C)</option>
          </select>
        </label>

        <button type="button" className="btn-secondary" onClick={handleReset}>
          Reset demo
        </button>
      </div>

      <div className="panel controls-bar">
        <label className="field-inline">
          <span>From</span>
          <input
            type="datetime-local"
            value={fromTs}
            onChange={(e) => setFromTs(e.target.value)}
          />
        </label>
        <label className="field-inline">
          <span>To</span>
          <input
            type="datetime-local"
            value={toTs}
            onChange={(e) => setToTs(e.target.value)}
          />
        </label>
        <span className="muted">
          Source: <code>simulated</code> &middot; Matched: {totalMatched} records
        </span>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {message && <p className="save-message">{message}</p>}

      {loading ? (
        <div className="empty-card">
          <p className="muted">Loading synthetic dataset...</p>
        </div>
      ) : (
        <>
          {summary && (
            <div className="meta-bar">
              <span>
                <strong>Total records:</strong> {summary.total_records}
              </span>
              <span>
                <strong>Days:</strong> {summary.days}
              </span>
              <span>
                <strong>Range:</strong>{" "}
                {parseUtcDate(summary.start_timestamp)?.toLocaleDateString()} &rarr;{" "}
                {parseUtcDate(summary.end_timestamp)?.toLocaleDateString()}
              </span>
            </div>
          )}

          <section className="panel chart-card">
            <div className="chart-head">
              <h2>Historical Trend — {selectedMeta.label}</h2>
              <span className="badge badge-test">simulated</span>
            </div>
            <div className="chart-wrap">
              <ResponsiveContainer width="100%" height={260}>
                <LineChart data={readings} margin={{ top: 10, right: 16, left: 8, bottom: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#dce4eb" />
                  <XAxis
                    dataKey="timestamp"
                    tickFormatter={(v: string) =>
                      parseUtcDate(v)?.toLocaleDateString(undefined, {
                        month: "short",
                        day: "numeric",
                      }) ?? ""
                    }
                    minTickGap={28}
                  />
                  <YAxis width={64} />
                  <Tooltip
                    labelFormatter={(v: string) => parseUtcDate(v)?.toLocaleString() ?? v}
                    formatter={(value: number) => [`${value} ${selectedMeta.unit}`, selectedMeta.label]}
                  />
                  <Line
                    type="monotone"
                    dataKey={parameter}
                    stroke={selectedMeta.color}
                    strokeWidth={2}
                    dot={false}
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </section>

          {compareChartData.length > 0 && (
            <div className="cards-grid">
              <section className="panel chart-card">
                <h2>TDS Comparison (avg ppm)</h2>
                <ResponsiveContainer width="100%" height={220}>
                  <BarChart data={compareChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#dce4eb" />
                    <XAxis dataKey="name" />
                    <YAxis width={52} />
                    <Tooltip />
                    <Bar dataKey="tds_ppm" fill="#0d6e8a" isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </section>

              <section className="panel chart-card">
                <h2>Turbidity Comparison (avg V, uncalibrated)</h2>
                <ResponsiveContainer width="100%" height={220}>
                  <BarChart data={compareChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#dce4eb" />
                    <XAxis dataKey="name" />
                    <YAxis width={52} />
                    <Tooltip />
                    <Bar dataKey="turbidity_v" fill="#b45309" isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </section>

              <section className="panel chart-card">
                <h2>Temperature Comparison (avg °C)</h2>
                <ResponsiveContainer width="100%" height={220}>
                  <BarChart data={compareChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#dce4eb" />
                    <XAxis dataKey="name" />
                    <YAxis width={52} />
                    <Tooltip />
                    <Bar dataKey="temperature_c" fill="#15803d" isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </section>
            </div>
          )}

          {comparison && (
            <section className="panel">
              <h2>Five-Checkpoint Summary &amp; Risk View</h2>
              <div className="table-wrap" style={{ marginTop: 10 }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Checkpoint</th>
                      <th>Records</th>
                      <th>Avg TDS (ppm)</th>
                      <th>Avg Turb (V)</th>
                      <th>Avg Temp (°C)</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {comparison.checkpoints.map((cp) => (
                      <tr key={cp.checkpoint}>
                        <td><strong>{cp.label}</strong></td>
                        <td>{cp.count}</td>
                        <td>{cp.tds_avg !== null ? cp.tds_avg.toFixed(1) : "—"}</td>
                        <td>{cp.turbidity_v_avg !== null ? cp.turbidity_v_avg.toFixed(2) : "—"}</td>
                        <td>{cp.temp_avg !== null ? cp.temp_avg.toFixed(1) : "—"}</td>
                        <td><span className="badge badge-waiting">{cp.status}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {analysis && (
            <section className="panel">
              <div className="journey-head">
                <h2>Chronological ML Evaluation (Isolation Forest)</h2>
                <span className="badge badge-test">simulated evaluation</span>
              </div>
              <p className="muted">{analysis.split_strategy}</p>
              <p className="muted">{analysis.limitations}</p>

              <div className="meta-bar" style={{ marginTop: 10 }}>
                <span><strong>Precision:</strong> {analysis.overall_metrics.precision}</span>
                <span><strong>Recall:</strong> {analysis.overall_metrics.recall}</span>
                <span><strong>F1:</strong> {analysis.overall_metrics.f1}</span>
                <span>
                  <strong>TP/FP/TN/FN:</strong> {analysis.overall_metrics.tp}/
                  {analysis.overall_metrics.fp}/{analysis.overall_metrics.tn}/
                  {analysis.overall_metrics.fn}
                </span>
              </div>

              <div className="table-wrap" style={{ marginTop: 10 }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Checkpoint</th>
                      <th>Train</th>
                      <th>Test</th>
                      <th>Flagged</th>
                      <th>Precision</th>
                      <th>Recall</th>
                      <th>F1</th>
                      <th>Demo Risk Score</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analysis.checkpoints.map((cp) => (
                      <tr key={cp.checkpoint}>
                        <td><strong>{cp.label}</strong></td>
                        <td>{cp.train_count}</td>
                        <td>{cp.test_count}</td>
                        <td>{cp.flagged_anomalies}</td>
                        <td>{cp.precision}</td>
                        <td>{cp.recall}</td>
                        <td>{cp.f1}</td>
                        <td>{cp.demo_risk_score}/100</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {analysis.anomaly_timeline.length > 0 && (
                <div style={{ marginTop: 14 }}>
                  <h3>Recent Flagged Anomalies (Simulated Timeline)</h3>
                  <div className="table-wrap" style={{ marginTop: 8 }}>
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Timestamp</th>
                          <th>Checkpoint</th>
                          <th>Scenario</th>
                          <th>TDS (ppm)</th>
                          <th>Turb (V)</th>
                          <th>Score</th>
                          <th>Labeled?</th>
                        </tr>
                      </thead>
                      <tbody>
                        {analysis.anomaly_timeline.slice(0, 15).map((row) => (
                          <tr key={row.id}>
                            <td>{parseUtcDate(row.timestamp)?.toLocaleString() ?? row.timestamp}</td>
                            <td>{checkpointLabel(row.checkpoint)}</td>
                            <td><code>{row.scenario}</code></td>
                            <td>{row.tds_ppm.toFixed(1)}</td>
                            <td>{row.turbidity_v.toFixed(2)}</td>
                            <td>{row.anomaly_score}</td>
                            <td>{row.labeled_anomaly ? "Yes" : "No"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </section>
          )}
        </>
      )}
    </section>
  );
}
