"""Preferencias y foto del perfil."""

from alembic import op
import sqlalchemy as sa

revision = "0006_user_preferences"
down_revision = "0005_academic_delivery"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "user_preferences",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("locale", sa.String(5), nullable=False),
        sa.Column("avatar", sa.LargeBinary),
        sa.Column("avatar_version", sa.String(32)),
    )


def downgrade():
    op.drop_table("user_preferences")
