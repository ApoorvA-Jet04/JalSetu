# JalSetu2 Synthetic Demonstration Datasets (`data/synthetic/`)

All files in this folder are **SIMULATED** (`source = "simulated"`) and completely isolated from live ESP32 SQLite readings and Firebase.

## Files
- `synthetic_water_quality_30days.csv` — Full 30-day dataset (CSV).
- `synthetic_water_quality_30days.json` — Full 30-day dataset (JSON, consumed by `/api/demo/*`).
- `checkpoint_summary.csv` — Per-checkpoint summary statistics.
- `scenario_metadata.json` — Scenario schedule, record counts, and provenance.
- `synthetic_dataset_documentation.md` — Detailed assumptions and scenario documentation.

## Regenerate
```powershell
cd "d:\D DRIVE\JalSetu\JalSetu2\backend"
.\.venv\Scripts\python.exe ..\tools\generate_synthetic_data.py
```

## Demo Mode API
The FastAPI backend serves these files read-only via `/api/demo/*` without touching `jalsetu.db` or Firebase.
