"""Cola de correo académico."""
from alembic import op
import sqlalchemy as sa

revision = "0003_academic_email"
down_revision = "0002_whatsapp_pilot"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "academic_email_notices",
        sa.Column("event_key", sa.String(80), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("section_id", sa.Integer(), sa.ForeignKey("wa_pilot_sections.id"), nullable=False),
        sa.Column("subject", sa.Unicode(180), nullable=False),
        sa.Column("body", sa.Unicode(2200), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
    )
    op.create_index("ix_academic_email_notices_status", "academic_email_notices", ["status"])


def downgrade():
    op.drop_index("ix_academic_email_notices_status", table_name="academic_email_notices")
    op.drop_table("academic_email_notices")
