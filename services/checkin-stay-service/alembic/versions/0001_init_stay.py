from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_init_stay"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# create_type=False prevents op.create_table from re-creating enums already created via checkfirst=True.
deposit_status_enum = postgresql.ENUM("NONE", "HELD", "REFUNDED", "DEDUCTED", name="deposit_status", create_type=False)
folio_status_enum = postgresql.ENUM("OPEN", "SETTLED", name="folio_status", create_type=False)
stay_status_enum = postgresql.ENUM("WAITING", "CHECKED_IN", "CHECKED_OUT", name="stay_status", create_type=False)
id_document_type_enum = postgresql.ENUM("CCCD", "PASSPORT", "STUDENT_ID", name="id_document_type", create_type=False)
room_assignment_reason_enum = postgresql.ENUM(
    "INITIAL",
    "MAINTENANCE_MOVE",
    "UPGRADE",
    name="room_assignment_reason",
    create_type=False,
)
folio_item_type_enum = postgresql.ENUM(
    "ROOM_CHARGE",
    "SERVICE_FEE",
    "VAT",
    "MINIBAR",
    "LAUNDRY",
    "LATE_CHECKOUT",
    "EARLY_CHECKIN",
    "DAMAGE",
    "PAYMENT",
    "ADJUSTMENT",
    name="folio_item_type",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    for enum_type in (
        deposit_status_enum,
        folio_status_enum,
        stay_status_enum,
        id_document_type_enum,
        room_assignment_reason_enum,
        folio_item_type_enum,
    ):
        enum_type.create(bind, checkfirst=True)

    op.create_table(
        "stays",
        sa.Column("stay_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("booking_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("booking_item_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("hotel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("current_physical_room_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("voucher_qr_code", sa.String(length=128), nullable=True),
        sa.Column("incidental_deposit_amount", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("deposit_status", deposit_status_enum, nullable=False, server_default=sa.text("'NONE'")),
        sa.Column("folio_balance_due", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("folio_status", folio_status_enum, nullable=False, server_default=sa.text("'OPEN'")),
        sa.Column("actual_check_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_check_out_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", stay_status_enum, nullable=False, server_default=sa.text("'WAITING'")),
        sa.Column("handled_by_staff_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_stays_booking_id", "stays", ["booking_id"], unique=False)
    op.create_index("ix_stays_booking_item_id", "stays", ["booking_item_id"], unique=True)
    op.create_index("ix_stays_hotel_id", "stays", ["hotel_id"], unique=False)
    op.create_index("ix_stays_voucher_qr_code", "stays", ["voucher_qr_code"], unique=True)

    op.create_table(
        "stay_guests",
        sa.Column("stay_guest_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "stay_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stays.stay_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("id_document_type", id_document_type_enum, nullable=False),
        sa.Column("id_document_encrypted", sa.Text(), nullable=False),
        sa.Column("id_document_masked", sa.String(length=64), nullable=False),
        sa.Column("nationality", sa.String(length=100), nullable=False),
        sa.Column("is_primary_guest", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("residence_declared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_stay_guests_stay_id", "stay_guests", ["stay_id"], unique=False)

    op.create_table(
        "stay_room_assignments",
        sa.Column("assignment_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "stay_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stays.stay_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("physical_room_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assigned_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("assigned_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reason", room_assignment_reason_enum, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_stay_room_assignments_stay_id", "stay_room_assignments", ["stay_id"], unique=False)

    op.create_table(
        "folio_items",
        sa.Column("folio_item_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "stay_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stays.stay_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("item_type", folio_item_type_enum, nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("payment_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by_staff_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_folio_items_stay_id", "folio_items", ["stay_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_folio_items_stay_id", table_name="folio_items")
    op.drop_table("folio_items")

    op.drop_index("ix_stay_room_assignments_stay_id", table_name="stay_room_assignments")
    op.drop_table("stay_room_assignments")

    op.drop_index("ix_stay_guests_stay_id", table_name="stay_guests")
    op.drop_table("stay_guests")

    op.drop_index("ix_stays_voucher_qr_code", table_name="stays")
    op.drop_index("ix_stays_hotel_id", table_name="stays")
    op.drop_index("ix_stays_booking_item_id", table_name="stays")
    op.drop_index("ix_stays_booking_id", table_name="stays")
    op.drop_table("stays")

    bind = op.get_bind()
    for enum_type in (
        folio_item_type_enum,
        room_assignment_reason_enum,
        id_document_type_enum,
        stay_status_enum,
        folio_status_enum,
        deposit_status_enum,
    ):
        enum_type.drop(bind, checkfirst=True)
