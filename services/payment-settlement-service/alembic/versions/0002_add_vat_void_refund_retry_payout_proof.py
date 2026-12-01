from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_vat_void_refund_payout"
down_revision: Union[str, Sequence[str], None] = "0001_init_payment"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE vat_invoice_status ADD VALUE IF NOT EXISTS 'VOID'")

    op.add_column(
        "refunds",
        sa.Column(
            "gateway",
            postgresql.ENUM("VNPAY", "MOMO", "CASH", name="payment_gateway", create_type=False),
            nullable=True,
        ),
    )
    op.add_column("refunds", sa.Column("gateway_refund_id", sa.String(length=128), nullable=True))
    op.add_column("refunds", sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("refunds", sa.Column("last_error", sa.Text(), nullable=True))
    op.add_column("refunds", sa.Column("processed_by_user_id", postgresql.UUID(as_uuid=True), nullable=True))

    op.add_column("payout_batches", sa.Column("transfer_reference", sa.String(length=128), nullable=True))
    op.add_column("payout_batches", sa.Column("bank_name", sa.String(length=128), nullable=True))
    op.add_column("payout_batches", sa.Column("bank_account_number", sa.String(length=64), nullable=True))
    op.add_column("payout_batches", sa.Column("transfer_note", sa.Text(), nullable=True))
    op.add_column("payout_batches", sa.Column("approved_by_user_id", postgresql.UUID(as_uuid=True), nullable=True))


def downgrade() -> None:
    op.drop_column("payout_batches", "approved_by_user_id")
    op.drop_column("payout_batches", "transfer_note")
    op.drop_column("payout_batches", "bank_account_number")
    op.drop_column("payout_batches", "bank_name")
    op.drop_column("payout_batches", "transfer_reference")

    op.drop_column("refunds", "processed_by_user_id")
    op.drop_column("refunds", "last_error")
    op.drop_column("refunds", "retry_count")
    op.drop_column("refunds", "gateway_refund_id")
    op.drop_column("refunds", "gateway")
