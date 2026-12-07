import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import FloorMapResponse, RoomRackResponse
from app.security import AuthUser, require_roles
from app.services import get_staff_floor_map, get_staff_room_rack

router = APIRouter(prefix="/api/v1/staff", tags=["staff-ops"])
staff_dep = require_roles("HOTEL_STAFF", "HOTEL_PARTNER", "ADMIN")


@router.get("/floor-map", response_model=FloorMapResponse)
def staff_floor_map_endpoint(
    hotel_id: uuid.UUID | None = None,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> FloorMapResponse:
    return get_staff_floor_map(db, actor, requested_hotel_id=hotel_id)


@router.get("/room-rack", response_model=RoomRackResponse)
def staff_room_rack_endpoint(
    start_date: date | None = None,
    days: int = Query(default=14, ge=1, le=31),
    hotel_id: uuid.UUID | None = None,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> RoomRackResponse:
    return get_staff_room_rack(
        db,
        actor,
        start_date=start_date,
        days=days,
        requested_hotel_id=hotel_id,
    )
