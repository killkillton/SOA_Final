import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Enum, ForeignKey, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class PayoutStatus(str, enum.Enum):
    PENDING = "PENDING"
    SETTLED = "SETTLED"


class PaymentStage(str, enum.Enum):
    DEPOSIT = "DEPOSIT"
    BALANCE = "BALANCE"
    FULL = "FULL"
    EXTRA_CHARGE = "EXTRA_CHARGE"


class PaymentGateway(str, enum.Enum):
    VNPAY = "VNPAY"
    MOMO = "MOMO"
    CASH = "CASH"


class PaymentStatus(str, enum.Enum):
    PENDING = "PENDING"
    PAID = "PAID"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"


class RefundStatus(str, enum.Enum):
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class VatIssuerType(str, enum.Enum):
    HOTEL_TO_CUSTOMER = "HOTEL_TO_CUSTOMER"
    PLATFORM_TO_HOTEL = "PLATFORM_TO_HOTEL"


class VatInvoiceStatus(str, enum.Enum):
    REGISTERED = "REGISTERED"
    ISSUED = "ISSUED"
    VOID = "VOID"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        onupdate=func.now(),
    )


class PayoutBatch(TimestampMixin, Base):
    __tablename__ = "payout_batches"

    payout_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    hotel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    total_gross_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_commission: Mapped[int] = mapped_column(BigInteger, nullable=False)
    net_payout_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[PayoutStatus] = mapped_column(
        Enum(PayoutStatus, name="payout_status"),
        nullable=False,
        default=PayoutStatus.PENDING,
    )
    transfer_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    bank_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    bank_account_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    transfer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Payment(TimestampMixin, Base):
    __tablename__ = "payments"

    payment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    booking_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    hotel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    payout_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payout_batches.payout_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    payment_stage: Mapped[PaymentStage] = mapped_column(
        Enum(PaymentStage, name="payment_stage"),
        nullable=False,
    )
    gateway: Mapped[PaymentGateway] = mapped_column(
        Enum(PaymentGateway, name="payment_gateway"),
        nullable=False,
    )
    gateway_txn_id: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True, index=True)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    commission_rate_snapshot: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    commission_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    hotel_payout_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    is_disputed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, name="payment_status"),
        nullable=False,
        default=PaymentStatus.PENDING,
    )
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VatInvoice(TimestampMixin, Base):
    __tablename__ = "vat_invoices"

    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    issuer_type: Mapped[VatIssuerType] = mapped_column(
        Enum(VatIssuerType, name="vat_issuer_type"),
        nullable=False,
    )
    booking_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    payout_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payout_batches.payout_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    buyer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    buyer_tax_code: Mapped[str] = mapped_column(String(64), nullable=False)
    buyer_address: Mapped[str] = mapped_column(String(500), nullable=False)
    receiver_email: Mapped[str] = mapped_column(String(255), nullable=False)
    subtotal_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vat_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[VatInvoiceStatus] = mapped_column(
        Enum(VatInvoiceStatus, name="vat_invoice_status"),
        nullable=False,
        default=VatInvoiceStatus.REGISTERED,
    )
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Refund(TimestampMixin, Base):
    __tablename__ = "refunds"

    refund_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    payment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payments.payment_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    booking_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    gateway: Mapped[PaymentGateway | None] = mapped_column(
        Enum(PaymentGateway, name="payment_gateway"),
        nullable=True,
    )
    gateway_refund_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    refund_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[RefundStatus] = mapped_column(
        Enum(RefundStatus, name="refund_status"),
        nullable=False,
        default=RefundStatus.PROCESSING,
    )
    retry_count: Mapped[int] = mapped_column(nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
