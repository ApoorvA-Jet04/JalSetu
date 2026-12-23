import { useCallback, useEffect, useState } from "react";
import {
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
  HistoryRange,
  Reading,
  SeriesResponse,
  checkpointLabel,
  fetchReadingHistory,
  fetchReadingSeries,
  parseUtcDate,
} from "../api";

const RANGE_OPTIONS: { value: HistoryRange; label: string }[] = [
  { value: "1h", label: "1 hour" },
  { value: "24h", label: "24 hours" },
  { value: "7d", label: "7 days" },
];

function formatAxisTime(iso: string, range: HistoryRange): string {
  const d = parseUtcDate(iso);
  if (!d) return "";
  if (range === "7d") {
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }
  return d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

interface MetricChartProps {
  title: string;
  subtitle?: string;
  dataKey: "tds_ppm" | "turbidity_v" | "temperature_c";
  yLabel: string;
  color: string;
  range: HistoryRange;
  points: SeriesResponse["points"];
}

function MetricChart({
  title,
  subtitle,
  dataKey,
  yLabel,
  color,
  range,
  points,
}: MetricChartProps) {
  return (
    <article className="panel chart-card">
      <div className="chart-head">
        <h2>{title}</h2>
        {subtitle && <span className="tag-uncalibrated">{subtitle}</span>}
      </div>
      <div className="chart-wrap">
        <ResponsiveContainer width="100%" height={240}>
          <LineChart data={points} margin={{ top: 10, right: 16, left: 8, bottom: 20 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#dce4eb" />
            <XAxis
              dataKey="timestamp"
              tickFormatter={(val: string) => formatAxisTime(val, range)}
              label={{ value: "Time", position: "insideBottom", offset: -12 }}
              minTickGap={28}
            />
            <YAxis
              width={64}
              label={{
                value: yLabel,
                angle: -90,
                position: "insideLeft",
                style: { textAnchor: "middle" },
              }}
            />
            <Tooltip
              labelFormatter={(val: string) => parseUtcDate(val)?.toLocaleString() ?? val}
              formatter={(value: number) => [`${value} ${yLabel}`, title]}
            />
            <Line
              type="monotone"
              dataKey={dataKey}
              stroke={color}
              strokeWidth={2}
              dot={points.length <= 20}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </article>
  );
}

export function History() {
  const [checkpoint, setCheckpoint] = useState<CheckpointId | "all">("all");
  const [range, setRange] = useState<HistoryRange>("24h");
  const [includeTest, setIncludeTest] = useState<boolean>(false);
  const [fromTs, setFromTs] = useState<string>("");
  const [toTs, setToTs] = useState<string>("");
  const [series, setSeries] = useState<SeriesResponse | null>(null);
  const [recentReadings, setRecentReadings] = useState<Reading[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const loadHistory = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [seriesData, historyRows] = await Promise.all([
        fetchReadingSeries({ checkpoint, range, includeTest }),
        fetchReadingHistory({
          checkpoint,
          limit: 50,
          includeTest,
          fromTs: fromTs || undefined,
          toTs: toTs || undefined,
        }),
      ]);
      setSeries(seriesData);
      setRecentReadings(historyRows);
    } catch (err: unknown) {
      setError(
        err instanceof Error
          ? `Could not reach backend (${API_BASE_URL}): ${err.message}`
          : "Could not load history."
      );
    } finally {
      setLoading(false);
    }
  }, [checkpoint, range, includeTest, fromTs, toTs]);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  const hasTestPoints = series?.points.some((p) => p.has_test) ?? false;

  return (
    <section className="page">
      <div className="page-top">
        <div>
          <h1>History</h1>
          <p className="muted">
            Readings averaged into time buckets (up to 500 points per chart).
          </p>
        </div>
        {(includeTest || hasTestPoints) && (
          <span className="badge badge-test">Test data included</span>
        )}
      </div>

      <div className="panel controls-bar">
        <label className="field-inline">
          <span>Checkpoint</span>
          <select
            value={checkpoint}
            onChange={(e) => setCheckpoint(e.target.value as CheckpointId | "all")}
          >
            <option value="all">All checkpoints</option>
            {CHECKPOINTS.map((cp) => (
              <option key={cp.id} value={cp.id}>
                {cp.label}
              </option>
            ))}
          </select>
        </label>

        <div className="range-group" role="group" aria-label="Time range">
          {RANGE_OPTIONS.map((opt) => (
            <button
              key={opt.value}
              type="button"
              className={range === opt.value ? "range-btn active" : "range-btn"}
              onClick={() => setRange(opt.value)}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <label className="toggle-label">
          <input
            type="checkbox"
            checked={includeTest}
            onChange={(e) => setIncludeTest(e.target.checked)}
          />
          <span>Include test data</span>
        </label>

        <button type="button" className="btn-secondary" onClick={() => void loadHistory()}>
          Refresh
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

        {(fromTs || toTs) && (
          <button
            type="button"
            className="btn-secondary"
            onClick={() => {
              setFromTs("");
              setToTs("");
            }}
          >
            Clear dates
          </button>
        )}
      </div>

      {error && <div className="error-banner">{error}</div>}

      {loading ? (
        <div className="empty-card">
          <p className="muted">Loading history...</p>
        </div>
      ) : !series || series.points.length === 0 ? (
        <div className="empty-card">
          <p className="empty-title">No readings in this time range</p>
          <p className="muted">
            {checkpoint === "all"
              ? "Waiting for readings to be recorded."
              : `No readings found for ${checkpointLabel(checkpoint)} in the last ${range}.`}
            {!includeTest && " Test and simulated readings are hidden by default."}
          </p>
        </div>
      ) : (
        <>
          <div className="meta-bar">
            <span>
              <strong>Total readings:</strong> {series.total_readings}
            </span>
            <span>
              <strong>Chart points:</strong> {series.points.length}
            </span>
            <span>
              <strong>Bucket size:</strong> {series.bucket_seconds}s average
            </span>
          </div>

          <MetricChart
            title="TDS"
            dataKey="tds_ppm"
            yLabel="ppm"
            color="#0d6e8a"
            range={range}
            points={series.points}
          />

          <MetricChart
            title="Turbidity"
            subtitle="uncalibrated"
            dataKey="turbidity_v"
            yLabel="V"
            color="#b45309"
            range={range}
            points={series.points}
          />

          <MetricChart
            title="Temperature"
            dataKey="temperature_c"
            yLabel="°C"
            color="#15803d"
            range={range}
            points={series.points}
          />

          <section className="panel">
            <h2>Recent Historical Readings</h2>
            <p className="muted">
              Showing up to 50 most recent individual readings from SQLite.
            </p>
            {recentReadings.length === 0 ? (
              <p className="muted" style={{ marginTop: 10 }}>
                No individual readings found for the selected filters.
              </p>
            ) : (
              <div className="table-wrap" style={{ marginTop: 10 }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Checkpoint</th>
                      <th>Device</th>
                      <th>TDS (ppm)</th>
                      <th>Turbidity (V)</th>
                      <th>NTU</th>
                      <th>Temp (&deg;C)</th>
                      <th>Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recentReadings.map((row) => (
                      <tr key={row.id}>
                        <td>{parseUtcDate(row.recorded_at)?.toLocaleString() ?? "—"}</td>
                        <td>{checkpointLabel(row.checkpoint)}</td>
                        <td><code>{row.device_id}</code></td>
                        <td>{row.tds_ppm.toFixed(1)}</td>
                        <td>{row.turbidity_v.toFixed(2)}</td>
                        <td>{row.turbidity_ntu !== null ? row.turbidity_ntu.toFixed(2) : "—"}</td>
                        <td>{row.temperature_c.toFixed(1)}</td>
                        <td>
                          <span className={row.source === "esp32" ? "badge badge-connected" : "badge badge-test"}>
                            {row.source}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </section>
  );
}
