"""Add database-controlled administrator access and assignable functions.

Revision ID: 20261203_03
Revises: 20261203_02
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261203_03"
down_revision = "20261203_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_profiles",
        sa.Column("is_admin", sa.Boolean(), server_default=sa.false(), nullable=False),
    )

    op.create_table(
        "system_functions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_system_functions_key", "system_functions", ["key"], unique=True)

    op.create_table(
        "function_assignments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("function_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("member_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assigned_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["function_id"], ["system_functions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["member_id"], ["user_profiles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_by"], ["user_profiles.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("function_id", "member_id", name="uq_function_assignment_member"),
    )
    op.create_index("ix_function_assignments_function_id", "function_assignments", ["function_id"])
    op.create_index("ix_function_assignments_member_id", "function_assignments", ["member_id"])

    op.execute("""
        INSERT INTO system_functions (id, key, name, description, is_active)
        VALUES (
            gen_random_uuid(),
            'membership_application_review',
            'Membership Application Review',
            'Review pending membership applications and approve or reject them.',
            TRUE
        )
    """)


def downgrade() -> None:
    op.drop_index("ix_function_assignments_member_id", table_name="function_assignments")
    op.drop_index("ix_function_assignments_function_id", table_name="function_assignments")
    op.drop_table("function_assignments")
    op.drop_index("ix_system_functions_key", table_name="system_functions")
    op.drop_table("system_functions")
    op.drop_column("user_profiles", "is_admin")
