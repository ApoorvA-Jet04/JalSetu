# JalSetu2 Production Deployment Guide

## 1. Architecture Note (USB Serial vs Cloud)
A cloud server **cannot** access a USB-connected ESP32 directly. For remote production deployments:
- Run `tools/serial_bridge.py` on a continuously running local host/gateway physically connected to the ESP32 via USB (e.g., a laptop, mini-PC, or Raspberry Pi).
- Point `--url` at your deployed HTTPS backend:
  ```bash
  python tools/serial_bridge.py --port COM7 --baud 115200 --url https://api.your-domain.com/api/readings
  ```
- Keep the gateway powered on with internet access. If the backend or Firebase is temporarily unreachable, the bridge logs errors and retries the next reading.

---

## 2. Firebase Security
- **Never** commit `backend/firebase-service-account.json` to Git (now blocked by root `.gitignore`).
- **Never** place Firebase Admin credentials or private keys in `frontend/`.
- In production hosting, store the service account JSON as a **secret file** and set `FIREBASE_CREDENTIALS_PATH` to its path.
- Recommended locked-down Realtime Database rules (Admin SDK bypasses rules server-side; public clients are denied direct writes):
  ```json
  {
    "rules": {
      ".read": false,
      ".write": false
    }
  }
  ```
  If you later add authenticated frontend reads, restrict `.read` to `auth != null`.

---

## 3. Backend Hosting (FastAPI)
- **Install dependencies:** `pip install -r backend/requirements.txt`
- **Production start command (no `--reload`):**
  ```bash
  uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2
  ```
- **Required environment variables** (see `backend/.env.example`):
  - `DATABASE_URL` — point to a **persistent disk/volume** (e.g., `sqlite:////data/jalsetu.db`) so redeployments do not wipe history.
  - `ALLOWED_ORIGINS` — exact frontend HTTPS origin(s), comma-separated (e.g., `https://jalsetu.your-domain.com`).
  - `FIREBASE_CREDENTIALS_PATH` — path to the secret service-account JSON file.
  - `FIREBASE_DATABASE_URL` — your Firebase RTDB URL.
- **Health check endpoint:** `GET /api/health` (returns HTTP `200` with `status: "ok"` and SQLite `reading_count`).
- **Firebase sync health:** `GET /api/readings/firebase-status`.

---

## 4. Frontend Hosting (React + Vite)
- Set environment variable before building:
  ```bash
  VITE_API_BASE_URL=https://api.your-domain.com
  ```
- Build static bundle:
  ```bash
  cd frontend
  npm ci
  npm run build
  ```
- Deploy `frontend/dist/` to any static host (Vercel, Netlify, Cloudflare Pages, Nginx, etc.) with SPA fallback routing (`/* -> /index.html`).

---

## 5. Database Backup & Recovery
For SQLite on a persistent volume, take hot backups using SQLite's backup API (safe while FastAPI is running):
```bash
python -c "import sqlite3; src=sqlite3.connect('/data/jalsetu.db'); dst=sqlite3.connect('/backups/jalsetu_backup.db'); src.backup(dst); dst.close(); src.close()"
```
- Schedule daily backups to off-host storage.
- To restore, stop the backend, replace `jalsetu.db` with the verified backup, and restart the backend.

---

## 6. Troubleshooting
| Symptom | Likely Cause & Fix |
|---|---|
| `PermissionError: Access is denied` on `COM7` | Another app (Arduino Serial Monitor or duplicate bridge) holds the port. Close it and restart `serial_bridge.py`. |
| Dashboard shows `Disconnected` | Check `GET /api/readings/latest` and confirm `serial_bridge.py` is printing `OK HTTP 201`. |
| CORS error in browser | Set `ALLOWED_ORIGINS` on backend to the exact frontend URL (including `https://`, no trailing slash). |
| Firebase `pending_count > 0` | Backend was offline or Firebase unreachable. Check `GET /api/readings/firebase-status` and call `POST /api/readings/sync-firebase`. |
| `ESP32 SKIP: invalid DS18B20 temperature` | Firmware skipped invalid temperature read; inspect DS18B20 wiring/contact. |
