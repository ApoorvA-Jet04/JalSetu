from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.ai_model import (
    generate_water_quality_insights,
    get_ai_status,
    train_ai_models,
)

router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.get("/status")
def ai_status(db: Session = Depends(get_db)) -> dict:
    """Return training status and real esp32 reading counts per checkpoint."""
    return get_ai_status(db)


@router.get("/insights")
def ai_insights(db: Session = Depends(get_db)) -> dict:
    """Return explainable AI, statistical, and rule-based water-quality insights."""
    return generate_water_quality_insights(db)


@router.post("/train")
def ai_train(db: Session = Depends(get_db)) -> dict:
    """Train per-checkpoint Isolation Forest models using only real esp32 readings."""
    return train_ai_models(db)
