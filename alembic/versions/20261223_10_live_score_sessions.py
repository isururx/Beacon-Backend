"""Add standalone live score sessions and function assignment."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261223_10"
down_revision = "20261222_09"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "live_score_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("sport", sa.String(100), nullable=False),
        sa.Column("stage", sa.String(30), nullable=False),
        sa.Column("faculty_a_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("faculty_standings.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("faculty_b_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("faculty_standings.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("faculty_a_name", sa.String(160), nullable=False),
        sa.Column("faculty_b_name", sa.String(160), nullable=False),
        sa.Column("score_a", sa.String(40), nullable=False, server_default="0"),
        sa.Column("score_b", sa.String(40), nullable=False, server_default="0"),
        sa.Column("venue", sa.String(200), nullable=False, server_default=""),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_live_score_sessions_is_active", "live_score_sessions", ["is_active"])
    op.create_index("uq_live_score_single_active", "live_score_sessions", ["is_active"], unique=True, postgresql_where=sa.text("is_active IS TRUE"))
    op.execute("""
        INSERT INTO system_functions (id, key, name, description, is_active, created_at, updated_at)
        SELECT gen_random_uuid(), 'live_score_management', 'Live Score Management',
               'Operate and publish live match scores from the stadium.', true, now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM system_functions WHERE key = 'live_score_management')
    """)


def downgrade() -> None:
    op.execute("DELETE FROM system_functions WHERE key = 'live_score_management'")
    op.drop_index("uq_live_score_single_active", table_name="live_score_sessions")
    op.drop_index("ix_live_score_sessions_is_active", table_name="live_score_sessions")
    op.drop_table("live_score_sessions")
