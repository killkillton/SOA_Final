import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models import (
    PaymentGateway,
    PaymentStage,
    PaymentStatus,
    PayoutStatus,
    RefundStatus,
    VatInvoiceStatus,
    VatIssuerType,
)


class PaymentOtpRequest(BaseModel):
    booking_id: uuid.UUID


class PaymentOtpResponse(BaseModel):
    booking_id: uuid.UUID
    expires_in_seconds: int
    dev_otp_code: str | None = None


class PaymentInitRequest(BaseModel):
    booking_id: uuid.UUID
    payment_stage: PaymentStage
    gateway: PaymentGateway
    amount: int | None = Field(default=None, ge=1)
    otp_code: str | None = Field(default=None, min_length=6, max_length=6)


class PaymentInitResponse(BaseModel):
    payment_id: uuid.UUID
    booking_id: uuid.UUID
    amount: int
    commission_amount: int
    hotel_payout_amount: int
    gateway: PaymentGateway
    status: PaymentStatus
    payment_url: str | None
    dev_webhook_signature: str


class VnpayCreateUrlRequest(BaseModel):
    order_id: uuid.UUID | None = None
    booking_id: uuid.UUID | None = None
    payment_stage: PaymentStage = PaymentStage.FULL
    amount: int | None = Field(default=None, ge=1)
    otp_code: str | None = Field(default=None, min_length=6, max_length=6)
    order_info: str | None = Field(default=None, max_length=255)
    bank_code: str | None = Field(default=None, max_length=32)


class VnpayCreateUrlResponse(BaseModel):
    payment_id: uuid.UUID
    booking_id: uuid.UUID
    vnp_txn_ref: str
    amount: int
    status: PaymentStatus
    payment_url: str


class VnpayReturnResponse(BaseModel):
    verified: bool
    status: str
    payment_status: PaymentStatus
    payment_id: uuid.UUID
    booking_id: uuid.UUID
    vnp_txn_ref: str
    vnp_transaction_no: str | None = None
    vnp_response_code: str
    vnp_transaction_status: str
    amount: int
    already_processed: bool = False
    message: str


class PaymentWebhookRequest(BaseModel):
    payment_id: uuid.UUID
    gateway_txn_id: str = Field(min_length=1, max_length=128)
    amount: int = Field(ge=1)
    status: str = Field(default="SUCCESS")


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    payment_id: uuid.UUID
    booking_id: uuid.UUID
    hotel_id: uuid.UUID
    payout_id: uuid.UUID | None
    payment_stage: PaymentStage
    gateway: PaymentGateway
    gateway_txn_id: str | None
    amount: int
    commission_rate_snapshot: Decimal
    commission_amount: int
    hotel_payout_amount: int
    is_disputed: bool
    status: PaymentStatus
    paid_at: datetime | None
    created_at: datetime
    updated_at: datetime | None


class InternalExtraChargePaymentRequest(BaseModel):
    booking_id: uuid.UUID
    hotel_id: uuid.UUID
    amount: int = Field(ge=1)
    gateway: PaymentGateway = PaymentGateway.CASH


class InternalRefundRequest(BaseModel):
    booking_id: uuid.UUID
    refund_amount: int = Field(ge=1)
    reason: str | None = None
    simulate_gateway_failure: bool = False


class CancelSettlementRequest(BaseModel):
    booking_id: uuid.UUID
    refund_amount: int = Field(default=0, ge=0)
    retained_penalty_amount: int = Field(default=0, ge=0)
    reason: str | None = None
    simulate_gateway_failure: bool = False


class CancelSettlementResponse(BaseModel):
    booking_id: uuid.UUID
    refund_id: uuid.UUID | None = None
    refund_status: RefundStatus | None = None
    refund_amount: int = 0
    adjusted_commission_amount: int = 0
    adjusted_hotel_payout_amount: int = 0
    voided_vat_invoice_ids: list[uuid.UUID] = []


class ModifySettlementRequest(BaseModel):
    booking_id: uuid.UUID
    new_room_subtotal: int = Field(ge=0)
    new_service_charge: int = Field(ge=0)
    new_vat_amount: int = Field(ge=0)
    new_total_amount: int = Field(ge=0)
    refund_amount: int = Field(default=0, ge=0)
    reason: str | None = None
    simulate_gateway_failure: bool = False


class ManualRefundCompleteRequest(BaseModel):
    gateway_refund_id: str = Field(min_length=2, max_length=128)
    note: str | None = None


class RefundResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    refund_id: uuid.UUID
    payment_id: uuid.UUID
    booking_id: uuid.UUID
    gateway: PaymentGateway | None = None
    gateway_refund_id: str | None = None
    refund_amount: int
    reason: str | None
    status: RefundStatus
    retry_count: int = 0
    last_error: str | None = None
    processed_by_user_id: uuid.UUID | None = None
    refunded_at: datetime | None
    created_at: datetime
    updated_at: datetime | None


class VatRegisterRequest(BaseModel):
    booking_id: uuid.UUID
    buyer_name: str = Field(min_length=1, max_length=255)
    buyer_tax_code: str = Field(min_length=1, max_length=64)
    buyer_address: str = Field(min_length=1, max_length=500)
    receiver_email: EmailStr


class InternalVatRegisterRequest(VatRegisterRequest):
    subtotal_amount: int = Field(ge=0)
    vat_amount: int = Field(ge=0)
    total_amount: int = Field(ge=0)


class VatIssueRequest(BaseModel):
    extra_subtotal: int = Field(default=0, ge=0)
    extra_vat_amount: int = Field(default=0, ge=0)


class VatInvoiceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    invoice_id: uuid.UUID
    issuer_type: VatIssuerType
    booking_id: uuid.UUID | None
    payout_id: uuid.UUID | None
    buyer_name: str
    buyer_tax_code: str
    buyer_address: str
    receiver_email: str
    subtotal_amount: int
    vat_amount: int
    total_amount: int
    status: VatInvoiceStatus
    issued_at: datetime | None
    created_at: datetime
    updated_at: datetime | None


class DisputeUpdateRequest(BaseModel):
    is_disputed: bool


class PayoutOtpRequest(BaseModel):
    hotel_id: uuid.UUID


class PayoutOtpResponse(BaseModel):
    hotel_id: uuid.UUID
    expires_in_seconds: int
    dev_otp_code: str


class PayoutSettleRequest(BaseModel):
    hotel_id: uuid.UUID
    period_start: date
    period_end: date
    otp_code: str | None = Field(default=None, min_length=6, max_length=6)
    transfer_reference: str | None = Field(default=None, max_length=128)
    bank_name: str | None = Field(default=None, max_length=128)
    bank_account_number: str | None = Field(default=None, max_length=64)
    transfer_note: str | None = None
    create_as_pending: bool = False


class PayoutConfirmTransferRequest(BaseModel):
    otp_code: str = Field(min_length=6, max_length=6)
    transfer_reference: str = Field(min_length=3, max_length=128)
    bank_name: str | None = Field(default=None, max_length=128)
    bank_account_number: str | None = Field(default=None, max_length=64)
    transfer_note: str | None = None


class PayoutBatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    payout_id: uuid.UUID
    hotel_id: uuid.UUID
    period_start: date
    period_end: date
    total_gross_amount: int
    total_commission: int
    net_payout_amount: int
    status: PayoutStatus
    transfer_reference: str | None = None
    bank_name: str | None = None
    bank_account_number: str | None = None
    transfer_note: str | None = None
    approved_by_user_id: uuid.UUID | None = None
    settled_at: datetime | None
    created_at: datetime
    updated_at: datetime | None


class RevenueReportResponse(BaseModel):
    hotel_id: uuid.UUID
    total_gross_amount: int
    total_commission: int
    net_hotel_payout: int
    unsettled_amount: int
    settled_amount: int
    disputed_amount: int
