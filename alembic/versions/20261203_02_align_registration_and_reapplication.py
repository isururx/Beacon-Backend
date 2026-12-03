"""Align registration fields and allow membership reapplications.

Revision ID: 20261203_02
Revises: 20261203_01
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa

revision = "20261203_02"
down_revision = "20261203_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_profiles", sa.Column("name_with_initials", sa.String(length=80), nullable=True))
    op.add_column("user_profiles", sa.Column("first_name", sa.String(length=80), nullable=True))
    op.add_column("user_profiles", sa.Column("middle_name", sa.String(length=80), nullable=True))
    op.add_column("user_profiles", sa.Column("last_name", sa.String(length=80), nullable=True))
    op.execute(
        "UPDATE user_profiles SET "
        "name_with_initials = COALESCE(full_name, ''), "
        "first_name = COALESCE(full_name, ''), "
        "last_name = COALESCE(full_name, '') "
        "WHERE name_with_initials IS NULL"
    )
    op.alter_column("user_profiles", "name_with_initials", nullable=False)
    op.alter_column("user_profiles", "first_name", nullable=False)
    op.alter_column("user_profiles", "last_name", nullable=False)

    op.drop_index("ix_membership_applications_applicant_id", table_name="membership_applications")
    op.create_index(
        "ix_membership_applications_applicant_id",
        "membership_applications",
        ["applicant_id"],
        unique=False,
    )
    op.alter_column("membership_applications", "motivation", existing_type=sa.Text(), nullable=True)


def downgrade() -> None:
    op.alter_column("membership_applications", "motivation", existing_type=sa.Text(), nullable=False)
    op.drop_index("ix_membership_applications_applicant_id", table_name="membership_applications")
    op.create_index(
        "ix_membership_applications_applicant_id",
        "membership_applications",
        ["applicant_id"],
        unique=True,
    )
    op.drop_column("user_profiles", "last_name")
    op.drop_column("user_profiles", "middle_name")
    op.drop_column("user_profiles", "first_name")
    op.drop_column("user_profiles", "name_with_initials")
