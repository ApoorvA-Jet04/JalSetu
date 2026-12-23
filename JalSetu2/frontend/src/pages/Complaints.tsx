import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  API_BASE_URL,
  CHECKPOINTS,
  COMPLAINT_STATUSES,
  CheckpointId,
  ComplaintDetail,
  ComplaintItem,
  ComplaintStatus,
  NEXT_COMPLAINT_STATUS,
  addMaintenanceLog,
  checkpointLabel,
  createComplaint,
  fetchComplaintDetail,
  fetchComplaints,
  parseUtcDate,
  transitionComplaintStatus,
} from "../api";

function formatDateTime(iso: string | null | undefined): string {
  const d = parseUtcDate(iso);
  if (!d) return "—";
  return d.toLocaleString();
}

export function Complaints() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [statusFilter, setStatusFilter] = useState<ComplaintStatus | "ALL">("ALL");
  const [checkpointFilter, setCheckpointFilter] = useState<CheckpointId | "ALL">("ALL");
  const [overdueOnly, setOverdueOnly] = useState<boolean>(false);

  const [items, setItems] = useState<ComplaintItem[]>([]);
  const [selected, setSelected] = useState<ComplaintDetail | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  // Create form state (prefilled when arriving from an alert).
  const [title, setTitle] = useState<string>(searchParams.get("title") ?? "");
  const [description, setDescription] = useState<string>("");
  const [checkpoint, setCheckpoint] = useState<CheckpointId>(
    (searchParams.get("checkpoint") as CheckpointId) || "water_source"
  );
  const [reportedBy, setReportedBy] = useState<string>("");
  const [deadline, setDeadline] = useState<string>("");
  const [sourceAlertId, setSourceAlertId] = useState<number | null>(() => {
    const raw = searchParams.get("alertId");
    return raw ? Number(raw) : null;
  });

  // Transition & log form state.
  const [assignedTo, setAssignedTo] = useState<string>("");
  const [statusNote, setStatusNote] = useState<string>("");
  const [statusActor, setStatusActor] = useState<string>("");
  const [logNote, setLogNote] = useState<string>("");
  const [logActor, setLogActor] = useState<string>("");

  const loadList = useCallback(async () => {
    try {
      const list = await fetchComplaints({
        status: statusFilter,
        checkpoint: checkpointFilter,
        overdueOnly,
      });
      setItems(list);
      setError(null);
    } catch (err) {
      setError(
        err instanceof Error
          ? `Could not reach backend (${API_BASE_URL}): ${err.message}`
          : "Could not load complaints."
      );
    } finally {
      setLoading(false);
    }
  }, [statusFilter, checkpointFilter, overdueOnly]);

  useEffect(() => {
    setLoading(true);
    void loadList();
  }, [loadList]);

  async function openDetail(id: number) {
    setError(null);
    try {
      const detail = await fetchComplaintDetail(id);
      setSelected(detail);
      setAssignedTo(detail.assigned_to ?? "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load complaint detail.");
    }
  }

  async function handleCreate(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    try {
      const created = await createComplaint({
        title,
        description,
        checkpoint,
        reported_by: reportedBy,
        deadline: deadline ? new Date(deadline).toISOString() : null,
        source_alert_id: sourceAlertId,
      });
      setTitle("");
      setDescription("");
      setReportedBy("");
      setDeadline("");
      setSourceAlertId(null);
      setSearchParams({});
      setSelected(created);
      setMessage(`Created complaint #${created.id}.`);
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create complaint.");
    }
  }

  async function handleTransition(nextStatus: ComplaintStatus) {
    if (!selected) return;
    setError(null);
    setMessage(null);
    try {
      const updated = await transitionComplaintStatus(selected.id, {
        status: nextStatus,
        assigned_to: nextStatus === "Assigned" ? assignedTo : undefined,
        note: statusNote || undefined,
        performed_by: statusActor || undefined,
      });
      setSelected(updated);
      setStatusNote("");
      setMessage(`Moved complaint #${updated.id} to ${updated.status}.`);
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Status update failed.");
    }
  }

  async function handleAddLog(event: React.FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setError(null);
    setMessage(null);
    try {
      await addMaintenanceLog(selected.id, {
        note: logNote,
        performed_by: logActor,
      });
      setLogNote("");
      setLogActor("");
      await openDetail(selected.id);
      setMessage("Maintenance log added.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add maintenance log.");
    }
  }

  const nextStatus = selected ? NEXT_COMPLAINT_STATUS[selected.status] : undefined;

  return (
    <section className="page">
      <div>
        <h1>Complaints</h1>
        <p className="muted">
          Track issues from Open &rarr; Assigned &rarr; In progress &rarr; Resolved &rarr; Verified.
          No login required; enter names as free text.
        </p>
      </div>

      {error && <div className="error-banner">{error}</div>}
      {message && <p className="save-message">{message}</p>}

      <section className="panel">
        <h2>
          Create Complaint
          {sourceAlertId !== null && (
            <span className="badge badge-test" style={{ marginLeft: 8 }}>
              From Alert #{sourceAlertId}
            </span>
          )}
        </h2>
        <form className="complaint-form" onSubmit={handleCreate}>
          <div className="threshold-grid">
            <label className="field">
              <span>Title</span>
              <input
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="High TDS observed"
              />
            </label>
            <label className="field">
              <span>Checkpoint</span>
              <select
                value={checkpoint}
                onChange={(e) => setCheckpoint(e.target.value as CheckpointId)}
              >
                {CHECKPOINTS.map((cp) => (
                  <option key={cp.id} value={cp.id}>
                    {cp.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Reported by (free text)</span>
              <input
                type="text"
                required
                value={reportedBy}
                onChange={(e) => setReportedBy(e.target.value)}
                placeholder="Your name"
              />
            </label>
            <label className="field">
              <span>Deadline (optional)</span>
              <input
                type="datetime-local"
                value={deadline}
                onChange={(e) => setDeadline(e.target.value)}
              />
            </label>
          </div>
          <label className="field">
            <span>Description</span>
            <textarea
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="What was observed?"
            />
          </label>
          <div className="button-row">
            <button type="submit" className="btn-primary">
              Create complaint
            </button>
            {sourceAlertId !== null && (
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  setSourceAlertId(null);
                  setSearchParams({});
                }}
              >
                Clear alert link
              </button>
            )}
          </div>
        </form>
      </section>

      <div className="panel controls-bar">
        <label className="field-inline">
          <span>Status</span>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as ComplaintStatus | "ALL")}
          >
            <option value="ALL">All statuses</option>
            {COMPLAINT_STATUSES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>

        <label className="field-inline">
          <span>Checkpoint</span>
          <select
            value={checkpointFilter}
            onChange={(e) => setCheckpointFilter(e.target.value as CheckpointId | "ALL")}
          >
            <option value="ALL">All checkpoints</option>
            {CHECKPOINTS.map((cp) => (
              <option key={cp.id} value={cp.id}>
                {cp.label}
              </option>
            ))}
          </select>
        </label>

        <label className="toggle-label">
          <input
            type="checkbox"
            checked={overdueOnly}
            onChange={(e) => setOverdueOnly(e.target.checked)}
          />
          <span>Overdue only</span>
        </label>

        <button type="button" className="btn-secondary" onClick={() => void loadList()}>
          Refresh
        </button>
      </div>

      {loading ? (
        <div className="empty-card">
          <p className="muted">Loading complaints...</p>
        </div>
      ) : items.length === 0 ? (
        <div className="empty-card">
          <p className="empty-title">No complaints match your filters</p>
        </div>
      ) : (
        <div className="complaints-layout">
          <div className="alerts-list">
            {items.map((item) => (
              <article
                key={item.id}
                className={
                  selected?.id === item.id ? "panel complaint-card selected" : "panel complaint-card"
                }
                onClick={() => openDetail(item.id)}
              >
                <div className="alert-top">
                  <strong>
                    #{item.id} {item.title}
                  </strong>
                  <div className="status-group">
                    <span className="badge badge-waiting">{item.status}</span>
                    {item.is_overdue && <span className="badge badge-disconnected">Overdue</span>}
                  </div>
                </div>
                <p className="muted">
                  {checkpointLabel(item.checkpoint)} &middot; Reported by {item.reported_by}
                  {item.assigned_to ? ` · Assigned to ${item.assigned_to}` : ""}
                </p>
              </article>
            ))}
          </div>

          {selected && (
            <section className="panel detail-panel">
              <div className="alert-top">
                <h2>
                  #{selected.id} {selected.title}
                </h2>
                <div className="status-group">
                  <span className="badge badge-connected">{selected.status}</span>
                  {selected.is_overdue && (
                    <span className="badge badge-disconnected">Overdue</span>
                  )}
                </div>
              </div>
              <p>{selected.description || "No description provided."}</p>
              <p className="muted">
                Checkpoint: {checkpointLabel(selected.checkpoint)} &middot; Reported by:{" "}
                {selected.reported_by} &middot; Created: {formatDateTime(selected.created_at)}
                {selected.deadline ? ` · Deadline: ${formatDateTime(selected.deadline)}` : ""}
              </p>

              {selected.evidence_reading && (
                <div className="evidence-box">
                  <strong>Evidence reading (#{selected.evidence_reading.id})</strong>
                  <div className="muted">
                    TDS {selected.evidence_reading.tds_ppm} ppm &middot; Turbidity{" "}
                    {selected.evidence_reading.turbidity_v} V &middot; Temp{" "}
                    {selected.evidence_reading.temperature_c} &deg;C &middot;{" "}
                    {formatDateTime(selected.evidence_reading.recorded_at)}
                  </div>
                </div>
              )}

              {selected.post_work_reading && (
                <div className="evidence-box">
                  <strong>Post-work reading (#{selected.post_work_reading.id})</strong>
                  <div className="muted">
                    TDS {selected.post_work_reading.tds_ppm} ppm &middot; Turbidity{" "}
                    {selected.post_work_reading.turbidity_v} V &middot; Temp{" "}
                    {selected.post_work_reading.temperature_c} &deg;C &middot;{" "}
                    {formatDateTime(selected.post_work_reading.recorded_at)}
                  </div>
                </div>
              )}

              {nextStatus && (
                <div className="transition-box">
                  <h3>Move to: {nextStatus}</h3>
                  {nextStatus === "Assigned" && (
                    <label className="field">
                      <span>Assigned to</span>
                      <input
                        type="text"
                        value={assignedTo}
                        onChange={(e) => setAssignedTo(e.target.value)}
                        placeholder="Technician name"
                      />
                    </label>
                  )}
                  <label className="field">
                    <span>
                      Note {nextStatus === "Resolved" ? "(required)" : "(optional)"}
                    </span>
                    <input
                      type="text"
                      value={statusNote}
                      onChange={(e) => setStatusNote(e.target.value)}
                      placeholder={
                        nextStatus === "Resolved"
                          ? "Describe what work was done"
                          : "Optional note"
                      }
                    />
                  </label>
                  <label className="field">
                    <span>Performed by</span>
                    <input
                      type="text"
                      value={statusActor}
                      onChange={(e) => setStatusActor(e.target.value)}
                      placeholder="Your name"
                    />
                  </label>
                  {nextStatus === "Verified" && (
                    <p className="muted">
                      Requires a latest real <code>esp32</code> reading at{" "}
                      {checkpointLabel(selected.checkpoint)}.
                    </p>
                  )}
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={() => handleTransition(nextStatus)}
                  >
                    Mark as {nextStatus}
                  </button>
                </div>
              )}

              <div className="timeline-section">
                <h3>Timeline &amp; Maintenance Logs</h3>
                <ul className="timeline">
                  <li>
                    <strong>Created</strong> by {selected.reported_by} &middot;{" "}
                    <span className="muted">{formatDateTime(selected.created_at)}</span>
                  </li>
                  {selected.logs.map((log) => (
                    <li key={log.id}>
                      <strong>{log.performed_by}:</strong> {log.note}{" "}
                      <span className="muted">({formatDateTime(log.created_at)})</span>
                    </li>
                  ))}
                </ul>

                <form className="complaint-form" onSubmit={handleAddLog}>
                  <div className="threshold-grid">
                    <label className="field">
                      <span>Maintenance note</span>
                      <input
                        type="text"
                        required
                        value={logNote}
                        onChange={(e) => setLogNote(e.target.value)}
                        placeholder="Flushed line, inspected valve..."
                      />
                    </label>
                    <label className="field">
                      <span>Performed by</span>
                      <input
                        type="text"
                        required
                        value={logActor}
                        onChange={(e) => setLogActor(e.target.value)}
                        placeholder="Technician name"
                      />
                    </label>
                  </div>
                  <button type="submit" className="btn-secondary">
                    Add maintenance log
                  </button>
                </form>
              </div>
            </section>
          )}
        </div>
      )}
    </section>
  );
}
