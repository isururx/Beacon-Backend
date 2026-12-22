"""Store per-faculty points awarded by completed sports events."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261222_08"
down_revision = "20261222_07"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sports_matches",
        sa.Column("faculty_points", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("sports_matches", "faculty_points")
