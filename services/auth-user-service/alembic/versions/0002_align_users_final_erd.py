from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_align_users_final_erd"
down_revision: Union[str, Sequence[str], None] = "0001_create_users_table"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.add_column(
        "users",
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.drop_column("users", "nationality")

    # PostgreSQL has no ALTER TYPE ... DROP VALUE, so swap the enum type safely.
    op.execute("UPDATE users SET customer_segment = NULL WHERE customer_segment = 'FOREIGNER'")
    op.execute("ALTER TYPE customer_segment RENAME TO customer_segment_old")
    op.execute("CREATE TYPE customer_segment AS ENUM ('STUDENT', 'BUSINESS', 'SENIOR')")
    op.execute(
        "ALTER TABLE users ALTER COLUMN customer_segment TYPE customer_segment "
        "USING customer_segment::text::customer_segment"
    )
    op.execute("DROP TYPE customer_segment_old")


def downgrade() -> None:
    op.execute("ALTER TYPE customer_segment ADD VALUE IF NOT EXISTS 'FOREIGNER'")
    op.add_column("users", sa.Column("nationality", sa.String(length=100), nullable=True))
    op.drop_column("users", "updated_at")
    op.drop_column("users", "created_at")
