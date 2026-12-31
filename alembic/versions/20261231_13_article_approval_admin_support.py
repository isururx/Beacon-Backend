"""Seed article approval and support administrator review attribution."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261231_13"
down_revision = "20261231_12"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("reviewer_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("articles", sa.Column("review_locked_by_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_articles_reviewer_admin_id_admins", "articles", "admins", ["reviewer_admin_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_articles_review_locked_by_admin_id_admins", "articles", "admins", ["review_locked_by_admin_id"], ["id"], ondelete="SET NULL")
    op.execute(sa.text("""
        INSERT INTO system_functions (id, key, name, description, is_active, created_at, updated_at)
        SELECT gen_random_uuid(), 'article_approval', 'Article approval',
               'Review, approve, reject and manage submitted Beacon articles.', TRUE, now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM system_functions WHERE key = 'article_approval')
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM system_functions
        WHERE key = 'article_approval'
          AND NOT EXISTS (
              SELECT 1 FROM function_assignments
              WHERE function_assignments.function_id = system_functions.id
          )
    """))
    op.drop_constraint("fk_articles_review_locked_by_admin_id_admins", "articles", type_="foreignkey")
    op.drop_constraint("fk_articles_reviewer_admin_id_admins", "articles", type_="foreignkey")
    op.drop_column("articles", "review_locked_by_admin_id")
    op.drop_column("articles", "reviewer_admin_id")
