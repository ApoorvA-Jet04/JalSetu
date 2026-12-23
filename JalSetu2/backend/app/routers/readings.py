from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CHECKPOINTS, Device, Reading
from app.schemas import (
    CheckpointLiteral,
    LatestResponse,
    ReadingCreate,
    ReadingOut,
    SeriesResponse,
    SourceLiteral,
)
from app.services.alerts import evaluate_and_save_alerts
from app.services.bucketing import RANGE_DURATIONS, bucket_readings
from app.services.firebase_sync import (
    get_firebase_sync_status,
    push_reading_to_firebase,
    sync_firebase_readings,
)

router = APIRouter(prefix="/api/readings", tags=["readings"])


@router.post("", response_model=ReadingOut, status_code=status.HTTP_201_CREATED)
def create_reading(payload: ReadingCreate, db: Session = Depends(get_db)) -> Reading:
    """Save a sensor reading using the server's UTC clock."""
    device = db.get(Device, payload.device_id)

    checkpoint = payload.checkpoint
    if checkpoint is None:
        if device is None or not device.active_checkpoint:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"checkpoint is required because device '{payload.device_id}' "
                    "has no active_checkpoint configured. Set one with "
                    f"PUT /api/devices/{payload.device_id}/checkpoint or include checkpoint in the request."
                ),
            )
        checkpoint = device.active_checkpoint

    now = datetime.now(timezone.utc)

    reading = Reading(
        device_id=payload.device_id,
        checkpoint=checkpoint,
        tds_ppm=payload.tds_ppm,
        turbidity_v=payload.turbidity_v,
        turbidity_ntu=payload.turbidity_ntu,
        temperature_c=payload.temperature_c,
        source=payload.source,
        recorded_at=now,
    )
    db.add(reading)

    # Test and simulated data must never affect real sensor connection status.
    if payload.source == "esp32":
        if device is None:
            device = Device(
                device_id=payload.device_id,
                active_checkpoint=checkpoint,
                last_seen_at=now,
            )
            db.add(device)
        else:
            device.last_seen_at = now

    db.commit()
    db.refresh(reading)

    if reading.source == "esp32":
        evaluate_and_save_alerts(db, reading)
        push_reading_to_firebase(db, reading)

    return reading


@router.get("/latest", response_model=LatestResponse)
def get_latest_readings(
    source: SourceLiteral = Query(default="esp32"),
    db: Session = Depends(get_db),
) -> LatestResponse:
    """Return the latest reading per checkpoint for the requested source plus real device last_seen_at."""
    latest_by_checkpoint: dict[str, Reading | None] = {}
    for checkpoint in CHECKPOINTS:
        stmt = (
            select(Reading)
            .where(Reading.checkpoint == checkpoint, Reading.source == source)
            .order_by(Reading.recorded_at.desc(), Reading.id.desc())
            .limit(1)
        )
        latest_by_checkpoint[checkpoint] = db.scalar(stmt)

    # Device list only tracks real esp32 connections (last_seen_at is never set by test/simulated).
    devices = list(db.scalars(select(Device).order_by(Device.device_id.asc())).all())
    return LatestResponse(checkpoints=latest_by_checkpoint, devices=devices)


@router.get("/history", response_model=list[ReadingOut])
def get_reading_history(
    checkpoint: CheckpointLiteral | None = Query(default=None),
    from_ts: datetime | None = Query(default=None, alias="from"),
    to_ts: datetime | None = Query(default=None, alias="to"),
    limit: int = Query(default=100, ge=1, le=1000),
    include_test: bool = Query(default=False),
    source: SourceLiteral = Query(default="esp32"),
    db: Session = Depends(get_db),
) -> list[Reading]:
    """Return historical readings filtered by checkpoint, time window, limit, and source."""
    stmt = select(Reading)

    if checkpoint is not None:
        stmt = stmt.where(Reading.checkpoint == checkpoint)
    if not include_test:
        stmt = stmt.where(Reading.source == source)
    if from_ts is not None:
        stmt = stmt.where(Reading.recorded_at >= from_ts)
    if to_ts is not None:
        stmt = stmt.where(Reading.recorded_at <= to_ts)

    stmt = stmt.order_by(Reading.recorded_at.desc(), Reading.id.desc()).limit(limit)
    return list(db.scalars(stmt).all())


@router.get("/series", response_model=SeriesResponse)
def get_reading_series(
    checkpoint: CheckpointLiteral | None = Query(default=None),
    range_key: Literal["1h", "24h", "7d"] = Query(default="24h", alias="range"),
    include_test: bool = Query(default=False),
    max_points: int = Query(default=500, ge=10, le=500),
    db: Session = Depends(get_db),
) -> SeriesResponse:
    """Return readings averaged into time buckets so charts stay under max_points."""
    now = datetime.now(timezone.utc)
    start = now - RANGE_DURATIONS[range_key]

    stmt = select(Reading).where(Reading.recorded_at >= start, Reading.recorded_at <= now)
    if checkpoint is not None:
        stmt = stmt.where(Reading.checkpoint == checkpoint)
    if not include_test:
        stmt = stmt.where(Reading.source == "esp32")

    stmt = stmt.order_by(Reading.recorded_at.asc(), Reading.id.asc())
    rows = list(db.scalars(stmt).all())

    bucket_seconds, points = bucket_readings(
        rows, window_start=start, window_end=now, max_points=max_points
    )
    return SeriesResponse(
        checkpoint=checkpoint,
        range=range_key,
        include_test=include_test,
        bucket_seconds=bucket_seconds,
        total_readings=len(rows),
        points=points,
    )
@router.get("/firebase-status")
def firebase_status(db: Session = Depends(get_db)) -> dict:
    """Return Firebase synchronization health and pending upload count."""
    return get_firebase_sync_status(db)


@router.post("/sync-firebase")
def sync_from_firebase(db: Session = Depends(get_db)):
    return sync_firebase_readings(db)
