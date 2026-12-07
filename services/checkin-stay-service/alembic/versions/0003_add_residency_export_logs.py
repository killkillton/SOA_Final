from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_add_residency_export_logs"
down_revision: Union[str, Sequence[str], None] = "0002_align_stay_and_folio_enums"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

residency_export_format_enum = postgresql.ENUM(
    "CSV",
    "XLSX",
    name="residency_export_format",
    create_type=False,
)


def upgrade() -> None:
    residency_export_format_enum.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "residency_export_logs",
        sa.Column("export_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("hotel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("exported_by_staff_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("date_from", sa.Date(), nullable=True),
        sa.Column("date_to", sa.Date(), nullable=True),
        sa.Column("file_format", residency_export_format_enum, nullable=False),
        sa.Column("guest_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("exported_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_residency_export_logs_hotel_id", "residency_export_logs", ["hotel_id"])
    op.create_index("ix_residency_export_logs_exported_at", "residency_export_logs", ["exported_at"])


def downgrade() -> None:
    op.drop_index("ix_residency_export_logs_exported_at", table_name="residency_export_logs")
    op.drop_index("ix_residency_export_logs_hotel_id", table_name="residency_export_logs")
    op.drop_table("residency_export_logs")
    residency_export_format_enum.drop(op.get_bind(), checkfirst=True)
