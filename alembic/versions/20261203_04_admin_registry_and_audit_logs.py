"""Create independent admin credentials and audit logs.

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
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("username", sa.String(length=80), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("full_name", sa.String(length=160), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
    )
    op.create_index("ix_admins_username", "admins", ["username"], unique=True)
    op.create_index("ix_admins_email", "admins", ["email"], unique=True)

    op.create_table(
        "admin_audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("admin_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("member_actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor_label", sa.String(length=200), nullable=False),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("target_type", sa.String(length=100), nullable=False),
        sa.Column("target_id", sa.String(length=100), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["admin_id"], ["admins.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["member_actor_id"], ["user_profiles.id"], ondelete="RESTRICT"),
        sa.CheckConstraint(
            "(admin_id IS NOT NULL AND member_actor_id IS NULL) OR (admin_id IS NULL AND member_actor_id IS NOT NULL)",
            name="ck_admin_audit_logs_exactly_one_actor",
        ),
    )
    op.create_index("ix_admin_audit_logs_admin_created", "admin_audit_logs", ["admin_id", "created_at"])
    op.create_index("ix_admin_audit_logs_member_created", "admin_audit_logs", ["member_actor_id", "created_at"])
    op.create_index("ix_admin_audit_logs_action_created", "admin_audit_logs", ["action", "created_at"])
    op.create_index("ix_admin_audit_logs_target", "admin_audit_logs", ["target_type", "target_id"])

    op.alter_column("function_assignments", "assigned_by", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.add_column("function_assignments", sa.Column("assigned_by_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_function_assignments_assigned_by_admin_id_admins",
        "function_assignments", "admins", ["assigned_by_admin_id"], ["id"], ondelete="RESTRICT",
    )
    op.add_column("membership_applications", sa.Column("reviewed_by_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_membership_applications_reviewed_by_admin_id_admins",
        "membership_applications", "admins", ["reviewed_by_admin_id"], ["id"], ondelete="SET NULL",
    )
    # Admin accounts are now provisioned independently with their own credentials.
    op.drop_column("user_profiles", "is_admin")


def downgrade() -> None:
    op.add_column("user_profiles", sa.Column("is_admin", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.drop_constraint("fk_membership_applications_reviewed_by_admin_id_admins", "membership_applications", type_="foreignkey")
    op.drop_column("membership_applications", "reviewed_by_admin_id")
    op.drop_constraint("fk_function_assignments_assigned_by_admin_id_admins", "function_assignments", type_="foreignkey")
    op.drop_column("function_assignments", "assigned_by_admin_id")
    op.alter_column("function_assignments", "assigned_by", existing_type=postgresql.UUID(as_uuid=True), nullable=False)
    op.drop_index("ix_admin_audit_logs_target", table_name="admin_audit_logs")
    op.drop_index("ix_admin_audit_logs_action_created", table_name="admin_audit_logs")
    op.drop_index("ix_admin_audit_logs_member_created", table_name="admin_audit_logs")
    op.drop_index("ix_admin_audit_logs_admin_created", table_name="admin_audit_logs")
    op.drop_table("admin_audit_logs")
    op.drop_index("ix_admins_email", table_name="admins")
    op.drop_index("ix_admins_username", table_name="admins")
    op.drop_table("admins")
