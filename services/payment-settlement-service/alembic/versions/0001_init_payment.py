from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_init_payment"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# create_type=False prevents op.create_table from re-creating enums already created via checkfirst=True.
payout_status_enum = postgresql.ENUM("PENDING", "SETTLED", name="payout_status", create_type=False)
payment_stage_enum = postgresql.ENUM(
    "DEPOSIT",
    "BALANCE",
    "FULL",
    "EXTRA_CHARGE",
    name="payment_stage",
    create_type=False,
)
payment_gateway_enum = postgresql.ENUM("VNPAY", "MOMO", "CASH", name="payment_gateway", create_type=False)
payment_status_enum = postgresql.ENUM("PENDING", "PAID", "REFUNDED", name="payment_status", create_type=False)
refund_status_enum = postgresql.ENUM("PROCESSING", "COMPLETED", "FAILED", name="refund_status", create_type=False)
vat_issuer_type_enum = postgresql.ENUM(
    "HOTEL_TO_CUSTOMER",
    "PLATFORM_TO_HOTEL",
    name="vat_issuer_type",
    create_type=False,
)
vat_invoice_status_enum = postgresql.ENUM("REGISTERED", "ISSUED", name="vat_invoice_status", create_type=False)


def upgrade() -> None:
    bind = op.get_bind()
    for enum_type in (
        payout_status_enum,
        payment_stage_enum,
        payment_gateway_enum,
        payment_status_enum,
        refund_status_enum,
        vat_issuer_type_enum,
        vat_invoice_status_enum,
    ):
        enum_type.create(bind, checkfirst=True)

    op.create_table(
        "payout_batches",
        sa.Column("payout_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("hotel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("total_gross_amount", sa.BigInteger(), nullable=False),
        sa.Column("total_commission", sa.BigInteger(), nullable=False),
        sa.Column("net_payout_amount", sa.BigInteger(), nullable=False),
        sa.Column("status", payout_status_enum, nullable=False, server_default=sa.text("'PENDING'")),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_payout_batches_hotel_id", "payout_batches", ["hotel_id"], unique=False)

    op.create_table(
        "payments",
        sa.Column("payment_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("booking_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("hotel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "payout_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payout_batches.payout_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("payment_stage", payment_stage_enum, nullable=False),
        sa.Column("gateway", payment_gateway_enum, nullable=False),
        sa.Column("gateway_txn_id", sa.String(length=128), nullable=True),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("commission_rate_snapshot", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("commission_amount", sa.BigInteger(), nullable=False),
        sa.Column("hotel_payout_amount", sa.BigInteger(), nullable=False),
        sa.Column("is_disputed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", payment_status_enum, nullable=False, server_default=sa.text("'PENDING'")),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_payments_booking_id", "payments", ["booking_id"], unique=False)
    op.create_index("ix_payments_hotel_id", "payments", ["hotel_id"], unique=False)
    op.create_index("ix_payments_payout_id", "payments", ["payout_id"], unique=False)
    op.create_index("ix_payments_gateway_txn_id", "payments", ["gateway_txn_id"], unique=True)

    op.create_table(
        "vat_invoices",
        sa.Column("invoice_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("issuer_type", vat_issuer_type_enum, nullable=False),
        sa.Column("booking_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "payout_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payout_batches.payout_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("buyer_name", sa.String(length=255), nullable=False),
        sa.Column("buyer_tax_code", sa.String(length=64), nullable=False),
        sa.Column("buyer_address", sa.String(length=500), nullable=False),
        sa.Column("receiver_email", sa.String(length=255), nullable=False),
        sa.Column("subtotal_amount", sa.BigInteger(), nullable=False),
        sa.Column("vat_amount", sa.BigInteger(), nullable=False),
        sa.Column("total_amount", sa.BigInteger(), nullable=False),
        sa.Column("status", vat_invoice_status_enum, nullable=False, server_default=sa.text("'REGISTERED'")),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_vat_invoices_booking_id", "vat_invoices", ["booking_id"], unique=False)
    op.create_index("ix_vat_invoices_payout_id", "vat_invoices", ["payout_id"], unique=False)

    op.create_table(
        "refunds",
        sa.Column("refund_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "payment_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("payments.payment_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("booking_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("refund_amount", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", refund_status_enum, nullable=False, server_default=sa.text("'PROCESSING'")),
        sa.Column("refunded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_refunds_payment_id", "refunds", ["payment_id"], unique=False)
    op.create_index("ix_refunds_booking_id", "refunds", ["booking_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_refunds_booking_id", table_name="refunds")
    op.drop_index("ix_refunds_payment_id", table_name="refunds")
    op.drop_table("refunds")

    op.drop_index("ix_vat_invoices_payout_id", table_name="vat_invoices")
    op.drop_index("ix_vat_invoices_booking_id", table_name="vat_invoices")
    op.drop_table("vat_invoices")

    op.drop_index("ix_payments_gateway_txn_id", table_name="payments")
    op.drop_index("ix_payments_payout_id", table_name="payments")
    op.drop_index("ix_payments_hotel_id", table_name="payments")
    op.drop_index("ix_payments_booking_id", table_name="payments")
    op.drop_table("payments")

    op.drop_index("ix_payout_batches_hotel_id", table_name="payout_batches")
    op.drop_table("payout_batches")

    bind = op.get_bind()
    for enum_type in (
        vat_invoice_status_enum,
        vat_issuer_type_enum,
        refund_status_enum,
        payment_status_enum,
        payment_gateway_enum,
        payment_stage_enum,
        payout_status_enum,
    ):
        enum_type.drop(bind, checkfirst=True)
