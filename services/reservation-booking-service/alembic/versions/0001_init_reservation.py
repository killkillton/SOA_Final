from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_init_reservation"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# create_type=False prevents op.create_table from re-creating enums already created via checkfirst=True.
booking_source_enum = postgresql.ENUM("ONLINE", "WALK_IN", name="booking_source", create_type=False)
booking_status_enum = postgresql.ENUM(
    "PENDING_PAYMENT",
    "CONFIRMED",
    "PARTIALLY_PAID",
    "EXPIRED",
    "CANCELLED",
    "COMPLETED",
    "NO_SHOW",
    "OVERPAID_CONFLICT",
    name="booking_status",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    booking_source_enum.create(bind, checkfirst=True)
    booking_status_enum.create(bind, checkfirst=True)

    op.create_table(
        "bookings",
        sa.Column("booking_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("booking_code", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("source", booking_source_enum, nullable=False, server_default=sa.text("'ONLINE'")),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("hotel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("primary_guest_name", sa.String(length=255), nullable=False),
        sa.Column("primary_guest_phone", sa.String(length=32), nullable=False),
        sa.Column("primary_guest_email", sa.String(length=255), nullable=True),
        sa.Column("check_in_date", sa.Date(), nullable=False),
        sa.Column("check_out_date", sa.Date(), nullable=False),
        sa.Column("room_subtotal", sa.BigInteger(), nullable=False),
        sa.Column("service_charge", sa.BigInteger(), nullable=False),
        sa.Column("vat_amount", sa.BigInteger(), nullable=False),
        sa.Column("total_amount", sa.BigInteger(), nullable=False),
        sa.Column("paid_amount", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("special_requests", sa.Text(), nullable=True),
        sa.Column("require_vat_invoice", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", booking_status_enum, nullable=False, server_default=sa.text("'PENDING_PAYMENT'")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_bookings_booking_code", "bookings", ["booking_code"], unique=True)
    op.create_index("ix_bookings_idempotency_key", "bookings", ["idempotency_key"], unique=True)
    op.create_index("ix_bookings_customer_id", "bookings", ["customer_id"], unique=False)
    op.create_index("ix_bookings_hotel_id", "bookings", ["hotel_id"], unique=False)

    op.create_table(
        "booking_items",
        sa.Column("item_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "booking_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("bookings.booking_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("room_type_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rate_plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rooms_count", sa.Integer(), nullable=False),
        sa.Column("num_adults", sa.Integer(), nullable=False),
        sa.Column("num_children", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("unit_price_snapshot", sa.BigInteger(), nullable=False),
        sa.Column("policy_snapshot_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("subtotal", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_booking_items_booking_id", "booking_items", ["booking_id"], unique=False)

    op.create_table(
        "booking_logs",
        sa.Column("log_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "booking_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("bookings.booking_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("old_status", booking_status_enum, nullable=True),
        sa.Column("new_status", booking_status_enum, nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("changed_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_booking_logs_booking_id", "booking_logs", ["booking_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_booking_logs_booking_id", table_name="booking_logs")
    op.drop_table("booking_logs")

    op.drop_index("ix_booking_items_booking_id", table_name="booking_items")
    op.drop_table("booking_items")

    op.drop_index("ix_bookings_hotel_id", table_name="bookings")
    op.drop_index("ix_bookings_customer_id", table_name="bookings")
    op.drop_index("ix_bookings_idempotency_key", table_name="bookings")
    op.drop_index("ix_bookings_booking_code", table_name="bookings")
    op.drop_table("bookings")

    bind = op.get_bind()
    booking_status_enum.drop(bind, checkfirst=True)
    booking_source_enum.drop(bind, checkfirst=True)
