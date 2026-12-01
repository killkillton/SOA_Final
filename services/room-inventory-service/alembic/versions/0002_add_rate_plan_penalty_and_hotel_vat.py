from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_rate_penalty_hotel_vat"
down_revision: Union[str, Sequence[str], None] = "0001_init_room_inventory"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("hotels", sa.Column("vat_rate", sa.Numeric(precision=4, scale=2), nullable=True))
    op.add_column(
        "rate_plans",
        sa.Column(
            "cancellation_penalty_rate",
            sa.Numeric(precision=5, scale=4),
            nullable=False,
            server_default="0.5000",
        ),
    )


def downgrade() -> None:
    op.drop_column("rate_plans", "cancellation_penalty_rate")
    op.drop_column("hotels", "vat_rate")
