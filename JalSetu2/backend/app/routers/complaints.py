from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    ALLOWED_STATUS_TRANSITIONS,
    Alert,
    Complaint,
    MaintenanceLog,
    Reading,
    utc_now,
)
from app.schemas import (
    CheckpointLiteral,
    ComplaintCreate,
    ComplaintDetailOut,
    ComplaintOut,
    ComplaintStatusLiteral,
    ComplaintStatusUpdate,
    MaintenanceLogCreate,
    MaintenanceLogOut,
)

router = APIRouter(prefix="/api/complaints", tags=["complaints"])


def _is_overdue(complaint: Complaint, now: datetime | None = None) -> bool:
    if complaint.deadline is None or complaint.status in ("Resolved", "Verified"):
        return False
    current = now or datetime.now(timezone.utc)
    deadline = complaint.deadline
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    return deadline < current


def _to_out(complaint: Complaint) -> ComplaintOut:
    data = ComplaintOut.model_validate(complaint)
    data.is_overdue = _is_overdue(complaint)
    return data


def _to_detail(db: Session, complaint: Complaint) -> ComplaintDetailOut:
    logs = list(
        db.scalars(
            select(MaintenanceLog)
            .where(MaintenanceLog.complaint_id == complaint.id)
            .order_by(MaintenanceLog.created_at.asc(), MaintenanceLog.id.asc())
        ).all()
    )
    evidence = db.get(Reading, complaint.evidence_reading_id) if complaint.evidence_reading_id else None
    post_work = db.get(Reading, complaint.post_work_reading_id) if complaint.post_work_reading_id else None
    return ComplaintDetailOut(
        **complaint.__dict__,
        is_overdue=_is_overdue(complaint),
        logs=[MaintenanceLogOut.model_validate(log) for log in logs],
        evidence_reading=evidence,
        post_work_reading=post_work,
    )


def _latest_reading(db: Session, checkpoint: str, *, real_only: bool) -> Reading | None:
    stmt = select(Reading).where(Reading.checkpoint == checkpoint)
    if real_only:
        stmt = stmt.where(Reading.source == "esp32")
    stmt = stmt.order_by(Reading.recorded_at.desc(), Reading.id.desc()).limit(1)
    return db.scalar(stmt)


@router.get("", response_model=list[ComplaintOut])
def list_complaints(
    status_filter: ComplaintStatusLiteral | None = Query(default=None, alias="status"),
    checkpoint: CheckpointLiteral | None = Query(default=None),
    overdue: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[ComplaintOut]:
    """List complaints newest-first with optional status, checkpoint, and overdue filters."""
    stmt = select(Complaint)
    if status_filter is not None:
        stmt = stmt.where(Complaint.status == status_filter)
    if checkpoint is not None:
        stmt = stmt.where(Complaint.checkpoint == checkpoint)
    stmt = stmt.order_by(Complaint.created_at.desc(), Complaint.id.desc())

    results = [_to_out(c) for c in db.scalars(stmt).all()]
    if overdue is not None:
        results = [c for c in results if c.is_overdue == overdue]
    return results


@router.post("", response_model=ComplaintDetailOut, status_code=status.HTTP_201_CREATED)
def create_complaint(
    payload: ComplaintCreate,
    db: Session = Depends(get_db),
) -> ComplaintDetailOut:
    """Create a complaint; if source_alert_id is given, attach the latest reading as evidence."""
    evidence_reading_id: int | None = None
    if payload.source_alert_id is not None:
        alert = db.get(Alert, payload.source_alert_id)
        if alert is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Alert {payload.source_alert_id} not found.",
            )
        evidence_reading = _latest_reading(db, payload.checkpoint, real_only=False)
        if evidence_reading is not None:
            evidence_reading_id = evidence_reading.id
        elif alert.reading_id is not None:
            evidence_reading_id = alert.reading_id

    complaint = Complaint(
        title=payload.title,
        description=payload.description.strip(),
        checkpoint=payload.checkpoint,
        reported_by=payload.reported_by,
        status="Open",
        assigned_to=payload.assigned_to.strip() if payload.assigned_to else None,
        deadline=payload.deadline,
        source_alert_id=payload.source_alert_id,
        evidence_reading_id=evidence_reading_id,
        post_work_reading_id=None,
        created_at=utc_now(),
    )
    db.add(complaint)
    db.commit()
    db.refresh(complaint)
    return _to_detail(db, complaint)


@router.get("/{complaint_id}", response_model=ComplaintDetailOut)
def get_complaint(complaint_id: int, db: Session = Depends(get_db)) -> ComplaintDetailOut:
    complaint = db.get(Complaint, complaint_id)
    if complaint is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Complaint {complaint_id} not found.",
        )
    return _to_detail(db, complaint)


@router.patch("/{complaint_id}/status", response_model=ComplaintDetailOut)
def update_complaint_status(
    complaint_id: int,
    payload: ComplaintStatusUpdate,
    db: Session = Depends(get_db),
) -> ComplaintDetailOut:
    """Advance complaint status along Open -> Assigned -> In progress -> Resolved -> Verified."""
    complaint = db.get(Complaint, complaint_id)
    if complaint is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Complaint {complaint_id} not found.",
        )

    expected_next = ALLOWED_STATUS_TRANSITIONS.get(complaint.status)
    if expected_next != payload.status:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Invalid status transition from '{complaint.status}' to '{payload.status}'. "
                + (
                    f"Next allowed status is '{expected_next}'."
                    if expected_next
                    else "Verified complaints cannot transition further."
                )
            ),
        )

    note_clean = payload.note.strip() if payload.note else ""
    actor = payload.performed_by.strip() if payload.performed_by else (complaint.assigned_to or complaint.reported_by)

    if payload.status == "Assigned" and payload.assigned_to:
        complaint.assigned_to = payload.assigned_to.strip()

    if payload.status == "Resolved":
        if not note_clean:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Resolving a complaint requires a maintenance note.",
            )
        db.add(
            MaintenanceLog(
                complaint_id=complaint.id,
                note=note_clean,
                performed_by=actor,
                created_at=utc_now(),
            )
        )

    if payload.status == "Verified":
        post_work: Reading | None = None
        if payload.post_work_reading_id is not None:
            candidate = db.get(Reading, payload.post_work_reading_id)
            if (
                candidate is None
                or candidate.source != "esp32"
                or candidate.checkpoint != complaint.checkpoint
            ):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="post_work_reading_id must be a real esp32 reading at this checkpoint.",
                )
            post_work = candidate
        else:
            post_work = _latest_reading(db, complaint.checkpoint, real_only=True)

        if post_work is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Verifying requires a post-work real esp32 reading at checkpoint "
                    f"'{complaint.checkpoint}'."
                ),
            )
        complaint.post_work_reading_id = post_work.id
        if note_clean:
            db.add(
                MaintenanceLog(
                    complaint_id=complaint.id,
                    note=note_clean,
                    performed_by=actor,
                    created_at=utc_now(),
                )
            )
    elif payload.status in ("Assigned", "In progress") and note_clean:
        db.add(
            MaintenanceLog(
                complaint_id=complaint.id,
                note=note_clean,
                performed_by=actor,
                created_at=utc_now(),
            )
        )

    complaint.status = payload.status
    db.commit()
    db.refresh(complaint)
    return _to_detail(db, complaint)


@router.post(
    "/{complaint_id}/logs",
    response_model=MaintenanceLogOut,
    status_code=status.HTTP_201_CREATED,
)
def add_maintenance_log(
    complaint_id: int,
    payload: MaintenanceLogCreate,
    db: Session = Depends(get_db),
) -> MaintenanceLog:
    """Append a maintenance log entry to a complaint's timeline."""
    complaint = db.get(Complaint, complaint_id)
    if complaint is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Complaint {complaint_id} not found.",
        )

    log = MaintenanceLog(
        complaint_id=complaint.id,
        note=payload.note,
        performed_by=payload.performed_by,
        created_at=utc_now(),
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return log
