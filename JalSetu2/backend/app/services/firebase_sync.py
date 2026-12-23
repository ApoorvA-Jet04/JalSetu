import logging
import re
import time
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.firebase_config import get_firebase_data, get_firebase_reference
from app.models import Device, FirebaseSync, Reading
from app.services.alerts import evaluate_and_save_alerts

logger = logging.getLogger(__name__)

_INVALID_RTDB_KEY_CHARS = re.compile(r"[.$#\[\]/]")
_BACKEND_KEY_PREFIX = "reading_"
DEFAULT_MAX_RETRIES = 1
DEFAULT_BACKOFF_SECONDS = 0.05

_sync_state: dict[str, object] = {
    "status": "idle",
    "last_attempt_at": None,
    "last_success_at": None,
    "last_error": None,
    "consecutive_failures": 0,
    "total_pushed": 0,
    "total_failed": 0,
}


def _record_sync_success() -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    _sync_state["status"] = "ok"
    _sync_state["last_attempt_at"] = now_iso
    _sync_state["last_success_at"] = now_iso
    _sync_state["last_error"] = None
    _sync_state["consecutive_failures"] = 0
    _sync_state["total_pushed"] = int(_sync_state["total_pushed"]) + 1


def _record_sync_failure(error_summary: str) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    _sync_state["status"] = "degraded"
    _sync_state["last_attempt_at"] = now_iso
    _sync_state["last_error"] = error_summary
    _sync_state["consecutive_failures"] = int(_sync_state["consecutive_failures"]) + 1
    _sync_state["total_failed"] = int(_sync_state["total_failed"]) + 1


def get_firebase_sync_status(db: Session) -> dict:
    """Return Firebase synchronization health and pending backlog counts."""
    synced_reading_ids = select(FirebaseSync.reading_id)
    pending_count = int(
        db.scalar(
            select(func.count())
            .select_from(Reading)
            .where(
                Reading.source == "esp32",
                Reading.id.not_in(synced_reading_ids),
            )
        )
        or 0
    )
    synced_count = int(db.scalar(select(func.count()).select_from(FirebaseSync)) or 0)
    status = str(_sync_state["status"])
    if pending_count > 0 and status == "ok":
        status = "degraded"

    return {
        "status": status,
        "synced_count": synced_count,
        "pending_count": pending_count,
        "last_attempt_at": _sync_state["last_attempt_at"],
        "last_success_at": _sync_state["last_success_at"],
        "last_error": _sync_state["last_error"],
        "consecutive_failures": int(_sync_state["consecutive_failures"]),
        "total_pushed": int(_sync_state["total_pushed"]),
        "total_failed": int(_sync_state["total_failed"]),
    }


def _sanitize_key(value: str) -> str:
    """Replace characters disallowed in Firebase Realtime Database keys."""
    return _INVALID_RTDB_KEY_CHARS.sub("_", value.strip())


def _build_sync_key(device_id: str, firebase_push_id: str) -> str:
    """Build a unique FirebaseSync primary key fitting within String(150)."""
    return f"{device_id}_{firebase_push_id}"[:150]


def _build_reading_push_id(reading_id: int) -> str:
    """Deterministic Firebase key per SQLite reading ID for idempotent writes."""
    return f"{_BACKEND_KEY_PREFIX}{reading_id}"


def _format_utc_timestamp(dt: datetime) -> str:
    """Format a datetime as an ISO-8601 UTC timestamp string."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat()


def _parse_utc_timestamp(value: object) -> datetime:
    """Parse an ISO-8601 timestamp string into a UTC datetime, defaulting to now."""
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                return parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _reading_to_firebase_payload(reading: Reading) -> dict:
    """Serialize a Reading model to the Firebase Realtime Database payload."""
    payload: dict = {
        "device_id": reading.device_id,
        "checkpoint": reading.checkpoint,
        "tds_ppm": float(reading.tds_ppm),
        "turbidity_v": float(reading.turbidity_v),
        "temperature_c": float(reading.temperature_c),
        "source": reading.source,
        "recorded_at": _format_utc_timestamp(reading.recorded_at),
    }
    if reading.turbidity_ntu is not None:
        payload["turbidity_ntu"] = float(reading.turbidity_ntu)
    return payload


def push_reading_to_firebase(db: Session, reading: Reading) -> bool:
    """Push a real ESP32 reading to Firebase RTDB idempotently.

    Path: devices/{device_id}/readings/{firebase_push_id}

    - Ignores non-esp32 readings (test / simulated).
    - Uses a deterministic push ID derived from reading.id so retries never
      create duplicate Firebase records.
    - Tracks successful uploads in FirebaseSync so sync_firebase_readings()
      never re-imports them as duplicate SQLite rows.
    - Swallows and logs Firebase errors so an already-committed SQLite reading
      is never lost or rolled back.
    """
    if reading.source != "esp32":
        return False

    if reading.id is None:
        logger.warning("Cannot push unsaved reading without ID to Firebase.")
        return False

    safe_device_id = _sanitize_key(reading.device_id)
    firebase_push_id = _build_reading_push_id(reading.id)
    unique_key = _build_sync_key(safe_device_id, firebase_push_id)

    # Already uploaded and tracked; skip redundant write.
    if db.get(FirebaseSync, unique_key) is not None:
        return True

    payload = _reading_to_firebase_payload(reading)
    path = f"devices/{safe_device_id}/readings/{firebase_push_id}"

    last_exc: Exception | None = None
    for attempt in range(DEFAULT_MAX_RETRIES + 1):
        try:
            reference = get_firebase_reference(path)
            reference.set(payload)
            last_exc = None
            break
        except Exception as exc:
            last_exc = exc
            if attempt < DEFAULT_MAX_RETRIES:
                delay = DEFAULT_BACKOFF_SECONDS * (2 ** attempt)
                logger.warning(
                    "Firebase push attempt %s/%s failed for reading id=%s (%s); retrying in %.2fs.",
                    attempt + 1,
                    DEFAULT_MAX_RETRIES + 1,
                    reading.id,
                    type(exc).__name__,
                    delay,
                )
                time.sleep(delay)

    if last_exc is not None:
        err_summary = f"{type(last_exc).__name__}: {last_exc}"
        _record_sync_failure(err_summary)
        logger.error(
            "Failed to push reading id=%s (device=%s) to Firebase path '%s' after %s attempts: %s",
            reading.id,
            reading.device_id,
            path,
            DEFAULT_MAX_RETRIES + 1,
            err_summary,
        )
        return False

    try:
        db.add(FirebaseSync(firebase_key=unique_key, reading_id=reading.id))
        db.commit()
    except IntegrityError:
        db.rollback()
        logger.debug(
            "FirebaseSync entry '%s' already recorded for reading id=%s.",
            unique_key,
            reading.id,
        )
    except Exception as exc:
        db.rollback()
        _record_sync_failure(f"{type(exc).__name__}: {exc}")
        logger.error(
            "Pushed reading id=%s to Firebase but failed to record FirebaseSync '%s': %s: %s",
            reading.id,
            unique_key,
            type(exc).__name__,
            exc,
        )
        return False

    _record_sync_success()
    logger.info("Pushed reading id=%s to Firebase path '%s'.", reading.id, path)
    return True


def retry_unsynced_readings(db: Session, limit: int = 100) -> dict:
    """Retry pushing ESP32 readings from SQLite that have no FirebaseSync record."""
    synced_reading_ids = select(FirebaseSync.reading_id)
    stmt = (
        select(Reading)
        .where(
            Reading.source == "esp32",
            Reading.id.not_in(synced_reading_ids),
        )
        .order_by(Reading.id.asc())
        .limit(limit)
    )
    pending = list(db.scalars(stmt).all())

    pushed = 0
    failed = 0
    for reading in pending:
        if push_reading_to_firebase(db, reading):
            pushed += 1
        else:
            failed += 1

    return {"pushed": pushed, "push_failed": failed, "pending_checked": len(pending)}


def sync_firebase_readings(db: Session):
    """Reconcile Firebase Realtime Database with SQLite without duplicates."""
    # First retry any ESP32 readings that failed to upload during an outage.
    retry_result = retry_unsynced_readings(db)

    try:
        devices_data = get_firebase_data("devices")
    except Exception as exc:
        logger.error(
            "Failed to read from Firebase during sync: %s: %s",
            type(exc).__name__,
            exc,
        )
        return {
            "message": "Firebase synchronization failed",
            "error": f"{type(exc).__name__}: {exc}",
            "synced": 0,
            "skipped": 0,
            **retry_result,
        }

    if not isinstance(devices_data, dict):
        return {
            "synced": 0,
            "skipped": 0,
            "message": "No Firebase data found",
            **retry_result,
        }

    synced = 0
    skipped = 0

    for device_id, device_data in devices_data.items():
        if not isinstance(device_data, dict):
            continue

        readings_data = device_data.get("readings", {})

        if not isinstance(readings_data, dict):
            continue

        device = db.get(Device, device_id)

        for firebase_key, data in readings_data.items():
            safe_device_id = _sanitize_key(str(device_id))
            unique_key = _build_sync_key(safe_device_id, str(firebase_key))

            if db.get(FirebaseSync, unique_key) is not None:
                skipped += 1
                continue

            if not isinstance(data, dict):
                skipped += 1
                continue

            # Never import test or simulated readings as real ESP32 data.
            source = str(data.get("source", "esp32")).strip().lower()
            if source != "esp32":
                skipped += 1
                continue

            # If this key originated from our backend (reading_{id}) and the
            # reading already exists in SQLite (e.g. crash before FirebaseSync commit),
            # backfill the tracking record instead of duplicating the reading.
            if str(firebase_key).startswith(_BACKEND_KEY_PREFIX):
                raw_id = str(firebase_key)[len(_BACKEND_KEY_PREFIX):]
                if raw_id.isdigit():
                    existing = db.get(Reading, int(raw_id))
                    if existing is not None:
                        try:
                            db.add(FirebaseSync(firebase_key=unique_key, reading_id=existing.id))
                            db.commit()
                        except IntegrityError:
                            db.rollback()
                        skipped += 1
                        continue

            checkpoint = data.get(
                "checkpoint",
                device.active_checkpoint if device else None,
            )

            try:
                if not checkpoint:
                    raise ValueError("Missing checkpoint")

                recorded_at = _parse_utc_timestamp(data.get("recorded_at"))

                reading = Reading(
                    device_id=device_id,
                    checkpoint=checkpoint,
                    tds_ppm=float(data["tds_ppm"]),
                    turbidity_v=float(data["turbidity_v"]),
                    turbidity_ntu=(
                        float(data["turbidity_ntu"])
                        if data.get("turbidity_ntu") is not None
                        else None
                    ),
                    temperature_c=float(data["temperature_c"]),
                    source="esp32",
                    recorded_at=recorded_at,
                )

                db.add(reading)
                db.flush()

                db.add(
                    FirebaseSync(
                        firebase_key=unique_key,
                        reading_id=reading.id,
                    )
                )

                now_utc = datetime.now(timezone.utc)
                if device is None:
                    device = Device(
                        device_id=device_id,
                        active_checkpoint=checkpoint,
                        last_seen_at=now_utc,
                    )
                    db.add(device)
                else:
                    device.last_seen_at = now_utc

                db.commit()
                db.refresh(reading)

                evaluate_and_save_alerts(db, reading)
                synced += 1

            except (KeyError, TypeError, ValueError, IntegrityError):
                db.rollback()
                skipped += 1

    return {
        "message": "Firebase synchronization completed",
        "synced": synced,
        "skipped": skipped,
        **retry_result,
    }
