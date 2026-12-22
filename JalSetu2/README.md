# JalSetu2

Local-network water monitoring project built with React + TypeScript + Vite (frontend), Python FastAPI (backend), SQLite (database), and plain CSS. No cloud services, no login, no third-party API keys.

See [PROJECT_RULES.md](./PROJECT_RULES.md) for the rules this project follows.

## Folder Structure

- `PROJECT_RULES.md` — Ground rules for the stack, data labeling, wording, testing, and fixed ESP32 pins.
- `README.md` — This guide explaining every file and folder in simple words.
- `backend/` — The Python FastAPI server.
  - `backend/requirements.txt` — List of Python packages the backend needs.
  - `backend/.env.example` — Sample settings file (database path and host/port) showing what environment variables can be set.
  - `backend/jalsetu.db` — SQLite database file created automatically when the backend starts.
  - `backend/app/__init__.py` — Marks `app` as a Python package.
  - `backend/app/database.py` — Connects SQLAlchemy to `backend/jalsetu.db` and creates tables on startup.
  - `backend/app/models.py` — Defines the `readings` and `devices` tables and the 5 allowed checkpoints.
  - `backend/app/schemas.py` — Checks incoming/outgoing JSON data (TDS 0–5000 ppm, turbidity 0–5 V, temp -10 to 85 °C, rejects NaN and -127).
  - `backend/app/main.py` — Starts the FastAPI app, creates tables on startup, sets up local-network CORS, and plugs in routers.
  - `backend/app/routers/__init__.py` — Marks `routers` as a Python package.
  - `backend/app/routers/health.py` — `GET /api/health` returning server status, database status, and reading count.
  - `backend/app/routers/readings.py` — `POST /api/readings`, `GET /api/readings/latest`, and `GET /api/readings/history`.
  - `backend/app/routers/devices.py` — `GET` and `PUT /api/devices/{device_id}/checkpoint`.
  - `backend/app/services/__init__.py` — Placeholder folder for future helper/business-logic modules.
  - `backend/tests/test_api.py` — Automated pytest checks using a temporary in-memory SQLite database.
- `frontend/` — Folder for the future React + TypeScript + Vite app.
- `firmware/` — Folder for future ESP32 code (pins fixed: TDS `GPIO34`, turbidity `GPIO35`, DS18B20 `GPIO4`).
- `tools/send_test_reading.py` — Sends one reading marked `source="test"` to try the backend without hardware.
- `docs/` — Folder for future documentation.

## Allowed Checkpoints
- `water_source`
- `tanker`
- `underground_sump`
- `overhead_tank`
- `building_outlet`

## Exact Windows Commands

Run the backend from PowerShell:

```powershell
cd "d:\D DRIVE\JalSetu\JalSetu2\backend"
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Send one test reading (in a second terminal):

```powershell
cd "d:\D DRIVE\JalSetu\JalSetu2"
python tools\send_test_reading.py --checkpoint water_source
```

Run the automated tests:

```powershell
cd "d:\D DRIVE\JalSetu\JalSetu2\backend"
.\.venv\Scripts\pytest.exe -v
```
