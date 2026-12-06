"""Roles y estructura académica."""
from alembic import op
import sqlalchemy as sa

revision = "0004_academic_roles"
down_revision = "0003_academic_email"
branch_labels = None
depends_on = None


def upgrade():
    roles = sa.table("roles", sa.column("name", sa.String))
    op.bulk_insert(roles, [{"name": "profesor"}, {"name": "estudiante"}])
    op.execute("""
        INSERT INTO user_roles (user_id, role)
        SELECT DISTINCT user_id, 'profesor' FROM user_roles
        WHERE role IN ('tutor', 'coordinador')
    """)
    op.execute("INSERT INTO user_roles (user_id, role) SELECT user_id, 'estudiante' FROM user_roles WHERE role = 'postulante'")
    op.execute("DELETE FROM user_roles WHERE role IN ('tutor', 'coordinador', 'postulante')")
    op.execute("DELETE FROM roles WHERE name IN ('tutor', 'coordinador', 'postulante')")
    section = "wa_pilot_sections.id"
    item = "academic_items.id"
    user = "users.id"
    op.create_table("academic_teachers",
                    sa.Column("section_id", sa.Integer, sa.ForeignKey(section), primary_key=True),
                    sa.Column("user_id", sa.Integer, sa.ForeignKey(user), primary_key=True))
    op.create_table("academic_items",
                    sa.Column("id", sa.Integer, primary_key=True),
                    sa.Column("section_id", sa.Integer, sa.ForeignKey(section), nullable=False),
                    sa.Column("author_id", sa.Integer, sa.ForeignKey(user), nullable=False),
                    sa.Column("parent_id", sa.Integer, sa.ForeignKey(item)),
                    sa.Column("kind", sa.String(24), nullable=False),
                    sa.Column("title", sa.Unicode(160), nullable=False),
                    sa.Column("body", sa.UnicodeText, nullable=False),
                    sa.Column("starts_at", sa.BigInteger),
                    sa.Column("published", sa.Boolean, nullable=False))
    op.create_index("ix_academic_items_section_id", "academic_items", ["section_id"])
    op.create_table("academic_comments",
                    sa.Column("id", sa.Integer, primary_key=True),
                    sa.Column("item_id", sa.Integer, sa.ForeignKey(item), nullable=False),
                    sa.Column("user_id", sa.Integer, sa.ForeignKey(user), nullable=False),
                    sa.Column("body", sa.UnicodeText, nullable=False),
                    sa.Column("created_at", sa.BigInteger, nullable=False))
    op.create_table("academic_inbox",
                    sa.Column("id", sa.Integer, primary_key=True),
                    sa.Column("section_id", sa.Integer, sa.ForeignKey(section), nullable=False),
                    sa.Column("sender_id", sa.Integer, sa.ForeignKey(user), nullable=False),
                    sa.Column("recipient_id", sa.Integer, sa.ForeignKey(user), nullable=False),
                    sa.Column("source", sa.String(24), nullable=False),
                    sa.Column("title", sa.Unicode(160), nullable=False),
                    sa.Column("body", sa.UnicodeText, nullable=False),
                    sa.Column("created_at", sa.BigInteger, nullable=False))
    op.create_index("ix_academic_inbox_recipient_id", "academic_inbox", ["recipient_id"])
    op.create_table("academic_grades",
                    sa.Column("item_id", sa.Integer, sa.ForeignKey(item), primary_key=True),
                    sa.Column("user_id", sa.Integer, sa.ForeignKey(user), primary_key=True),
                    sa.Column("score", sa.Integer, nullable=False),
                    sa.Column("rubric", sa.UnicodeText, nullable=False),
                    sa.Column("feedback", sa.UnicodeText, nullable=False))
    op.create_table("academic_attendance",
                    sa.Column("item_id", sa.Integer, sa.ForeignKey(item), primary_key=True),
                    sa.Column("user_id", sa.Integer, sa.ForeignKey(user), primary_key=True),
                    sa.Column("status", sa.String(16), nullable=False))
    op.create_table("academic_covers",
                    sa.Column("section_id", sa.Integer, sa.ForeignKey(section), primary_key=True),
                    sa.Column("proposed_url", sa.Unicode(500)),
                    sa.Column("approved_url", sa.Unicode(500)))


def downgrade():
    raise RuntimeError("Restaura una copia previa: la conversión de roles agrupa tutor y coordinador.")
