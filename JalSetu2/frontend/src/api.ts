export type SourceType = "esp32" | "test" | "simulated";

export const CHECKPOINTS = [
  { id: "water_source", label: "Water Source" },
  { id: "tanker", label: "Tanker" },
  { id: "underground_sump", label: "Underground Sump" },
  { id: "overhead_tank", label: "Overhead Tank" },
  { id: "building_outlet", label: "Building Outlet" },
] as const;

export type CheckpointId = (typeof CHECKPOINTS)[number]["id"];

export interface Reading {
  id: number;
  device_id: string;
  checkpoint: string;
  tds_ppm: number;
  turbidity_v: number;
  turbidity_ntu: number | null;
  temperature_c: number;
  source: SourceType;
  recorded_at: string;
}

export interface DeviceInfo {
  device_id: string;
  active_checkpoint: string;
  last_seen_at: string | null;
}

export interface LatestResponse {
  checkpoints: Record<string, Reading | null>;
  devices: DeviceInfo[];
  allowed_checkpoints: string[];
}

export type HistoryRange = "1h" | "24h" | "7d";

export interface BucketPoint {
  timestamp: string;
  tds_ppm: number;
  turbidity_v: number;
  temperature_c: number;
  count: number;
  has_test: boolean;
}

export interface SeriesResponse {
  checkpoint: string | null;
  range: HistoryRange;
  include_test: boolean;
  bucket_seconds: number;
  total_readings: number;
  points: BucketPoint[];
}

export type ParameterKey = "tds_ppm" | "turbidity_v" | "temperature_c";

export interface Threshold {
  parameter: ParameterKey;
  watch_low: number | null;
  watch_high: number | null;
  inspect_low: number | null;
  inspect_high: number | null;
  label: string;
  updated_at: string;
}

export type LimitStatus =
  | "Within configured limits"
  | "Watch"
  | "Outside configured limits; inspect";

export function evaluateParameterStatus(
  value: number,
  threshold: Threshold | undefined
): LimitStatus {
  if (!threshold) return "Within configured limits";
  if (
    (threshold.inspect_low !== null && value < threshold.inspect_low) ||
    (threshold.inspect_high !== null && value > threshold.inspect_high)
  ) {
    return "Outside configured limits; inspect";
  }
  if (
    (threshold.watch_low !== null && value < threshold.watch_low) ||
    (threshold.watch_high !== null && value > threshold.watch_high)
  ) {
    return "Watch";
  }
  return "Within configured limits";
}

export const API_BASE_URL: string =
  import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ||
  `http://${window.location.hostname}:8000`;

export function checkpointLabel(id: string | null | undefined): string {
  if (!id) return "—";
  return CHECKPOINTS.find((cp) => cp.id === id)?.label ?? id;
}

export async function fetchLatestReadings(
  source: SourceType = "esp32"
): Promise<LatestResponse> {
  const response = await fetch(`${API_BASE_URL}/api/readings/latest?source=${source}`);
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<LatestResponse>;
}

export async function updateDeviceCheckpoint(
  deviceId: string,
  activeCheckpoint: CheckpointId
): Promise<DeviceInfo> {
  const response = await fetch(
    `${API_BASE_URL}/api/devices/${encodeURIComponent(deviceId)}/checkpoint`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ active_checkpoint: activeCheckpoint }),
    }
  );
  if (!response.ok) {
    const text = await response.text();
    throw new Error(`HTTP ${response.status}: ${text}`);
  }
  return response.json() as Promise<DeviceInfo>;
}

export async function fetchReadingSeries(params: {
  checkpoint: CheckpointId | "all";
  range: HistoryRange;
  includeTest: boolean;
}): Promise<SeriesResponse> {
  const query = new URLSearchParams({
    range: params.range,
    include_test: String(params.includeTest),
    max_points: "500",
  });
  if (params.checkpoint !== "all") {
    query.set("checkpoint", params.checkpoint);
  }
  const response = await fetch(`${API_BASE_URL}/api/readings/series?${query.toString()}`);
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<SeriesResponse>;
}

export async function fetchThresholds(): Promise<Threshold[]> {
  const response = await fetch(`${API_BASE_URL}/api/thresholds`);
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<Threshold[]>;
}

export async function updateThresholds(
  items: Array<Omit<Threshold, "label" | "updated_at">>
): Promise<Threshold[]> {
  const response = await fetch(`${API_BASE_URL}/api/thresholds`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(items),
  });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(`HTTP ${response.status}: ${text}`);
  }
  return response.json() as Promise<Threshold[]>;
}

export async function resetThresholds(): Promise<Threshold[]> {
  const response = await fetch(`${API_BASE_URL}/api/thresholds/reset`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<Threshold[]>;
}

export interface HourlyAveragePoint {
  hour_start: string;
  tds_ppm: number;
  turbidity_v: number;
  temperature_c: number;
  count: number;
}

export interface PassportCheckpoint {
  checkpoint: string;
  label: string;
  latest: Reading | null;
  hourly_averages: HourlyAveragePoint[];
}

export interface LargestTdsChange {
  from_checkpoint: string;
  from_label: string;
  to_checkpoint: string;
  to_label: string;
  from_tds_ppm: number;
  to_tds_ppm: number;
  delta_tds_ppm: number;
  abs_delta_tds_ppm: number;
  from_recorded_at: string;
  to_recorded_at: string;
  message: string;
}

export interface PassportResponse {
  source: SourceType;
  journey: PassportCheckpoint[];
  largest_tds_change: LargestTdsChange | null;
}

export async function fetchWaterPassport(
  source: SourceType = "esp32"
): Promise<PassportResponse> {
  const response = await fetch(`${API_BASE_URL}/api/passport?source=${source}`);
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<PassportResponse>;
}

export type AlertType = "RULE" | "STATISTICAL" | "AI";

export interface AlertItem {
  id: number;
  type: AlertType;
  severity: "watch" | "inspect";
  checkpoint: string;
  message: string;
  reading_id: number | null;
  created_at: string;
  acknowledged: boolean;
}

export interface AiCheckpointStatus {
  checkpoint: string;
  real_reading_count: number;
  trained: boolean;
  trained_at: string | null;
  message: string;
}

export interface AiStatusResponse {
  min_readings: number;
  checkpoints: AiCheckpointStatus[];
}

export async function fetchAlerts(typeFilter: AlertType | "ALL" = "ALL"): Promise<AlertItem[]> {
  const query = typeFilter === "ALL" ? "" : `?type=${typeFilter}`;
  const response = await fetch(`${API_BASE_URL}/api/alerts${query}`);
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<AlertItem[]>;
}

export async function acknowledgeAlert(alertId: number): Promise<AlertItem> {
  const response = await fetch(`${API_BASE_URL}/api/alerts/${alertId}/acknowledge`, {
    method: "PATCH",
  });
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<AlertItem>;
}

export async function fetchAiStatus(): Promise<AiStatusResponse> {
  const response = await fetch(`${API_BASE_URL}/api/ai/status`);
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<AiStatusResponse>;
}

export async function trainAiModels(): Promise<unknown> {
  const response = await fetch(`${API_BASE_URL}/api/ai/train`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json();
}

export type ComplaintStatus =
  | "Open"
  | "Assigned"
  | "In progress"
  | "Resolved"
  | "Verified";

export const COMPLAINT_STATUSES: ComplaintStatus[] = [
  "Open",
  "Assigned",
  "In progress",
  "Resolved",
  "Verified",
];

export const NEXT_COMPLAINT_STATUS: Partial<Record<ComplaintStatus, ComplaintStatus>> = {
  Open: "Assigned",
  Assigned: "In progress",
  "In progress": "Resolved",
  Resolved: "Verified",
};

export interface MaintenanceLog {
  id: number;
  complaint_id: number;
  note: string;
  performed_by: string;
  created_at: string;
}

export interface ComplaintItem {
  id: number;
  title: string;
  description: string;
  checkpoint: string;
  reported_by: string;
  status: ComplaintStatus;
  assigned_to: string | null;
  deadline: string | null;
  source_alert_id: number | null;
  evidence_reading_id: number | null;
  post_work_reading_id: number | null;
  created_at: string;
  is_overdue: boolean;
}

export interface ComplaintDetail extends ComplaintItem {
  logs: MaintenanceLog[];
  evidence_reading: Reading | null;
  post_work_reading: Reading | null;
}

export async function fetchComplaints(params: {
  status?: ComplaintStatus | "ALL";
  checkpoint?: CheckpointId | "ALL";
  overdueOnly?: boolean;
}): Promise<ComplaintItem[]> {
  const query = new URLSearchParams();
  if (params.status && params.status !== "ALL") query.set("status", params.status);
  if (params.checkpoint && params.checkpoint !== "ALL") {
    query.set("checkpoint", params.checkpoint);
  }
  if (params.overdueOnly) query.set("overdue", "true");
  const suffix = query.toString() ? `?${query.toString()}` : "";
  const response = await fetch(`${API_BASE_URL}/api/complaints${suffix}`);
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<ComplaintItem[]>;
}

export async function fetchComplaintDetail(id: number): Promise<ComplaintDetail> {
  const response = await fetch(`${API_BASE_URL}/api/complaints/${id}`);
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<ComplaintDetail>;
}

export async function createComplaint(payload: {
  title: string;
  description: string;
  checkpoint: CheckpointId;
  reported_by: string;
  deadline?: string | null;
  source_alert_id?: number | null;
}): Promise<ComplaintDetail> {
  const response = await fetch(`${API_BASE_URL}/api/complaints`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(`HTTP ${response.status}: ${text}`);
  }
  return response.json() as Promise<ComplaintDetail>;
}

export async function transitionComplaintStatus(
  id: number,
  payload: {
    status: ComplaintStatus;
    note?: string;
    performed_by?: string;
    assigned_to?: string;
  }
): Promise<ComplaintDetail> {
  const response = await fetch(`${API_BASE_URL}/api/complaints/${id}/status`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(`HTTP ${response.status}: ${text}`);
  }
  return response.json() as Promise<ComplaintDetail>;
}

export async function addMaintenanceLog(
  id: number,
  payload: { note: string; performed_by: string }
): Promise<MaintenanceLog> {
  const response = await fetch(`${API_BASE_URL}/api/complaints/${id}/logs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(`HTTP ${response.status}: ${text}`);
  }
  return response.json() as Promise<MaintenanceLog>;
}
