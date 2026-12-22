from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Alert
from app.schemas import AlertOut, AlertTypeLiteral, CheckpointLiteral

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("", response_model=list[AlertOut])
def list_alerts(
    alert_type: AlertTypeLiteral | None = Query(default=None, alias="type"),
    checkpoint: CheckpointLiteral | None = Query(default=None),
    acknowledged: bool | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[Alert]:
    """Return alerts newest-first with optional filters by type, checkpoint, and acknowledged."""
    stmt = select(Alert)
    if alert_type is not None:
        stmt = stmt.where(Alert.type == alert_type)
    if checkpoint is not None:
        stmt = stmt.where(Alert.checkpoint == checkpoint)
    if acknowledged is not None:
        stmt = stmt.where(Alert.acknowledged == acknowledged)
    stmt = stmt.order_by(Alert.created_at.desc(), Alert.id.desc()).limit(limit)
    return list(db.scalars(stmt).all())


@router.patch("/{alert_id}/acknowledge", response_model=AlertOut)
def acknowledge_alert(alert_id: int, db: Session = Depends(get_db)) -> Alert:
    """Mark an alert as acknowledged."""
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alert {alert_id} not found.",
        )
    alert.acknowledged = True
    db.commit()
    db.refresh(alert)
    return alert
