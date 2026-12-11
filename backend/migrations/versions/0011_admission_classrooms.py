"""Track academic enrollments linked to approved admissions."""
from alembic import op
import sqlalchemy as sa

revision = "0011_admission_classrooms"
down_revision = "0010_academic_access"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "admission_classrooms",
        sa.Column("admission_id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("section_id", sa.Integer, sa.ForeignKey("wa_pilot_sections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_membership", sa.Boolean, nullable=False),
        sa.UniqueConstraint("section_id", "user_id"),
    )


def downgrade():
    op.drop_table("admission_classrooms")
