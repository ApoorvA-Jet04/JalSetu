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

export function parseUtcDate(iso: string | null | undefined): Date | null {
  if (!iso) return null;
  const trimmed = iso.trim();
  if (!trimmed) return null;
  // SQLite can omit timezone offsets; treat bare ISO timestamps as UTC.
  const hasTz = /[zZ]$|[+-]\d{2}:\d{2}$/.test(trimmed);
  const date = new Date(hasTz ? trimmed : `${trimmed}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function checkpointLabel(id: string | null | undefined): string {
  if (!id) return "—";
  return CHECKPOINTS.find((cp) => cp.id === id)?.label ?? id;
}

export async function fetchLatestReadings(
  source: SourceType = "esp32"
): Promise<LatestResponse> {
  const response = await fetch(`${API_BASE_URL}/api/readings/latest?source=${source}`, {
    cache: "no-store",
  });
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

export interface HealthResponse {
  status: string;
  service: string;
  timestamp: string;
  database: string;
  reading_count: number;
}

export interface FirebaseSyncStatus {
  status: "idle" | "ok" | "degraded";
  synced_count: number;
  pending_count: number;
  last_attempt_at: string | null;
  last_success_at: string | null;
  last_error: string | null;
  consecutive_failures: number;
  total_pushed: number;
  total_failed: number;
}

export async function fetchFirebaseSyncStatus(): Promise<FirebaseSyncStatus> {
  const response = await fetch(`${API_BASE_URL}/api/readings/firebase-status`, {
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<FirebaseSyncStatus>;
}

export async function triggerFirebaseSync(): Promise<Record<string, unknown>> {
  const response = await fetch(`${API_BASE_URL}/api/readings/sync-firebase`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<Record<string, unknown>>;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE_URL}/api/health`, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<HealthResponse>;
}

export async function fetchReadingHistory(params: {
  checkpoint: CheckpointId | "all";
  limit?: number;
  includeTest: boolean;
  source?: SourceType;
  fromTs?: string;
  toTs?: string;
}): Promise<Reading[]> {
  const query = new URLSearchParams({
    limit: String(params.limit ?? 50),
    include_test: String(params.includeTest),
    source: params.source ?? "esp32",
  });
  if (params.checkpoint !== "all") {
    query.set("checkpoint", params.checkpoint);
  }
  if (params.fromTs) {
    query.set("from", new Date(params.fromTs).toISOString());
  }
  if (params.toTs) {
    query.set("to", new Date(params.toTs).toISOString());
  }
  const response = await fetch(`${API_BASE_URL}/api/readings/history?${query.toString()}`);
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<Reading[]>;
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
  const response = await fetch(`${API_BASE_URL}/api/passport?source=${source}`, {
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<PassportResponse>;
}

export interface DailyAveragePoint {
  date: string;
  tds_ppm: number;
  turbidity_v: number;
  temperature_c: number;
  count: number;
}

export interface ComparisonCheckpoint {
  checkpoint: string;
  label: string;
  status: "No data" | "Normal" | "Watch" | "Inspect";
  is_outdated: boolean;
  latest: Reading | null;
  previous: Reading | null;
  daily_averages: DailyAveragePoint[];
}

export interface CheckpointTransition {
  from_checkpoint: string;
  from_label: string;
  to_checkpoint: string;
  to_label: string;
  available: boolean;
  time_gap_minutes: number | null;
  tds_delta: number | null;
  turbidity_v_delta: number | null;
  temperature_delta: number | null;
  assessment: "missing_data" | "stable" | "improvement" | "deterioration";
  summary: string;
}

export interface EarliestConcern {
  checkpoint: string;
  label: string;
  reason: string;
  disclaimer: string;
}

export interface PassportComparisonResponse {
  source: SourceType;
  checkpoints: ComparisonCheckpoint[];
  transitions: CheckpointTransition[];
  earliest_concern: EarliestConcern | null;
  generated_at: string;
}

export async function fetchPassportComparison(
  source: SourceType = "esp32"
): Promise<PassportComparisonResponse> {
  const response = await fetch(`${API_BASE_URL}/api/passport/comparison?source=${source}`, {
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<PassportComparisonResponse>;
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

export interface AiIssueExplanation {
  what_happened: string;
  parameter: string;
  checkpoint: string;
  checkpoint_label: string;
  severity: "watch" | "inspect";
  source_type: AlertType;
  possible_causes: string[];
  recommended_action: string;
  recorded_at: string | null;
}

export interface AiRiskFactor {
  method: "RULE" | "STATISTICAL" | "AI" | "TREND";
  parameter: string;
  points: number;
  reason: string;
}

export interface AiParameterTrend {
  parameter: ParameterKey;
  latest: number;
  baseline_avg: number;
  delta: number;
  direction: "rising" | "falling" | "stable";
  sample_count: number;
}

export interface AiCheckpointInsight {
  checkpoint: string;
  label: string;
  risk_level: "no_data" | "low" | "medium" | "high";
  risk_score: number | null;
  risk_category: "No Data" | "Low" | "Moderate" | "High" | "Critical";
  risk_factors: AiRiskFactor[];
  risk_explanation: string;
  reading_count: number;
  ai_trained: boolean;
  latest_recorded_at: string | null;
  anomalies: AiIssueExplanation[];
  trends: AiParameterTrend[];
  recommended_action: string;
}

export interface AiDeteriorationFinding {
  from_checkpoint: string;
  from_label: string;
  to_checkpoint: string;
  to_label: string;
  parameter: ParameterKey;
  delta: number;
  unit: string;
  severity: "watch" | "inspect";
  explanation: string;
  possible_causes: string[];
  recommended_action: string;
}

export interface AiInsightsResponse {
  overall_status: "No Data" | "Normal" | "Watch" | "Inspect";
  overall_risk_score: number | null;
  overall_risk_category: "No Data" | "Low" | "Moderate" | "High" | "Critical";
  overall_risk_checkpoint: string | null;
  overall_risk_explanation: string;
  scoring_methodology: string;
  summary: string;
  checkpoints_with_data: number;
  ai_models_trained: number;
  ai_min_readings: number;
  unacknowledged_alert_count: number;
  checkpoints: AiCheckpointInsight[];
  deterioration: AiDeteriorationFinding[];
  detected_issues: AiIssueExplanation[];
  generated_at: string;
}

export async function fetchAiInsights(): Promise<AiInsightsResponse> {
  const response = await fetch(`${API_BASE_URL}/api/ai/insights`);
  if (!response.ok) {
    throw new Error(`Backend returned HTTP ${response.status}`);
  }
  return response.json() as Promise<AiInsightsResponse>;
}

export async function fetchAlerts(
  typeFilter: AlertType | "ALL" = "ALL",
  unacknowledgedOnly = false
): Promise<AlertItem[]> {
  const query = new URLSearchParams();
  if (typeFilter !== "ALL") query.set("type", typeFilter);
  if (unacknowledgedOnly) query.set("acknowledged", "false");
  const suffix = query.toString() ? `?${query.toString()}` : "";
  const response = await fetch(`${API_BASE_URL}/api/alerts${suffix}`);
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

export type DemoScenario =
  | "all"
  | "normal"
  | "gradual_deterioration"
  | "sudden_deterioration"
  | "recovery"
  | "sensor_failure"
  | "checkpoint_comparison";

export interface DemoReading {
  id: number;
  timestamp: string;
  device_id: string;
  checkpoint: string;
  tds_ppm: number;
  turbidity_v: number;
  turbidity_ntu: number | null;
  temperature_c: number;
  source: "simulated";
  scenario: string;
  is_anomaly_label: boolean;
}

export interface DemoSummaryResponse {
  mode: "DEMO";
  source: "simulated";
  dataset_name: string;
  disclaimer: string;
  days: number;
  start_timestamp: string;
  end_timestamp: string;
  total_records: number;
  records_per_checkpoint: Record<string, number>;
  scenarios: Array<{
    scenario: string;
    start_day: number;
    end_day: number;
    description: string;
    record_count: number;
  }>;
}

export interface DemoComparisonCheckpoint {
  checkpoint: string;
  label: string;
  count: number;
  tds_avg: number | null;
  tds_min: number | null;
  tds_max: number | null;
  turbidity_v_avg: number | null;
  turbidity_v_min: number | null;
  turbidity_v_max: number | null;
  temp_avg: number | null;
  temp_min: number | null;
  temp_max: number | null;
  status: string;
  recommended_action: string;
  daily_averages: DailyAveragePoint[];
}

export interface DemoComparisonResponse {
  mode: "DEMO";
  source: "simulated";
  scenario: string;
  checkpoints: DemoComparisonCheckpoint[];
  transitions: Array<{
    from_checkpoint: string;
    from_label: string;
    to_checkpoint: string;
    to_label: string;
    tds_delta: number | null;
    turbidity_v_delta: number | null;
    temp_delta: number | null;
    assessment: string;
  }>;
}

export interface DemoAnalysisResponse {
  mode: "DEMO";
  source: "simulated";
  model: string;
  split_strategy: string;
  limitations: string;
  overall_metrics: {
    tp: number;
    fp: number;
    tn: number;
    fn: number;
    precision: number;
    recall: number;
    f1: number;
  };
  checkpoints: Array<{
    checkpoint: string;
    label: string;
    train_count: number;
    test_count: number;
    flagged_anomalies: number;
    precision: number;
    recall: number;
    f1: number;
    demo_risk_score: number;
  }>;
  anomaly_timeline: Array<{
    id: number;
    timestamp: string;
    checkpoint: string;
    scenario: string;
    tds_ppm: number;
    turbidity_v: number;
    temperature_c: number;
    anomaly_score: number;
    labeled_anomaly: boolean;
  }>;
}

export async function fetchDemoSummary(): Promise<DemoSummaryResponse> {
  const response = await fetch(`${API_BASE_URL}/api/demo/summary`, { cache: "no-store" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json() as Promise<DemoSummaryResponse>;
}

export async function fetchDemoReadings(params: {
  checkpoint: CheckpointId | "all";
  scenario: DemoScenario;
  fromTs?: string;
  toTs?: string;
  limit?: number;
}): Promise<{ total_matched: number; readings: DemoReading[] }> {
  const q = new URLSearchParams({
    checkpoint: params.checkpoint,
    scenario: params.scenario,
    limit: String(params.limit ?? 300),
  });
  if (params.fromTs) q.set("from", new Date(params.fromTs).toISOString());
  if (params.toTs) q.set("to", new Date(params.toTs).toISOString());
  const response = await fetch(`${API_BASE_URL}/api/demo/readings?${q.toString()}`, {
    cache: "no-store",
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json() as Promise<{ total_matched: number; readings: DemoReading[] }>;
}

export async function fetchDemoComparison(
  scenario: DemoScenario,
  fromTs?: string,
  toTs?: string
): Promise<DemoComparisonResponse> {
  const q = new URLSearchParams({ scenario });
  if (fromTs) q.set("from", new Date(fromTs).toISOString());
  if (toTs) q.set("to", new Date(toTs).toISOString());
  const response = await fetch(`${API_BASE_URL}/api/demo/comparison?${q.toString()}`, {
    cache: "no-store",
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json() as Promise<DemoComparisonResponse>;
}

export async function fetchDemoAnalysis(
  checkpoint: CheckpointId | "all"
): Promise<DemoAnalysisResponse> {
  const q = new URLSearchParams({ checkpoint });
  const response = await fetch(`${API_BASE_URL}/api/demo/analysis?${q.toString()}`, {
    cache: "no-store",
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json() as Promise<DemoAnalysisResponse>;
}

export async function resetDemoData(): Promise<unknown> {
  const response = await fetch(`${API_BASE_URL}/api/demo/reset`, { method: "POST" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}
