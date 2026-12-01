from typing import Sequence, Union

from alembic import op

revision: str = "0003_payment_failed_status"
down_revision: Union[str, Sequence[str], None] = "0002_vat_void_refund_payout"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE payment_status ADD VALUE IF NOT EXISTS 'FAILED'")


def downgrade() -> None:
    # PostgreSQL enums do not support dropping individual values cleanly.
    pass
