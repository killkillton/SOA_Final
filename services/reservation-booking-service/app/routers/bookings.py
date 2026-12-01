import uuid

from fastapi import APIRouter, Depends, Header, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import (
    BookingCancelPreviewResponse,
    BookingCancelRequest,
    BookingCreateRequest,
    BookingModifyRequest,
    BookingNoShowRequest,
    BookingOtpRequest,
    BookingOtpResponse,
    BookingResponse,
    LateArrivalRequest,
    WalkInBookingCreateRequest,
)
from app.security import AuthUser, get_current_user, require_roles
from app.services import (
    cancel_booking,
    create_booking,
    create_walkin_booking,
    get_booking_detail,
    list_my_bookings,
    mark_no_show,
    modify_booking,
    notify_late_arrival,
    preview_cancel_booking,
    request_booking_otp,
)

router = APIRouter(prefix="/api/v1/bookings", tags=["bookings"])
staff_dep = require_roles("HOTEL_STAFF", "HOTEL_PARTNER", "ADMIN")


@router.post("", response_model=BookingResponse, status_code=status.HTTP_201_CREATED)
def create_booking_endpoint(
    payload: BookingCreateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BookingResponse:
    return create_booking(db, actor, payload, idempotency_key)


@router.post("/walk-in", response_model=BookingResponse, status_code=status.HTTP_201_CREATED)
def create_walkin_endpoint(
    payload: WalkInBookingCreateRequest,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> BookingResponse:
    return create_walkin_booking(db, actor, payload)


@router.get("/me", response_model=list[BookingResponse])
def list_my_bookings_endpoint(
    hotel_id: uuid.UUID | None = None,
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BookingResponse]:
    return list_my_bookings(db, actor, hotel_id)


@router.get("/{booking_id}", response_model=BookingResponse)
def get_booking_endpoint(
    booking_id: uuid.UUID,
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BookingResponse:
    return get_booking_detail(db, booking_id, actor)


@router.patch("/{booking_id}/modify", response_model=BookingResponse)
def modify_booking_endpoint(
    booking_id: uuid.UUID,
    payload: BookingModifyRequest,
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BookingResponse:
    return modify_booking(db, booking_id, actor, payload)


@router.post("/{booking_id}/otp", response_model=BookingOtpResponse)
def request_otp_endpoint(
    booking_id: uuid.UUID,
    payload: BookingOtpRequest = BookingOtpRequest(),
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BookingOtpResponse:
    return request_booking_otp(db, booking_id, actor, payload)


@router.get("/{booking_id}/cancel-preview", response_model=BookingCancelPreviewResponse)
def cancel_preview_endpoint(
    booking_id: uuid.UUID,
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BookingCancelPreviewResponse:
    return preview_cancel_booking(db, booking_id, actor)


@router.post("/{booking_id}/cancel", response_model=BookingResponse)
def cancel_booking_endpoint(
    booking_id: uuid.UUID,
    payload: BookingCancelRequest,
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BookingResponse:
    return cancel_booking(db, booking_id, actor, payload)


@router.post("/{booking_id}/late-arrival", response_model=BookingResponse)
def late_arrival_endpoint(
    booking_id: uuid.UUID,
    payload: LateArrivalRequest = LateArrivalRequest(),
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BookingResponse:
    return notify_late_arrival(db, booking_id, actor, payload)


@router.post("/{booking_id}/no-show", response_model=BookingResponse)
def mark_no_show_endpoint(
    booking_id: uuid.UUID,
    payload: BookingNoShowRequest = BookingNoShowRequest(),
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> BookingResponse:
    return mark_no_show(db, booking_id, actor, payload)
