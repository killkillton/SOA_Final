import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models import (
    CustomerSegment,
    HotelServiceCategory,
    HotelStatus,
    InventoryHoldStatus,
    PhysicalRoomStatus,
)


class HotelCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    tax_code: str = Field(min_length=1, max_length=64)
    city: str = Field(min_length=1, max_length=120)
    address: str | None = Field(default=None, max_length=500)
    star_rating: int | None = Field(default=None, ge=1, le=5)
    check_in_time: time = time(14, 0)
    check_out_time: time = time(12, 0)
    vat_rate: Decimal | None = Field(default=None, ge=Decimal("0.00"), le=Decimal("0.20"))
    partner_user_id: uuid.UUID | None = None
    image_urls: list[str] = Field(default_factory=list)


class HotelUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    tax_code: str | None = Field(default=None, min_length=1, max_length=64)
    city: str | None = Field(default=None, min_length=1, max_length=120)
    address: str | None = Field(default=None, max_length=500)
    star_rating: int | None = Field(default=None, ge=1, le=5)
    check_in_time: time | None = None
    check_out_time: time | None = None
    vat_rate: Decimal | None = Field(default=None, ge=Decimal("0.00"), le=Decimal("0.20"))
    image_urls: list[str] | None = None


class HotelStatusUpdateRequest(BaseModel):
    status: HotelStatus


class HotelCommissionUpdateRequest(BaseModel):
    commission_rate: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))


class HotelResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    hotel_id: uuid.UUID
    partner_user_id: uuid.UUID
    name: str
    tax_code: str
    city: str
    address: str | None
    star_rating: int | None
    check_in_time: time
    check_out_time: time
    commission_rate: Decimal
    vat_rate: Decimal | None
    status: HotelStatus
    image_urls: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime | None


class RoomTypeCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    max_adults: int = Field(ge=1)
    max_children: int = Field(default=0, ge=0)
    base_price: int = Field(ge=0)
    total_rooms: int = Field(ge=1)
    is_accessible: bool = False
    has_workspace: bool = False
    amenities_json: dict[str, Any] | list[Any] | None = None


class RoomTypeUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    max_adults: int | None = Field(default=None, ge=1)
    max_children: int | None = Field(default=None, ge=0)
    base_price: int | None = Field(default=None, ge=0)
    total_rooms: int | None = Field(default=None, ge=1)
    is_accessible: bool | None = None
    has_workspace: bool | None = None
    amenities_json: dict[str, Any] | list[Any] | None = None


class RoomTypeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    room_type_id: uuid.UUID
    hotel_id: uuid.UUID
    name: str
    max_adults: int
    max_children: int
    base_price: int
    total_rooms: int
    is_accessible: bool
    has_workspace: bool
    amenities_json: dict[str, Any] | list[Any] | None
    created_at: datetime
    updated_at: datetime | None


class PhysicalRoomCreateRequest(BaseModel):
    room_number: str = Field(min_length=1, max_length=32)
    floor: int | None = None
    is_near_elevator: bool = False


class PhysicalRoomStatusUpdateRequest(BaseModel):
    status: PhysicalRoomStatus
    expected_hotel_id: uuid.UUID | None = None


class PhysicalRoomResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    physical_room_id: uuid.UUID
    room_type_id: uuid.UUID
    room_number: str
    floor: int | None
    is_near_elevator: bool
    status: PhysicalRoomStatus
    created_at: datetime
    updated_at: datetime | None


class InternalHotelPhysicalRoomResponse(BaseModel):
    physical_room_id: uuid.UUID
    room_type_id: uuid.UUID
    room_type_name: str
    base_price: int
    room_number: str
    floor: int | None
    is_near_elevator: bool
    status: PhysicalRoomStatus


class RatePlanCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    target_segment: CustomerSegment | None = None
    price_modifier: int = 0
    is_refundable: bool = True
    free_cancel_hours: int | None = Field(default=None, ge=0)
    cancellation_penalty_rate: Decimal = Field(default=Decimal("0.5000"), ge=Decimal("0.0000"), le=Decimal("1.0000"))
    extra_adult_fee: int = Field(default=0, ge=0)
    extra_child_fee: int = Field(default=0, ge=0)
    late_checkout_policy_json: dict[str, Any] | None = None


class RatePlanUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    target_segment: CustomerSegment | None = None
    price_modifier: int | None = None
    is_refundable: bool | None = None
    free_cancel_hours: int | None = Field(default=None, ge=0)
    cancellation_penalty_rate: Decimal | None = Field(default=None, ge=Decimal("0.0000"), le=Decimal("1.0000"))
    extra_adult_fee: int | None = Field(default=None, ge=0)
    extra_child_fee: int | None = Field(default=None, ge=0)
    late_checkout_policy_json: dict[str, Any] | None = None


class RatePlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rate_plan_id: uuid.UUID
    room_type_id: uuid.UUID
    name: str
    target_segment: CustomerSegment | None
    price_modifier: int
    is_refundable: bool
    free_cancel_hours: int | None
    cancellation_penalty_rate: Decimal
    extra_adult_fee: int
    extra_child_fee: int
    late_checkout_policy_json: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime | None


class CalendarUpsertRangeRequest(BaseModel):
    start_date: date
    end_date: date
    allotment: int = Field(ge=0)
    override_price: int | None = Field(default=None, ge=0)
    is_stop_sell: bool = False


class CalendarDayResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    calendar_id: uuid.UUID
    room_type_id: uuid.UUID
    date: date
    allotment: int
    reserved_count: int
    override_price: int | None
    is_stop_sell: bool
    version: int
    created_at: datetime
    updated_at: datetime | None


class PriceBreakdown(BaseModel):
    nights: int
    room_subtotal: int
    service_charge: int
    vat_amount: int
    total_amount: int


class RatePlanQuote(BaseModel):
    rate_plan_id: uuid.UUID
    name: str
    target_segment: CustomerSegment | None
    is_refundable: bool
    free_cancel_hours: int | None
    extra_adult_fee: int
    extra_child_fee: int
    late_checkout_policy_json: dict[str, Any] | None
    price: PriceBreakdown


class RoomTypeSearchResult(BaseModel):
    room_type_id: uuid.UUID
    name: str
    max_adults: int
    max_children: int
    available_rooms: int
    is_accessible: bool
    has_workspace: bool
    amenities_json: dict[str, Any] | list[Any] | None
    rate_plans: list[RatePlanQuote]


class HotelSearchResult(BaseModel):
    hotel_id: uuid.UUID
    name: str
    city: str
    address: str | None
    star_rating: int | None
    check_in_time: time
    check_out_time: time
    image_urls: list[str] = Field(default_factory=list)
    room_types: list[RoomTypeSearchResult]


class InternalQuoteRequest(BaseModel):
    hotel_id: uuid.UUID
    room_type_id: uuid.UUID
    rate_plan_id: uuid.UUID
    check_in_date: date
    check_out_date: date
    rooms_count: int = Field(ge=1)
    num_adults: int = Field(ge=1)
    num_children: int = Field(default=0, ge=0)


class InternalQuoteResponse(BaseModel):
    hotel_id: uuid.UUID
    room_type_id: uuid.UUID
    rate_plan_id: uuid.UUID
    commission_rate: Decimal
    unit_price_snapshot: int
    policy_snapshot_json: dict[str, Any]
    price: PriceBreakdown


class HoldCreateRequest(BaseModel):
    booking_id: uuid.UUID
    room_type_id: uuid.UUID
    check_in_date: date
    check_out_date: date
    rooms_count: int = Field(ge=1)


class HoldReleaseRequest(BaseModel):
    from_date: date | None = None


class HoldResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    hold_id: uuid.UUID
    booking_id: uuid.UUID
    room_type_id: uuid.UUID
    check_in_date: date
    check_out_date: date
    rooms_count: int
    status: InventoryHoldStatus
    expires_at: datetime
    created_at: datetime
    updated_at: datetime | None


class HotelServiceCreateRequest(BaseModel):
    hotel_id: uuid.UUID | None = None
    category: HotelServiceCategory
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=1000)
    unit_price: int = Field(ge=0)
    is_active: bool = True


class HotelServiceUpdateRequest(BaseModel):
    category: HotelServiceCategory | None = None
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=1000)
    unit_price: int | None = Field(default=None, ge=0)
    is_active: bool | None = None


class HotelServiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    service_id: uuid.UUID
    hotel_id: uuid.UUID
    category: HotelServiceCategory
    name: str
    description: str | None
    unit_price: int
    is_active: bool
    created_at: datetime
    updated_at: datetime | None
