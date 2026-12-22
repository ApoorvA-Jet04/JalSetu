"""Alert evaluation for RULE, STATISTICAL (rolling Z-score), and AI (Isolation Forest)."""

from datetime import datetime, timedelta, timezone
import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Alert, Reading, Threshold
from app.services.ai_model import score_reading_if_trained

COOLDOWN_MINUTES = 10
ZSCORE_MIN_READINGS = 20
ZSCORE_WINDOW = 100
ZSCORE_WATCH_THRESHOLD = 3.0
ZSCORE_INSPECT_THRESHOLD = 4.0

PARAMETERS = (
    ("tds_ppm", "TDS", "ppm"),
    ("turbidity_v", "Turbidity", "V"),
    ("temperature_c", "Temperature", "°C"),
)

AI_ALERT_LABEL = "AI anomaly score: unusual compared with learned normal; not a contamination test"


def evaluate_rule_alerts(
    reading: Reading, thresholds_by_param: dict[str, Threshold]
) -> list[dict]:
    """Check reading values against configured watch/inspect thresholds."""
    alerts: list[dict] = []
    for field, label, unit in PARAMETERS:
        threshold = thresholds_by_param.get(field)
        if threshold is None:
            continue
        value = float(getattr(reading, field))

        outside_inspect = (
            threshold.inspect_low is not None and value < threshold.inspect_low
        ) or (threshold.inspect_high is not None and value > threshold.inspect_high)
        if outside_inspect:
            alerts.append(
                {
                    "type": "RULE",
                    "severity": "inspect",
                    "checkpoint": reading.checkpoint,
                    "message": (
                        f"{label} ({value:.2f} {unit}) is outside configured limits; "
                        "inspect and arrange a lab test"
                    ),
                    "reading_id": reading.id,
                }
            )
            continue

        outside_watch = (
            threshold.watch_low is not None and value < threshold.watch_low
        ) or (threshold.watch_high is not None and value > threshold.watch_high)
        if outside_watch:
            alerts.append(
                {
                    "type": "RULE",
                    "severity": "watch",
                    "checkpoint": reading.checkpoint,
                    "message": f"{label} ({value:.2f} {unit}) is in watch range",
                    "reading_id": reading.id,
                }
            )

    return alerts


def evaluate_statistical_alerts(
    reading: Reading, history: list[Reading]
) -> list[dict]:
    """Compute rolling Z-score against up to the last 100 real esp32 readings.

    Needs at least 20 historical readings and safely skips parameters with zero std.
    """
    real_history = [r for r in history if r.source == "esp32" and r.id != reading.id]
    if len(real_history) < ZSCORE_MIN_READINGS:
        return []

    window = real_history[:ZSCORE_WINDOW]
    alerts: list[dict] = []
    for field, label, unit in PARAMETERS:
        values = [float(getattr(r, field)) for r in window]
        mean = sum(values) / len(values)
        variance = sum((v - mean) ** 2 for v in values) / len(values)
        std = math.sqrt(variance)
        if std == 0.0:
            # Zero deviation: skip safely without dividing by zero.
            continue

        current = float(getattr(reading, field))
        z = (current - mean) / std
        abs_z = abs(z)
        if abs_z >= ZSCORE_WATCH_THRESHOLD:
            severity = "inspect" if abs_z >= ZSCORE_INSPECT_THRESHOLD else "watch"
            alerts.append(
                {
                    "type": "STATISTICAL",
                    "severity": severity,
                    "checkpoint": reading.checkpoint,
                    "message": (
                        f"{label} ({current:.2f} {unit}) has rolling Z-score {z:+.2f} "
                        f"vs last {len(window)} real readings; inspect and repeat the reading"
                    ),
                    "reading_id": reading.id,
                }
            )

    return alerts


def save_alert_with_cooldown(
    db: Session,
    *,
    alert_type: str,
    severity: str,
    checkpoint: str,
    message: str,
    reading_id: int | None,
    now: datetime | None = None,
) -> Alert | None:
    """Insert an alert unless the same (type, checkpoint, severity) fired within 10 minutes."""
    current = now or datetime.now(timezone.utc)
    cutoff = current - timedelta(minutes=COOLDOWN_MINUTES)

    existing = db.scalar(
        select(Alert)
        .where(
            Alert.type == alert_type,
            Alert.checkpoint == checkpoint,
            Alert.severity == severity,
            Alert.created_at >= cutoff,
        )
        .limit(1)
    )
    if existing is not None:
        return None

    alert = Alert(
        type=alert_type,
        severity=severity,
        checkpoint=checkpoint,
        message=message,
        reading_id=reading_id,
        created_at=current,
        acknowledged=False,
    )
    db.add(alert)
    return alert


def evaluate_and_save_alerts(db: Session, reading: Reading) -> list[Alert]:
    """Run RULE, STATISTICAL, and AI checks for a real esp32 reading with cooldown."""
    if reading.source != "esp32":
        return []

    thresholds_by_param = {t.parameter: t for t in db.scalars(select(Threshold)).all()}
    history = list(
        db.scalars(
            select(Reading)
            .where(
                Reading.checkpoint == reading.checkpoint,
                Reading.source == "esp32",
                Reading.id != reading.id,
            )
            .order_by(Reading.recorded_at.desc(), Reading.id.desc())
            .limit(ZSCORE_WINDOW)
        ).all()
    )

    candidates = evaluate_rule_alerts(reading, thresholds_by_param)
    candidates.extend(evaluate_statistical_alerts(reading, history))

    ai_result = score_reading_if_trained(reading)
    if ai_result is not None and ai_result[0]:
        _is_anomaly, score = ai_result
        candidates.append(
            {
                "type": "AI",
                "severity": "watch",
                "checkpoint": reading.checkpoint,
                "message": f"{AI_ALERT_LABEL} (score: {score:.4f})",
                "reading_id": reading.id,
            }
        )

    created: list[Alert] = []
    now = datetime.now(timezone.utc)
    for item in candidates:
        saved = save_alert_with_cooldown(
            db,
            alert_type=item["type"],
            severity=item["severity"],
            checkpoint=item["checkpoint"],
            message=item["message"],
            reading_id=item["reading_id"],
            now=now,
        )
        if saved is not None:
            created.append(saved)

    if created:
        db.commit()
    return created
