from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

CHECKPOINTS = (
    "water_source",
    "tanker",
    "underground_sump",
    "overhead_tank",
    "building_outlet",
)

SOURCES = ("esp32", "test", "simulated")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Reading(Base):
    __tablename__ = "readings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    checkpoint: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    tds_ppm: Mapped[float] = mapped_column(Float, nullable=False)
    turbidity_v: Mapped[float] = mapped_column(Float, nullable=False)
    turbidity_ntu: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature_c: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="esp32")
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class Device(Base):
    __tablename__ = "devices"

    device_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    active_checkpoint: Mapped[str] = mapped_column(String(50), nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
