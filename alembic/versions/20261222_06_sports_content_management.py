"""Add sports content management tables and function assignment."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261222_06"
down_revision = "20261212_05"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "faculty_standings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("faculty_key", sa.String(80), nullable=False),
        sa.Column("faculty_name", sa.String(160), nullable=False),
        sa.Column("short_name", sa.String(30), nullable=False),
        sa.Column("logo", sa.String(500), nullable=False, server_default=""),
        sa.Column("men_points", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("women_points", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("faculty_key", name="uq_faculty_standings_faculty_key"),
    )
    op.create_table(
        "sports_matches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("sport", sa.String(100), nullable=False),
        sa.Column("category", sa.String(10), nullable=False),
        sa.Column("faculty_a", sa.String(160), nullable=False),
        sa.Column("faculty_b", sa.String(160), nullable=False),
        sa.Column("score_a", sa.String(80)),
        sa.Column("score_b", sa.String(80)),
        sa.Column("match_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("venue", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="upcoming"),
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "sports_live_updates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("sport", sa.String(100), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("venue", sa.String(200), nullable=False),
        sa.Column("score_home", sa.String(80)),
        sa.Column("score_away", sa.String(80)),
        sa.Column("status", sa.String(20), nullable=False, server_default="live"),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.execute("""
        INSERT INTO system_functions (id, key, name, description, is_active, created_at, updated_at)
        SELECT gen_random_uuid(), 'sports_content_management', 'Sports Content Management',
               'Manage faculty standings, match schedules and results, and live sports updates.', true, now(), now()
        WHERE NOT EXISTS (SELECT 1 FROM system_functions WHERE key = 'sports_content_management')
    """)
    op.execute("""
        INSERT INTO faculty_standings
            (id, faculty_key, faculty_name, short_name, logo, men_points, women_points)
        VALUES
            (gen_random_uuid(), 'arts', 'Faculty of Arts', 'ARTS', '/images/faculties/Arts.jpg', 42, 42),
            (gen_random_uuid(), 'education', 'Faculty of Education', 'EDU', '/images/faculties/Education.jpg', 38, 38),
            (gen_random_uuid(), 'indigenous-medicine', 'Faculty of Indigenous Medicine', 'FIM', '/images/faculties/Indigenous Medicine.jpg', 34, 34),
            (gen_random_uuid(), 'law', 'Faculty of Law', 'LAW', '/images/faculties/Law.jpg', 31, 31),
            (gen_random_uuid(), 'management-finance', 'Faculty of Management & Finance', 'FMF', '/images/faculties/Fmf.png', 29, 29),
            (gen_random_uuid(), 'medicine', 'Faculty of Medicine', 'MED', '/images/faculties/Medicine.jpg', 26, 26),
            (gen_random_uuid(), 'nursing', 'Faculty of Nursing', 'NURS', '/images/faculties/Nursing.jpg', 23, 23),
            (gen_random_uuid(), 'science', 'Faculty of Science', 'SCI', '/images/faculties/Science.jpg', 20, 20),
            (gen_random_uuid(), 'technology', 'Faculty of Technology', 'TECH', '/images/faculties/Technology.jpg', 17, 17)
    """)


def downgrade() -> None:
    op.execute("DELETE FROM system_functions WHERE key = 'sports_content_management'")
    op.drop_table("sports_live_updates")
    op.drop_table("sports_matches")
    op.drop_table("faculty_standings")
