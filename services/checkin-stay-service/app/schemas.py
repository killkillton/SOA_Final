import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models import (
    DepositStatus,
    FolioItemType,
    FolioStatus,
    IdDocumentType,
    RoomAssignmentReason,
    StayStatus,
)


class StayCreateInternalRequest(BaseModel):
    booking_id: uuid.UUID
    booking_item_id: uuid.UUID
    hotel_id: uuid.UUID


class StayGuestInput(BaseModel):
    full_name: str = Field(min_length=1, max_length=255)
    id_document_type: IdDocumentType
    id_document_number: str = Field(min_length=3, max_length=64)
    nationality: str = Field(min_length=2, max_length=100)
    is_primary_guest: bool = False


class StayCheckInRequest(BaseModel):
    physical_room_id: uuid.UUID
    incidental_deposit_amount: int = Field(default=0, ge=0)
    guests: list[StayGuestInput] = Field(min_length=1)


class StayMoveRoomRequest(BaseModel):
    new_physical_room_id: uuid.UUID
    reason: RoomAssignmentReason = RoomAssignmentReason.MAINTENANCE_MOVE
    old_room_status: str = Field(default="MAINTENANCE")


class FolioItemCreateRequest(BaseModel):
    item_type: FolioItemType
    description: str = Field(min_length=1, max_length=255)
    amount: int
    record_payment: bool = False
    gateway: str = Field(default="CASH")


class SettleDepositRequest(BaseModel):
    action: str = Field(pattern="^(REFUND|DEDUCT)$")
    deducted_amount: int = Field(default=0, ge=0)


class StayGuestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    stay_guest_id: uuid.UUID
    stay_id: uuid.UUID
    full_name: str
    id_document_type: IdDocumentType
    id_document_masked: str
    nationality: str
    is_primary_guest: bool
    residence_declared_at: datetime | None
    created_at: datetime
    updated_at: datetime | None


class StayRoomAssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    assignment_id: uuid.UUID
    stay_id: uuid.UUID
    physical_room_id: uuid.UUID
    assigned_from: datetime
    assigned_to: datetime | None
    reason: RoomAssignmentReason
    created_at: datetime
    updated_at: datetime | None


class FolioItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    folio_item_id: uuid.UUID
    stay_id: uuid.UUID
    item_type: FolioItemType
    description: str
    amount: int
    payment_id: uuid.UUID | None
    created_by_staff_id: uuid.UUID | None
    created_at: datetime


class StayResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    stay_id: uuid.UUID
    booking_id: uuid.UUID
    booking_item_id: uuid.UUID
    hotel_id: uuid.UUID
    current_physical_room_id: uuid.UUID | None
    voucher_qr_code: str | None
    is_qr_valid: bool = True
    qr_invalidated_at: datetime | None = None
    cancelled_at: datetime | None = None
    incidental_deposit_amount: int
    deposit_status: DepositStatus
    folio_balance_due: int
    folio_status: FolioStatus
    actual_check_in_at: datetime | None
    actual_check_out_at: datetime | None
    status: StayStatus
    handled_by_staff_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime | None
    booking_status: str | None = None
    can_check_in: bool = False
    check_in_block_reason: str | None = None
    guests: list[StayGuestResponse] = []
    assignments: list[StayRoomAssignmentResponse] = []
    folio_items: list[FolioItemResponse] = []


class StayInvalidateRequest(BaseModel):
    reason_status: Literal["CANCELLED", "NO_SHOW"] = "CANCELLED"


class CheckOutRequest(BaseModel):
    waive_late_fee: bool = False
    waive_reason: str | None = None


class CheckoutPreviewResponse(BaseModel):
    stay_id: uuid.UUID
    folio_balance_due: int
    deposit_status: DepositStatus
    incidental_deposit_amount: int
    calculated_late_checkout_fee: int
    late_checkout_reason: str | None = None
    total_due_with_late_fee: int
    can_checkout: bool
    block_reasons: list[str] = []
