"""Per-checkpoint Isolation Forest anomaly detection on real esp32 readings only."""

from datetime import datetime, timezone
import os
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import CHECKPOINTS, Reading

BACKEND_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BACKEND_DIR / "models"


def get_ai_min_readings() -> int:
    raw = os.getenv("AI_MIN_READINGS", "200")
    try:
        return max(1, int(raw))
    except ValueError:
        return 200


def _model_path(checkpoint: str) -> Path:
    return MODELS_DIR / f"isolation_forest_{checkpoint}.joblib"


def _meta_path(checkpoint: str) -> Path:
    return MODELS_DIR / f"isolation_forest_{checkpoint}.meta.joblib"


def count_real_readings(db: Session, checkpoint: str) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(Reading)
            .where(Reading.checkpoint == checkpoint, Reading.source == "esp32")
        )
        or 0
    )


def get_ai_status(db: Session) -> dict:
    min_readings = get_ai_min_readings()
    statuses = []
    for cp in CHECKPOINTS:
        real_count = count_real_readings(db, cp)
        model_file = _model_path(cp)
        trained = model_file.exists()
        trained_at = None
        if trained and _meta_path(cp).exists():
            meta = joblib.load(_meta_path(cp))
            trained_at = meta.get("trained_at")
        message = (
            "AI model trained and active"
            if trained
            else f"AI model not trained yet ({real_count} of {min_readings} real readings)"
        )
        statuses.append(
            {
                "checkpoint": cp,
                "real_reading_count": real_count,
                "trained": trained,
                "trained_at": trained_at,
                "message": message,
            }
        )
    return {"min_readings": min_readings, "checkpoints": statuses}


def train_ai_models(db: Session) -> dict:
    """Train one Isolation Forest per checkpoint using ONLY real esp32 readings."""
    min_readings = get_ai_min_readings()
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    results = []

    for cp in CHECKPOINTS:
        rows = list(
            db.scalars(
                select(Reading)
                .where(Reading.checkpoint == cp, Reading.source == "esp32")
                .order_by(Reading.recorded_at.asc(), Reading.id.asc())
            ).all()
        )
        real_count = len(rows)
        if real_count < min_readings:
            results.append(
                {
                    "checkpoint": cp,
                    "trained": False,
                    "real_reading_count": real_count,
                    "message": f"AI model not trained yet ({real_count} of {min_readings} real readings)",
                }
            )
            continue

        features = np.array(
            [[r.tds_ppm, r.turbidity_v, r.temperature_c] for r in rows],
            dtype=float,
        )
        model = IsolationForest(random_state=42, contamination="auto")
        model.fit(features)
        trained_at = datetime.now(timezone.utc).isoformat()
        joblib.dump(model, _model_path(cp))
        joblib.dump({"trained_at": trained_at, "count": real_count}, _meta_path(cp))

        results.append(
            {
                "checkpoint": cp,
                "trained": True,
                "real_reading_count": real_count,
                "trained_at": trained_at,
                "message": f"Trained Isolation Forest on {real_count} real esp32 readings",
            }
        )

    return {"min_readings": min_readings, "results": results}


def score_reading_if_trained(reading: Reading) -> tuple[bool, float] | None:
    """Return (is_anomaly, score) if a trained model exists for this checkpoint, else None."""
    if reading.source != "esp32":
        return None
    path = _model_path(reading.checkpoint)
    if not path.exists():
        return None
    model: IsolationForest = joblib.load(path)
    sample = np.array(
        [[reading.tds_ppm, reading.turbidity_v, reading.temperature_c]],
        dtype=float,
    )
    prediction = int(model.predict(sample)[0])
    score = float(model.decision_function(sample)[0])
    return (prediction == -1, round(score, 4))


CHECKPOINT_LABELS: dict[str, str] = {
    "water_source": "Water Source",
    "tanker": "Tanker",
    "underground_sump": "Underground Sump",
    "overhead_tank": "Overhead Tank",
    "building_outlet": "Building Outlet",
}

_POSSIBLE_CAUSES: dict[str, list[str]] = {
    "tds_ppm": [
        "Higher dissolved salts or mineral content in incoming supply (not confirmed)",
        "Tank sediment disturbance, evaporation, or sensor probe drift/scaling",
    ],
    "turbidity_v": [
        "Increased suspended particles, rust, or sediment (not confirmed)",
        "Biofilm/fouling on the turbidity sensor window or uncalibrated voltage drift",
    ],
    "temperature_c": [
        "Ambient heating of storage tank/pipes exposed to sunlight (not confirmed)",
        "Change in water inflow source temperature or probe contact issue",
    ],
    "ai_pattern": [
        "Unusual combination of TDS, turbidity, and temperature compared to historical baseline (not confirmed)",
        "Sensor noise, recent maintenance, or a real change in water composition",
    ],
}

_RECOMMENDED_ACTIONS: dict[str, str] = {
    "tds_ppm": "Repeat the reading after rinsing the TDS probe; if persistently elevated, inspect the tank/inlet and arrange a lab water test.",
    "turbidity_v": "Inspect water clarity visually and clean the turbidity sensor lens; repeat the reading and check for pipe sediment if low voltage persists.",
    "temperature_c": "Check probe immersion and tank shading; verify temperature against a reference thermometer.",
    "ai_pattern": "Verify sensor connections and repeat the measurement at this checkpoint; treat this score as an early warning, not a contamination confirmation.",
}


def _to_utc_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).isoformat()
    return dt.astimezone(timezone.utc).isoformat()


def _compute_parameter_trend(rows_desc: list[Reading], field: str) -> dict | None:
    """Compare newest reading against an older baseline within recent real readings."""
    if len(rows_desc) < 2:
        return None
    newest = float(getattr(rows_desc[0], field))
    baseline_slice = rows_desc[1:min(len(rows_desc), 11)]
    baseline_avg = sum(float(getattr(r, field)) for r in baseline_slice) / len(baseline_slice)
    delta = round(newest - baseline_avg, 3)

    threshold_stable = 10.0 if field == "tds_ppm" else 0.1 if field == "turbidity_v" else 0.5
    if delta >= threshold_stable:
        direction = "rising"
    elif delta <= -threshold_stable:
        direction = "falling"
    else:
        direction = "stable"

    return {
        "parameter": field,
        "latest": round(newest, 3),
        "baseline_avg": round(baseline_avg, 3),
        "delta": delta,
        "direction": direction,
        "sample_count": len(baseline_slice),
    }


def _risk_category(score: int | None) -> str:
    if score is None:
        return "No Data"
    if score >= 75:
        return "Critical"
    if score >= 50:
        return "High"
    if score >= 25:
        return "Moderate"
    return "Low"


def _compute_checkpoint_risk_score(
    *,
    rule_hits: list[dict],
    stat_hits: list[dict],
    ai_score_info: tuple[bool, float] | None,
    trends: list[dict],
) -> dict:
    """Compute a transparent, additive 0-100 water-quality risk score.

    Weights (capped at 100):
      - Threshold rule (RULE):         watch = +20, inspect = +40 per parameter
      - Rolling Z-score (STATISTICAL): watch = +15, inspect = +25 per parameter
      - Isolation Forest (AI / ML):    flagged anomaly = +20
      - Gradual drift (TREND):         TDS rising >= +50 ppm or turbidity falling <= -0.3 V = +10

    NOTE: This score is a transparent monitoring indicator, NOT a certified
    water safety assessment. Basic threshold checks are labeled RULE, never ML.
    """
    score = 0
    factors: list[dict] = []

    for hit in rule_hits:
        points = 40 if hit["severity"] == "inspect" else 20
        param = (
            "tds_ppm"
            if hit["message"].startswith("TDS")
            else "turbidity_v"
            if hit["message"].startswith("Turbidity")
            else "temperature_c"
        )
        score += points
        factors.append(
            {
                "method": "RULE",
                "parameter": param,
                "points": points,
                "reason": hit["message"],
            }
        )

    for hit in stat_hits:
        points = 25 if hit["severity"] == "inspect" else 15
        param = (
            "tds_ppm"
            if hit["message"].startswith("TDS")
            else "turbidity_v"
            if hit["message"].startswith("Turbidity")
            else "temperature_c"
        )
        score += points
        factors.append(
            {
                "method": "STATISTICAL",
                "parameter": param,
                "points": points,
                "reason": hit["message"],
            }
        )

    if ai_score_info is not None and ai_score_info[0]:
        points = 20
        score += points
        factors.append(
            {
                "method": "AI",
                "parameter": "multi_parameter",
                "points": points,
                "reason": f"Isolation Forest flagged an unusual pattern (score {ai_score_info[1]:.4f}).",
            }
        )

    for trend in trends:
        if trend["parameter"] == "tds_ppm" and trend["delta"] >= 50.0:
            score += 10
            factors.append(
                {
                    "method": "TREND",
                    "parameter": "tds_ppm",
                    "points": 10,
                    "reason": f"TDS rose +{trend['delta']:.1f} ppm vs recent baseline average ({trend['sample_count']} readings).",
                }
            )
        elif trend["parameter"] == "turbidity_v" and trend["delta"] <= -0.3:
            score += 10
            factors.append(
                {
                    "method": "TREND",
                    "parameter": "turbidity_v",
                    "points": 10,
                    "reason": f"Turbidity voltage fell {trend['delta']:.2f} V vs recent baseline average (uncalibrated).",
                }
            )

    final_score = min(100, score)
    category = _risk_category(final_score)
    if not factors:
        explanation = "0/100 — Latest real reading is within configured thresholds with no statistical, trend, or AI anomalies flagged."
    else:
        explanation = (
            f"{final_score}/100 ({category}) — Sum of {len(factors)} contributing factor(s) "
            "(capped at 100). Not a certified water safety assessment."
        )

    return {
        "score": final_score,
        "category": category,
        "factors": factors,
        "explanation": explanation,
    }


def _risk_rank(level: str) -> int:
    return {"no_data": 0, "low": 1, "medium": 2, "high": 3}.get(level, 0)


def generate_water_quality_insights(db: Session) -> dict:
    """Produce explainable AI + statistical + rule-based water quality insights.

    Uses ONLY real esp32 readings from SQLite. Never fabricates values and
    works gracefully even when Isolation Forest models are not trained yet.
    """
    from app.models import Alert, Threshold
    from app.services.alerts import (
        evaluate_rule_alerts,
        evaluate_statistical_alerts,
    )

    min_readings = get_ai_min_readings()
    thresholds_by_param = {t.parameter: t for t in db.scalars(select(Threshold)).all()}
    unack_alerts = list(
        db.scalars(
            select(Alert)
            .where(Alert.acknowledged.is_(False))
            .order_by(Alert.created_at.desc(), Alert.id.desc())
            .limit(20)
        ).all()
    )

    checkpoint_insights: list[dict] = []
    detected_issues: list[dict] = []
    latest_by_cp: dict[str, Reading | None] = {}
    overall_rank = 0
    checkpoints_with_data = 0
    trained_count = 0

    for cp in CHECKPOINTS:
        label = CHECKPOINT_LABELS.get(cp, cp)
        real_count = count_real_readings(db, cp)
        trained = _model_path(cp).exists()
        if trained:
            trained_count += 1

        recent_rows = list(
            db.scalars(
                select(Reading)
                .where(Reading.checkpoint == cp, Reading.source == "esp32")
                .order_by(Reading.recorded_at.desc(), Reading.id.desc())
                .limit(100)
            ).all()
        )
        latest = recent_rows[0] if recent_rows else None
        latest_by_cp[cp] = latest

        if latest is None:
            checkpoint_insights.append(
                {
                    "checkpoint": cp,
                    "label": label,
                    "risk_level": "no_data",
                    "risk_score": None,
                    "risk_category": "No Data",
                    "risk_factors": [],
                    "risk_explanation": "No real ESP32 readings recorded at this checkpoint yet.",
                    "reading_count": real_count,
                    "ai_trained": trained,
                    "latest_recorded_at": None,
                    "anomalies": [],
                    "trends": [],
                    "recommended_action": "Waiting for real ESP32 readings at this checkpoint.",
                }
            )
            continue

        checkpoints_with_data += 1
        history = recent_rows[1:]
        rule_hits = evaluate_rule_alerts(latest, thresholds_by_param)
        stat_hits = evaluate_statistical_alerts(latest, history)
        ai_score_info = score_reading_if_trained(latest)

        anomalies: list[dict] = []
        cp_rank = 1  # low (normal)

        for hit in rule_hits + stat_hits:
            sev = hit["severity"]
            cp_rank = max(cp_rank, 3 if sev == "inspect" else 2)
            msg = hit["message"]
            param_key = (
                "tds_ppm"
                if msg.startswith("TDS")
                else "turbidity_v"
                if msg.startswith("Turbidity")
                else "temperature_c"
            )
            issue = {
                "what_happened": msg,
                "parameter": param_key,
                "checkpoint": cp,
                "checkpoint_label": label,
                "severity": sev,
                "source_type": hit["type"],
                "possible_causes": _POSSIBLE_CAUSES[param_key],
                "recommended_action": _RECOMMENDED_ACTIONS[param_key],
                "recorded_at": _to_utc_iso(latest.recorded_at),
            }
            anomalies.append(issue)
            detected_issues.append(issue)

        if ai_score_info is not None and ai_score_info[0]:
            _is_anom, score = ai_score_info
            cp_rank = max(cp_rank, 2)
            issue = {
                "what_happened": (
                    f"AI Isolation Forest flagged reading #{latest.id} as unusual "
                    f"(anomaly score {score:.4f}) relative to historical normal readings."
                ),
                "parameter": "multi_parameter",
                "checkpoint": cp,
                "checkpoint_label": label,
                "severity": "watch",
                "source_type": "AI",
                "possible_causes": _POSSIBLE_CAUSES["ai_pattern"],
                "recommended_action": _RECOMMENDED_ACTIONS["ai_pattern"],
                "recorded_at": _to_utc_iso(latest.recorded_at),
            }
            anomalies.append(issue)
            detected_issues.append(issue)

        overall_rank = max(overall_rank, cp_rank)
        risk_level = {1: "low", 2: "medium", 3: "high"}[cp_rank]

        trends = [
            t
            for t in (
                _compute_parameter_trend(recent_rows, "tds_ppm"),
                _compute_parameter_trend(recent_rows, "turbidity_v"),
                _compute_parameter_trend(recent_rows, "temperature_c"),
            )
            if t is not None
        ]

        risk_info = _compute_checkpoint_risk_score(
            rule_hits=rule_hits,
            stat_hits=stat_hits,
            ai_score_info=ai_score_info,
            trends=trends,
        )

        checkpoint_insights.append(
            {
                "checkpoint": cp,
                "label": label,
                "risk_level": risk_level,
                "risk_score": risk_info["score"],
                "risk_category": risk_info["category"],
                "risk_factors": risk_info["factors"],
                "risk_explanation": risk_info["explanation"],
                "reading_count": real_count,
                "ai_trained": trained,
                "latest_recorded_at": _to_utc_iso(latest.recorded_at),
                "anomalies": anomalies,
                "trends": trends,
                "recommended_action": (
                    anomalies[0]["recommended_action"]
                    if anomalies
                    else (
                        "Readings are within configured limits. Continue collecting real ESP32 data."
                        if trained
                        else f"Within configured limits. Need {max(0, min_readings - real_count)} more real readings to train the AI model."
                    )
                ),
            }
        )

    # Cross-checkpoint deterioration check across consecutive checkpoints.
    deterioration: list[dict] = []
    for i in range(len(CHECKPOINTS) - 1):
        from_cp = CHECKPOINTS[i]
        to_cp = CHECKPOINTS[i + 1]
        from_r = latest_by_cp.get(from_cp)
        to_r = latest_by_cp.get(to_cp)
        if from_r is None or to_r is None:
            continue

        tds_delta = round(to_r.tds_ppm - from_r.tds_ppm, 2)
        if tds_delta >= 50.0:
            deterioration.append(
                {
                    "from_checkpoint": from_cp,
                    "from_label": CHECKPOINT_LABELS[from_cp],
                    "to_checkpoint": to_cp,
                    "to_label": CHECKPOINT_LABELS[to_cp],
                    "parameter": "tds_ppm",
                    "delta": tds_delta,
                    "unit": "ppm",
                    "severity": "inspect" if tds_delta >= 150.0 else "watch",
                    "explanation": (
                        f"TDS increased by +{tds_delta:.1f} ppm between "
                        f"{CHECKPOINT_LABELS[from_cp]} and {CHECKPOINT_LABELS[to_cp]} "
                        "(note: one probe moves between checkpoints, so readings are not simultaneous)."
                    ),
                    "possible_causes": _POSSIBLE_CAUSES["tds_ppm"],
                    "recommended_action": _RECOMMENDED_ACTIONS["tds_ppm"],
                }
            )

        turb_delta = round(to_r.turbidity_v - from_r.turbidity_v, 3)
        # Lower turbidity voltage generally indicates cloudier water (uncalibrated).
        if turb_delta <= -0.5:
            deterioration.append(
                {
                    "from_checkpoint": from_cp,
                    "from_label": CHECKPOINT_LABELS[from_cp],
                    "to_checkpoint": to_cp,
                    "to_label": CHECKPOINT_LABELS[to_cp],
                    "parameter": "turbidity_v",
                    "delta": turb_delta,
                    "unit": "V",
                    "severity": "inspect" if turb_delta <= -1.0 else "watch",
                    "explanation": (
                        f"Turbidity voltage dropped by {turb_delta:.2f} V between "
                        f"{CHECKPOINT_LABELS[from_cp]} and {CHECKPOINT_LABELS[to_cp]}, "
                        "which may indicate cloudier water (uncalibrated voltage)."
                    ),
                    "possible_causes": _POSSIBLE_CAUSES["turbidity_v"],
                    "recommended_action": _RECOMMENDED_ACTIONS["turbidity_v"],
                }
            )

    status_map = {0: "No Data", 1: "Normal", 2: "Watch", 3: "Inspect"}
    overall_status = status_map[overall_rank]

    if checkpoints_with_data == 0:
        summary = "No real ESP32 readings found yet. Waiting for live sensor data before generating water-quality insights."
    elif not detected_issues and not deterioration:
        summary = (
            f"All {checkpoints_with_data} monitored checkpoint(s) are currently within configured limits "
            f"({trained_count}/{len(CHECKPOINTS)} AI models trained)."
        )
    else:
        summary = (
            f"Detected {len(detected_issues)} anomaly/limit issue(s) and {len(deterioration)} "
            f"cross-checkpoint deterioration indicator(s) across {checkpoints_with_data} checkpoint(s)."
        )

    scored_checkpoints = [
        cp for cp in checkpoint_insights if cp["risk_score"] is not None
    ]
    if scored_checkpoints:
        highest_cp = max(scored_checkpoints, key=lambda c: c["risk_score"])
        overall_risk_score: int | None = int(highest_cp["risk_score"])
        overall_risk_category = str(highest_cp["risk_category"])
        overall_risk_checkpoint: str | None = str(highest_cp["checkpoint"])
        overall_risk_explanation = (
            f"Highest checkpoint risk is {overall_risk_score}/100 ({overall_risk_category}) "
            f"at {highest_cp['label']}. {highest_cp['risk_explanation']}"
        )
    else:
        overall_risk_score = None
        overall_risk_category = "No Data"
        overall_risk_checkpoint = None
        overall_risk_explanation = "No real ESP32 readings available to calculate a risk score."

    return {
        "overall_status": overall_status,
        "overall_risk_score": overall_risk_score,
        "overall_risk_category": overall_risk_category,
        "overall_risk_checkpoint": overall_risk_checkpoint,
        "overall_risk_explanation": overall_risk_explanation,
        "scoring_methodology": (
            "Additive 0-100 monitoring score (capped at 100): RULE watch +20 / inspect +40, "
            "STATISTICAL Z-score watch +15 / inspect +25, AI Isolation Forest anomaly +20, "
            "gradual TREND drift +10. Not a certified water safety assessment."
        ),
        "summary": summary,
        "checkpoints_with_data": checkpoints_with_data,
        "ai_models_trained": trained_count,
        "ai_min_readings": min_readings,
        "unacknowledged_alert_count": len(unack_alerts),
        "checkpoints": checkpoint_insights,
        "deterioration": deterioration,
        "detected_issues": detected_issues,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
