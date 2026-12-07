"""Solicitudes de vinculación de números por el estudiante."""

from alembic import op
import sqlalchemy as sa

revision = "0007_whatsapp_link"
down_revision = "0006_user_preferences"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("wa_pilot_contacts", sa.Column("last_link_id", sa.String(24)))
    op.create_table(
        "wa_pilot_links",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("number", sa.String(16), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.BigInteger, nullable=False),
        sa.UniqueConstraint("digest", name="uq_wa_pilot_links_digest"),
    )


def downgrade():
    op.drop_table("wa_pilot_links")
    op.drop_column("wa_pilot_contacts", "last_link_id")
