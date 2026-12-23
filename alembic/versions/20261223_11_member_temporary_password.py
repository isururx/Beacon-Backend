"""Require members to change administrator-issued temporary passwords."""

from alembic import op
import sqlalchemy as sa

revision = "20261223_11"
down_revision = "20261223_10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_profiles",
        sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("user_profiles", "must_change_password")
