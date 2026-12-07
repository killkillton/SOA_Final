import uuid

from fastapi import APIRouter, Body, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Hotel, HotelService, InventoryHold, PhysicalRoom
from app.schemas import (
    HoldCreateRequest,
    HoldReleaseRequest,
    HoldResponse,
    HotelResponse,
    HotelServiceResponse,
    InternalHotelPhysicalRoomResponse,
    InternalQuoteRequest,
    InternalQuoteResponse,
    PhysicalRoomResponse,
    PhysicalRoomStatusUpdateRequest,
)
from app.security import verify_internal_api_key
from app.services import (
    _get_hotel_or_404,
    calculate_internal_quote,
    confirm_inventory_hold,
    create_inventory_hold,
    expire_inventory_hold,
    get_hotel_service_internal,
    internal_update_physical_room_status,
    list_hotel_physical_rooms_internal,
    list_hotels_by_partner_internal,
    release_inventory_hold,
)

router = APIRouter(
    prefix="/api/v1/internal",
    tags=["internal"],
    dependencies=[Depends(verify_internal_api_key)],
)


@router.get("/hotels/by-partner/{partner_user_id}", response_model=list[HotelResponse])
def get_internal_hotels_by_partner(
    partner_user_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> list[Hotel]:
    return list_hotels_by_partner_internal(db, partner_user_id)


@router.get("/hotels/{hotel_id}", response_model=HotelResponse)
def get_internal_hotel(hotel_id: uuid.UUID, db: Session = Depends(get_db)) -> Hotel:
    return _get_hotel_or_404(db, hotel_id)


@router.get(
    "/hotels/{hotel_id}/physical-rooms",
    response_model=list[InternalHotelPhysicalRoomResponse],
)
def get_internal_hotel_physical_rooms(
    hotel_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> list[InternalHotelPhysicalRoomResponse]:
    return list_hotel_physical_rooms_internal(db, hotel_id)


@router.get(
    "/hotels/{hotel_id}/services/{service_id}",
    response_model=HotelServiceResponse,
)
def get_internal_hotel_service(
    hotel_id: uuid.UUID,
    service_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> HotelService:
    return get_hotel_service_internal(db, hotel_id, service_id)


@router.post("/quote", response_model=InternalQuoteResponse)
def internal_quote(payload: InternalQuoteRequest, db: Session = Depends(get_db)) -> InternalQuoteResponse:
    return calculate_internal_quote(db, payload)


@router.post("/holds", response_model=HoldResponse, status_code=status.HTTP_201_CREATED)
def create_hold(payload: HoldCreateRequest, db: Session = Depends(get_db)) -> InventoryHold:
    return create_inventory_hold(db, payload)


@router.post("/holds/{hold_id}/confirm", response_model=HoldResponse)
def confirm_hold(hold_id: uuid.UUID, db: Session = Depends(get_db)) -> InventoryHold:
    return confirm_inventory_hold(db, hold_id)


@router.post("/holds/{hold_id}/release", response_model=HoldResponse)
def release_hold(
    hold_id: uuid.UUID,
    payload: HoldReleaseRequest | None = Body(default=None),
    db: Session = Depends(get_db),
) -> InventoryHold:
    return release_inventory_hold(db, hold_id, from_date=payload.from_date if payload else None)


@router.post("/holds/{hold_id}/expire", response_model=HoldResponse)
def expire_hold(hold_id: uuid.UUID, db: Session = Depends(get_db)) -> InventoryHold:
    return expire_inventory_hold(db, hold_id)


@router.patch("/physical-rooms/{physical_room_id}/status", response_model=PhysicalRoomResponse)
def internal_update_room_status(
    physical_room_id: uuid.UUID,
    payload: PhysicalRoomStatusUpdateRequest,
    db: Session = Depends(get_db),
) -> PhysicalRoom:
    return internal_update_physical_room_status(db, physical_room_id, payload)
