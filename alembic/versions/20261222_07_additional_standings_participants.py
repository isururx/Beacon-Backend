"""Add additional UOC sports standings participants."""
from alembic import op

revision = "20261222_07"
down_revision = "20261222_06"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # These are included as standings participants at the product owner's
    # request, although some are institutes/campuses rather than faculties.
    op.execute("""
        INSERT INTO faculty_standings
            (id, faculty_key, faculty_name, short_name, logo, men_points, women_points)
        SELECT gen_random_uuid(), seed.faculty_key, seed.faculty_name,
               seed.short_name, '', 0, 0
        FROM (VALUES
            ('graduate-studies', 'Faculty of Graduate Studies', 'FGS'),
            ('ucsc', 'University of Colombo School of Computing', 'UCSC'),
            ('sri-palee-campus', 'Sri Palee Campus', 'SPC'),
            ('uciars', 'University of Colombo Institute of Agro-Technology and Rural Sciences', 'UCIARS')
        ) AS seed(faculty_key, faculty_name, short_name)
        WHERE NOT EXISTS (
            SELECT 1 FROM faculty_standings existing
            WHERE existing.faculty_key = seed.faculty_key
        )
    """)


def downgrade() -> None:
    op.execute("""
        DELETE FROM faculty_standings
        WHERE faculty_key IN (
            'graduate-studies', 'ucsc', 'sri-palee-campus', 'uciars'
        )
    """)
