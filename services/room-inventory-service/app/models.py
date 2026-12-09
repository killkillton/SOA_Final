import enum
import uuid
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class HotelStatus(str, enum.Enum):
    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"


class PhysicalRoomStatus(str, enum.Enum):
    AVAILABLE = "AVAILABLE"
    OCCUPIED = "OCCUPIED"
    CLEANING = "CLEANING"
    MAINTENANCE = "MAINTENANCE"


class CustomerSegment(str, enum.Enum):
    STUDENT = "STUDENT"
    BUSINESS = "BUSINESS"
    SENIOR = "SENIOR"


class InventoryHoldStatus(str, enum.Enum):
    HELD = "HELD"
    CONFIRMED = "CONFIRMED"
    RELEASED = "RELEASED"
    EXPIRED = "EXPIRED"


class HotelServiceCategory(str, enum.Enum):
    DINING = "DINING"
    TRANSPORT = "TRANSPORT"
    LAUNDRY = "LAUNDRY"
    OTHER = "OTHER"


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


class Hotel(TimestampMixin, Base):
    __tablename__ = "hotels"

    hotel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    partner_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    tax_code: Mapped[str] = mapped_column(String(64), nullable=False)
    city: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    star_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    check_in_time: Mapped[time] = mapped_column(Time, nullable=False, default=time(14, 0))
    check_out_time: Mapped[time] = mapped_column(Time, nullable=False, default=time(12, 0))
    commission_rate: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False, default=Decimal("0.1500"))
    vat_rate: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)
    status: Mapped[HotelStatus] = mapped_column(
        Enum(HotelStatus, name="hotel_status"),
        nullable=False,
        default=HotelStatus.PENDING,
    )
    image_urls: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'"),
    )


class RoomType(TimestampMixin, Base):
    __tablename__ = "room_types"

    room_type_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    hotel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hotels.hotel_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    max_adults: Mapped[int] = mapped_column(Integer, nullable=False)
    max_children: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    base_price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_rooms: Mapped[int] = mapped_column(Integer, nullable=False)
    is_accessible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    has_workspace: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    amenities_json: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)


class PhysicalRoom(TimestampMixin, Base):
    __tablename__ = "physical_rooms"
    __table_args__ = (UniqueConstraint("room_type_id", "room_number", name="uq_physical_rooms_type_number"),)

    physical_room_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    room_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("room_types.room_type_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    room_number: Mapped[str] = mapped_column(String(32), nullable=False)
    floor: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_near_elevator: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[PhysicalRoomStatus] = mapped_column(
        Enum(PhysicalRoomStatus, name="physical_room_status"),
        nullable=False,
        default=PhysicalRoomStatus.AVAILABLE,
    )


class RatePlan(TimestampMixin, Base):
    __tablename__ = "rate_plans"

    rate_plan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    room_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("room_types.room_type_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    target_segment: Mapped[CustomerSegment | None] = mapped_column(
        Enum(CustomerSegment, name="customer_segment"),
        nullable=True,
    )
    price_modifier: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    is_refundable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    free_cancel_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cancellation_penalty_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 4),
        nullable=False,
        default=Decimal("0.5000"),
    )
    extra_adult_fee: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    extra_child_fee: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    late_checkout_policy_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


class RoomInventoryCalendar(TimestampMixin, Base):
    __tablename__ = "room_inventory_calendar"
    __table_args__ = (
        UniqueConstraint("room_type_id", "date", name="uq_calendar_room_type_date"),
        CheckConstraint("reserved_count >= 0 AND reserved_count <= allotment", name="ck_calendar_reserved_bounds"),
    )

    calendar_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    room_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("room_types.room_type_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    allotment: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    override_price: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    is_stop_sell: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class InventoryHold(TimestampMixin, Base):
    __tablename__ = "inventory_holds"

    hold_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    booking_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    room_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("room_types.room_type_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    check_in_date: Mapped[date] = mapped_column(Date, nullable=False)
    check_out_date: Mapped[date] = mapped_column(Date, nullable=False)
    rooms_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[InventoryHoldStatus] = mapped_column(
        Enum(InventoryHoldStatus, name="inventory_hold_status"),
        nullable=False,
        default=InventoryHoldStatus.HELD,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class HotelService(TimestampMixin, Base):
    __tablename__ = "hotel_services"
    __table_args__ = (
        CheckConstraint("unit_price >= 0", name="ck_hotel_services_unit_price_nonneg"),
    )

    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    hotel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hotels.hotel_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category: Mapped[HotelServiceCategory] = mapped_column(
        Enum(HotelServiceCategory, name="hotel_service_category"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    unit_price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
