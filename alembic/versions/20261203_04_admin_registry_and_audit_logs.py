"""Create DB-managed admin registry and append-only audit logs.

Revision ID: 20261203_04
Revises: 20261203_03
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261203_04"
down_revision = "20261203_03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "admins",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["user_profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    # Preserve any existing administrators when migrating from user_profiles.is_admin.
    op.execute("""
        INSERT INTO admins (user_id)
        SELECT id FROM user_profiles WHERE is_admin IS TRUE
        ON CONFLICT (user_id) DO NOTHING
    """)
    op.create_table(
        "admin_audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("target_type", sa.String(length=100), nullable=False),
        sa.Column("target_id", sa.String(length=100), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["user_profiles.id"], ondelete="RESTRICT"),
    )
    op.create_index("ix_admin_audit_logs_actor_created", "admin_audit_logs", ["actor_id", "created_at"])
    op.create_index("ix_admin_audit_logs_action_created", "admin_audit_logs", ["action", "created_at"])
    op.create_index("ix_admin_audit_logs_target", "admin_audit_logs", ["target_type", "target_id"])
    op.drop_column("user_profiles", "is_admin")


def downgrade() -> None:
    op.add_column("user_profiles", sa.Column("is_admin", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.execute("""
        UPDATE user_profiles SET is_admin = TRUE
        WHERE id IN (SELECT user_id FROM admins)
    """)
    op.drop_index("ix_admin_audit_logs_target", table_name="admin_audit_logs")
    op.drop_index("ix_admin_audit_logs_action_created", table_name="admin_audit_logs")
    op.drop_index("ix_admin_audit_logs_actor_created", table_name="admin_audit_logs")
    op.drop_table("admin_audit_logs")
    op.drop_table("admins")
