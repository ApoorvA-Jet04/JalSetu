from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CHECKPOINTS, Reading
from app.schemas import (
    HourlyAveragePoint,
    LargestTdsChange,
    PassportCheckpoint,
    PassportResponse,
    SourceLiteral,
)

router = APIRouter(prefix="/api", tags=["passport"])

CHECKPOINT_LABELS: dict[str, str] = {
    "water_source": "Water Source",
    "tanker": "Tanker",
    "underground_sump": "Underground Sump",
    "overhead_tank": "Overhead Tank",
    "building_outlet": "Building Outlet",
}


def _hourly_averages(rows: list[Reading]) -> list[HourlyAveragePoint]:
    grouped: dict[datetime, list[Reading]] = defaultdict(list)
    for row in rows:
        ts = row.recorded_at
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        hour_start = ts.replace(minute=0, second=0, microsecond=0)
        grouped[hour_start].append(row)

    points: list[HourlyAveragePoint] = []
    for hour_start in sorted(grouped.keys()):
        items = grouped[hour_start]
        count = len(items)
        points.append(
            HourlyAveragePoint(
                hour_start=hour_start,
                tds_ppm=round(sum(r.tds_ppm for r in items) / count, 2),
                turbidity_v=round(sum(r.turbidity_v for r in items) / count, 3),
                temperature_c=round(sum(r.temperature_c for r in items) / count, 2),
                count=count,
            )
        )
    return points


@router.get("/passport", response_model=PassportResponse)
def get_water_passport(
    source: SourceLiteral = Query(default="esp32"),
    db: Session = Depends(get_db),
) -> PassportResponse:
    """Return the 5-checkpoint journey with latest readings, 24h hourly averages, and largest consecutive TDS change."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=24)

    journey: list[PassportCheckpoint] = []
    latest_by_cp: dict[str, Reading | None] = {}

    for cp in CHECKPOINTS:
        latest = db.scalar(
            select(Reading)
            .where(Reading.checkpoint == cp, Reading.source == source)
            .order_by(Reading.recorded_at.desc(), Reading.id.desc())
            .limit(1)
        )
        latest_by_cp[cp] = latest

        recent_rows = list(
            db.scalars(
                select(Reading)
                .where(
                    Reading.checkpoint == cp,
                    Reading.source == source,
                    Reading.recorded_at >= cutoff,
                    Reading.recorded_at <= now,
                )
                .order_by(Reading.recorded_at.asc(), Reading.id.asc())
            ).all()
        )

        journey.append(
            PassportCheckpoint(
                checkpoint=cp,
                label=CHECKPOINT_LABELS[cp],
                latest=latest,
                hourly_averages=_hourly_averages(recent_rows),
            )
        )

    largest: LargestTdsChange | None = None
    for i in range(len(CHECKPOINTS) - 1):
        from_cp = CHECKPOINTS[i]
        to_cp = CHECKPOINTS[i + 1]
        from_r = latest_by_cp[from_cp]
        to_r = latest_by_cp[to_cp]
        if from_r is None or to_r is None:
            continue

        delta = round(to_r.tds_ppm - from_r.tds_ppm, 2)
        abs_delta = round(abs(delta), 2)
        if largest is None or abs_delta > largest.abs_delta_tds_ppm:
            from_label = CHECKPOINT_LABELS[from_cp]
            to_label = CHECKPOINT_LABELS[to_cp]
            largest = LargestTdsChange(
                from_checkpoint=from_cp,
                from_label=from_label,
                to_checkpoint=to_cp,
                to_label=to_label,
                from_tds_ppm=from_r.tds_ppm,
                to_tds_ppm=to_r.tds_ppm,
                delta_tds_ppm=delta,
                abs_delta_tds_ppm=abs_delta,
                from_recorded_at=from_r.recorded_at,
                to_recorded_at=to_r.recorded_at,
                message=(
                    f"Significant variation between {from_label} and {to_label}; "
                    "inspect and repeat the reading"
                ),
            )

    return PassportResponse(source=source, journey=journey, largest_tds_change=largest)
