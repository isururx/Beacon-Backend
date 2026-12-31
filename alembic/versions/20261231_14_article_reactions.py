"""Add member article reactions."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261231_14"
down_revision = "20261231_13"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "article_reactions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("article_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("articles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("member_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("article_id", "member_id", name="uq_article_reactions_article_member"),
    )
    op.create_index("ix_article_reactions_article_id", "article_reactions", ["article_id"])
    op.create_index("ix_article_reactions_member_id", "article_reactions", ["member_id"])


def downgrade() -> None:
    op.drop_index("ix_article_reactions_member_id", table_name="article_reactions")
    op.drop_index("ix_article_reactions_article_id", table_name="article_reactions")
    op.drop_table("article_reactions")
