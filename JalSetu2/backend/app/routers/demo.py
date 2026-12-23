"""Isolated DEMO MODE API backed strictly by data/synthetic/ (source="simulated").

NEVER reads/writes live ESP32 SQLite rows, NEVER writes to Firebase, and
NEVER triggers real alerts or notifications.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import numpy as np
from fastapi import APIRouter, HTTPException, Query
from sklearn.ensemble import IsolationForest

router = APIRouter(prefix="/api/demo", tags=["demo"])

ROOT_DIR = Path(__file__).resolve().parents[3]
SYNTHETIC_DIR = ROOT_DIR / "data" / "synthetic"
RECORDS_PATH = SYNTHETIC_DIR / "synthetic_water_quality_30days.json"
METADATA_PATH = SYNTHETIC_DIR / "scenario_metadata.json"

CHECKPOINTS = (
    "water_source",
    "tanker",
    "underground_sump",
    "overhead_tank",
    "building_outlet",
)

CHECKPOINT_LABELS = {
    "water_source": "Water Source",
    "tanker": "Tanker",
    "underground_sump": "Underground Sump",
    "overhead_tank": "Overhead Tank",
    "building_outlet": "Building Outlet",
}

ScenarioFilter = Literal[
    "all",
    "normal",
    "gradual_deterioration",
    "sudden_deterioration",
    "recovery",
    "sensor_failure",
    "checkpoint_comparison",
]

_cache: dict[str, object] = {}


def _load_records() -> list[dict]:
    if "records" not in _cache:
        if not RECORDS_PATH.exists():
            raise HTTPException(
                status_code=404,
                detail="Synthetic dataset not found. Run tools/generate_synthetic_data.py first.",
            )
        with RECORDS_PATH.open(encoding="utf-8") as fh:
            _cache["records"] = json.load(fh)
    return _cache["records"]  # type: ignore[return-value]


def _load_metadata() -> dict:
    if "metadata" not in _cache:
        if not METADATA_PATH.exists():
            raise HTTPException(
                status_code=404,
                detail="Synthetic metadata not found. Run tools/generate_synthetic_data.py first.",
            )
        with METADATA_PATH.open(encoding="utf-8") as fh:
            _cache["metadata"] = json.load(fh)
    return _cache["metadata"]  # type: ignore[return-value]


def _parse_iso(ts: str) -> datetime:
    parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _filter_records(
    records: list[dict],
    *,
    checkpoint: str | None = None,
    scenario: str = "all",
    from_ts: str | None = None,
    to_ts: str | None = None,
) -> list[dict]:
    out = records
    if checkpoint and checkpoint != "all":
        out = [r for r in out if r["checkpoint"] == checkpoint]
    if scenario and scenario != "all":
        out = [r for r in out if r["scenario"] == scenario]
    if from_ts:
        start = _parse_iso(from_ts)
        out = [r for r in out if _parse_iso(r["timestamp"]) >= start]
    if to_ts:
        end = _parse_iso(to_ts)
        out = [r for r in out if _parse_iso(r["timestamp"]) <= end]
    return out


@router.get("/summary")
def demo_summary() -> dict:
    """Return synthetic dataset metadata, scenarios, and provenance."""
    meta = _load_metadata()
    return {
        "mode": "DEMO",
        "source": "simulated",
        **meta,
    }


@router.get("/readings")
def demo_readings(
    checkpoint: str = Query(default="all"),
    scenario: ScenarioFilter = Query(default="all"),
    from_ts: str | None = Query(default=None, alias="from"),
    to_ts: str | None = Query(default=None, alias="to"),
    limit: int = Query(default=300, ge=1, le=2000),
) -> dict:
    """Return filtered simulated readings (always labelled source='simulated')."""
    records = _filter_records(
        _load_records(),
        checkpoint=checkpoint,
        scenario=scenario,
        from_ts=from_ts,
        to_ts=to_ts,
    )
    sliced = records[-limit:]
    return {
        "mode": "DEMO",
        "source": "simulated",
        "total_matched": len(records),
        "returned": len(sliced),
        "readings": sliced,
    }


@router.get("/comparison")
def demo_comparison(
    scenario: ScenarioFilter = Query(default="all"),
    from_ts: str | None = Query(default=None, alias="from"),
    to_ts: str | None = Query(default=None, alias="to"),
) -> dict:
    """Compare all five checkpoints using simulated readings."""
    records = _filter_records(
        _load_records(),
        scenario=scenario,
        from_ts=from_ts,
        to_ts=to_ts,
    )
    by_cp: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_cp[r["checkpoint"]].append(r)

    checkpoints_out = []
    for cp in CHECKPOINTS:
        rows = by_cp[cp]
        if not rows:
            checkpoints_out.append(
                {
                    "checkpoint": cp,
                    "label": CHECKPOINT_LABELS[cp],
                    "count": 0,
                    "tds_avg": None,
                    "tds_min": None,
                    "tds_max": None,
                    "turbidity_v_avg": None,
                    "turbidity_v_min": None,
                    "turbidity_v_max": None,
                    "temp_avg": None,
                    "temp_min": None,
                    "temp_max": None,
                    "latest": None,
                    "daily_averages": [],
                    "status": "No data",
                    "recommended_action": "No simulated readings match the current filter.",
                }
            )
            continue

        n = len(rows)
        tds_avg = round(sum(r["tds_ppm"] for r in rows) / n, 2)
        turb_avg = round(sum(r["turbidity_v"] for r in rows) / n, 3)
        temp_avg = round(sum(r["temperature_c"] for r in rows) / n, 2)
        latest = rows[-1]

        by_day: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            by_day[r["timestamp"][:10]].append(r)

        daily_averages = [
            {
                "date": day,
                "tds_ppm": round(sum(x["tds_ppm"] for x in items) / len(items), 2),
                "turbidity_v": round(sum(x["turbidity_v"] for x in items) / len(items), 3),
                "temperature_c": round(sum(x["temperature_c"] for x in items) / len(items), 2),
                "count": len(items),
            }
            for day, items in sorted(by_day.items())
        ]

        if tds_avg >= 1000 or turb_avg <= 1.5:
            status = "Inspect"
            action = "Simulated values exceeded inspect limit; inspect tank and repeat sampling."
        elif tds_avg >= 500 or turb_avg <= 2.5:
            status = "Watch"
            action = "Simulated values entered watch range; monitor trend closely."
        else:
            status = "Normal"
            action = "Within configured limits across the selected simulated window."

        checkpoints_out.append(
            {
                "checkpoint": cp,
                "label": CHECKPOINT_LABELS[cp],
                "count": n,
                "tds_avg": tds_avg,
                "tds_min": round(min(r["tds_ppm"] for r in rows), 2),
                "tds_max": round(max(r["tds_ppm"] for r in rows), 2),
                "turbidity_v_avg": turb_avg,
                "turbidity_v_min": round(min(r["turbidity_v"] for r in rows), 3),
                "turbidity_v_max": round(max(r["turbidity_v"] for r in rows), 3),
                "temp_avg": temp_avg,
                "temp_min": round(min(r["temperature_c"] for r in rows), 2),
                "temp_max": round(max(r["temperature_c"] for r in rows), 2),
                "latest": latest,
                "daily_averages": daily_averages,
                "status": status,
                "recommended_action": action,
            }
        )

    transitions = []
    for i in range(len(checkpoints_out) - 1):
        a = checkpoints_out[i]
        b = checkpoints_out[i + 1]
        if a["tds_avg"] is None or b["tds_avg"] is None:
            transitions.append(
                {
                    "from_checkpoint": a["checkpoint"],
                    "from_label": a["label"],
                    "to_checkpoint": b["checkpoint"],
                    "to_label": b["label"],
                    "tds_delta": None,
                    "turbidity_v_delta": None,
                    "temp_delta": None,
                    "assessment": "missing_data",
                }
            )
            continue

        tds_d = round(b["tds_avg"] - a["tds_avg"], 2)
        turb_d = round(b["turbidity_v_avg"] - a["turbidity_v_avg"], 3)
        temp_d = round(b["temp_avg"] - a["temp_avg"], 2)
        assessment = (
            "deterioration"
            if (tds_d >= 50.0 or turb_d <= -0.3)
            else "improvement"
            if (tds_d <= -50.0 or turb_d >= 0.3)
            else "stable"
        )
        transitions.append(
            {
                "from_checkpoint": a["checkpoint"],
                "from_label": a["label"],
                "to_checkpoint": b["checkpoint"],
                "to_label": b["label"],
                "tds_delta": tds_d,
                "turbidity_v_delta": turb_d,
                "temp_delta": temp_d,
                "assessment": assessment,
            }
        )

    return {
        "mode": "DEMO",
        "source": "simulated",
        "scenario": scenario,
        "checkpoints": checkpoints_out,
        "transitions": transitions,
    }


@router.get("/analysis")
def demo_analysis(checkpoint: str = Query(default="all")) -> dict:
    """Chronological Isolation Forest train/test evaluation on SIMULATED data.

    - Trains strictly on the 'normal' baseline window (Days 0-9).
    - Evaluates strictly out-of-time on Days 10-29 to avoid data leakage.
    - Reports real precision, recall, F1, confusion matrix, and risk scores.
    """
    records = _filter_records(_load_records(), checkpoint=checkpoint)
    by_cp: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_cp[r["checkpoint"]].append(r)

    target_checkpoints = [checkpoint] if checkpoint in CHECKPOINTS else list(CHECKPOINTS)
    per_checkpoint = []
    anomaly_timeline: list[dict] = []

    total_tp = total_fp = total_tn = total_fn = 0

    for cp in target_checkpoints:
        rows = sorted(by_cp[cp], key=lambda r: r["timestamp"])
        train_rows = [r for r in rows if r["scenario"] == "normal"]
        test_rows = [r for r in rows if r["scenario"] != "normal"]

        if len(train_rows) < 20 or not test_rows:
            continue

        x_train = np.array(
            [[r["tds_ppm"], r["turbidity_v"], r["temperature_c"]] for r in train_rows],
            dtype=float,
        )
        x_test = np.array(
            [[r["tds_ppm"], r["turbidity_v"], r["temperature_c"]] for r in test_rows],
            dtype=float,
        )

        model = IsolationForest(random_state=42, contamination=0.05)
        model.fit(x_train)
        preds = model.predict(x_test)
        scores = model.decision_function(x_test)

        tp = fp = tn = fn = 0
        flagged_count = 0
        for row, pred, score in zip(test_rows, preds, scores):
            predicted_anom = int(pred) == -1
            actual_anom = bool(row["is_anomaly_label"])
            if predicted_anom and actual_anom:
                tp += 1
            elif predicted_anom and not actual_anom:
                fp += 1
            elif not predicted_anom and actual_anom:
                fn += 1
            else:
                tn += 1

            if predicted_anom:
                flagged_count += 1
                anomaly_timeline.append(
                    {
                        "id": row["id"],
                        "timestamp": row["timestamp"],
                        "checkpoint": cp,
                        "scenario": row["scenario"],
                        "tds_ppm": row["tds_ppm"],
                        "turbidity_v": row["turbidity_v"],
                        "temperature_c": row["temperature_c"],
                        "anomaly_score": round(float(score), 4),
                        "labeled_anomaly": actual_anom,
                        "source": "simulated",
                    }
                )

        total_tp += tp
        total_fp += fp
        total_tn += tn
        total_fn += fn

        precision = round(tp / (tp + fp), 3) if (tp + fp) > 0 else 0.0
        recall = round(tp / (tp + fn), 3) if (tp + fn) > 0 else 0.0
        f1 = (
            round(2 * precision * recall / (precision + recall), 3)
            if (precision + recall) > 0
            else 0.0
        )

        risk_score = min(100, int(round((flagged_count / max(1, len(test_rows))) * 150)))
        per_checkpoint.append(
            {
                "checkpoint": cp,
                "label": CHECKPOINT_LABELS[cp],
                "train_count": len(train_rows),
                "test_count": len(test_rows),
                "flagged_anomalies": flagged_count,
                "tp": tp,
                "fp": fp,
                "tn": tn,
                "fn": fn,
                "precision": precision,
                "recall": recall,
                "f1": f1,
                "demo_risk_score": risk_score,
            }
        )

    overall_precision = (
        round(total_tp / (total_tp + total_fp), 3) if (total_tp + total_fp) > 0 else 0.0
    )
    overall_recall = (
        round(total_tp / (total_tp + total_fn), 3) if (total_tp + total_fn) > 0 else 0.0
    )
    overall_f1 = (
        round(
            2 * overall_precision * overall_recall / (overall_precision + overall_recall),
            3,
        )
        if (overall_precision + overall_recall) > 0
        else 0.0
    )

    anomaly_timeline.sort(key=lambda r: r["timestamp"], reverse=True)

    return {
        "mode": "DEMO",
        "source": "simulated",
        "model": "IsolationForest (random_state=42, contamination=0.05)",
        "split_strategy": "Chronological: trained on Days 0-9 (normal), tested on Days 10-29 (out-of-time).",
        "overall_metrics": {
            "tp": total_tp,
            "fp": total_fp,
            "tn": total_tn,
            "fn": total_fn,
            "precision": overall_precision,
            "recall": overall_recall,
            "f1": overall_f1,
        },
        "limitations": (
            "Metrics reflect performance on SIMULATED scenarios only — NOT real ESP32 hardware accuracy. "
            "Turbidity NTU is uncalibrated (null)."
        ),
        "checkpoints": per_checkpoint,
        "anomaly_timeline": anomaly_timeline[:60],
    }


@router.post("/reset")
def demo_reset() -> dict:
    """Clear in-memory demo cache so the default synthetic dataset is freshly loaded."""
    _cache.clear()
    meta = _load_metadata()
    return {
        "mode": "DEMO",
        "source": "simulated",
        "message": "Demo dataset reset to default 30-day synthetic records.",
        "total_records": meta["total_records"],
    }
