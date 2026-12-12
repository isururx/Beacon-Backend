"""Reconcile legacy Beacon tables with the current ORM models.

Revision ID: 20261212_05
Revises: 20261203_04

This forward-only migration preserves existing rows and legacy audit identifiers.
For databases that were created manually, baseline the schema at 20261203_04
only after running the documented preflight against the target database.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261212_05"
down_revision = "20261203_04"
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return _inspector().has_table(name, schema="public")


def _columns(name: str) -> set[str]:
    return {c["name"] for c in _inspector().get_columns(name, schema="public")}


def upgrade() -> None:
    # Fail fast on unsupported schema shapes rather than silently producing a
    # partially reconciled database. This migration is for the inspected legacy
    # Beacon layout; unexpected layouts must be reconciled explicitly.
    required_tables = {
        "admins", "user_profiles", "membership_applications",
        "function_assignments", "system_functions", "admin_audit_logs",
    }
    missing_tables = required_tables - {
        name for name in required_tables if _has_table(name)
    }
    if missing_tables:
        raise RuntimeError(
            "Cannot reconcile legacy Beacon schema; missing tables: "
            + ", ".join(sorted(missing_tables))
        )

    expected_columns = {
        "admins": {"id", "username", "full_name", "password_hash", "is_active"},
        "user_profiles": {"id"},
        "membership_applications": {"id", "applicant_id", "reviewed_by", "status"},
        "function_assignments": {"id", "member_id", "function_id", "assigned_by"},
        "system_functions": {"id", "key", "name", "description", "is_active"},
        "admin_audit_logs": {"id", "actor_id", "action", "target_type"},
    }
    for table_name, expected in expected_columns.items():
        actual = _columns(table_name)
        missing = expected - actual
        if missing:
            raise RuntimeError(
                f"Cannot reconcile public.{table_name}; missing expected legacy "
                f"columns: {', '.join(sorted(missing))}"
            )

    if _has_table("function_assignments"):
        cols = _columns("function_assignments")
        if "assigned_by" in cols:
            legacy_assigned_by_fk = {
                item["name"]: item for item in _inspector().get_foreign_keys("function_assignments", schema="public")
            }.get("function_assignments_assigned_by_fkey")
            if legacy_assigned_by_fk and (
                legacy_assigned_by_fk.get("referred_table") != "user_profiles"
                or legacy_assigned_by_fk.get("constrained_columns") != ["assigned_by"]
            ):
                raise RuntimeError("Unexpected function_assignments.assigned_by foreign key; reconcile manually.")

        # The original FK on assigned_by still points to user_profiles.
        # Admin assignments write assigned_by_admin_id, so allow assigned_by
        # to be NULL while preserving all legacy values and the old FK.
        if "assigned_by" in cols:
            op.alter_column("function_assignments", "assigned_by", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
        if "assigned_by_admin_id" not in cols:
            op.add_column("function_assignments", sa.Column("assigned_by_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
        if _has_table("admins"):
            fks = {c["name"] for c in _inspector().get_foreign_keys("function_assignments", schema="public")}
            if "fk_function_assignments_assigned_by_admin_id_admins" not in fks:
                op.create_foreign_key(
                    "fk_function_assignments_assigned_by_admin_id_admins",
                    "function_assignments", "admins", ["assigned_by_admin_id"], ["id"], ondelete="RESTRICT",
                )

    if _has_table("membership_applications"):
        legacy_reviewed_by_fk = {
            item["name"]: item for item in _inspector().get_foreign_keys("membership_applications", schema="public")
        }.get("membership_applications_reviewed_by_fkey")
        if legacy_reviewed_by_fk and (
            legacy_reviewed_by_fk.get("referred_table") != "user_profiles"
            or legacy_reviewed_by_fk.get("constrained_columns") != ["reviewed_by"]
        ):
            raise RuntimeError("Unexpected membership_applications.reviewed_by foreign key; reconcile manually.")
        if "reviewed_by_admin_id" not in _columns("membership_applications"):
            op.add_column("membership_applications", sa.Column("reviewed_by_admin_id", postgresql.UUID(as_uuid=True), nullable=True))
        if _has_table("admins"):
            fks = {c["name"] for c in _inspector().get_foreign_keys("membership_applications", schema="public")}
            if "fk_membership_applications_reviewed_by_admin_id_admins" not in fks:
                op.create_foreign_key(
                    "fk_membership_applications_reviewed_by_admin_id_admins",
                    "membership_applications", "admins", ["reviewed_by_admin_id"], ["id"], ondelete="SET NULL",
                )
        # Preserve legacy reviewed_by -> user_profiles records. New admin
        # review attribution is stored separately in reviewed_by_admin_id.

    if _has_table("admins"):
        admin_indexes = {item["name"]: item for item in _inspector().get_indexes("admins", schema="public")}
        admin_unique_indexes = [
            item for item in admin_indexes.values()
            if item.get("unique") and item.get("column_names") == ["username"]
        ]
        if not admin_unique_indexes:
            raise RuntimeError("Expected unique admins.username index is missing; reconcile admin uniqueness manually.")
        if not any(item.get("unique") and item.get("column_names") == ["email"] for item in admin_indexes.values()):
            # A nullable, case-insensitive unique email constraint is represented
            # as a partial expression index in the observed production schema.
            if not any("lower((email)" in item.get("expressions", "") for item in admin_indexes.values()):
                raise RuntimeError("Expected unique admins.email index is missing; reconcile admin uniqueness manually.")
        cols = _columns("admins")
        # Preserve every existing administrator row and credential. Backfill
        # only nullable display/identifier fields, and do not touch is_active.
        if "username" in cols:
            op.execute("UPDATE admins SET username = 'legacy-' || id::text WHERE username IS NULL OR btrim(username) = ''")
            op.alter_column("admins", "username", existing_type=sa.String(length=80), nullable=False)
        if "full_name" in cols:
            op.execute("UPDATE admins SET full_name = COALESCE(NULLIF(btrim(full_name), ''), COALESCE(NULLIF(username, ''), 'Administrator'))")
            op.alter_column("admins", "full_name", existing_type=sa.String(length=160), nullable=False)

    if _has_table("admin_audit_logs"):
        cols = _columns("admin_audit_logs")
        legacy_actor_fk = {
            item["name"]: item for item in _inspector().get_foreign_keys("admin_audit_logs", schema="public")
        }.get("admin_audit_logs_actor_id_fkey")
        if legacy_actor_fk and (
            legacy_actor_fk.get("referred_table") != "user_profiles"
            or legacy_actor_fk.get("constrained_columns") != ["actor_id"]
        ):
            raise RuntimeError("Unexpected admin_audit_logs.actor_id foreign key; reconcile manually.")
        if "admin_id" not in cols:
            op.add_column("admin_audit_logs", sa.Column("admin_id", postgresql.UUID(as_uuid=True), nullable=True))
        if "member_actor_id" not in cols:
            op.add_column("admin_audit_logs", sa.Column("member_actor_id", postgresql.UUID(as_uuid=True), nullable=True))
        if "actor_label" not in cols:
            op.add_column("admin_audit_logs", sa.Column("actor_label", sa.String(length=200), nullable=True))
        if "actor_id" in cols:
            # Preserve the legacy actor_id and its existing FK unchanged. It is
            # not safe to classify historic actors as admins or members here.
            op.alter_column("admin_audit_logs", "actor_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
            op.execute("""
                UPDATE admin_audit_logs
                SET member_actor_id = actor_id
                WHERE member_actor_id IS NULL
                  AND actor_id IN (SELECT id FROM user_profiles)
            """)
        op.execute("""
            UPDATE admin_audit_logs
            SET actor_label = COALESCE(
                (SELECT full_name FROM admins WHERE admins.id = admin_audit_logs.admin_id),
                (SELECT full_name FROM user_profiles WHERE user_profiles.id = admin_audit_logs.member_actor_id),
                'Legacy actor'
            )
            WHERE actor_label IS NULL
        """)
        # Do not fabricate actor attribution for historical rows. Use the
        # descriptive actor_label only when no legacy actor reference exists.
        op.execute("""
            UPDATE admin_audit_logs
            SET actor_label = 'Legacy actor'
            WHERE actor_label IS NULL
        """)
        op.alter_column("admin_audit_logs", "actor_label", existing_type=sa.String(length=200), nullable=False)

        fks = {c["name"] for c in _inspector().get_foreign_keys("admin_audit_logs", schema="public")}
        if "fk_admin_audit_logs_admin_id_admins" not in fks:
            op.create_foreign_key("fk_admin_audit_logs_admin_id_admins", "admin_audit_logs", "admins", ["admin_id"], ["id"], ondelete="RESTRICT")
        if "fk_admin_audit_logs_member_actor_id_user_profiles" not in fks:
            op.create_foreign_key("fk_admin_audit_logs_member_actor_id_user_profiles", "admin_audit_logs", "user_profiles", ["member_actor_id"], ["id"], ondelete="RESTRICT")
        # Legacy rows may not have enough information to assign a modern actor.
        # Keep the constraint permissive for those records while preventing two actors.
        checks = {c["name"] for c in _inspector().get_check_constraints("admin_audit_logs", schema="public")}
        if "ck_admin_audit_logs_at_most_one_actor" not in checks:
            op.create_check_constraint(
                "ck_admin_audit_logs_at_most_one_actor", "admin_audit_logs",
                "NOT (admin_id IS NOT NULL AND member_actor_id IS NOT NULL)",
            )

    if _has_table("system_functions"):
        op.execute("""
            INSERT INTO system_functions (id, key, name, description, is_active)
            SELECT gen_random_uuid(), 'membership_application_review',
                   'Membership Application Review',
                   'Review pending membership applications and approve or reject them.', TRUE
            WHERE NOT EXISTS (
                SELECT 1 FROM system_functions WHERE key = 'membership_application_review'
            )
        """)


def downgrade() -> None:
    raise RuntimeError("20261212_05 is a forward-only legacy schema reconciliation.")
