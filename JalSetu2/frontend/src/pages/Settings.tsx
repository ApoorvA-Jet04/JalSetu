import { useEffect, useState } from "react";
import {
  ParameterKey,
  Threshold,
  fetchThresholds,
  parseUtcDate,
  resetThresholds,
  updateThresholds,
} from "../api";

const PARAM_LABELS: Record<ParameterKey, { title: string; unit: string; note?: string }> = {
  tds_ppm: { title: "TDS", unit: "ppm" },
  turbidity_v: {
    title: "Turbidity",
    unit: "V",
    note: "uncalibrated — lower voltage typically means cloudier water",
  },
  temperature_c: { title: "Temperature", unit: "°C" },
};

type FormRow = {
  parameter: ParameterKey;
  watch_low: string;
  watch_high: string;
  inspect_low: string;
  inspect_high: string;
  label: string;
  updated_at: string;
};

function toFormRow(item: Threshold): FormRow {
  return {
    parameter: item.parameter,
    watch_low: item.watch_low === null ? "" : String(item.watch_low),
    watch_high: item.watch_high === null ? "" : String(item.watch_high),
    inspect_low: item.inspect_low === null ? "" : String(item.inspect_low),
    inspect_high: item.inspect_high === null ? "" : String(item.inspect_high),
    label: item.label,
    updated_at: item.updated_at,
  };
}

function parseOptionalNumber(raw: string): number | null {
  const trimmed = raw.trim();
  if (trimmed === "") return null;
  const num = Number(trimmed);
  return Number.isFinite(num) ? num : Number.NaN;
}

export function Settings() {
  const [rows, setRows] = useState<FormRow[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [saving, setSaving] = useState<boolean>(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchThresholds()
      .then((data) => setRows(data.map(toFormRow)))
      .catch((err: unknown) =>
        setError(err instanceof Error ? err.message : "Could not load thresholds.")
      )
      .finally(() => setLoading(false));
  }, []);

  function updateField(
    parameter: ParameterKey,
    field: "watch_low" | "watch_high" | "inspect_low" | "inspect_high",
    value: string
  ) {
    setRows((prev) =>
      prev.map((row) => (row.parameter === parameter ? { ...row, [field]: value } : row))
    );
  }

  async function handleSave(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setMessage(null);

    const payload = [];
    for (const row of rows) {
      const watch_low = parseOptionalNumber(row.watch_low);
      const watch_high = parseOptionalNumber(row.watch_high);
      const inspect_low = parseOptionalNumber(row.inspect_low);
      const inspect_high = parseOptionalNumber(row.inspect_high);

      if (
        Number.isNaN(watch_low) ||
        Number.isNaN(watch_high) ||
        Number.isNaN(inspect_low) ||
        Number.isNaN(inspect_high)
      ) {
        setError(`Invalid number in ${PARAM_LABELS[row.parameter].title}. Leave blank for no limit.`);
        return;
      }

      if (inspect_low !== null && watch_low !== null && inspect_low > watch_low) {
        setError(`${PARAM_LABELS[row.parameter].title}: Inspect low must be <= Watch low.`);
        return;
      }
      if (watch_low !== null && watch_high !== null && watch_low > watch_high) {
        setError(`${PARAM_LABELS[row.parameter].title}: Watch low must be <= Watch high.`);
        return;
      }
      if (watch_high !== null && inspect_high !== null && watch_high > inspect_high) {
        setError(`${PARAM_LABELS[row.parameter].title}: Watch high must be <= Inspect high.`);
        return;
      }

      payload.push({
        parameter: row.parameter,
        watch_low,
        watch_high,
        inspect_low,
        inspect_high,
      });
    }

    setSaving(true);
    try {
      const updated = await updateThresholds(payload);
      setRows(updated.map(toFormRow));
      setMessage("Thresholds saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save thresholds.");
    } finally {
      setSaving(false);
    }
  }

  async function handleReset() {
    setError(null);
    setMessage(null);
    setSaving(true);
    try {
      const defaults = await resetThresholds();
      setRows(defaults.map(toFormRow));
      setMessage("Thresholds reset to placeholder defaults.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not reset thresholds.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="page">
      <div>
        <h1>Settings</h1>
        <p className="muted">Configure local watch and inspect limits for each parameter.</p>
      </div>

      <div className="notice-banner">
        placeholder: verify against IS 10500 and your sensor calibration
      </div>

      {error && <div className="error-banner">{error}</div>}
      {message && <p className="save-message">{message}</p>}

      {loading ? (
        <div className="empty-card">
          <p className="muted">Loading thresholds...</p>
        </div>
      ) : rows.length === 0 ? (
        <div className="empty-card">
          <p className="empty-title">No thresholds available</p>
          <p className="muted">Check that the backend is running and try refreshing.</p>
        </div>
      ) : (
        <form onSubmit={handleSave} className="threshold-form">
          {rows.map((row) => {
            const meta = PARAM_LABELS[row.parameter];
            return (
              <section key={row.parameter} className="panel">
                <div className="chart-head">
                  <h2>
                    {meta.title} ({meta.unit})
                  </h2>
                  <span className="tag-uncalibrated">{row.label}</span>
                </div>
                {meta.note && <p className="muted">{meta.note}</p>}
                <p className="muted">
                  Last updated: {parseUtcDate(row.updated_at)?.toLocaleString() ?? "—"}
                </p>

                <div className="threshold-grid">
                  <label className="field">
                    <span>Inspect low ({meta.unit})</span>
                    <input
                      type="text"
                      inputMode="decimal"
                      value={row.inspect_low}
                      onChange={(e) => updateField(row.parameter, "inspect_low", e.target.value)}
                      placeholder="none"
                    />
                  </label>
                  <label className="field">
                    <span>Watch low ({meta.unit})</span>
                    <input
                      type="text"
                      inputMode="decimal"
                      value={row.watch_low}
                      onChange={(e) => updateField(row.parameter, "watch_low", e.target.value)}
                      placeholder="none"
                    />
                  </label>
                  <label className="field">
                    <span>Watch high ({meta.unit})</span>
                    <input
                      type="text"
                      inputMode="decimal"
                      value={row.watch_high}
                      onChange={(e) => updateField(row.parameter, "watch_high", e.target.value)}
                      placeholder="none"
                    />
                  </label>
                  <label className="field">
                    <span>Inspect high ({meta.unit})</span>
                    <input
                      type="text"
                      inputMode="decimal"
                      value={row.inspect_high}
                      onChange={(e) => updateField(row.parameter, "inspect_high", e.target.value)}
                      placeholder="none"
                    />
                  </label>
                </div>
              </section>
            );
          })}

          <div className="button-row">
            <button type="submit" className="btn-primary" disabled={saving}>
              {saving ? "Saving..." : "Save thresholds"}
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={saving}
              onClick={handleReset}
            >
              Reset to defaults
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
