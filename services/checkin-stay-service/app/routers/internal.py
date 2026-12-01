import uuid

from fastapi import APIRouter, Body, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Stay
from app.schemas import StayCreateInternalRequest, StayInvalidateRequest, StayResponse
from app.security import verify_internal_api_key
from app.services import (
    create_stay_for_booking,
    invalidate_stays_for_booking,
    list_stays_by_booking_internal,
)

router = APIRouter(
    prefix="/api/v1/internal/stays",
    tags=["internal"],
    dependencies=[Depends(verify_internal_api_key)],
)


@router.post("", response_model=StayResponse, status_code=status.HTTP_201_CREATED)
def create_internal_stay(
    payload: StayCreateInternalRequest,
    db: Session = Depends(get_db),
) -> Stay:
    return create_stay_for_booking(
        db=db,
        booking_id=payload.booking_id,
        booking_item_id=payload.booking_item_id,
        hotel_id=payload.hotel_id,
    )


@router.get("/by-booking/{booking_id}", response_model=list[StayResponse])
def get_internal_stays_by_booking(
    booking_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> list[StayResponse]:
    return list_stays_by_booking_internal(db, booking_id)


@router.post("/by-booking/{booking_id}/invalidate", response_model=list[StayResponse])
def invalidate_internal_stays_by_booking(
    booking_id: uuid.UUID,
    payload: StayInvalidateRequest = Body(default=StayInvalidateRequest()),
    db: Session = Depends(get_db),
) -> list[StayResponse]:
    return invalidate_stays_for_booking(db, booking_id, reason_status=payload.reason_status)
