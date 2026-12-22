# JalSetu2 API Reference

Base URL (local laptop): `http://localhost:8000`
Interactive docs: `http://localhost:8000/docs`

All timestamps returned by the API are **server UTC ISO-8601 strings**. The device clock is never trusted.

---

## Health

### `GET /api/health`
Returns server status, SQLite database status, and total reading count.

---

## Readings

Allowed checkpoints:
`water_source`, `tanker`, `underground_sump`, `overhead_tank`, `building_outlet`

Allowed sources:
`esp32` (default, real hardware), `test`, `simulated`

Validation rules (rejected with HTTP `422` and a clear message):
- `tds_ppm`: `0` to `5000` ppm (no `NaN`/`Inf`)
- `turbidity_v`: `0` to `5` V (no `NaN`/`Inf`)
- `turbidity_ntu`: optional, `>= 0` (no `NaN`/`Inf`)
- `temperature_c`: `-10` to `85` °C (no `NaN`/`Inf`, rejects `-127` DS18B20 disconnected error)

### `POST /api/readings`
Save one reading. If `checkpoint` is omitted, uses the device's `active_checkpoint` (or returns `422` if unset).
Updates `devices.last_seen_at` and runs `RULE` / `STATISTICAL` / `AI` alert checks **only** when `source == "esp32"`.

### `GET /api/readings/latest?source=esp32`
Returns the latest reading per checkpoint for the given `source` (`esp32`, `test`, or `simulated`), plus real `esp32` device `last_seen_at` entries.

### `GET /api/readings/history?checkpoint=&from=&to=&limit=100&include_test=false&source=esp32`
Returns raw historical readings newest-first.

### `GET /api/readings/series?checkpoint=&range=24h&include_test=false&max_points=500`
Returns readings averaged into evenly spaced time buckets (`range`: `1h`, `24h`, or `7d`) so charts do not exceed `max_points` (500).

---

## Devices

### `GET /api/devices/{device_id}/checkpoint`
Returns `device_id`, `active_checkpoint`, and `last_seen_at`.

### `PUT /api/devices/{device_id}/checkpoint`
Body: `{ "active_checkpoint": "water_source" }`
Creates or updates the device's active checkpoint without faking `last_seen_at`.

---

## Thresholds

### `GET /api/thresholds`
Returns configured limits for `tds_ppm`, `turbidity_v`, and `temperature_c` (seeded with placeholder defaults).

### `PUT /api/thresholds`
Body: list of `{ parameter, watch_low, watch_high, inspect_low, inspect_high }`.
Validates finite numbers and bound order: `inspect_low <= watch_low <= watch_high <= inspect_high`.

### `POST /api/thresholds/reset`
Resets all thresholds back to placeholder defaults labelled:
`"placeholder: verify against IS 10500 and your sensor calibration"`.

---

## WaterPassport

### `GET /api/passport?source=esp32`
Returns the 5-checkpoint journey (`water_source` → `tanker` → `underground_sump` → `overhead_tank` → `building_outlet`) with:
- latest reading and timestamp per checkpoint
- hourly averages for the last 24 hours
- `largest_tds_change` between consecutive checkpoints that have data, including **both timestamps** and neutral wording:
  `"Significant variation between X and Y; inspect and repeat the reading"`

---

## Alerts & AI

### `GET /api/alerts?type=&checkpoint=&acknowledged=&limit=100`
Returns alerts newest-first (`type`: `RULE`, `STATISTICAL`, or `AI`).

### `PATCH /api/alerts/{alert_id}/acknowledge`
Marks an alert as acknowledged.

### `GET /api/ai/status`
Returns real `esp32` reading count, `min_readings` (`AI_MIN_READINGS`, default `200`), and training status per checkpoint.

### `POST /api/ai/train`
Trains one Isolation Forest (`scikit-learn`) per checkpoint on `[tds_ppm, turbidity_v, temperature_c]` using **only real `esp32` readings**. Skips checkpoints below `AI_MIN_READINGS`.

---

## Complaints & Maintenance Logs

### `GET /api/complaints?status=&checkpoint=&overdue=`
Lists complaints newest-first with computed `is_overdue`.

### `POST /api/complaints`
Creates a complaint (`title`, `description`, `checkpoint`, `reported_by` free text, optional `deadline`, optional `source_alert_id`). When `source_alert_id` is supplied, attaches the latest reading at that checkpoint as evidence.

### `GET /api/complaints/{complaint_id}`
Returns complaint details, `logs` timeline, `evidence_reading`, and `post_work_reading`.

### `PATCH /api/complaints/{complaint_id}/status`
Strict transition order: `Open` → `Assigned` → `In progress` → `Resolved` → `Verified`.
- `Resolved` requires a non-empty `note`.
- `Verified` requires a post-work real `esp32` reading at that checkpoint.

### `POST /api/complaints/{complaint_id}/logs`
Appends a maintenance log (`note`, `performed_by`) to the complaint timeline.
