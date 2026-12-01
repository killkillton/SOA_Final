from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_student_verifications"
down_revision: Union[str, Sequence[str], None] = "0002_align_users_final_erd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "DO $$ BEGIN "
        "CREATE TYPE student_verification_status AS ENUM ('PENDING', 'APPROVED', 'REJECTED'); "
        "EXCEPTION WHEN duplicate_object THEN NULL; "
        "END $$;"
    )

    op.create_table(
        "student_verification_requests",
        sa.Column("request_id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.user_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("edu_email", sa.String(length=255), nullable=False),
        sa.Column("student_id_number", sa.String(length=64), nullable=True),
        sa.Column("school_name", sa.String(length=255), nullable=True),
        sa.Column("otp_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "status",
            postgresql.ENUM("PENDING", "APPROVED", "REJECTED", name="student_verification_status", create_type=False),
            nullable=False,
            server_default="PENDING",
        ),
        sa.Column("reviewed_by_admin_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reject_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_student_verification_requests_user_id",
        "student_verification_requests",
        ["user_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_student_verification_requests_user_id", table_name="student_verification_requests")
    op.drop_table("student_verification_requests")
    op.execute("DROP TYPE IF EXISTS student_verification_status")
