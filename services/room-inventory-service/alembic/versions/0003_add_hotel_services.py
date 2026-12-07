from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_add_hotel_services"
down_revision: Union[str, Sequence[str], None] = "0002_rate_penalty_hotel_vat"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

hotel_service_category_enum = postgresql.ENUM(
    "DINING",
    "TRANSPORT",
    "LAUNDRY",
    "OTHER",
    name="hotel_service_category",
    create_type=False,
)


def upgrade() -> None:
    bind = op.get_bind()
    hotel_service_category_enum.create(bind, checkfirst=True)

    op.create_table(
        "hotel_services",
        sa.Column("service_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "hotel_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("hotels.hotel_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("category", hotel_service_category_enum, nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("unit_price", sa.BigInteger(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("unit_price >= 0", name="ck_hotel_services_unit_price_nonneg"),
    )
    op.create_index("ix_hotel_services_hotel_id", "hotel_services", ["hotel_id"])


def downgrade() -> None:
    op.drop_index("ix_hotel_services_hotel_id", table_name="hotel_services")
    op.drop_table("hotel_services")
    hotel_service_category_enum.drop(op.get_bind(), checkfirst=True)
