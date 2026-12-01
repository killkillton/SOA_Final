from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_align_stay_and_folio_enums"
down_revision: Union[str, Sequence[str], None] = "0001_init_stay"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE stay_status ADD VALUE IF NOT EXISTS 'CANCELLED'")
        op.execute("ALTER TYPE stay_status ADD VALUE IF NOT EXISTS 'NO_SHOW'")

    op.add_column(
        "stays",
        sa.Column("is_qr_valid", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column("stays", sa.Column("qr_invalidated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("stays", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))

    # Align folio_item_type enum with spec:
    # ROOM_CHARGE, SERVICE_CHARGE, VAT, EXTRA_CHARGE, EARLY_CHECKIN, LATE_CHECKOUT, ONLINE_PAYMENT, PAYMENT, ADJUSTMENT
    op.execute(
        """
        CREATE TYPE folio_item_type_new AS ENUM (
            'ROOM_CHARGE',
            'SERVICE_CHARGE',
            'VAT',
            'EXTRA_CHARGE',
            'EARLY_CHECKIN',
            'LATE_CHECKOUT',
            'ONLINE_PAYMENT',
            'PAYMENT',
            'ADJUSTMENT'
        )
        """
    )
    op.execute(
        """
        ALTER TABLE folio_items
        ALTER COLUMN item_type TYPE folio_item_type_new
        USING (
            CASE item_type::text
                WHEN 'SERVICE_FEE' THEN 'SERVICE_CHARGE'
                WHEN 'SERVICE' THEN 'EXTRA_CHARGE'
                WHEN 'MINIBAR' THEN 'EXTRA_CHARGE'
                WHEN 'LAUNDRY' THEN 'EXTRA_CHARGE'
                WHEN 'DAMAGE' THEN 'EXTRA_CHARGE'
                WHEN 'DAMAGE_FEE' THEN 'EXTRA_CHARGE'
                WHEN 'LATE_CHECKOUT_FEE' THEN 'LATE_CHECKOUT'
                ELSE item_type::text
            END
        )::folio_item_type_new
        """
    )
    op.execute("DROP TYPE folio_item_type")
    op.execute("ALTER TYPE folio_item_type_new RENAME TO folio_item_type")


def downgrade() -> None:
    op.drop_column("stays", "cancelled_at")
    op.drop_column("stays", "qr_invalidated_at")
    op.drop_column("stays", "is_qr_valid")
