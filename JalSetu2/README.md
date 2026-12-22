# JalSetu2

Local-network water monitoring project built with **React + TypeScript + Vite**, **Python FastAPI**, **SQLite**, and **plain CSS**. No Firebase, paid APIs, cloud services, login, or third-party API keys.

See also:
- [PROJECT_RULES.md](./PROJECT_RULES.md) — Ground rules for data integrity, wording, transport, and fixed ESP32 pins.
- [docs/api.md](./docs/api.md) — Full list of backend API endpoints and validation rules.
- [docs/limitations.md](./docs/limitations.md) — Known limitations (no login, single moving probe, uncalibrated turbidity, placeholder thresholds, unverified hardware).

---

## Exact Windows Commands (Two Terminals)

### Terminal 1 — Backend (FastAPI + SQLite)
```powershell
cd "d:\D DRIVE\JalSetu\JalSetu2\backend"
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
*(If PowerShell blocks `Activate.ps1`, run directly: `.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --reload`.)*

Check backend health: `http://localhost:8000/api/health`

### Terminal 2 — Frontend (React + Vite)
```powershell
cd "d:\D DRIVE\JalSetu\JalSetu2\frontend"
npm run dev -- --host
```
Open `http://localhost:5173` on your laptop, or the `Network:` URL printed by Vite on your phone (same Wi-Fi).

### Optional Terminal 3 — USB Serial Bridge (when ESP32 is plugged in)
Close the Arduino Serial Monitor first, then:
```powershell
cd "d:\D DRIVE\JalSetu\JalSetu2"
.\backend\.venv\Scripts\python.exe tools\serial_bridge.py --list-ports
.\backend\.venv\Scripts\python.exe tools\serial_bridge.py --port COM5
```
*(Replace `COM5` with the port listed by `--list-ports` or Windows Device Manager → Ports (COM & LPT).)*

### Optional — Send One Test Reading (No Hardware)
```powershell
cd "d:\D DRIVE\JalSetu\JalSetu2"
python tools\send_test_reading.py --checkpoint water_source
```

### Run Tests & Frontend Build
```powershell
cd "d:\D DRIVE\JalSetu\JalSetu2\backend"
.\.venv\Scripts\pytest.exe -v

cd "d:\D DRIVE\JalSetu\JalSetu2\frontend"
npm run build
```

---

## File Guide (in Simple Words)

- `PROJECT_RULES.md` — Project ground rules and fixed ESP32 pins (`TDS GPIO34`, `turbidity GPIO35`, `DS18B20 GPIO4`).
- `backend/requirements.txt` — Python packages needed by the backend and serial bridge.
- `backend/.env.example` — Sample host, port, and SQLite URL settings.
- `backend/jalsetu.db` — SQLite database file created automatically on backend startup.
- `backend/app/database.py` — Connects SQLAlchemy to SQLite and creates tables + placeholder thresholds.
- `backend/app/models.py` — Tables: `readings`, `devices`, `thresholds`, `alerts`, `complaints`, `maintenance_logs`.
- `backend/app/schemas.py` — Input/output validation rules (TDS `0–5000`, turbidity `0–5 V`, temp `-10` to `85 °C`, rejects `NaN` and `-127`).
- `backend/app/main.py` — FastAPI app, local-network CORS regex, `NaN`-safe `422` handler, and router wiring.
- `backend/app/routers/health.py` — `GET /api/health`.
- `backend/app/routers/readings.py` — `POST /api/readings`, `GET /api/readings/latest`, `/history`, `/series`.
- `backend/app/routers/devices.py` — `GET` and `PUT /api/devices/{id}/checkpoint`.
- `backend/app/routers/thresholds.py` — `GET`/`PUT /api/thresholds` and `POST /api/thresholds/reset`.
- `backend/app/routers/passport.py` — `GET /api/passport` (5-checkpoint journey + 24h hourly averages + largest TDS change).
- `backend/app/routers/alerts.py` — `GET /api/alerts` and `PATCH /api/alerts/{id}/acknowledge`.
- `backend/app/routers/ai.py` — `GET /api/ai/status` and `POST /api/ai/train`.
- `backend/app/routers/complaints.py` — Complaints CRUD, strict status transitions, and maintenance logs.
- `backend/app/services/bucketing.py` — Averages readings into time buckets capped at 500 points.
- `backend/app/services/alerts.py` — `RULE`, `STATISTICAL` Z-score, and `AI` alert checks with 10-minute cooldown.
- `backend/app/services/ai_model.py` — Per-checkpoint Isolation Forest training/scoring on real `esp32` readings only.
- `backend/tests/` — Automated pytest tests (`test_api.py`, `test_alerts.py`, `test_bucketing.py`, `test_complaints.py`, `test_serial_bridge.py`).
- `frontend/src/api.ts` — API base URL (`VITE_API_BASE_URL` or `http://<hostname>:8000`) and fetch helpers.
- `frontend/src/components/Layout.tsx` — Header (`JalSetu 2.0`), laptop sidebar, and mobile bottom navigation.
- `frontend/src/pages/Dashboard.tsx` — Live cards, connection badge, status chips, and checkpoint selector.
- `frontend/src/pages/History.tsx` — Recharts line charts with checkpoint selector, `1h`/`24h`/`7d` ranges, and `"Include test data"` toggle.
- `frontend/src/pages/WaterPassport.tsx` — 5-checkpoint journey, timestamps, 24h hourly averages, and largest consecutive TDS change.
- `frontend/src/pages/Alerts.tsx` — Alert list (`RULE`, `STATISTICAL`, `AI`), acknowledge button, create-complaint link, and AI status/train controls.
- `frontend/src/pages/Complaints.tsx` — Complaint list/filters, `Overdue` badge, create form, detail timeline, status transitions, and maintenance log form.
- `frontend/src/pages/Settings.tsx` — Edit placeholder watch/inspect thresholds and reset to defaults.
- `frontend/src/styles.css` — Plain CSS, responsive from `360px` to desktop.
- `tools/send_test_reading.py` — Sends one reading marked `source="test"`.
- `tools/serial_bridge.py` — Reads `JS {...}` JSON lines over USB serial and posts them as `source="esp32"`.
- `firmware/jalsetu_esp32/jalsetu_esp32.ino` — Arduino ESP32 sketch using fixed pins (`TDS GPIO34`, `turbidity GPIO35`, `DS18B20 GPIO4`) printing `JS {...}` JSON lines at `115200` baud.
- `docs/api.md` & `docs/limitations.md` — API reference and known limitations.
