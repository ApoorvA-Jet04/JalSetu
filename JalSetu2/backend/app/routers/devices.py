from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Device
from app.schemas import DeviceCheckpointUpdate, DeviceOut

router = APIRouter(prefix="/api/devices", tags=["devices"])


@router.get("/{device_id}/checkpoint", response_model=DeviceOut)
def get_device_checkpoint(device_id: str, db: Session = Depends(get_db)) -> Device:
    """Return the active checkpoint and last_seen_at for a device."""
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device '{device_id}' not found. Set its checkpoint with PUT /api/devices/{device_id}/checkpoint.",
        )
    return device


@router.put("/{device_id}/checkpoint", response_model=DeviceOut)
def set_device_checkpoint(
    device_id: str,
    payload: DeviceCheckpointUpdate,
    db: Session = Depends(get_db),
) -> Device:
    """Create or update the active checkpoint assigned to a device."""
    cleaned_id = device_id.strip()
    if not cleaned_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="device_id must not be empty.",
        )

    device = db.get(Device, cleaned_id)
    if device is None:
        device = Device(
            device_id=cleaned_id,
            active_checkpoint=payload.active_checkpoint,
            last_seen_at=None,
        )
        db.add(device)
    else:
        device.active_checkpoint = payload.active_checkpoint

    db.commit()
    db.refresh(device)
    return device
