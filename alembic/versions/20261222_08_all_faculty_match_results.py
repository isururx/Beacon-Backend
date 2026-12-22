"""Support all-faculty match results and additive standings points."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261222_08"
down_revision = "20261222_07"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("sports_matches", "category", existing_type=sa.String(10), nullable=True)
    op.alter_column("sports_matches", "faculty_a", existing_type=sa.String(160), nullable=True)
    op.alter_column("sports_matches", "faculty_b", existing_type=sa.String(160), nullable=True)
    op.add_column(
        "sports_matches",
        sa.Column("faculty_results", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("sports_matches", "faculty_results")
    # Keep legacy columns nullable so existing all-faculty events remain valid.
