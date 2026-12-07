from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_add_guest_profiles"
down_revision: Union[str, Sequence[str], None] = "0003_add_residency_export_logs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

id_document_type_enum = postgresql.ENUM(
    "CCCD",
    "PASSPORT",
    "STUDENT_ID",
    name="id_document_type",
    create_type=False,
)


def upgrade() -> None:
    op.create_table(
        "guest_profiles",
        sa.Column("guest_profile_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("id_document_type", id_document_type_enum, nullable=True),
        sa.Column("id_document_encrypted", sa.Text(), nullable=True),
        sa.Column("id_document_masked", sa.String(length=64), nullable=True),
        sa.Column("id_document_hash", sa.String(length=64), nullable=True),
        sa.Column("nationality", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_guest_profiles_user_id", "guest_profiles", ["user_id"])
    op.create_index("ix_guest_profiles_phone", "guest_profiles", ["phone"])
    op.create_index("ix_guest_profiles_email", "guest_profiles", ["email"])
    op.create_index("ix_guest_profiles_id_document_hash", "guest_profiles", ["id_document_hash"], unique=True)

    op.add_column(
        "stay_guests",
        sa.Column("guest_profile_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_stay_guests_guest_profile_id",
        "stay_guests",
        "guest_profiles",
        ["guest_profile_id"],
        ["guest_profile_id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_stay_guests_guest_profile_id", "stay_guests", ["guest_profile_id"])


def downgrade() -> None:
    op.drop_index("ix_stay_guests_guest_profile_id", table_name="stay_guests")
    op.drop_constraint("fk_stay_guests_guest_profile_id", "stay_guests", type_="foreignkey")
    op.drop_column("stay_guests", "guest_profile_id")

    op.drop_index("ix_guest_profiles_id_document_hash", table_name="guest_profiles")
    op.drop_index("ix_guest_profiles_email", table_name="guest_profiles")
    op.drop_index("ix_guest_profiles_phone", table_name="guest_profiles")
    op.drop_index("ix_guest_profiles_user_id", table_name="guest_profiles")
    op.drop_table("guest_profiles")
