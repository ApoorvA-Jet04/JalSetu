import math
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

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


class DeviceCheckpointUpdate(BaseModel):
    active_checkpoint: CheckpointLiteral


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: str
    active_checkpoint: str
    last_seen_at: datetime | None


class LatestResponse(BaseModel):
    checkpoints: dict[str, ReadingOut | None]
    devices: list[DeviceOut]
    allowed_checkpoints: tuple[str, ...] = CHECKPOINTS
