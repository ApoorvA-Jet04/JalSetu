"""Deterministic 30-day synthetic water-quality dataset generator for JalSetu2.

Generates SIMULATED data ONLY (source="simulated") for demonstration,
UI visualization, and chronological ML pipeline evaluation.

NEVER writes to SQLite, Firebase, or live ESP32 paths.

Usage:
    cd "d:\\D DRIVE\\JalSetu\\JalSetu2\\backend"
    .\\.venv\\Scripts\\python.exe ..\\tools\\generate_synthetic_data.py
"""

from __future__ import annotations

import csv
import json
import math
import random
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT_DIR / "data" / "synthetic"

SEED = 42
DAYS = 30
INTERVAL_HOURS = 2  # 12 readings/day/checkpoint -> up to 360 records/checkpoint (~1,750 total with sensor_failure gaps)

CHECKPOINTS = (
    "water_source",
    "tanker",
    "underground_sump",
    "overhead_tank",
    "building_outlet",
)

# Distinct realistic baseline profiles per checkpoint (scenario F: checkpoint comparison)
CHECKPOINT_PROFILES: dict[str, dict[str, float]] = {
    "water_source": {"tds": 195.0, "turb_v": 3.45, "temp": 22.0},
    "tanker": {"tds": 265.0, "turb_v": 3.10, "temp": 25.5},
    "underground_sump": {"tds": 290.0, "turb_v": 2.95, "temp": 23.0},
    "overhead_tank": {"tds": 315.0, "turb_v": 2.80, "temp": 27.5},
    "building_outlet": {"tds": 335.0, "turb_v": 2.70, "temp": 26.0},
}

# Chronological scenario schedule across the 30-day window (0-indexed day).
# Days 0-9:   normal                (clean chronological ML training baseline)
# Days 10-16: gradual_deterioration (slow drift across successive checkpoints)
# Days 17-19: sudden_deterioration  (abrupt spike/drop on tanker/sump/overhead_tank)
# Days 20-23: recovery              (improvement after simulated tank cleaning/flushing)
# Days 24-25: sensor_failure        (intentional missing readings / stale gaps)
# Days 26-29: checkpoint_comparison (distinct stable profiles across all 5 checkpoints)
SCENARIO_SCHEDULE = [
    {
        "scenario": "normal",
        "start_day": 0,
        "end_day": 9,
        "description": "Stable baseline water-quality readings with mild diurnal temperature variation and natural sensor noise.",
    },
    {
        "scenario": "gradual_deterioration",
        "start_day": 10,
        "end_day": 16,
        "description": "Progressive TDS increase and turbidity voltage drop across downstream storage stages (tanker -> building_outlet).",
    },
    {
        "scenario": "sudden_deterioration",
        "start_day": 17,
        "end_day": 19,
        "description": "Abrupt contamination-like disturbance (sharp TDS rise and turbidity voltage drop) starting at tanker and propagating downstream.",
    },
    {
        "scenario": "recovery",
        "start_day": 20,
        "end_day": 23,
        "description": "Gradual return toward baseline following a simulated maintenance/cleaning and flushing event.",
    },
    {
        "scenario": "sensor_failure",
        "start_day": 24,
        "end_day": 25,
        "description": "Simulated device disconnection and missing readings (dropped records) on tanker and overhead_tank.",
    },
    {
        "scenario": "checkpoint_comparison",
        "start_day": 26,
        "end_day": 29,
        "description": "Steady operation highlighting distinct baseline quality profiles across all five checkpoints.",
    },
]


def _scenario_for_day(day_index: int) -> str:
    for entry in SCENARIO_SCHEDULE:
        if entry["start_day"] <= day_index <= entry["end_day"]:
            return str(entry["scenario"])
    return "normal"


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def generate_records() -> tuple[list[dict], datetime, datetime]:
    rng = random.Random(SEED)
    # Fixed deterministic 30-day window ending 2026-12-22 22:00 UTC
    end_dt = datetime(2026, 12, 22, 22, 0, 0, tzinfo=timezone.utc)
    start_dt = end_dt - timedelta(days=DAYS) + timedelta(hours=INTERVAL_HOURS)

    records: list[dict] = []
    reading_id = 1

    total_steps = (DAYS * 24) // INTERVAL_HOURS
    for step in range(total_steps):
        ts = start_dt + timedelta(hours=step * INTERVAL_HOURS)
        day_idx = step // (24 // INTERVAL_HOURS)
        hour = ts.hour
        scenario = _scenario_for_day(day_idx)

        # Mild diurnal temperature wave (-1.5 C at night to +2.0 C mid-afternoon)
        diurnal_temp = 1.75 * math.sin(((hour - 8) / 24.0) * 2.0 * math.pi)

        for cp_index, cp in enumerate(CHECKPOINTS):
            base = CHECKPOINT_PROFILES[cp]

            # Scenario E: intentionally drop readings to simulate sensor/bridge outages
            if scenario == "sensor_failure":
                if cp == "tanker" and (step % 3 != 0):
                    continue
                if cp == "overhead_tank" and day_idx == 24 and (6 <= hour <= 22):
                    continue

            tds = base["tds"] + rng.gauss(0.0, 9.0)
            turb_v = base["turb_v"] + rng.gauss(0.0, 0.05)
            temp_c = base["temp"] + diurnal_temp + rng.gauss(0.0, 0.35)
            is_anomaly = False

            if scenario == "gradual_deterioration":
                # 0.0 -> 1.0 progression over Days 10-16
                progress = (day_idx - 10 + (hour / 24.0)) / 7.0
                downstream_weight = max(0.0, cp_index - 0.5) / 3.5
                tds += 280.0 * progress * downstream_weight
                turb_v -= 0.95 * progress * downstream_weight
                if cp_index >= 2 and progress > 0.45:
                    is_anomaly = True

            elif scenario == "sudden_deterioration":
                # Abrupt disturbance from tanker onwards
                if cp_index >= 1:
                    pulse = 1.0 if day_idx in (17, 18) else 0.75
                    tds += (480.0 + cp_index * 65.0) * pulse + rng.gauss(0.0, 20.0)
                    turb_v -= (1.55 + cp_index * 0.12) * pulse + rng.gauss(0.0, 0.06)
                    temp_c += 3.2 * pulse
                    is_anomaly = True

            elif scenario == "recovery":
                # Exponential-like decay back to baseline after maintenance on Day 20
                recovery_progress = (day_idx - 20 + (hour / 24.0)) / 4.0
                residual = max(0.0, 1.0 - recovery_progress)
                if cp_index >= 1:
                    tds += 260.0 * residual
                    turb_v -= 0.85 * residual
                    temp_c += 1.4 * residual
                    if residual > 0.55:
                        is_anomaly = True

            elif scenario == "checkpoint_comparison":
                # Slightly emphasize separation between checkpoints for visual comparison
                tds += (cp_index - 2) * 30.0
                turb_v -= (cp_index - 2) * 0.08

            tds = round(_clamp(tds, 20.0, 2500.0), 2)
            turb_v = round(_clamp(turb_v, 0.2, 4.5), 3)
            temp_c = round(_clamp(temp_c, 5.0, 50.0), 2)

            records.append(
                {
                    "id": reading_id,
                    "timestamp": ts.isoformat(),
                    "device_id": f"sim-{cp}",
                    "checkpoint": cp,
                    "tds_ppm": tds,
                    "turbidity_v": turb_v,
                    # Turbidity NTU is intentionally null because no unit-specific calibration curve is verified.
                    "turbidity_ntu": None,
                    "temperature_c": temp_c,
                    "source": "simulated",
                    "scenario": scenario,
                    "is_anomaly_label": is_anomaly,
                }
            )
            reading_id += 1

    return records, start_dt, end_dt


def write_outputs(records: list[dict], start_dt: datetime, end_dt: datetime) -> dict:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. synthetic_water_quality_30days.csv
    csv_path = OUTPUT_DIR / "synthetic_water_quality_30days.csv"
    fieldnames = [
        "id",
        "timestamp",
        "device_id",
        "checkpoint",
        "tds_ppm",
        "turbidity_v",
        "turbidity_ntu",
        "temperature_c",
        "source",
        "scenario",
        "is_anomaly_label",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in records:
            writer.writerow(row)

    # 2. synthetic_water_quality_30days.json
    json_path = OUTPUT_DIR / "synthetic_water_quality_30days.json"
    with json_path.open("w", encoding="utf-8") as fh:
        json.dump(records, fh, indent=2)

    # 3. checkpoint_summary.csv
    by_cp: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_cp[r["checkpoint"]].append(r)

    summary_rows = []
    for cp in CHECKPOINTS:
        rows = by_cp[cp]
        n = len(rows)
        anom_count = sum(1 for r in rows if r["is_anomaly_label"])
        summary_rows.append(
            {
                "checkpoint": cp,
                "record_count": n,
                "anomaly_count": anom_count,
                "tds_min": round(min(r["tds_ppm"] for r in rows), 2),
                "tds_avg": round(sum(r["tds_ppm"] for r in rows) / n, 2),
                "tds_max": round(max(r["tds_ppm"] for r in rows), 2),
                "turbidity_v_min": round(min(r["turbidity_v"] for r in rows), 3),
                "turbidity_v_avg": round(sum(r["turbidity_v"] for r in rows) / n, 3),
                "turbidity_v_max": round(max(r["turbidity_v"] for r in rows), 3),
                "temp_min": round(min(r["temperature_c"] for r in rows), 2),
                "temp_avg": round(sum(r["temperature_c"] for r in rows) / n, 2),
                "temp_max": round(max(r["temperature_c"] for r in rows), 2),
                "source": "simulated",
            }
        )

    summary_csv_path = OUTPUT_DIR / "checkpoint_summary.csv"
    with summary_csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(summary_rows[0].keys()))
        writer.writeheader()
        for row in summary_rows:
            writer.writerow(row)

    # 4. scenario_metadata.json
    scenario_counts: dict[str, int] = defaultdict(int)
    for r in records:
        scenario_counts[r["scenario"]] += 1

    metadata = {
        "dataset_name": "JalSetu2 30-Day Synthetic Water Quality Dataset",
        "source": "simulated",
        "disclaimer": (
            "ALL RECORDS ARE SYNTHETIC/SIMULATED FOR DEMONSTRATION AND PIPELINE TESTING ONLY. "
            "Never represent these records as actual ESP32 measurements or verified hardware tests."
        ),
        "seed": SEED,
        "days": DAYS,
        "interval_hours": INTERVAL_HOURS,
        "start_timestamp": start_dt.isoformat(),
        "end_timestamp": end_dt.isoformat(),
        "total_records": len(records),
        "checkpoints": list(CHECKPOINTS),
        "records_per_checkpoint": {cp: len(by_cp[cp]) for cp in CHECKPOINTS},
        "scenarios": [
            {
                **entry,
                "record_count": scenario_counts[entry["scenario"]],
            }
            for entry in SCENARIO_SCHEDULE
        ],
        "turbidity_ntu_note": (
            "turbidity_ntu is set to null for all records because no unit-specific turbidity "
            "calibration curve has been verified for this project (see docs/limitations.md)."
        ),
        "baseline_profiles": CHECKPOINT_PROFILES,
    }
    meta_path = OUTPUT_DIR / "scenario_metadata.json"
    with meta_path.open("w", encoding="utf-8") as fh:
        json.dump(metadata, fh, indent=2)

    # 5. synthetic_dataset_documentation.md
    doc_lines = [
        "# JalSetu2 Synthetic Water Quality Dataset Documentation",
        "",
        "> **IMPORTANT:** Every record in this directory has `source = \"simulated\"`.",
        "> These files are **demonstration data only** and must never be represented as",
        "> actual ESP32 hardware measurements or uploaded to the production Firebase device path.",
        "",
        "## Overview",
        f"- **Date range (UTC):** `{start_dt.isoformat()}` to `{end_dt.isoformat()}` ({DAYS} days)",
        f"- **Sampling interval:** Every {INTERVAL_HOURS} hours",
        f"- **Total records:** {len(records)}",
        f"- **Deterministic seed:** `{SEED}`",
        "- **Checkpoints:** `water_source`, `tanker`, `underground_sump`, `overhead_tank`, `building_outlet`",
        "",
        "## Records per Checkpoint",
        "| Checkpoint | Records | Labeled Anomalies | TDS Avg (ppm) | Turbidity Avg (V) | Temp Avg (°C) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in summary_rows:
        doc_lines.append(
            f"| `{row['checkpoint']}` | {row['record_count']} | {row['anomaly_count']} | "
            f"{row['tds_avg']} | {row['turbidity_v_avg']} | {row['temp_avg']} |"
        )
    doc_lines.extend(
        [
            "",
            "## Scenarios Included",
            "| Scenario | Days (0-indexed) | Records | Description |",
            "|---|---|---:|---|",
        ]
    )
    for entry in metadata["scenarios"]:
        doc_lines.append(
            f"| `{entry['scenario']}` | {entry['start_day']}–{entry['end_day']} | "
            f"{entry['record_count']} | {entry['description']} |"
        )
    doc_lines.extend(
        [
            "",
            "## Key Assumptions & Limitations",
            "- **No fabricated NTU calibration:** `turbidity_ntu` is intentionally `null` because no calibrated voltage-to-NTU curve exists for the hardware module.",
            "- **Lower turbidity voltage = cloudier water:** Following typical analog turbidity module behavior.",
            "- **Chronological train/test split:** Days 0–9 (`normal`) serve as the clean baseline training split for Isolation Forest; Days 10–29 are used for out-of-time evaluation to prevent data leakage.",
            "- **Synthetic evaluation ≠ real-world accuracy:** Metrics computed on these simulated scenarios verify pipeline behavior only, not field sensor performance.",
        ]
    )
    doc_path = OUTPUT_DIR / "synthetic_dataset_documentation.md"
    doc_path.write_text("\n".join(doc_lines) + "\n", encoding="utf-8")

    # 6. README.md
    readme_lines = [
        "# JalSetu2 Synthetic Demonstration Datasets (`data/synthetic/`)",
        "",
        "All files in this folder are **SIMULATED** (`source = \"simulated\"`) and completely isolated from live ESP32 SQLite readings and Firebase.",
        "",
        "## Files",
        "- `synthetic_water_quality_30days.csv` — Full 30-day dataset (CSV).",
        "- `synthetic_water_quality_30days.json` — Full 30-day dataset (JSON, consumed by `/api/demo/*`).",
        "- `checkpoint_summary.csv` — Per-checkpoint summary statistics.",
        "- `scenario_metadata.json` — Scenario schedule, record counts, and provenance.",
        "- `synthetic_dataset_documentation.md` — Detailed assumptions and scenario documentation.",
        "",
        "## Regenerate",
        "```powershell",
        "cd \"d:\\D DRIVE\\JalSetu\\JalSetu2\\backend\"",
        ".\\.venv\\Scripts\\python.exe ..\\tools\\generate_synthetic_data.py",
        "```",
        "",
        "## Demo Mode API",
        "The FastAPI backend serves these files read-only via `/api/demo/*` without touching `jalsetu.db` or Firebase.",
    ]
    (OUTPUT_DIR / "README.md").write_text("\n".join(readme_lines) + "\n", encoding="utf-8")

    return metadata


if __name__ == "__main__":
    generated, start, end = generate_records()
    meta = write_outputs(generated, start, end)
    print(f"Generated {meta['total_records']} SIMULATED records in {OUTPUT_DIR}")
    print("Records per checkpoint:", meta["records_per_checkpoint"])
