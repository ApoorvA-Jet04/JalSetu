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


def _iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).isoformat()
    return dt.astimezone(timezone.utc).isoformat()


def _evaluate_reading_status(reading: Reading | None, thresholds: dict) -> str:
    if reading is None:
        return "No data"
    severity = "Normal"
    for param in ("tds_ppm", "turbidity_v", "temperature_c"):
        t = thresholds.get(param)
        if t is None:
            continue
        val = float(getattr(reading, param))
        if (t.inspect_low is not None and val < t.inspect_low) or (
            t.inspect_high is not None and val > t.inspect_high
        ):
            return "Inspect"
        if (t.watch_low is not None and val < t.watch_low) or (
            t.watch_high is not None and val > t.watch_high
        ):
            severity = "Watch"
    return severity


def _daily_averages(rows: list[Reading]) -> list[dict]:
    grouped: dict[str, list[Reading]] = defaultdict(list)
    for row in rows:
        ts = row.recorded_at
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        else:
            ts = ts.astimezone(timezone.utc)
        grouped[ts.strftime("%Y-%m-%d")].append(row)

    result = []
    for day in sorted(grouped.keys()):
        items = grouped[day]
        n = len(items)
        result.append(
            {
                "date": day,
                "tds_ppm": round(sum(r.tds_ppm for r in items) / n, 2),
                "turbidity_v": round(sum(r.turbidity_v for r in items) / n, 3),
                "temperature_c": round(sum(r.temperature_c for r in items) / n, 2),
                "count": n,
            }
        )
    return result


@router.get("/passport/comparison")
def get_passport_comparison(
    source: SourceLiteral = Query(default="esp32"),
    db: Session = Depends(get_db),
) -> dict:
    """Detailed 5-checkpoint comparison with previous reading, daily averages, transitions, and earliest concern."""
    from app.models import Threshold

    now = datetime.now(timezone.utc)
    week_cutoff = now - timedelta(days=7)
    thresholds = {t.parameter: t for t in db.scalars(select(Threshold)).all()}

    checkpoints_out: list[dict] = []
    latest_by_cp: dict[str, Reading | None] = {}

    for cp in CHECKPOINTS:
        top_two = list(
            db.scalars(
                select(Reading)
                .where(Reading.checkpoint == cp, Reading.source == source)
                .order_by(Reading.recorded_at.desc(), Reading.id.desc())
                .limit(2)
            ).all()
        )
        latest = top_two[0] if len(top_two) >= 1 else None
        previous = top_two[1] if len(top_two) >= 2 else None
        latest_by_cp[cp] = latest

        week_rows = list(
            db.scalars(
                select(Reading)
                .where(
                    Reading.checkpoint == cp,
                    Reading.source == source,
                    Reading.recorded_at >= week_cutoff,
                    Reading.recorded_at <= now,
                )
                .order_by(Reading.recorded_at.asc(), Reading.id.asc())
            ).all()
        )

        is_outdated = False
        if latest is not None:
            ts = latest.recorded_at
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            is_outdated = (now - ts) > timedelta(hours=24)

        def _serialize(r: Reading | None) -> dict | None:
            if r is None:
                return None
            return {
                "id": r.id,
                "device_id": r.device_id,
                "checkpoint": r.checkpoint,
                "tds_ppm": r.tds_ppm,
                "turbidity_v": r.turbidity_v,
                "turbidity_ntu": r.turbidity_ntu,
                "temperature_c": r.temperature_c,
                "source": r.source,
                "recorded_at": _iso_utc(r.recorded_at),
            }

        checkpoints_out.append(
            {
                "checkpoint": cp,
                "label": CHECKPOINT_LABELS[cp],
                "status": _evaluate_reading_status(latest, thresholds),
                "is_outdated": is_outdated,
                "latest": _serialize(latest),
                "previous": _serialize(previous),
                "daily_averages": _daily_averages(week_rows),
            }
        )

    transitions: list[dict] = []
    earliest_deterioration_cp: str | None = None

    for i in range(len(CHECKPOINTS) - 1):
        from_cp = CHECKPOINTS[i]
        to_cp = CHECKPOINTS[i + 1]
        from_r = latest_by_cp[from_cp]
        to_r = latest_by_cp[to_cp]

        if from_r is None or to_r is None:
            transitions.append(
                {
                    "from_checkpoint": from_cp,
                    "from_label": CHECKPOINT_LABELS[from_cp],
                    "to_checkpoint": to_cp,
                    "to_label": CHECKPOINT_LABELS[to_cp],
                    "available": False,
                    "time_gap_minutes": None,
                    "tds_delta": None,
                    "turbidity_v_delta": None,
                    "temperature_delta": None,
                    "assessment": "missing_data",
                    "summary": f"Waiting for real readings at both {CHECKPOINT_LABELS[from_cp]} and {CHECKPOINT_LABELS[to_cp]} to compare.",
                }
            )
            continue

        t1 = from_r.recorded_at.replace(tzinfo=timezone.utc) if from_r.recorded_at.tzinfo is None else from_r.recorded_at.astimezone(timezone.utc)
        t2 = to_r.recorded_at.replace(tzinfo=timezone.utc) if to_r.recorded_at.tzinfo is None else to_r.recorded_at.astimezone(timezone.utc)
        gap_minutes = round(abs((t2 - t1).total_seconds()) / 60.0, 1)

        tds_delta = round(to_r.tds_ppm - from_r.tds_ppm, 2)
        turb_delta = round(to_r.turbidity_v - from_r.turbidity_v, 3)
        temp_delta = round(to_r.temperature_c - from_r.temperature_c, 2)

        deteriorated = tds_delta >= 50.0 or turb_delta <= -0.5
        improved = (tds_delta <= -50.0 or turb_delta >= 0.5) and not deteriorated

        if deteriorated:
            assessment = "deterioration"
            if earliest_deterioration_cp is None:
                earliest_deterioration_cp = to_cp
        elif improved:
            assessment = "improvement"
        else:
            assessment = "stable"

        gap_note = (
            f" Readings are {gap_minutes:.0f} min apart (not simultaneous)."
            if gap_minutes > 30
            else f" Readings are {gap_minutes:.1f} min apart."
        )
        transitions.append(
            {
                "from_checkpoint": from_cp,
                "from_label": CHECKPOINT_LABELS[from_cp],
                "to_checkpoint": to_cp,
                "to_label": CHECKPOINT_LABELS[to_cp],
                "available": True,
                "time_gap_minutes": gap_minutes,
                "tds_delta": tds_delta,
                "turbidity_v_delta": turb_delta,
                "temperature_delta": temp_delta,
                "assessment": assessment,
                "summary": (
                    f"TDS {tds_delta:+.1f} ppm, Turbidity {turb_delta:+.2f} V, "
                    f"Temp {temp_delta:+.1f} °C.{gap_note}"
                ),
            }
        )

    earliest_status_cp = next(
        (cp for cp in checkpoints_out if cp["status"] in ("Watch", "Inspect")),
        None,
    )
    if earliest_status_cp is not None:
        earliest_concern = {
            "checkpoint": earliest_status_cp["checkpoint"],
            "label": earliest_status_cp["label"],
            "reason": f"Earliest checkpoint currently in '{earliest_status_cp['status']}' status based on configured thresholds.",
            "disclaimer": (
                "A detected change at a checkpoint indicates where an abnormal reading was first observed, "
                "not a confirmed contamination source. Confirm with repeat measurements and lab testing."
            ),
        }
    elif earliest_deterioration_cp is not None:
        earliest_concern = {
            "checkpoint": earliest_deterioration_cp,
            "label": CHECKPOINT_LABELS[earliest_deterioration_cp],
            "reason": f"Earliest transition showing notable deterioration arrives at {CHECKPOINT_LABELS[earliest_deterioration_cp]}.",
            "disclaimer": (
                "A detected change between checkpoints is not a confirmed contamination source, "
                "especially when readings are taken at different times with a single mobile probe."
            ),
        }
    else:
        earliest_concern = None

    return {
        "source": source,
        "checkpoints": checkpoints_out,
        "transitions": transitions,
        "earliest_concern": earliest_concern,
        "generated_at": _iso_utc(now),
    }
