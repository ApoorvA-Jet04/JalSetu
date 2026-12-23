"""Generate a complete 24-hour (288 x 5 = 1,440) SIMULATED dataset for JalSetu2.

- 5-minute intervals across all 5 checkpoints (100% completeness).
- Every record has source="simulated" and device_id="sim-{checkpoint}".
- Outputs CSV, JSON, and full statistical + Isolation Forest analysis JSON.
- Optionally inserts into SQLite idempotently WITHOUT touching any esp32 rows
  and WITHOUT ever uploading to Firebase or triggering alerts.

Usage:
    cd "d:\\D DRIVE\\JalSetu\\JalSetu2\\backend"
    .\\.venv\\Scripts\\python.exe ..\\tools\\generate_24h_dataset.py --load-sqlite
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from sklearn.ensemble import IsolationForest

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
OUTPUT_DIR = ROOT_DIR / "data" / "synthetic"

SEED = 2026
RECORDS_PER_CHECKPOINT = 288  # 24h * 60min / 5min
INTERVAL_MINUTES = 5

CHECKPOINTS = (
    "water_source",
    "tanker",
    "underground_sump",
    "overhead_tank",
    "building_outlet",
)

PROFILES = {
    "water_source": {"tds": 190.0, "turb_v": 3.45, "temp": 22.0},
    "tanker": {"tds": 260.0, "turb_v": 3.05, "temp": 24.8},
    "underground_sump": {"tds": 285.0, "turb_v": 2.90, "temp": 23.2},
    "overhead_tank": {"tds": 310.0, "turb_v": 2.75, "temp": 26.8},
    "building_outlet": {"tds": 330.0, "turb_v": 2.65, "temp": 25.5},
}


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def generate_24h_records() -> list[dict]:
    rng = random.Random(SEED)
    # Anchor end time to recent UTC so 24h History & WaterPassport views show all rows immediately
    now_utc = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    end_dt = now_utc - timedelta(minutes=now_utc.minute % INTERVAL_MINUTES)
    start_dt = end_dt - timedelta(minutes=INTERVAL_MINUTES * (RECORDS_PER_CHECKPOINT - 1))

    records: list[dict] = []
    rec_id = 1

    for step in range(RECORDS_PER_CHECKPOINT):
        ts = start_dt + timedelta(minutes=step * INTERVAL_MINUTES)
        hour_frac = ts.hour + ts.minute / 60.0
        diurnal = 1.6 * math.sin(((hour_frac - 8.0) / 24.0) * 2.0 * math.pi)

        for cp_idx, cp in enumerate(CHECKPOINTS):
            base = PROFILES[cp]
            tds = base["tds"] + rng.gauss(0.0, 6.0)
            turb_v = base["turb_v"] + rng.gauss(0.0, 0.03)
            temp_c = base["temp"] + diurnal + rng.gauss(0.0, 0.25)
            scenario = "normal"

            # Coherent afternoon deterioration + evening recovery window across downstream stages
            if 120 <= step <= 160 and cp_idx >= 1:
                # Sudden spike/drop (roughly 3.3h disturbance)
                progress = (step - 120) / 40.0
                bump = math.sin(progress * math.pi)
                tds += (240.0 + cp_idx * 45.0) * bump
                turb_v -= (0.95 + cp_idx * 0.12) * bump
                temp_c += 2.2 * bump
                scenario = "sudden_deterioration"
            elif 161 <= step <= 210 and cp_idx >= 1:
                # Post-maintenance recovery back toward baseline
                residual = max(0.0, 1.0 - (step - 161) / 50.0)
                tds += 110.0 * residual
                turb_v -= 0.40 * residual
                scenario = "recovery"

            records.append(
                {
                    "id": rec_id,
                    "timestamp": ts.isoformat(),
                    "device_id": f"sim-{cp}",
                    "checkpoint": cp,
                    "tds_ppm": round(_clamp(tds, 20.0, 2500.0), 2),
                    "turbidity_v": round(_clamp(turb_v, 0.2, 4.5), 3),
                    # Intentionally null: no verified hardware calibration curve for NTU
                    "turbidity_ntu": None,
                    "temperature_c": round(_clamp(temp_c, 5.0, 50.0), 2),
                    "source": "simulated",
                    "scenario": scenario,
                }
            )
            rec_id += 1

    return records


def analyze_records(records: list[dict]) -> dict:
    by_cp: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_cp[r["checkpoint"]].append(r)

    checkpoint_stats: list[dict] = []
    for cp in CHECKPOINTS:
        rows = sorted(by_cp[cp], key=lambda x: x["timestamp"])
        tds_vals = [r["tds_ppm"] for r in rows]
        turb_vals = [r["turbidity_v"] for r in rows]
        temp_vals = [r["temperature_c"] for r in rows]

        # Detect sudden step-to-step changes
        sudden_changes = []
        for i in range(1, len(rows)):
            dt = rows[i]["tds_ppm"] - rows[i - 1]["tds_ppm"]
            dv = rows[i]["turbidity_v"] - rows[i - 1]["turbidity_v"]
            if abs(dt) >= 40.0 or abs(dv) >= 0.25:
                sudden_changes.append(
                    {
                        "timestamp": rows[i]["timestamp"],
                        "tds_delta": round(dt, 2),
                        "turbidity_v_delta": round(dv, 3),
                    }
                )

        # Hourly averages
        by_hour: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            by_hour[r["timestamp"][:13] + ":00:00+00:00"].append(r)
        hourly_averages = [
            {
                "hour_start": hr,
                "tds_ppm": round(statistics.mean(x["tds_ppm"] for x in items), 2),
                "turbidity_v": round(statistics.mean(x["turbidity_v"] for x in items), 3),
                "temperature_c": round(statistics.mean(x["temperature_c"] for x in items), 2),
                "count": len(items),
            }
            for hr, items in sorted(by_hour.items())
        ]

        # Isolation Forest anomaly detection (trained on first 100 normal baseline samples)
        train_x = np.array(
            [[r["tds_ppm"], r["turbidity_v"], r["temperature_c"]] for r in rows[:100]],
            dtype=float,
        )
        all_x = np.array(
            [[r["tds_ppm"], r["turbidity_v"], r["temperature_c"]] for r in rows],
            dtype=float,
        )
        model = IsolationForest(random_state=42, contamination=0.05)
        model.fit(train_x)
        preds = model.predict(all_x)
        flagged = sum(1 for p in preds if int(p) == -1)

        risk_score = min(100, int(round((flagged / len(rows)) * 180)))
        checkpoint_stats.append(
            {
                "checkpoint": cp,
                "record_count": len(rows),
                "expected_count": RECORDS_PER_CHECKPOINT,
                "completeness_pct": round((len(rows) / RECORDS_PER_CHECKPOINT) * 100.0, 1),
                "tds_ppm": {
                    "min": round(min(tds_vals), 2),
                    "max": round(max(tds_vals), 2),
                    "avg": round(statistics.mean(tds_vals), 2),
                    "median": round(statistics.median(tds_vals), 2),
                    "std": round(statistics.pstdev(tds_vals), 2),
                },
                "turbidity_v": {
                    "min": round(min(turb_vals), 3),
                    "max": round(max(turb_vals), 3),
                    "avg": round(statistics.mean(turb_vals), 3),
                    "median": round(statistics.median(turb_vals), 3),
                    "std": round(statistics.pstdev(turb_vals), 3),
                },
                "temperature_c": {
                    "min": round(min(temp_vals), 2),
                    "max": round(max(temp_vals), 2),
                    "avg": round(statistics.mean(temp_vals), 2),
                    "median": round(statistics.median(temp_vals), 2),
                    "std": round(statistics.pstdev(temp_vals), 2),
                },
                "sudden_change_count": len(sudden_changes),
                "isolation_forest_flagged": flagged,
                "risk_score_0_100": risk_score,
                "hourly_averages": hourly_averages,
            }
        )

    return {
        "dataset": "24-hour 5-checkpoint synthetic validation dataset",
        "source": "simulated",
        "total_records": len(records),
        "records_per_checkpoint": RECORDS_PER_CHECKPOINT,
        "interval_minutes": INTERVAL_MINUTES,
        "algorithm": "IsolationForest(random_state=42, contamination=0.05) trained chronologically on first 100 baseline samples per checkpoint.",
        "note": "All values are SIMULATED. Turbidity NTU is null (uncalibrated). Never represents real ESP32 hardware tests.",
        "checkpoints": checkpoint_stats,
    }


def write_files(records: list[dict], analysis: dict) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUTPUT_DIR / "synthetic_water_quality_24h.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(records[0].keys()))
        writer.writeheader()
        writer.writerows(records)

    (OUTPUT_DIR / "synthetic_water_quality_24h.json").write_text(
        json.dumps(records, indent=2), encoding="utf-8"
    )
    (OUTPUT_DIR / "analysis_24h_summary.json").write_text(
        json.dumps(analysis, indent=2), encoding="utf-8"
    )


def load_into_sqlite_safely(records: list[dict]) -> dict:
    """Replace ONLY prior sim-* 24h simulated rows; NEVER touch esp32 rows or Firebase."""
    sys.path.insert(0, str(BACKEND_DIR))
    from sqlalchemy import delete, func, select
    from app.database import SessionLocal, init_db
    from app.models import Reading

    init_db()
    with SessionLocal() as db:
        esp_before = int(
            db.scalar(
                select(func.count()).select_from(Reading).where(Reading.source == "esp32")
            )
            or 0
        )
        # Remove only simulated rows created by this script (device_id starts with 'sim-')
        db.execute(
            delete(Reading).where(
                Reading.source == "simulated",
                Reading.device_id.like("sim-%"),
            )
        )
        for r in records:
            ts = datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00"))
            db.add(
                Reading(
                    device_id=r["device_id"],
                    checkpoint=r["checkpoint"],
                    tds_ppm=r["tds_ppm"],
                    turbidity_v=r["turbidity_v"],
                    turbidity_ntu=r["turbidity_ntu"],
                    temperature_c=r["temperature_c"],
                    source="simulated",
                    recorded_at=ts,
                )
            )
        db.commit()

        esp_after = int(
            db.scalar(
                select(func.count()).select_from(Reading).where(Reading.source == "esp32")
            )
            or 0
        )
        sim_after = int(
            db.scalar(
                select(func.count()).select_from(Reading).where(Reading.source == "simulated")
            )
            or 0
        )
        return {
            "esp32_before": esp_before,
            "esp32_after": esp_after,
            "simulated_loaded": sim_after,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--load-sqlite", action="store_true")
    args = parser.parse_args()

    recs = generate_24h_records()
    summary = analyze_records(recs)
    write_files(recs, summary)
    print(f"Generated {len(recs)} SIMULATED 24h records ({RECORDS_PER_CHECKPOINT}/checkpoint) in {OUTPUT_DIR}")

    if args.load_sqlite:
        result = load_into_sqlite_safely(recs)
        print("SQLite safe load result:", result)
