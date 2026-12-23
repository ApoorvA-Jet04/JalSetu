from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String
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


PLACEHOLDER_LABEL = "placeholder: verify against IS 10500 and your sensor calibration"

DEFAULT_THRESHOLDS = (
    {
        "parameter": "tds_ppm",
        "watch_low": None,
        "watch_high": 500.0,
        "inspect_low": None,
        "inspect_high": 1000.0,
        "label": PLACEHOLDER_LABEL,
    },
    {
        "parameter": "turbidity_v",
        "watch_low": 2.5,
        "watch_high": None,
        "inspect_low": 1.5,
        "inspect_high": None,
        "label": PLACEHOLDER_LABEL,
    },
    {
        "parameter": "temperature_c",
        "watch_low": 10.0,
        "watch_high": 35.0,
        "inspect_low": 5.0,
        "inspect_high": 45.0,
        "label": PLACEHOLDER_LABEL,
    },
)


class Threshold(Base):
    __tablename__ = "thresholds"

    parameter: Mapped[str] = mapped_column(String(40), primary_key=True)
    watch_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    watch_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    inspect_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    inspect_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    label: Mapped[str] = mapped_column(String(200), nullable=False, default=PLACEHOLDER_LABEL)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


ALERT_TYPES = ("RULE", "STATISTICAL", "AI")


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    checkpoint: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    message: Mapped[str] = mapped_column(String(400), nullable=False)
    reading_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("readings.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    acknowledged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


COMPLAINT_STATUSES = ("Open", "Assigned", "In progress", "Resolved", "Verified")

ALLOWED_STATUS_TRANSITIONS: dict[str, str] = {
    "Open": "Assigned",
    "Assigned": "In progress",
    "In progress": "Resolved",
    "Resolved": "Verified",
}


class Complaint(Base):
    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(String(2000), nullable=False, default="")
    checkpoint: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    reported_by: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(30), index=True, nullable=False, default="Open")
    assigned_to: Mapped[str | None] = mapped_column(String(120), nullable=True)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_alert_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("alerts.id"), nullable=True
    )
    evidence_reading_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("readings.id"), nullable=True
    )
    post_work_reading_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("readings.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class MaintenanceLog(Base):
    __tablename__ = "maintenance_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True, autoincrement=True)
    complaint_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("complaints.id"), index=True, nullable=False
    )
    note: Mapped[str] = mapped_column(String(1000), nullable=False)
    performed_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
class FirebaseSync(Base):
    __tablename__ = "firebase_sync"

    firebase_key: Mapped[str] = mapped_column(
        String(150), primary_key=True
    )
    reading_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("readings.id"),
        nullable=False
    )
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now
    )