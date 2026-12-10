"""Separate admissions identity from academic access."""
from alembic import op
import sqlalchemy as sa

revision = "0010_academic_access"
down_revision = "0009_native_coordinator"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("academic_access",
                    sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"),
                              primary_key=True),
                    sa.Column("role", sa.String(32), nullable=False),
                    sa.CheckConstraint("role = 'estudiante'", name="ck_academic_access_role"))


def downgrade():
    op.drop_table("academic_access")
