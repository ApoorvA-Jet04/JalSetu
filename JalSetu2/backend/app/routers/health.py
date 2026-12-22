from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Reading

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict[str, object]:
    """Return server status, SQLite health, and total reading count."""
    try:
        db.execute(text("SELECT 1"))
        reading_count = db.scalar(select(func.count()).select_from(Reading)) or 0
        db_status = "ok"
    except Exception as exc:  # pragma: no cover
        return {
            "status": "degraded",
            "service": "jalsetu2-backend",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "database": f"error: {exc}",
            "reading_count": 0,
        }

    return {
        "status": "ok",
        "service": "jalsetu2-backend",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "database": db_status,
        "reading_count": int(reading_count),
    }
