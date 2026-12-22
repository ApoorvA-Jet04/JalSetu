from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CHECKPOINTS, Device, Reading
from app.schemas import CheckpointLiteral, LatestResponse, ReadingCreate, ReadingOut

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
    return reading


@router.get("/latest", response_model=LatestResponse)
def get_latest_readings(db: Session = Depends(get_db)) -> LatestResponse:
    """Return the latest real esp32 reading for each checkpoint plus device last_seen_at."""
    latest_by_checkpoint: dict[str, Reading | None] = {}
    for checkpoint in CHECKPOINTS:
        stmt = (
            select(Reading)
            .where(Reading.checkpoint == checkpoint, Reading.source == "esp32")
            .order_by(Reading.recorded_at.desc(), Reading.id.desc())
            .limit(1)
        )
        latest_by_checkpoint[checkpoint] = db.scalar(stmt)

    devices = list(db.scalars(select(Device).order_by(Device.device_id.asc())).all())
    return LatestResponse(checkpoints=latest_by_checkpoint, devices=devices)


@router.get("/history", response_model=list[ReadingOut])
def get_reading_history(
    checkpoint: CheckpointLiteral | None = Query(default=None),
    from_ts: datetime | None = Query(default=None, alias="from"),
    to_ts: datetime | None = Query(default=None, alias="to"),
    limit: int = Query(default=100, ge=1, le=1000),
    include_test: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[Reading]:
    """Return historical readings filtered by checkpoint, time window, limit, and source."""
    stmt = select(Reading)

    if checkpoint is not None:
        stmt = stmt.where(Reading.checkpoint == checkpoint)
    if not include_test:
        stmt = stmt.where(Reading.source == "esp32")
    if from_ts is not None:
        stmt = stmt.where(Reading.recorded_at >= from_ts)
    if to_ts is not None:
        stmt = stmt.where(Reading.recorded_at <= to_ts)

    stmt = stmt.order_by(Reading.recorded_at.desc(), Reading.id.desc()).limit(limit)
    return list(db.scalars(stmt).all())
