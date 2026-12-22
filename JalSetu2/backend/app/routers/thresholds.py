from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import DEFAULT_THRESHOLDS, PLACEHOLDER_LABEL, Threshold, utc_now
from app.schemas import ThresholdItem, ThresholdOut

router = APIRouter(prefix="/api/thresholds", tags=["thresholds"])

PARAMETER_ORDER = ("tds_ppm", "turbidity_v", "temperature_c")


def _ensure_defaults(db: Session) -> None:
    changed = False
    for item in DEFAULT_THRESHOLDS:
        if db.get(Threshold, item["parameter"]) is None:
            db.add(Threshold(**item, updated_at=utc_now()))
            changed = True
    if changed:
        db.commit()


def _list_ordered(db: Session) -> list[Threshold]:
    rows = {t.parameter: t for t in db.scalars(select(Threshold)).all()}
    return [rows[p] for p in PARAMETER_ORDER if p in rows]


@router.get("", response_model=list[ThresholdOut])
def get_thresholds(db: Session = Depends(get_db)) -> list[Threshold]:
    """Return configured thresholds for each parameter (placeholder defaults if unset)."""
    _ensure_defaults(db)
    return _list_ordered(db)


@router.put("", response_model=list[ThresholdOut])
def update_thresholds(
    items: list[ThresholdItem],
    db: Session = Depends(get_db),
) -> list[Threshold]:
    """Update one or more parameter thresholds."""
    _ensure_defaults(db)
    now = utc_now()
    for item in items:
        row = db.get(Threshold, item.parameter)
        if row is None:
            row = Threshold(
                parameter=item.parameter,
                watch_low=item.watch_low,
                watch_high=item.watch_high,
                inspect_low=item.inspect_low,
                inspect_high=item.inspect_high,
                label=PLACEHOLDER_LABEL,
                updated_at=now,
            )
            db.add(row)
        else:
            row.watch_low = item.watch_low
            row.watch_high = item.watch_high
            row.inspect_low = item.inspect_low
            row.inspect_high = item.inspect_high
            row.updated_at = now
    db.commit()
    return _list_ordered(db)


@router.post("/reset", response_model=list[ThresholdOut])
def reset_thresholds(db: Session = Depends(get_db)) -> list[Threshold]:
    """Reset all parameter thresholds back to placeholder defaults."""
    now = utc_now()
    for item in DEFAULT_THRESHOLDS:
        row = db.get(Threshold, item["parameter"])
        if row is None:
            db.add(Threshold(**item, updated_at=now))
        else:
            row.watch_low = item["watch_low"]
            row.watch_high = item["watch_high"]
            row.inspect_low = item["inspect_low"]
            row.inspect_high = item["inspect_high"]
            row.label = item["label"]
            row.updated_at = now
    db.commit()
    return _list_ordered(db)
