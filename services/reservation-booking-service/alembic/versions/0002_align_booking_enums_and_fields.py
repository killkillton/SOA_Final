from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_align_booking_enums"
down_revision: Union[str, Sequence[str], None] = "0001_init_reservation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE booking_status ADD VALUE IF NOT EXISTS 'CHECKED_IN'")

    # Standardize booking_source ONLINE -> OTA cleanly
    op.execute("CREATE TYPE booking_source_new AS ENUM ('OTA', 'WALK_IN')")
    op.execute(
        """
        ALTER TABLE bookings
        ALTER COLUMN source DROP DEFAULT,
        ALTER COLUMN source TYPE booking_source_new
        USING (
            CASE source::text
                WHEN 'ONLINE' THEN 'OTA'
                ELSE source::text
            END
        )::booking_source_new,
        ALTER COLUMN source SET DEFAULT 'OTA'
        """
    )
    op.execute("DROP TYPE booking_source")
    op.execute("ALTER TYPE booking_source_new RENAME TO booking_source")

    op.add_column("bookings", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "bookings",
        sa.Column("cancellation_penalty_amount", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.add_column(
        "bookings",
        sa.Column("refunded_amount", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.add_column(
        "bookings",
        sa.Column("late_arrival_notified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )


def downgrade() -> None:
    op.drop_column("bookings", "late_arrival_notified")
    op.drop_column("bookings", "refunded_amount")
    op.drop_column("bookings", "cancellation_penalty_amount")
    op.drop_column("bookings", "cancelled_at")
