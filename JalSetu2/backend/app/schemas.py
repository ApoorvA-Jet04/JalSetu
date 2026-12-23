import math
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_serializer, field_validator

from app.models import CHECKPOINTS

CheckpointLiteral = Literal[
    "water_source",
    "tanker",
    "underground_sump",
    "overhead_tank",
    "building_outlet",
]
SourceLiteral = Literal["esp32", "test", "simulated"]


class ReadingCreate(BaseModel):
    device_id: str
    checkpoint: CheckpointLiteral | None = None
    tds_ppm: float
    turbidity_v: float
    turbidity_ntu: float | None = None
    temperature_c: float
    source: SourceLiteral = "esp32"

    @field_validator("device_id")
    @classmethod
    def validate_device_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("device_id must not be empty.")
        return cleaned

    @field_validator("tds_ppm")
    @classmethod
    def validate_tds(cls, value: float) -> float:
        if math.isnan(value) or math.isinf(value):
            raise ValueError("tds_ppm must be a finite number (NaN/Inf rejected).")
        if not (0.0 <= value <= 5000.0):
            raise ValueError("tds_ppm must be between 0 and 5000 ppm.")
        return value

    @field_validator("turbidity_v")
    @classmethod
    def validate_turbidity_v(cls, value: float) -> float:
        if math.isnan(value) or math.isinf(value):
            raise ValueError("turbidity_v must be a finite number (NaN/Inf rejected).")
        if not (0.0 <= value <= 5.0):
            raise ValueError("turbidity_v must be between 0 and 5 V.")
        return value

    @field_validator("turbidity_ntu")
    @classmethod
    def validate_turbidity_ntu(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if math.isnan(value) or math.isinf(value):
            raise ValueError("turbidity_ntu must be a finite number (NaN/Inf rejected).")
        if value < 0.0:
            raise ValueError("turbidity_ntu must be 0 or greater.")
        return value

    @field_validator("temperature_c")
    @classmethod
    def validate_temperature(cls, value: float) -> float:
        if math.isnan(value) or math.isinf(value):
            raise ValueError("temperature_c must be a finite number (NaN/Inf rejected).")
        if value == -127.0:
            raise ValueError("temperature_c cannot be -127 C (DS18B20 disconnected sensor error).")
        if not (-10.0 <= value <= 85.0):
            raise ValueError("temperature_c must be between -10 and 85 C.")
        return value


def _as_utc_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc).isoformat()
    return value.astimezone(timezone.utc).isoformat()


class ReadingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: str
    checkpoint: str
    tds_ppm: float
    turbidity_v: float
    turbidity_ntu: float | None
    temperature_c: float
    source: str
    recorded_at: datetime

    @field_serializer("recorded_at")
    def serialize_recorded_at(self, value: datetime) -> str:
        return _as_utc_iso(value) or value.isoformat()


class DeviceCheckpointUpdate(BaseModel):
    active_checkpoint: CheckpointLiteral


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: str
    active_checkpoint: str
    last_seen_at: datetime | None

    @field_serializer("last_seen_at")
    def serialize_last_seen_at(self, value: datetime | None) -> str | None:
        return _as_utc_iso(value)


class LatestResponse(BaseModel):
    checkpoints: dict[str, ReadingOut | None]
    devices: list[DeviceOut]
    allowed_checkpoints: tuple[str, ...] = CHECKPOINTS


class BucketPoint(BaseModel):
    timestamp: datetime
    tds_ppm: float
    turbidity_v: float
    temperature_c: float
    count: int
    has_test: bool


class SeriesResponse(BaseModel):
    checkpoint: str | None
    range: str
    include_test: bool
    bucket_seconds: int
    total_readings: int
    points: list[BucketPoint]


ParameterLiteral = Literal["tds_ppm", "turbidity_v", "temperature_c"]


class ThresholdItem(BaseModel):
    parameter: ParameterLiteral
    watch_low: float | None = None
    watch_high: float | None = None
    inspect_low: float | None = None
    inspect_high: float | None = None

    @field_validator("watch_low", "watch_high", "inspect_low", "inspect_high")
    @classmethod
    def validate_finite(cls, value: float | None) -> float | None:
        if value is not None and (math.isnan(value) or math.isinf(value)):
            raise ValueError("Threshold values must be finite numbers.")
        return value

    @field_validator("inspect_high")
    @classmethod
    def validate_bounds(cls, inspect_high: float | None, info) -> float | None:
        data = info.data
        watch_low = data.get("watch_low")
        watch_high = data.get("watch_high")
        inspect_low = data.get("inspect_low")

        if inspect_low is not None and watch_low is not None and inspect_low > watch_low:
            raise ValueError("inspect_low must be less than or equal to watch_low.")
        if watch_low is not None and watch_high is not None and watch_low > watch_high:
            raise ValueError("watch_low must be less than or equal to watch_high.")
        if watch_high is not None and inspect_high is not None and watch_high > inspect_high:
            raise ValueError("watch_high must be less than or equal to inspect_high.")
        return inspect_high


class ThresholdOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    parameter: str
    watch_low: float | None
    watch_high: float | None
    inspect_low: float | None
    inspect_high: float | None
    label: str
    updated_at: datetime


class HourlyAveragePoint(BaseModel):
    hour_start: datetime
    tds_ppm: float
    turbidity_v: float
    temperature_c: float
    count: int


class PassportCheckpoint(BaseModel):
    checkpoint: str
    label: str
    latest: ReadingOut | None
    hourly_averages: list[HourlyAveragePoint]


class LargestTdsChange(BaseModel):
    from_checkpoint: str
    from_label: str
    to_checkpoint: str
    to_label: str
    from_tds_ppm: float
    to_tds_ppm: float
    delta_tds_ppm: float
    abs_delta_tds_ppm: float
    from_recorded_at: datetime
    to_recorded_at: datetime
    message: str


class PassportResponse(BaseModel):
    source: str
    journey: list[PassportCheckpoint]
    largest_tds_change: LargestTdsChange | None


AlertTypeLiteral = Literal["RULE", "STATISTICAL", "AI"]


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    severity: str
    checkpoint: str
    message: str
    reading_id: int | None
    created_at: datetime
    acknowledged: bool


ComplaintStatusLiteral = Literal[
    "Open",
    "Assigned",
    "In progress",
    "Resolved",
    "Verified",
]


class ComplaintCreate(BaseModel):
    title: str
    description: str = ""
    checkpoint: CheckpointLiteral
    reported_by: str
    assigned_to: str | None = None
    deadline: datetime | None = None
    source_alert_id: int | None = None

    @field_validator("title", "reported_by")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be empty.")
        return cleaned


class ComplaintStatusUpdate(BaseModel):
    status: ComplaintStatusLiteral
    note: str | None = None
    performed_by: str | None = None
    assigned_to: str | None = None
    post_work_reading_id: int | None = None


class MaintenanceLogCreate(BaseModel):
    note: str
    performed_by: str

    @field_validator("note", "performed_by")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be empty.")
        return cleaned


class MaintenanceLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    complaint_id: int
    note: str
    performed_by: str
    created_at: datetime


class ComplaintOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    checkpoint: str
    reported_by: str
    status: str
    assigned_to: str | None
    deadline: datetime | None
    source_alert_id: int | None
    evidence_reading_id: int | None
    post_work_reading_id: int | None
    created_at: datetime
    is_overdue: bool = False


class ComplaintDetailOut(ComplaintOut):
    logs: list[MaintenanceLogOut] = []
    evidence_reading: ReadingOut | None = None
    post_work_reading: ReadingOut | None = None
