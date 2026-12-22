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
