import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models import BookingSource, BookingStatus


class BookingItemInput(BaseModel):
    room_type_id: uuid.UUID
    rate_plan_id: uuid.UUID
    rooms_count: int = Field(ge=1)
    num_adults: int = Field(ge=1)
    num_children: int = Field(default=0, ge=0)


class BookingCreateRequest(BaseModel):
    hotel_id: uuid.UUID
    check_in_date: date
    check_out_date: date
    primary_guest_name: str = Field(min_length=1, max_length=255)
    primary_guest_phone: str = Field(min_length=1, max_length=32)
    primary_guest_email: EmailStr | None = None
    special_requests: str | None = None
    require_vat_invoice: bool = False
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    items: list[BookingItemInput] = Field(min_length=1)


class WalkInBookingCreateRequest(BaseModel):
    hotel_id: uuid.UUID | None = None
    check_in_date: date
    check_out_date: date
    primary_guest_name: str = Field(min_length=1, max_length=255)
    primary_guest_phone: str = Field(min_length=1, max_length=32)
    primary_guest_email: EmailStr | None = None
    special_requests: str | None = None
    require_vat_invoice: bool = False
    paid_amount: int = Field(default=0, ge=0)
    items: list[BookingItemInput] = Field(min_length=1)


class BookingModifyRequest(BaseModel):
    check_in_date: date
    check_out_date: date
    items: list[BookingItemInput] = Field(min_length=1)
    special_requests: str | None = None


class BookingOtpRequest(BaseModel):
    purpose: str = Field(default="CANCEL", min_length=2, max_length=32)


class BookingOtpResponse(BaseModel):
    purpose: str
    expires_in_seconds: int
    dev_otp_code: str


class BookingCancelRequest(BaseModel):
    otp_code: str = Field(min_length=6, max_length=6)
    reason: str | None = None


class BookingNoShowRequest(BaseModel):
    reason: str | None = None


class InternalMarkPaidRequest(BaseModel):
    paid_amount: int = Field(ge=1)
    payment_id: uuid.UUID | None = None
    allow_expired_recovery: bool = False


class BookingItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    item_id: uuid.UUID
    booking_id: uuid.UUID
    room_type_id: uuid.UUID
    rate_plan_id: uuid.UUID
    rooms_count: int
    num_adults: int
    num_children: int
    unit_price_snapshot: int
    policy_snapshot_json: dict[str, Any]
    subtotal: int
    created_at: datetime
    updated_at: datetime | None


class BookingLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    log_id: uuid.UUID
    booking_id: uuid.UUID
    old_status: BookingStatus | None
    new_status: BookingStatus
    reason: str | None
    changed_by_user_id: uuid.UUID | None
    created_at: datetime


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    booking_id: uuid.UUID
    booking_code: str
    idempotency_key: str
    source: BookingSource
    customer_id: uuid.UUID | None
    hotel_id: uuid.UUID
    primary_guest_name: str
    primary_guest_phone: str
    primary_guest_email: str | None
    check_in_date: date
    check_out_date: date
    room_subtotal: int
    service_charge: int
    vat_amount: int
    total_amount: int
    paid_amount: int
    special_requests: str | None
    require_vat_invoice: bool
    status: BookingStatus
    expires_at: datetime | None
    created_at: datetime
    updated_at: datetime | None
    items: list[BookingItemResponse] = []
    logs: list[BookingLogResponse] = []
