"""Reconcile the legacy Beacon schema with current ORM models.

Revision ID: 20261212_05
Revises: 20261203_04

This migration is intentionally additive/forward-only for the legacy
hand-created schema found in the project database. It preserves existing
rows and old audit actor_id values.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261212_05"
down_revision = "20261203_04"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name, schema="public")


def _columns(name: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(name, schema="public")}


def _add_column(table: str, column: sa.Column) -> None:
    if column.name not in _columns(table):
        op.add_column(table, column)


def upgrade() -> None:
    # Function assignment audit attribution. Existing member attribution is retained.
    if _has_table("function_assignments"):
        cols = _columns("function_assignments")
        if "assigned_by" in cols:
            op.alter_column("function_assignments", "assigned_by", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
        if "assigned_by_admin_id" not in cols:
            op.add_column("function_assignments", sa.Column("assigned_by_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
        if _has_table("admins"):
            constraints = {c["name"] for c in sa.inspect(op.get_bind()).get_foreign_keys("function_assignments", schema="public")}
            if "fk_function_assignments_assigned_by_admin_id_admins" not in constraints:
                op.create_foreign_key(
                    "fk_function_assignments_assigned_by_admin_id_admins",
                    "function_assignments", "admins", ["assigned_by_admin_id"], ["id"], ondelete="RESTRICT",
                )

    # Independent admin reviewer attribution.
    if _has_table("membership_applications"):
        cols = _columns("membership_applications")
        if "reviewed_by_admin_id" not in cols:
            op.add_column("membership_applications", sa.Column("reviewed_by_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
        if _has_table("admins"):
            constraints = {c["name"] for c in sa.inspect(op.get_bind()).get_foreign_keys("membership_applications", schema="public")}
            if "fk_membership_applications_reviewed_by_admin_id_admins" not in constraints:
                op.create_foreign_key(
                    "fk_membership_applications_reviewed_by_admin_id_admins",
                    "membership_applications", "admins", ["reviewed_by_admin_id"], ["id"], ondelete="SET NULL",
                )

    # Current Admin model requires these values; only enforce after backfill.
    if _has_table("admins"):
        cols = _columns("admins")
        if "username" in cols:
            op.execute("UPDATE admins SET username = 'legacy-' || id::text WHERE username IS NULL OR btrim(username) = ''")
            op.alter_column("admins", "username", existing_type=sa.String(length=80), nullable=False)
        if "full_name" in cols:
            op.execute("UPDATE admins SET full_name = COALESCE(NULLIF(btrim(full_name), ''), COALESCE(NULLIF(username, ''), 'Administrator'))")
            op.alter_column("admins", "full_name", existing_type=sa.String(length=160), nullable=False)
        if "password_hash" in cols:
            # Do not invent credentials. Existing accounts without a hash are deactivated.
            op.execute("UPDATE admins SET is_active = FALSE WHERE password_hash IS NULL OR btrim(password_hash) = ''")
            # Keep nullable until credentials are explicitly provisioned.

    # Bring legacy actor_id audit table into the current normalized model without
    # deleting the old column or historical audit records.
    if _has_table("admin_audit_logs"):
        cols = _columns("admin_audit_logs")
        if "admin_id" not in cols:
            op.add_column("admin_audit_logs", sa.Column("admin_id", postgresql.UUID(as_uuid=True), nullable=True))
        if "member_actor_id" not in cols:
            op.add_column("admin_audit_logs", sa.Column("member_actor_id", postgresql.UUID(as_uuid=True), nullable=True))
        if "actor_label" not in cols:
            op.add_column("admin_audit_logs", sa.Column("actor_label", sa.String(length=200), nullable=True))
        op.execute("""
            UPDATE admin_audit_logs
            SET actor_label = COALESCE(actor_label, 'Legacy actor'),
                member_actor_id = COALESCE(member_actor_id, actor_id)
            WHERE actor_label IS NULL
        """)
        op.alter_column("admin_audit_logs", "actor_label", existing_type=sa.String(length=200), nullable=False)
        constraints = {c["name"] for c in sa.inspect(op.get_bind()).get_foreign_keys("admin_audit_logs", schema="public")}
        if "fk_admin_audit_logs_admin_id_admins" not in constraints:
            op.create_foreign_key("fk_admin_audit_logs_admin_id_admins", "admin_audit_logs", "admins", ["admin_id"], ["id"], ondelete="RESTRICT")
        if "fk_admin_audit_logs_member_actor_id_user_profiles" not in constraints:
            op.create_foreign_key("fk_admin_audit_logs_member_actor_id_user_profiles", "admin_audit_logs", "user_profiles", ["member_actor_id"], ["id"], ondelete="RESTRICT")
        # Legacy actor_id may refer to either an admin or a member. Do not reinterpret
        # that history automatically; label it and preserve actor_id unchanged.

    # Ensure the approval workflow has its function key on previously hand-created DBs.
    if _has_table("system_functions"):
        op.execute("""
            INSERT INTO system_functions (id, key, name, description, is_active)
            SELECT gen_random_uuid(), 'membership_application_review',
                   'Membership Application Review',
                   'Review pending membership applications and approve or reject them.',
                   TRUE
            WHERE NOT EXISTS (
                SELECT 1 FROM system_functions WHERE key = 'membership_application_review'
            )
        """)


def downgrade() -> None:
    # Data-preserving schema reconciliation is intentionally irreversible.
    raise RuntimeError("20261212_05 is forward-only; do not downgrade legacy schema reconciliation.")
