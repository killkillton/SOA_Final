import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import BookingResponse, InternalMarkPaidRequest
from app.security import verify_internal_api_key
from app.services import (
    apply_payment_succeeded,
    get_booking_internal,
    mark_booking_completed,
    mark_booking_overpaid_conflict,
)

router = APIRouter(
    prefix="/api/v1/internal/bookings",
    tags=["internal"],
    dependencies=[Depends(verify_internal_api_key)],
)


@router.get("/{booking_id}", response_model=BookingResponse)
def get_internal_booking(booking_id: uuid.UUID, db: Session = Depends(get_db)) -> BookingResponse:
    return get_booking_internal(db, booking_id)


@router.post("/{booking_id}/mark-paid", response_model=BookingResponse)
def internal_mark_paid(
    booking_id: uuid.UUID,
    payload: InternalMarkPaidRequest,
    db: Session = Depends(get_db),
) -> BookingResponse:
    return apply_payment_succeeded(
        db,
        booking_id,
        payload.paid_amount,
        allow_expired_recovery=payload.allow_expired_recovery,
        payment_id=payload.payment_id,
    )


@router.post("/{booking_id}/complete", response_model=BookingResponse)
def internal_complete_booking(booking_id: uuid.UUID, db: Session = Depends(get_db)) -> BookingResponse:
    return mark_booking_completed(db, booking_id)


@router.post("/{booking_id}/mark-overpaid-conflict", response_model=BookingResponse)
def internal_mark_overpaid(booking_id: uuid.UUID, db: Session = Depends(get_db)) -> BookingResponse:
    return mark_booking_overpaid_conflict(db, booking_id)
