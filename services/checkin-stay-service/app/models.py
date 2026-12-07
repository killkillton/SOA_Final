import enum
import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, DateTime, Enum, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class DepositStatus(str, enum.Enum):
    NONE = "NONE"
    HELD = "HELD"
    REFUNDED = "REFUNDED"
    DEDUCTED = "DEDUCTED"


class FolioStatus(str, enum.Enum):
    OPEN = "OPEN"
    SETTLED = "SETTLED"


class StayStatus(str, enum.Enum):
    WAITING = "WAITING"
    CHECKED_IN = "CHECKED_IN"
    CHECKED_OUT = "CHECKED_OUT"
    CANCELLED = "CANCELLED"
    NO_SHOW = "NO_SHOW"


class IdDocumentType(str, enum.Enum):
    CCCD = "CCCD"
    PASSPORT = "PASSPORT"
    STUDENT_ID = "STUDENT_ID"


class RoomAssignmentReason(str, enum.Enum):
    INITIAL = "INITIAL"
    MAINTENANCE_MOVE = "MAINTENANCE_MOVE"
    UPGRADE = "UPGRADE"


class FolioItemType(str, enum.Enum):
    ROOM_CHARGE = "ROOM_CHARGE"
    SERVICE_CHARGE = "SERVICE_CHARGE"
    VAT = "VAT"
    EXTRA_CHARGE = "EXTRA_CHARGE"
    EARLY_CHECKIN = "EARLY_CHECKIN"
    LATE_CHECKOUT = "LATE_CHECKOUT"
    ONLINE_PAYMENT = "ONLINE_PAYMENT"
    PAYMENT = "PAYMENT"
    ADJUSTMENT = "ADJUSTMENT"


class ResidencyExportFormat(str, enum.Enum):
    CSV = "CSV"
    XLSX = "XLSX"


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


class Stay(TimestampMixin, Base):
    __tablename__ = "stays"

    stay_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    booking_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    booking_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True, nullable=False, index=True)
    hotel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    current_physical_room_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    voucher_qr_code: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True, index=True)
    is_qr_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    qr_invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    incidental_deposit_amount: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    deposit_status: Mapped[DepositStatus] = mapped_column(
        Enum(DepositStatus, name="deposit_status"),
        nullable=False,
        default=DepositStatus.NONE,
    )
    folio_balance_due: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    folio_status: Mapped[FolioStatus] = mapped_column(
        Enum(FolioStatus, name="folio_status"),
        nullable=False,
        default=FolioStatus.OPEN,
    )
    actual_check_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_check_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[StayStatus] = mapped_column(
        Enum(StayStatus, name="stay_status"),
        nullable=False,
        default=StayStatus.WAITING,
    )
    handled_by_staff_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class GuestProfile(TimestampMixin, Base):
    __tablename__ = "guest_profiles"

    guest_profile_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    id_document_type: Mapped[IdDocumentType | None] = mapped_column(
        Enum(IdDocumentType, name="id_document_type"),
        nullable=True,
    )
    id_document_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    id_document_masked: Mapped[str | None] = mapped_column(String(64), nullable=True)
    id_document_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    nationality: Mapped[str | None] = mapped_column(String(100), nullable=True)


class StayGuest(TimestampMixin, Base):
    __tablename__ = "stay_guests"

    stay_guest_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    stay_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stays.stay_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    guest_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("guest_profiles.guest_profile_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    id_document_type: Mapped[IdDocumentType] = mapped_column(
        Enum(IdDocumentType, name="id_document_type"),
        nullable=False,
    )
    id_document_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    id_document_masked: Mapped[str] = mapped_column(String(64), nullable=False)
    nationality: Mapped[str] = mapped_column(String(100), nullable=False)
    is_primary_guest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    residence_declared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StayRoomAssignment(TimestampMixin, Base):
    __tablename__ = "stay_room_assignments"

    assignment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    stay_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stays.stay_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    physical_room_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    assigned_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    assigned_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reason: Mapped[RoomAssignmentReason] = mapped_column(
        Enum(RoomAssignmentReason, name="room_assignment_reason"),
        nullable=False,
    )


class FolioItem(Base):
    __tablename__ = "folio_items"

    folio_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    stay_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stays.stay_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_type: Mapped[FolioItemType] = mapped_column(
        Enum(FolioItemType, name="folio_item_type"),
        nullable=False,
    )
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_by_staff_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class ResidencyExportLog(Base):
    __tablename__ = "residency_export_logs"

    export_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    hotel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    exported_by_staff_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    date_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    file_format: Mapped[ResidencyExportFormat] = mapped_column(
        Enum(ResidencyExportFormat, name="residency_export_format"),
        nullable=False,
    )
    guest_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    exported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
