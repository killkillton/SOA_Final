from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_init_room_inventory"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# create_type=False prevents op.create_table from re-creating enums already created via checkfirst=True.
hotel_status_enum = postgresql.ENUM("PENDING", "ACTIVE", "SUSPENDED", name="hotel_status", create_type=False)
physical_room_status_enum = postgresql.ENUM(
    "AVAILABLE",
    "OCCUPIED",
    "CLEANING",
    "MAINTENANCE",
    name="physical_room_status",
    create_type=False,
)
customer_segment_enum = postgresql.ENUM("STUDENT", "BUSINESS", "SENIOR", name="customer_segment", create_type=False)
inventory_hold_status_enum = postgresql.ENUM(
    "HELD",
    "CONFIRMED",
    "RELEASED",
    "EXPIRED",
    name="inventory_hold_status",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    hotel_status_enum.create(bind, checkfirst=True)
    physical_room_status_enum.create(bind, checkfirst=True)
    customer_segment_enum.create(bind, checkfirst=True)
    inventory_hold_status_enum.create(bind, checkfirst=True)

    op.create_table(
        "hotels",
        sa.Column("hotel_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("partner_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("tax_code", sa.String(length=64), nullable=False),
        sa.Column("city", sa.String(length=120), nullable=False),
        sa.Column("address", sa.String(length=500), nullable=True),
        sa.Column("star_rating", sa.Integer(), nullable=True),
        sa.Column("check_in_time", sa.Time(), nullable=False, server_default=sa.text("'14:00:00'")),
        sa.Column("check_out_time", sa.Time(), nullable=False, server_default=sa.text("'12:00:00'")),
        sa.Column("commission_rate", sa.Numeric(precision=5, scale=4), nullable=False, server_default=sa.text("0.1500")),
        sa.Column("status", hotel_status_enum, nullable=False, server_default=sa.text("'PENDING'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_hotels_partner_user_id", "hotels", ["partner_user_id"], unique=False)
    op.create_index("ix_hotels_city", "hotels", ["city"], unique=False)

    op.create_table(
        "room_types",
        sa.Column("room_type_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "hotel_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("hotels.hotel_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("max_adults", sa.Integer(), nullable=False),
        sa.Column("max_children", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("base_price", sa.BigInteger(), nullable=False),
        sa.Column("total_rooms", sa.Integer(), nullable=False),
        sa.Column("is_accessible", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("has_workspace", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("amenities_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_room_types_hotel_id", "room_types", ["hotel_id"], unique=False)

    op.create_table(
        "physical_rooms",
        sa.Column("physical_room_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "room_type_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("room_types.room_type_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("room_number", sa.String(length=32), nullable=False),
        sa.Column("floor", sa.Integer(), nullable=True),
        sa.Column("is_near_elevator", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", physical_room_status_enum, nullable=False, server_default=sa.text("'AVAILABLE'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("room_type_id", "room_number", name="uq_physical_rooms_type_number"),
    )
    op.create_index("ix_physical_rooms_room_type_id", "physical_rooms", ["room_type_id"], unique=False)

    op.create_table(
        "rate_plans",
        sa.Column("rate_plan_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "room_type_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("room_types.room_type_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("target_segment", customer_segment_enum, nullable=True),
        sa.Column("price_modifier", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_refundable", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("free_cancel_hours", sa.Integer(), nullable=True),
        sa.Column("extra_adult_fee", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("extra_child_fee", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("late_checkout_policy_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_rate_plans_room_type_id", "rate_plans", ["room_type_id"], unique=False)

    op.create_table(
        "room_inventory_calendar",
        sa.Column("calendar_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "room_type_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("room_types.room_type_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("allotment", sa.Integer(), nullable=False),
        sa.Column("reserved_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("override_price", sa.BigInteger(), nullable=True),
        sa.Column("is_stop_sell", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("room_type_id", "date", name="uq_calendar_room_type_date"),
        sa.CheckConstraint("reserved_count >= 0 AND reserved_count <= allotment", name="ck_calendar_reserved_bounds"),
    )
    op.create_index("ix_room_inventory_calendar_room_type_id", "room_inventory_calendar", ["room_type_id"], unique=False)

    op.create_table(
        "inventory_holds",
        sa.Column("hold_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("booking_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "room_type_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("room_types.room_type_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("check_in_date", sa.Date(), nullable=False),
        sa.Column("check_out_date", sa.Date(), nullable=False),
        sa.Column("rooms_count", sa.Integer(), nullable=False),
        sa.Column("status", inventory_hold_status_enum, nullable=False, server_default=sa.text("'HELD'")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_inventory_holds_booking_id", "inventory_holds", ["booking_id"], unique=False)
    op.create_index("ix_inventory_holds_room_type_id", "inventory_holds", ["room_type_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_inventory_holds_room_type_id", table_name="inventory_holds")
    op.drop_index("ix_inventory_holds_booking_id", table_name="inventory_holds")
    op.drop_table("inventory_holds")

    op.drop_index("ix_room_inventory_calendar_room_type_id", table_name="room_inventory_calendar")
    op.drop_table("room_inventory_calendar")

    op.drop_index("ix_rate_plans_room_type_id", table_name="rate_plans")
    op.drop_table("rate_plans")

    op.drop_index("ix_physical_rooms_room_type_id", table_name="physical_rooms")
    op.drop_table("physical_rooms")

    op.drop_index("ix_room_types_hotel_id", table_name="room_types")
    op.drop_table("room_types")

    op.drop_index("ix_hotels_city", table_name="hotels")
    op.drop_index("ix_hotels_partner_user_id", table_name="hotels")
    op.drop_table("hotels")

    bind = op.get_bind()
    inventory_hold_status_enum.drop(bind, checkfirst=True)
    customer_segment_enum.drop(bind, checkfirst=True)
    physical_room_status_enum.drop(bind, checkfirst=True)
    hotel_status_enum.drop(bind, checkfirst=True)
